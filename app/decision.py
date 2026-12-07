"""Выбор меры поддержки: многокритериальное сравнение альтернатив (теория принятия решений).

Альтернативы — меры поддержки (таблица support_options). Критерии:
  * fit    — соответствие проблемам студента (выгода, 0–10). Считается из разбора индекса риска:
             насколько мера направлена на те факторы, которые у студента выражены сильнее всего;
  * effect — ожидаемый эффект по экспертной оценке (выгода, 1–10);
  * hours  — затраты времени сотрудников, ч (затрата: меньше — лучше);
  * weeks  — время до результата, нед. (затрата: меньше — лучше).

Методы
  1. Метод взвешенной суммы (SAW): r = x / max для выгоды, r = min / x для затрат; балл = Σ wᵢ·rᵢ / Σ wᵢ · 100.
  2. TOPSIS — проверка: близость к идеальному решению C = d⁻ / (d⁺ + d⁻).
  Если оба метода выбрали одну меру — решение устойчиво к выбору метода.
  Дополнительно — анализ чувствительности: меняем каждый вес на ±25 % и смотрим, сохраняется ли лидер.

Связь с ИИ: если включено «учитывать прогноз ИИ», вес критерия «ожидаемый эффект» умножается на
(1 + p), где p — вероятность задолженности от модели: чем выше риск, тем важнее сильная мера.
"""
import math

CRITERIA = [
    {"code": "fit", "name": "Соответствие проблемам", "kind": "benefit", "unit": "/10"},
    {"code": "effect", "name": "Ожидаемый эффект", "kind": "benefit", "unit": "/10"},
    {"code": "hours", "name": "Затраты времени, ч", "kind": "cost", "unit": " ч"},
    {"code": "weeks", "name": "Время до результата, недель", "kind": "cost", "unit": " нед."},
]
DEFAULT_WEIGHTS = {"fit": 45, "effect": 30, "hours": 10, "weeks": 15}
FACTORS = {"absence": "fit_absence", "fails_streak": "fit_fails", "debts": "fit_debts", "dynamics": "fit_dynamics"}
FACTOR_RU = {"absence": "пропуски", "fails_streak": "двойки подряд", "debts": "долги", "dynamics": "падение успеваемости"}

# Экспертные оценки по умолчанию: (название, эффект, часы, недели, направленность на пропуски/двойки/долги/динамику)
DEFAULT_OPTIONS = [
    ("Беседа с тьютором", 4, 1, 1, 1.0, 0.1, 0.1, 0.4),
    ("Консультация по предмету", 7, 3, 2, 0.0, 1.0, 0.5, 0.7),
    ("Дополнительные занятия", 9, 12, 4, 0.1, 0.9, 0.6, 1.0),
    ("График пересдач", 8, 2, 3, 0.0, 0.3, 1.0, 0.2),
    ("Связь с родителями", 6, 1.5, 2, 0.9, 0.3, 0.3, 0.4),
    ("Пересмотр графика", 4, 2, 3, 0.6, 0.1, 0.4, 0.3),
]


# --------------------------------------------------------------------------- чистые функции расчёта
def fit_score(option, severity):
    """Соответствие меры проблемам студента, 0–10. severity: {фактор: 0..1} из разбора индекса риска."""
    total = sum(severity.values())
    if total <= 0:
        return 0.0
    s = sum(severity[f] * option[col] for f, col in FACTORS.items())
    return round(10 * s / total, 2)


def apply_ai(weights, probability):
    """Учёт прогноза ИИ: вес «ожидаемого эффекта» растёт вместе с вероятностью задолженности."""
    w = dict(weights)
    if probability is not None:
        w["effect"] = round(w["effect"] * (1 + probability), 1)
    return w


