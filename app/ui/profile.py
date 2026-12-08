from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from ..grade_model import predict_next_grade
from ..services import ACTION_STATUSES, ATT_RU, LEVEL_RU, fmt_date, initials
from .common import FormDialog, btn, cell, confirm, level_cell, make_table, selected_id, status_cell, warn
from .decision_panel import DecisionPanel
from .forecast_panel import ForecastPanel
from .students import student_dialog
from .theme import CHART, DANGER, PRIMARY, PRIMARY_SOFT, SUCCESS, WARNING
from .widgets import Gauge, Heatmap, LineChart, RiskBadge, card, label, splitter


def action_dialog(svc, parent, student_id=None, action_type="Беседа с тьютором"):
    studs = svc.students.list()
    types = ["Беседа с тьютором", "Консультация по предмету", "Дополнительные занятия",
             "График пересдач", "Связь с родителями", "Пересмотр графика"]
    types += [o["name"] for o in svc.decision.options() if o["name"] not in types]
    fields = [
        {"key": "student_id", "label": "Студент", "type": "combo", "required": True, "default": student_id,
         "options": [(s["student_id"], f"{s['full_name']} · {s['group_code']}") for s in studs]},
        {"key": "action_type", "label": "Вид меры", "type": "combo", "default": action_type,
         "options": [(t, t) for t in types]},
        {"key": "deadline", "label": "Срок", "type": "date"},
        {"key": "responsible", "label": "Ответственный", "default": svc.user["full_name"] if svc.user else ""},
        {"key": "status", "label": "Статус", "type": "combo", "default": "Запланировано", "options": [(s, s) for s in ACTION_STATUSES]},
    ]
    return FormDialog("Назначить меру поддержки", fields, parent, ok_text="Назначить")


