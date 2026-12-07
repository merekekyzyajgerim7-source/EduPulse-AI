"""ИИ-модуль EduPulse: прогноз академической задолженности методами машинного обучения (scikit-learn).

Что делает модуль
  * Обучающая выборка хранится в SQLite (таблица ml_training_data): признаки студентов прошлых наборов
    и итог — появилась ли у студента академическая задолженность по итогам сессии (1) или нет (0).
  * Обучаются ДВА алгоритма — логистическая регрессия и случайный лес. На отложенной тестовой части
    (25 %) сравниваются accuracy, precision, recall, F1; для прогноза выбирается модель с лучшим F1.
  * Для текущего студента признаки считаются из таблиц attendance / grades / academic_debts,
    модель выдаёт вероятность задолженности и объяснение: насколько каждый признак повышает
    или понижает вероятность (признак по очереди заменяется на типичное значение из выборки).
  * Модель сохраняется в файл рядом с базой (joblib) и переобучается кнопкой «Переобучить модель».

Ограничения (показываются и в интерфейсе)
  * Демонстрационная обучающая выборка синтетическая: она сгенерирована с закономерностями,
    похожими на реальные. На данных вуза модель нужно переобучить.
  * Модель видит только 6 признаков и не знает о болезни, работе, семейных причинах и т. п.
  * Вероятность — это оценка, а не решение: окончательное решение принимает тьютор.
"""
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

FEATURES = ["absence_pct", "avg_grade", "fails_streak", "open_debts", "grade_drop", "course"]
FEATURE_RU = {
    "absence_pct": "Пропуски, %",
    "avg_grade": "Средний балл",
    "fails_streak": "Двойки подряд",
    "open_debts": "Открытые долги",
    "grade_drop": "Падение успеваемости",
    "course": "Курс",
}
ALGO_RU = {"logreg": "Логистическая регрессия", "forest": "Случайный лес"}
MIN_ROWS = 40          # меньше — обучать бессмысленно
HIGH_PROB, MEDIUM_PROB = 0.6, 0.3
LIMITATIONS = [
    "Обучающая выборка демонстрационная (синтетическая) — на реальных данных вуза модель нужно переобучить.",
    "Модель учитывает только 6 признаков и не знает о болезни, работе или семейных причинах.",
    "Вероятность — подсказка для тьютора, а не окончательное решение.",
]


# --------------------------------------------------------------------------- генерация выборки
def generate_dataset(n=400, seed=42, noise=0.5, absence_shift=1.0):
    """Синтетический «архив» студентов прошлых наборов.

    noise — сила случайных факторов, которые модель не видит (чем больше, тем труднее прогноз);
    absence_shift — множитель пропусков (>1 — выборка с более «проблемными» студентами).
    Возвращает список словарей с признаками FEATURES и меткой outcome (0/1).
    """
    rng = np.random.default_rng(seed)
    course = rng.integers(1, 5, n)
    absence = np.clip(rng.gamma(2.0, 8.0, n) * absence_shift, 0, 85)
    avg = np.clip(4.35 - 0.022 * absence + rng.normal(0, 0.4, n), 2, 5)
    streak = np.clip(rng.poisson(np.maximum(0, (4.0 - avg) * 1.6)), 0, 6)
    debts = np.clip(rng.poisson(np.maximum(0, (4.1 - avg) * 1.1 + absence / 45)), 0, 5)
    drop = np.clip(rng.normal(0.25 + absence / 70, 0.4, n), 0, 3)
    logit = (-3.1 + 0.055 * absence + 0.45 * streak + 0.75 * debts + 0.8 * drop
             - 0.7 * (avg - 3.6) - 0.15 * (course - 2.5) + rng.normal(0, noise, n))
    outcome = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    rows = []
    for i in range(n):
        rows.append({"absence_pct": round(float(absence[i]), 1), "avg_grade": round(float(avg[i]), 2),
                     "fails_streak": int(streak[i]), "open_debts": int(debts[i]),
                     "grade_drop": round(float(drop[i]), 2), "course": int(course[i]), "outcome": int(outcome[i])})
    return rows