def validate(alternatives, weights):
    if len(alternatives) < 2:
        raise ValueError("Для сравнения нужно минимум две меры поддержки")
    if any(weights.get(c["code"], 0) < 0 for c in CRITERIA):
        raise ValueError("Веса критериев не могут быть отрицательными")
    if sum(weights.get(c["code"], 0) for c in CRITERIA) <= 0:
        raise ValueError("Задайте хотя бы один ненулевой вес критерия")
    for a in alternatives:
        for c in CRITERIA:
            v = a["values"][c["code"]]
            if v < 0 or (c["kind"] == "cost" and v <= 0):
                raise ValueError(f"Некорректное значение «{c['name']}» у меры «{a['name']}»")


def _normalized(alternatives):
    """Нормализация SAW: всё в 0..1, где 1 — лучшее значение."""
    out = {}
    for c in CRITERIA:
        vals = [a["values"][c["code"]] for a in alternatives]
        if c["kind"] == "benefit":
            mx = max(vals)
            out[c["code"]] = [v / mx if mx > 0 else 0.0 for v in vals]
        else:
            mn = min(vals)
            out[c["code"]] = [mn / v for v in vals]
    return out


def saw(alternatives, weights):
    total = sum(weights[c["code"]] for c in CRITERIA)
    norm = _normalized(alternatives)
    scores, parts = [], []
    for i, _ in enumerate(alternatives):
        p = {c["code"]: weights[c["code"]] * norm[c["code"]][i] / total * 100 for c in CRITERIA}
        parts.append(p)
        scores.append(sum(p.values()))
    return scores, parts


def topsis(alternatives, weights):
    total = sum(weights[c["code"]] for c in CRITERIA)
    v = {}
    for c in CRITERIA:
        col = [a["values"][c["code"]] for a in alternatives]
        den = math.sqrt(sum(x * x for x in col)) or 1.0
        v[c["code"]] = [weights[c["code"]] / total * x / den for x in col]
    best = {c["code"]: (max if c["kind"] == "benefit" else min)(v[c["code"]]) for c in CRITERIA}
    worst = {c["code"]: (min if c["kind"] == "benefit" else max)(v[c["code"]]) for c in CRITERIA}
    out = []
    for i, _ in enumerate(alternatives):
        dp = math.sqrt(sum((v[k][i] - best[k]) ** 2 for k in v))
        dm = math.sqrt(sum((v[k][i] - worst[k]) ** 2 for k in v))
        out.append(dm / (dp + dm) if dp + dm > 0 else 0.0)
    return out


def _winner(alternatives, weights):
    scores, _ = saw(alternatives, weights)
    return max(range(len(scores)), key=lambda i: scores[i])


def sensitivity(alternatives, weights, step=0.25):
    """Меняем каждый вес на ±step и проверяем, остаётся ли лидер тем же."""
    leader = _winner(alternatives, weights)
    changes = []
    for c in CRITERIA:
        for k in (1 - step, 1 + step):
            w = dict(weights)
            w[c["code"]] = weights[c["code"]] * k
            if sum(w.values()) <= 0:
                continue
            j = _winner(alternatives, w)
            if j != leader:
                changes.append({"criterion": c["name"], "factor": k, "new_leader": alternatives[j]["name"]})
    return {"stable": not changes, "changes": changes}


def decide(alternatives, weights):
    """Полный расчёт: рейтинг по SAW, проверка TOPSIS, объяснение и чувствительность."""
    validate(alternatives, weights)
    scores, parts = saw(alternatives, weights)
    closeness = topsis(alternatives, weights)
    order = sorted(range(len(alternatives)), key=lambda i: (-scores[i], -closeness[i]))
    t_order = sorted(range(len(alternatives)), key=lambda i: -closeness[i])
    rows = []
    for rank, i in enumerate(order, 1):
        a = alternatives[i]
        rows.append({"name": a["name"], "option_id": a.get("option_id"), "values": a["values"],
                     "saw": round(scores[i], 1), "topsis": round(closeness[i], 3), "rank": rank,
                     "topsis_rank": t_order.index(i) + 1, "parts": {k: round(v, 1) for k, v in parts[i].items()}})
    best, second = rows[0], rows[1]
    adv = sorted(((c["name"], best["parts"][c["code"]] - second["parts"][c["code"]]) for c in CRITERIA),
                 key=lambda x: -x[1])
    return {"rows": rows, "best": best, "second": second, "weights": weights,
            "methods_agree": t_order[0] == order[0],
            "advantages": [(n, round(d, 1)) for n, d in adv if d > 0.05],
            "weaknesses": [(n, round(d, 1)) for n, d in adv if d < -0.05],
            "margin": round(best["saw"] - second["saw"], 1),
            "sensitivity": sensitivity(alternatives, weights)}


