"""Вкладка «Модель ИИ»: качество модели, сравнение алгоритмов, важность признаков, проверка на 3 наборах данных."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QHeaderView, QScrollArea, QVBoxLayout, QWidget

from ..ml_model import ALGO_RU, FEATURE_RU, LIMITATIONS, evaluate_datasets
from .common import btn, cell, info, make_table, warn
from .theme import CHART, SUCCESS
from .widgets import BarChart, card, label

SHORT = {"absence_pct": "Пропуски", "avg_grade": "Ср. балл", "fails_streak": "Двойки", "open_debts": "Долги",
         "grade_drop": "Падение", "course": "Курс"}


class MLAdminTab(QScrollArea):
    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)

        top = card()
        top.layout().addWidget(label("Модель ИИ: прогноз академической задолженности", "h2"))
        top.layout().addWidget(label(
            "Задача — классификация: по 6 признакам студента (пропуски, средний балл, двойки подряд, открытые долги, "
            "падение успеваемости, курс) модель оценивает вероятность появления задолженности. Обучающая выборка "
            "хранится в таблице ml_training_data. Обучаются два алгоритма scikit-learn, на тестовой части (25%) "
            "выбирается лучший по F1.", "muted", True))
        self.summary = label("", None, True)
        top.layout().addWidget(self.summary)
        row = QHBoxLayout()
        row.addWidget(btn("Переобучить модель", None, self.retrain))
        row.addWidget(btn("Проверить на 3 наборах данных", "ghost", self.run_datasets))
        row.addStretch()
        top.layout().addLayout(row)
        v.addWidget(top)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        cmp_card = card()
        cmp_card.layout().addWidget(label("Сравнение алгоритмов (тестовая выборка)", "h2"))
        self.t_cmp = make_table(["Алгоритм", "Accuracy", "Precision", "Recall", "F1", "Матрица ошибок", "Выбран"])
        self.t_cmp.setMinimumHeight(120)
        cmp_card.layout().addWidget(self.t_cmp)
        cmp_card.layout().addWidget(label(
            "Accuracy — доля верных ответов; Precision — сколько из «будет долг» оказались правы; Recall — какую долю "
            "реальных должников модель нашла; F1 — баланс Precision и Recall. Матрица: [[верно «нет», ложная тревога], "
            "[пропущенный должник, верно «да»]].", "muted", True))
        mid.addWidget(cmp_card, 3)
        imp_card = card()
        imp_card.layout().addWidget(label("Важность признаков", "h2"))
        self.imp_chart = BarChart("%")
        imp_card.layout().addWidget(self.imp_chart)
        imp_card.layout().addWidget(label("Насколько падает точность модели, если перемешать признак "
                                          "(permutation importance).", "muted", True))
        mid.addWidget(imp_card, 2)
        v.addLayout(mid)

        ds = card()
        ds.layout().addWidget(label("Проверка на трёх разных наборах данных", "h2"))
        self.t_ds = make_table(["Набор данных", "Записей", "Доля «долг»", "Лучший алгоритм", "Accuracy", "Precision",
                                "Recall", "F1"])
        self.t_ds.setMinimumHeight(140)
        ds.layout().addWidget(self.t_ds)
        self.ds_note = label("Нажмите «Проверить на 3 наборах данных».", "muted", True)
        ds.layout().addWidget(self.ds_note)
        v.addWidget(ds)

        lim = card()
        lim.layout().addWidget(label("Ограничения модели", "h2"))
        for t in LIMITATIONS:
            lim.layout().addWidget(label("• " + t, None, True))
        v.addWidget(lim)
        v.addStretch()
        self.setWidget(body)
        for t, cols in ((self.t_cmp, (0, 5)), (self.t_ds, (0, 3))):
            for c in cols:
                t.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)

    # ------------------------------------------------------------------ данные
    def refresh(self):
        try:
            s = self.svc.ml.summary()
        except Exception as e:
            self.summary.setText(f"Модель ИИ недоступна: {e}")
            return
        best = s["comparison"][s["algo"]]
        self.summary.setText(
            f"Текущая модель: {s['algo_ru']} · обучающая часть {s['n_train']} записей, тестовая {s['n_test']} · "
            f"доля студентов с задолженностью {round(s['positive_share'] * 100)}% · "
            f"Accuracy {best['accuracy']:.2f} · F1 {best['f1']:.2f}")
        self.t_cmp.setRowCount(0)
        for algo, m in s["comparison"].items():
            i = self.t_cmp.rowCount()
            self.t_cmp.insertRow(i)
            chosen = algo == s["algo"]
            vals = [cell(ALGO_RU[algo], bold=True), cell(f"{m['accuracy']:.2f}"), cell(f"{m['precision']:.2f}"),
                    cell(f"{m['recall']:.2f}"), cell(f"{m['f1']:.2f}", bold=True), cell(str(m["confusion"])),
                    cell("✓ да" if chosen else "нет", color=SUCCESS[1] if chosen else None, bold=chosen)]
            for c, it in enumerate(vals):
                self.t_cmp.setItem(i, c, it)
        imp = sorted(s["importance"].items(), key=lambda kv: -kv[1])
        palette = [CHART["primary"]] * len(imp)
        self.imp_chart.set_data([(SHORT[f], v, col) for (f, v), col in zip(imp, palette)])

    def retrain(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.svc.ml.train()
        except ValueError as e:
            warn(self, str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh()
        info(self, "Модель переобучена на данных из базы")

    def run_datasets(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = evaluate_datasets()
        finally:
            QApplication.restoreOverrideCursor()
        self.t_ds.setRowCount(0)
        for r in res:
            i = self.t_ds.rowCount()
            self.t_ds.insertRow(i)
            vals = [cell(r["name"], bold=True), cell(r["rows"]), cell(f"{round(r['positive_share'] * 100)}%"),
                    cell(ALGO_RU[r["algo"]]), cell(f"{r['accuracy']:.2f}"), cell(f"{r['precision']:.2f}"),
                    cell(f"{r['recall']:.2f}"), cell(f"{r['f1']:.2f}", bold=True)]
            for c, it in enumerate(vals):
                self.t_ds.setItem(i, c, it)
        worst = min(res, key=lambda r: r["f1"])
        self.ds_note.setText(
            f"Вывод: лучший результат на каждом наборе показан выше. Хуже всего — «{worst['name']}» (F1 "
            f"{worst['f1']:.2f}): когда на исход сильно влияют неучтённые факторы, точность прогноза падает.")