# Три набора для проверки модели (требование: минимум три разных набора данных)
TEST_DATASETS = [
    ("A. Базовый архив", dict(n=400, seed=101, noise=0.5)),
    ("B. Много случайных факторов", dict(n=400, seed=202, noise=1.6)),
    ("C. Больше пропусков", dict(n=400, seed=303, noise=0.5, absence_shift=1.7)),
]


def _xy(rows):
    X = np.array([[float(r[f]) for f in FEATURES] for r in rows])
    y = np.array([int(r["outcome"]) for r in rows])
    return X, y


def _make(algo):
    if algo == "logreg":
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))
    return RandomForestClassifier(n_estimators=200, max_depth=5, min_samples_leaf=4,
                                  class_weight="balanced", random_state=0)


def _metrics(y_true, y_pred):
    return {"accuracy": round(accuracy_score(y_true, y_pred), 3),
            "precision": round(precision_score(y_true, y_pred, zero_division=0), 3),
            "recall": round(recall_score(y_true, y_pred, zero_division=0), 3),
            "f1": round(f1_score(y_true, y_pred, zero_division=0), 3),
            "confusion": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist()}


def train_models(rows, seed=0):
    """Обучает оба алгоритма, сравнивает на тестовой части и возвращает лучший (по F1)."""
    if len(rows) < MIN_ROWS:
        raise ValueError(f"Для обучения нужно минимум {MIN_ROWS} записей, сейчас {len(rows)}")
    X, y = _xy(rows)
    if len(set(y.tolist())) < 2:
        raise ValueError("В обучающей выборке должны быть оба исхода (0 и 1)")
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=seed, stratify=y)
    results = {}
    for algo in ("logreg", "forest"):
        m = _make(algo).fit(Xtr, ytr)
        results[algo] = {"model": m, **_metrics(yte, m.predict(Xte))}
    best = max(results, key=lambda a: (results[a]["f1"], results[a]["accuracy"]))
    model = results[best]["model"]
    return {
        "algo": best, "model": model,
        "comparison": {a: {k: v for k, v in r.items() if k != "model"} for a, r in results.items()},
        "importance": _importance(model, Xte, yte),
        "baseline": np.median(Xtr, axis=0).tolist(),   # «типичный студент» для объяснения
        "n_train": len(ytr), "n_test": len(yte), "positive_share": round(float(y.mean()), 3),
    }


def _importance(model, X, y):
    """Важность признаков (permutation importance): насколько падает точность без признака, в %."""
    from sklearn.inspection import permutation_importance
    r = permutation_importance(model, X, y, n_repeats=8, random_state=0, scoring="accuracy")
    imp = np.maximum(r.importances_mean, 0)
    total = float(imp.sum()) or 1.0
    return {f: round(100 * float(v) / total, 1) for f, v in zip(FEATURES, imp)}


def evaluate_datasets():
    """Проверка на трёх разных наборах: обучение и тест внутри каждого набора."""
    out = []
    for name, params in TEST_DATASETS:
        rows = generate_dataset(**params)
        t = train_models(rows)
        best = t["comparison"][t["algo"]]
        out.append({"name": name, "rows": len(rows), "positive_share": t["positive_share"], "algo": t["algo"],
                    "accuracy": best["accuracy"], "precision": best["precision"], "recall": best["recall"],
                    "f1": best["f1"], "comparison": t["comparison"]})
    return out


def explain(trained, features):
    """Вероятность и вклад каждого признака для одного студента."""
    model, base = trained["model"], trained["baseline"]
    x = np.array([[float(features[f]) for f in FEATURES]])
    p = float(model.predict_proba(x)[0, 1])
    b = np.array([base])
    pb = float(model.predict_proba(b)[0, 1])
    # Вклад признака = среднее двух оценок: (1) насколько упадёт вероятность, если у студента заменить
    # признак на типичное значение; (2) насколько вырастет вероятность у типичного студента с таким значением.
    contrib = []
    for i, f in enumerate(FEATURES):
        x2 = x.copy()
        x2[0, i] = base[i]
        removed = p - float(model.predict_proba(x2)[0, 1])          # убрали признак у студента
        b2 = b.copy()
        b2[0, i] = x[0, i]
        added = float(model.predict_proba(b2)[0, 1]) - pb             # дали признак «типичному» студенту
        delta = (removed + added) / 2
        contrib.append({"feature": f, "name": FEATURE_RU[f], "value": features[f],
                        "typical": round(base[i], 2), "delta": round(100 * delta, 1)})
    contrib.sort(key=lambda c: -abs(c["delta"]))
    level = "high" if p >= HIGH_PROB else "medium" if p >= MEDIUM_PROB else "low"
    return {"probability": round(p, 3), "level": level, "contributions": contrib}