# --------------------------------------------------------------------------- сервис (работа с БД)
class DecisionService:
    def __init__(self, db, risk, ml=None):
        self.db, self.risk, self.ml = db, risk, ml

    def ensure_options(self):
        if self.db.val("SELECT COUNT(*) FROM support_options", default=0) == 0:
            self.db.conn.executemany(
                "INSERT INTO support_options(name,effect,hours,weeks,fit_absence,fit_fails,fit_debts,fit_dynamics)"
                " VALUES(?,?,?,?,?,?,?,?)", DEFAULT_OPTIONS)
            self.db.conn.commit()

    def options(self, active_only=True):
        self.ensure_options()
        return self.db.all("SELECT * FROM support_options" + (" WHERE active=1" if active_only else "")
                           + " ORDER BY option_id")

    @staticmethod
    def validate_option(d):
        errs = []
        if not str(d.get("name", "")).strip():
            errs.append("Укажите название меры")
        if not 1 <= float(d.get("effect", 0)) <= 10:
            errs.append("Эффект — от 1 до 10")
        if float(d.get("hours", 0)) <= 0:
            errs.append("Затраты времени должны быть больше 0")
        if float(d.get("weeks", 0)) <= 0:
            errs.append("Время до результата должно быть больше 0")
        for col in FACTORS.values():
            if not 0 <= float(d.get(col, 0)) <= 1:
                errs.append("Направленность меры — от 0 до 1")
                break
        return errs

    def save_option(self, d, option_id=None):
        errs = self.validate_option(d)
        if errs:
            raise ValueError("; ".join(errs))
        vals = (d["name"].strip(), d["effect"], d["hours"], d["weeks"],
                d["fit_absence"], d["fit_fails"], d["fit_debts"], d["fit_dynamics"])
        if option_id:
            self.db.run("UPDATE support_options SET name=?,effect=?,hours=?,weeks=?,fit_absence=?,fit_fails=?,"
                        "fit_debts=?,fit_dynamics=? WHERE option_id=?", vals + (option_id,))
            return option_id
        return self.db.run("INSERT INTO support_options(name,effect,hours,weeks,fit_absence,fit_fails,fit_debts,"
                           "fit_dynamics) VALUES(?,?,?,?,?,?,?,?)", vals)

    def delete_option(self, option_id):
        if self.db.val("SELECT COUNT(*) FROM support_options WHERE active=1", default=0) <= 2:
            raise ValueError("Для сравнения нужно минимум две меры поддержки")
        self.db.run("DELETE FROM support_options WHERE option_id=?", (option_id,))

    def severity(self, sid):
        res = self.risk.calculate(sid, save=False)
        return {p["code"]: p["score"] for p in res["parts"] if p["code"] in FACTORS}

    def compare(self, sid, weights=None, use_ai=True):
        sev = self.severity(sid)
        alts = []
        for o in self.options():
            alts.append({"option_id": o["option_id"], "name": o["name"],
                         "values": {"fit": fit_score(o, sev), "effect": o["effect"],
                                    "hours": o["hours"], "weeks": o["weeks"]}})
        prob = None
        if use_ai and self.ml is not None:
            try:
                p = self.ml.predict(sid)
                prob = p["probability"] if p.get("state") == "ok" else None
            except Exception:
                prob = None
        base = dict(weights or DEFAULT_WEIGHTS)
        eff = apply_ai(base, prob) if use_ai else base
        r = decide(alts, eff)
        r.update({"severity": sev, "probability": prob, "base_weights": base})
        return r