class ProfilePage(QWidget):
    back = Signal()
    changed = Signal()
    goto_measures = Signal()

    def __init__(self, svc, can_edit=True):
        super().__init__()
        self.svc, self.can_edit, self.sid, self.data = svc, can_edit, None, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        head = card(QHBoxLayout(), (20, 16, 20, 16), 18)
        self.avatar = QLabel("")
        self.avatar.setFixedSize(76, 76)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar.setStyleSheet(f"background:{PRIMARY_SOFT};color:{PRIMARY};border-radius:38px;font-size:24px;font-weight:700;")
        head.layout().addWidget(self.avatar)
        info = QVBoxLayout()
        self.name = label("", "h1")
        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        info.addWidget(self.name)
        info.addLayout(self.chips)
        row = QHBoxLayout()
        row.addWidget(btn("← К списку", "ghost", self.back.emit))
        if can_edit:
            row.addWidget(btn("Редактировать", "ghost", self.edit))
        row.addWidget(btn("Пересчитать индекс", "ghost", self.recalc))
        row.addStretch()
        info.addLayout(row)
        head.layout().addLayout(info, 1)
        gcol = QVBoxLayout()
        self.gauge, self.badge = Gauge(), RiskBadge()
        gcol.addWidget(self.gauge, 0, Qt.AlignmentFlag.AlignHCenter)
        gcol.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignHCenter)
        head.layout().addLayout(gcol)
        lay.addWidget(head)

        tabs = QHBoxLayout()
        self.tab_btns = []
        self.stack = QStackedWidget()
        for i, name in enumerate(["Обзор", "Посещаемость", "Оценки", "Задолженности", "Меры поддержки", "История", "Учебный прогноз", "Выбор меры"]):
            b = btn(name, "tab")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.show_tab(i))
            tabs.addWidget(b)
            self.tab_btns.append(b)
        tabs.addStretch()
        lay.addLayout(tabs)
        lay.addWidget(self.stack, 1)
        self._build_tabs()
        self.show_tab(0)

    def _build_tabs(self):
        ov = QWidget()
        g = QVBoxLayout(ov)
        g.setContentsMargins(0, 0, 8, 0)
        g.setSpacing(12)
        self.crit_card = card()
        self.crit_card.layout().addWidget(label("Разбор индекса риска", "h2"))
        self.crit_box = QVBoxLayout()
        self.crit_box.setSpacing(10)
        self.crit_card.layout().addLayout(self.crit_box)
        self.crit_card.layout().addStretch()
        self.ai = card()
        self.ai.setProperty("tone", "info")
        self.ai.layout().addWidget(label("Прогноз оценки и меры поддержки", "h2"))
        self.rec_box = QVBoxLayout()
        self.ai.layout().addLayout(self.rec_box)
        self.ai.layout().addStretch()
        self.ai.layout().addWidget(btn("Назначить меру поддержки", None, self.assign))
        g.addWidget(splitter([self.crit_card, self.ai], [3, 2]))
        self.ml_card = card()
        self.ml_card.setProperty("tone", "info")
        self.ml_box = QVBoxLayout()
        self.ml_box.setSpacing(6)
        self.ml_card.layout().addLayout(self.ml_box)
        g.addWidget(self.ml_card)
        hc, gc, dc = card(), card(), card()
        self.heat, self.grades_chart = Heatmap(), LineChart(2, 5)
        hc.layout().addWidget(label("Посещаемость (5 недель)", "h2"))
        hc.layout().addWidget(self.heat)
        hc.layout().addWidget(label("✓ был · ✕ пропуск · У уважительная причина", "muted"))
        gc.layout().addWidget(label("Динамика оценок", "h2"))
        gc.layout().addWidget(self.grades_chart)
        dc.layout().addWidget(label("Академические долги", "h2"))
        self.debt_box = QVBoxLayout()
        dc.layout().addLayout(self.debt_box)
        dc.layout().addStretch()
        g.addWidget(splitter([hc, gc, dc]))
        g.addStretch()
        # обзор прокручивается: на маленьком экране карточки не сжимаются и текст не наезжает друг на друга
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(ov)
        self.stack.addWidget(scroll)
        self.t_att = make_table(["Дата", "Предмет", "Статус"])
        self.t_gr = make_table(["Дата", "Предмет", "Оценка", "Преподаватель"])
        self.t_debt = make_table(["Предмет", "Тип", "Статус", "Срок"])
        self.t_act = make_table(["Вид меры", "Срок", "Ответственный", "Статус"])
        self.t_hist = make_table(["Дата", "Событие", "Значение"])
        for t in (self.t_att, self.t_gr, self.t_debt, self.t_act, self.t_hist):
            self.stack.addWidget(t)
        self.forecast = ForecastPanel(self.svc)      # права доступа проверяет сервис прогноза
        self.stack.addWidget(self.forecast)
        self.decision = DecisionPanel(self.svc, self.can_edit)
        self.decision.assign_measure.connect(self.assign)
        self.stack.addWidget(self.decision)

    def show_tab(self, i):
        self.stack.setCurrentIndex(i)
        for k, b in enumerate(self.tab_btns):
            b.setChecked(k == i)

    @staticmethod
    def _clear(box):
        while box.count():
            it = box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                ProfilePage._clear(it.layout())

    def load(self, sid):
        self.sid = sid
        self.refresh()
        self.show_tab(0)

    def refresh(self):
        if not self.sid:
            return
        d = self.data = self.svc.students.profile(self.sid)
        if not d:
            self.back.emit()
            return
        st, risk = d["student"], d["risk"]
        self.avatar.setText(initials(st["full_name"]))
        self.name.setText(st["full_name"])
        self._clear(self.chips)
        for t in (f"Группа {st['group_code']}", f"Поступление {st['enroll_year']}", f"Статус: {st['status']}", st["email"] or "email не указан"):
            c = QLabel(t)
            c.setObjectName("chip")
            self.chips.addWidget(c)
        self.chips.addStretch()
        self.gauge.set_value(risk["score"], risk["level"])
        self.badge.set_level(risk["level"])
        self._clear(self.crit_box)
        for p in risk["parts"]:
            self.crit_box.addWidget(label(p["name"], "h2", True))
            self.crit_box.addWidget(label(
                f"значение {p['value']:g} · порог {p['threshold']:g} · вес {p['weight']:g}% · вклад {p['contribution']:.0f}", "muted", True))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(p["score"] * 100))
            bar.setTextVisible(False)
            bar.setProperty("level", "high" if p["score"] >= .75 else "medium" if p["score"] >= .4 else "low")
            self.crit_box.addWidget(bar)
        self._clear(self.rec_box)
        self._clear(self.ml_box)
        self._ml_block()
        gv = [g["value"] for g in d["grades"]]
        prediction = predict_next_grade(gv)
        if prediction:
            summary = (
                f"Линейная регрессия · следующая оценка {prediction['prediction']:.2f} из 5. "
                f"Учтено оценок: {prediction['count']}. Ошибка на последней оценке: "
                f"{prediction['last_error']:.2f}. Модель учитывает общий тренд по всем предметам."
            )
        else:
            summary = "Для прогноза следующей оценки нужны минимум четыре оценки."
        self.rec_box.addWidget(label(summary, "muted", True))
        for t in d["recommendations"]:
            self.rec_box.addWidget(label("• " + t, None, True))
        self._heat(d["attendance"])
        self.grades_chart.set_data([fmt_date(g["grade_date"])[:5] for g in d["grades"]], [("Оценки", gv, CHART["primary"])])
        self._clear(self.debt_box)
        debts = d["debts"] or []
        for x in debts:
            self.debt_box.addWidget(label(f"{x['subject']} — {x['debt_type']} · {x['status']} · до {fmt_date(x['deadline'])}", None, True))
        if not debts:
            self.debt_box.addWidget(label("Задолженностей нет", "muted"))
        self._fill(self.t_att, [[fmt_date(a["lesson_date"]), a["subject"], ATT_RU[a["present"]]] for a in d["attendance"]])
        self._fill(self.t_gr, [[fmt_date(g["grade_date"]), g["subject"], g["value"], g["teacher"] or "—"] for g in reversed(d["grades"])])
        self._fill(self.t_debt, [[x["subject"], x["debt_type"], x["status"], fmt_date(x["deadline"])] for x in debts])
        self._fill(self.t_act, [[a["action_type"], fmt_date(a["deadline"]), a["responsible"] or "—", a["status"]] for a in d["actions"]])
        hist = [[fmt_date(h["calculated_at"]), "Расчёт индекса риска", f"{h['score']} ({LEVEL_RU[h['level']]})"] for h in d["history"]]
        hist += [[fmt_date(a["created_at"]), "Оповещение", f"{a['message']} [{a['status']}]"] for a in d["alerts"]]
        self._fill(self.t_hist, hist)
        self.forecast.load(self.sid)
        self.decision.load(self.sid)

    def _ml_block(self):
        """ИИ-прогноз: вероятность задолженности, на каких данных он основан и что на него влияет."""
        try:
            r = self.svc.ml.predict(self.sid)
        except Exception as e:                 # ИИ не должен ломать профиль
            self.ml_box.addWidget(label(f"Модель ИИ недоступна: {e}", "muted", True))
            return
        if r["state"] != "ok":
            self.ml_box.addWidget(label("ИИ: недостаточно данных — нужны оценки и посещаемость студента.", "muted", True))
            return
        pr = r["probability"] * 100
        pct = round(pr)
        shown = f"{pr:.1f}" if pr > 99 or pr < 1 else f"{pct}"
        color = {"high": DANGER[1], "medium": WARNING[1], "low": SUCCESS[1]}[r["level"]]
        head = label(f"ИИ-прогноз: вероятность академической задолженности {shown}%", "h2", True)
        head.setStyleSheet(f"color:{color};")
        self.ml_box.addWidget(head)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(pct)
        bar.setTextVisible(False)
        bar.setProperty("level", r["level"])
        self.ml_box.addWidget(bar)
        f = r["features"]
        self.ml_box.addWidget(label(
            f"Модель: {r['algo_ru']}, обучена на {r['n_train']} записях. "
            f"Данные студента из БД: пропуски {f['absence_pct']:g}% · средний балл {f['avg_grade']:g} · "
            f"двойки подряд {f['fails_streak']} · открытые долги {f['open_debts']} · "
            f"падение успеваемости {f['grade_drop']:g} · курс {f['course']}", "muted", True))
        parts = [f"{c['name'].replace(', %', '')} {'+' if c['delta'] > 0 else '−'}{abs(c['delta']):g}%"
                 for c in r["contributions"][:3] if abs(c["delta"]) >= 0.5]
        if parts:
            self.ml_box.addWidget(label("Почему: " + " · ".join(parts), None, True))
        if r["level"] == "high":
            self.ml_box.addWidget(label("Решение: назначить меру поддержки в первую очередь", None, True))
        self.ml_box.addWidget(label("Ограничение: прогноз — подсказка, решение принимает тьютор.", "muted", True))

    def _heat(self, att):
        by = {}
        for a in att:
            by.setdefault(a["lesson_date"], []).append(a["present"])
        today = date.today()
        start = today - timedelta(days=today.weekday() + 28)
        weeks = []
        for w in range(5):
            row = []
            for dday in range(7):
                dt = (start + timedelta(days=w * 7 + dday)).isoformat()
                v = by.get(dt)
                row.append(None if not v else 0 if 0 in v else 2 if 2 in v else 1)
            weeks.append(row)
        self.heat.set_cells(weeks)

    @staticmethod
    def _fill(table, rows):
        table.setRowCount(0)
        for r in rows:
            i = table.rowCount()
            table.insertRow(i)
            for c, v in enumerate(r):
                table.setItem(i, c, cell(v))

    def recalc(self):
        self.svc.risk.calculate(self.sid)
        self.refresh()
        self.changed.emit()
        self.svc.notify("Индекс риска пересчитан")

    def edit(self):
        dlg = student_dialog(self.svc, self, self.svc.students.get(self.sid))
        if dlg.exec():
            try:
                self.svc.students.update(self.sid, dlg.values())
            except ValueError as e:
                return warn(self, str(e))
            self.refresh()
            self.changed.emit()
            self.svc.notify("Изменения сохранены")

    def assign(self, action_type="Беседа с тьютором"):
        dlg = action_dialog(self.svc, self, self.sid, action_type or "Беседа с тьютором")
        if dlg.exec():
            v = dlg.values()
            self.svc.support.create(v["student_id"], v["action_type"], v["deadline"], v["responsible"], v["status"])
            self.refresh()
            self.changed.emit()
            self.svc.notify("Мера поддержки назначена")