# --------------------------------------------------------------------------- сервис приложения
class MLService:
    """Связь ИИ-модели с базой данных приложения."""

    def __init__(self, db, risk):
        self.db, self.risk = db, risk
        self.path = Path(db.path).with_suffix(".model.joblib") if db.path != ":memory:" else None
        self._trained = None

    # -- выборка
    def ensure_training_data(self):
        if self.db.val("SELECT COUNT(*) FROM ml_training_data", default=0) == 0:
            self.db.conn.executemany(
                "INSERT INTO ml_training_data(absence_pct,avg_grade,fails_streak,open_debts,grade_drop,course,outcome,source)"
                " VALUES(?,?,?,?,?,?,?,?)",
                [tuple(r[f] for f in FEATURES) + (r["outcome"], "архив (демо)") for r in generate_dataset()])
            self.db.conn.commit()

    def training_rows(self):
        return self.db.all("SELECT * FROM ml_training_data ORDER BY record_id")

    # -- обучение
    def train(self):
        self.ensure_training_data()
        t = train_models(self.training_rows())
        self._trained = t
        if self.path:
            try:
                joblib.dump(t, self.path)
            except OSError:
                pass
        self.db.run("INSERT INTO integration_log(source,event,status,message,created_at) VALUES(?,?,?,?,datetime('now','localtime'))",
                    ("ml", "Обучение модели ИИ", "ok",
                     f"{ALGO_RU[t['algo']]}: F1={t['comparison'][t['algo']]['f1']}, записей {t['n_train'] + t['n_test']}"))
        return t

    def trained(self):
        if self._trained is None and self.path and self.path.exists():
            try:
                self._trained = joblib.load(self.path)
            except Exception:          # повреждённый или несовместимый файл — просто обучаем заново
                self._trained = None
        if self._trained is None:
            self.train()
        return self._trained

    # -- прогноз по данным студента из БД
    def features(self, sid):
        m = self.risk.metrics(sid)
        course = self.db.val("SELECT g.course FROM students s LEFT JOIN groups_ g ON g.group_id=s.group_id "
                             "WHERE s.student_id=?", (sid,), 1)
        return {"absence_pct": m["absence_pct"], "avg_grade": m["avg_grade"] or 0.0, "fails_streak": m["streak"],
                "open_debts": m["open_debts"], "grade_drop": m["drop"], "course": course or 1,
                "_lessons": m["lessons"], "_grades": len(self.db.all("SELECT 1 FROM grades WHERE student_id=?", (sid,)))}

    def predict(self, sid):
        f = self.features(sid)
        if f["_grades"] == 0 or f["_lessons"] == 0:
            return {"state": "no_data", "features": f}
        t = self.trained()
        r = explain(t, f)
        r.update({"state": "ok", "features": f, "algo": t["algo"], "algo_ru": ALGO_RU[t["algo"]],
                  "n_train": t["n_train"] + t["n_test"]})
        return r

    def probabilities(self, sids):
        """Быстрый пакетный прогноз для таблицы студентов: {student_id: вероятность или None}."""
        t, out, rows, ids = self.trained(), {}, [], []
        for sid in sids:
            f = self.features(sid)
            if f["_grades"] and f["_lessons"]:
                rows.append([float(f[k]) for k in FEATURES])
                ids.append(sid)
            else:
                out[sid] = None
        if rows:
            for sid, p in zip(ids, t["model"].predict_proba(np.array(rows))[:, 1]):
                out[sid] = round(float(p), 3)
        return out

    def summary(self):
        t = self.trained()
        return {"algo": t["algo"], "algo_ru": ALGO_RU[t["algo"]], "comparison": t["comparison"],
                "importance": t["importance"], "n_train": t["n_train"], "n_test": t["n_test"],
                "positive_share": t["positive_share"]}
