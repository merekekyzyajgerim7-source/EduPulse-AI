"""Компактный блок «Учебный прогноз» — встраивается во вкладку профиля и в кабинет студента.

Три режима: калькулятор оценок, проверка стипендии, риск академической задолженности.
Сценарные («Что, если?») значения живут только в виджетах и передаются в расчёт как параметры:
в базу они не записываются.
"""
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit,
                               QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from ..forecast import ALL_TIME, GRADE_MAX, GRADE_MIN, LEVEL_TEXT, AccessDenied
from .common import btn, cell, make_table
from .theme import DANGER, SUCCESS, WARNING
from .widgets import StateChip, card, label

HYPO_VALUES = [None, 2, 2.5, 3, 3.5, 4, 4.5, 5]          # None — «не предполагать»
RISK_TONE = {"high": "crit", "medium": "warn", "low": "ok", "no_data": "none"}


def _combo(items):
    c = QComboBox()
    for text, data in items:
        c.addItem(text, data)
    return c


def _field(title, widget):
    box = QVBoxLayout()
    box.setSpacing(3)
    box.addWidget(label(title, "small"))
    box.addWidget(widget)
    return box


def _parse_grades(text):
    """«5, 4 4;5» → [5, 4, 4, 5]. Ошибка ValueError с понятным текстом."""
    out = []
    for tok in text.replace(";", " ").replace(",", " ").split():
        try:
            v = float(tok.replace(",", "."))
        except ValueError:
            raise ValueError(f"«{tok}» — не число. Введите оценки через запятую, например: 5, 4, 4")
        if not GRADE_MIN <= v <= GRADE_MAX:
            raise ValueError(f"Оценка {tok} вне диапазона {GRADE_MIN}–{GRADE_MAX}")
        out.append(v)
    return out


class ForecastPanel(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc, self.sid = svc, None
        self._hypo = {}
        self._loading = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        self.note = label("", "empty", True)          # сообщение, если прогноз недоступен
        self.note.hide()
        root.addWidget(self.note)

        self.seg_row = QWidget()
        seg = QHBoxLayout(self.seg_row)
        seg.setContentsMargins(0, 0, 0, 0)
        seg.setSpacing(8)
        self.group, self.seg_btns = QButtonGroup(self), []
        for i, name in enumerate(["Калькулятор оценок", "Проверка стипендии", "Риск задолженности"]):
            b = btn(name, "seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.show_page(i))
            self.group.addButton(b)
            seg.addWidget(b)
            self.seg_btns.append(b)
        seg.addStretch()
        root.addWidget(self.seg_row)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_grades())
        self.stack.addWidget(self._build_scholarship())
        self.stack.addWidget(self._build_risk())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.stack)
        self.scroll = scroll
        root.addWidget(scroll, 1)
        self.show_page(0)

    # ------------------------------------------------------------------ каркас
    def show_page(self, i):
        self.stack.setCurrentIndex(i)
        for k, b in enumerate(self.seg_btns):
            b.setChecked(k == i)

    def _deny(self, msg):
        self.note.setText(msg or "")
        self.note.setVisible(bool(msg))
        self.seg_row.setVisible(not msg)
        self.scroll.setVisible(not msg)

    def load(self, sid):
        """Подгружает справочники и пересчитывает. Права проверяет сервис."""
        self.sid = sid
        self._hypo = {}
        try:
            subjects = self.svc.forecast.subjects_for(sid)
            periods = self.svc.forecast.periods()
            rules = self.svc.forecast.rules()
        except AccessDenied as e:
            return self._deny(str(e))
        self._deny(None)
        teacher = self.svc.user["role"] == "TEACHER"
        self.seg_btns[1].setEnabled(not teacher)
        self.seg_btns[1].setToolTip("Недоступно преподавателю: учитываются все дисциплины студента" if teacher else "")
        if teacher and self.stack.currentIndex() == 1:
            self.show_page(0)
        default = self.svc.forecast.default_period()
        self._loading = True
        try:
            self._fill(self.g_subject, [(s["name"], s["subject_id"]) for s in subjects] or [("Нет дисциплин с оценками", None)])
            pitems = [(p["name"], p["period_id"]) for p in periods]
            self._fill(self.g_period, pitems or [("Периоды не настроены", None)], default["period_id"] if default else None)
            self._fill(self.s_period, pitems + [("За всё время", ALL_TIME)], default["period_id"] if default else ALL_TIME)
            self._fill(self.r_period, pitems + [("За всё время", ALL_TIME)], default["period_id"] if default else ALL_TIME)
            self._fill(self.s_rule, [("Без правила (свой порог)", None)] + [(r["name"], r["rule_id"]) for r in rules])
            self._rules = {r["rule_id"]: r for r in rules}
            self.g_goal.setChecked(False)
            self.s_use_thr.setChecked(False)
            self.s_future.setValue(0)
            self.s_hypo.clear()
        finally:
            self._loading = False
        self.refresh_grades()
        self.refresh_scholarship()
        self.refresh_risk()

    @staticmethod
    def _fill(combo, items, select=None):
        combo.blockSignals(True)
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        combo.setCurrentIndex(max(combo.findData(select), 0) if select is not None else 0)
        combo.blockSignals(False)

    @staticmethod
    def _clear(box):
        while box.count():
            it = box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                ForecastPanel._clear(it.layout())

    @staticmethod
    def _lines(box, lines, color=None):
        for t in lines:
            lb = label(t, None, True)
            if color:
                lb.setStyleSheet(f"color:{color};")
            box.addWidget(lb)

    # ------------------------------------------------------------------ А. калькулятор оценок
    def _build_grades(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        c = card(QHBoxLayout(), (14, 12, 14, 12), 12)
        self.g_subject, self.g_period = QComboBox(), QComboBox()
        self.g_goal = QCheckBox("Цель: итог не ниже")
        self.g_target = QDoubleSpinBox()
        self.g_target.setRange(GRADE_MIN, GRADE_MAX)
        self.g_target.setSingleStep(0.1)
        self.g_target.setDecimals(1)
        self.g_target.setValue(4.0)
        self.g_target.setEnabled(False)
        c.layout().addLayout(_field("Дисциплина", self.g_subject), 3)
        c.layout().addLayout(_field("Учебный период", self.g_period), 2)
        goal = QVBoxLayout()
        goal.setSpacing(3)
        goal.addWidget(self.g_goal)
        goal.addWidget(self.g_target)
        c.layout().addLayout(goal, 1)
        for sig in (self.g_subject.currentIndexChanged, self.g_period.currentIndexChanged):
            sig.connect(self._grades_context_changed)
        self.g_goal.toggled.connect(lambda on: (self.g_target.setEnabled(on), self.refresh_grades(False)))
        self.g_target.valueChanged.connect(lambda _: self.refresh_grades(False))
        v.addWidget(c)

        self.g_table = make_table(["Компонент оценивания", "Вес", "Оценки", "Итог по компоненту", "Что, если? (оценка за остаток)"],
                                  empty="Нет компонентов оценивания для выбранной дисциплины")
        self.g_table.setMinimumHeight(190)
        v.addWidget(self.g_table)

        res = card(spacing=8)
        top = QHBoxLayout()
        self.g_chip = StateChip()
        top.addWidget(self.g_chip)
        top.addStretch()
        top.addWidget(btn("Сбросить предположения", "ghost", self._reset_hypo))
        res.layout().addLayout(top)
        self.g_explain = label("", "explain", True)
        res.layout().addWidget(self.g_explain)
        self.g_meta = label("", "small", True)
        res.layout().addWidget(self.g_meta)
        res.layout().addWidget(label("Предположения нужны только для расчёта: они не сохраняются и не влияют на оценки студента.", "small", True))
        v.addWidget(res)
        v.addStretch()
        return w

    def _grades_context_changed(self, *_):
        if self._loading:
            return
        self._hypo = {}
        self.refresh_grades()

    def _reset_hypo(self):
        self._hypo = {}
        self.refresh_grades()

    def _hypo_changed(self, cid, combo):
        val = combo.currentData()
        if val is None:
            self._hypo.pop(cid, None)
        else:
            self._hypo[cid] = float(val)
        self.refresh_grades(False)

    def refresh_grades(self, rebuild=True):
        if self._loading or self.sid is None:
            return
        sub, per = self.g_subject.currentData(), self.g_period.currentData()
        if sub is None:
            self.g_table.setRowCount(0)
            self.g_chip.set_state("none", "Нет данных")
            self.g_explain.setText("У студента пока нет оценок по дисциплинам и не заданы схемы оценивания.")
            self.g_meta.setText("")
            return
        target = self.g_target.value() if self.g_goal.isChecked() else None
        try:
            r = self.svc.forecast.grade_forecast(self.sid, sub, per, target, self._hypo or None)
        except (AccessDenied, ValueError) as e:
            self.g_table.setRowCount(0)
            self.g_chip.set_state("bad", "Расчёт невозможен")
            self.g_explain.setText(str(e))
            self.g_meta.setText("")
            return
        calc = r["calc"]
        parts = calc.get("parts", [])
        if rebuild:
            self._fill_components(parts)
        else:
            self._update_component_results(parts)
        self.g_explain.setText(r["explain"])
        meta = []
        if r["plain_avg"] is not None:
            meta.append(f"Простое среднее всех оценок по дисциплине за период: {r['plain_avg']:g} (справочно, в итог не входит).")
        if r["unlinked"]:
            meta.append(f"Оценок без привязки к компоненту: {r['unlinked']} — в взвешенный расчёт не входят.")
        self.g_meta.setText(" ".join(meta))
        self.g_chip.set_state(*self._grade_state(calc, target))

    @staticmethod
    def _grade_state(calc, target):
        st = calc["state"]
        if st == "no_scheme":
            return "none", "Нет схемы оценивания"
        if st == "bad_weights":
            return "bad", "Ошибка весов"
        t = calc.get("target")
        if t:
            if t["state"] == "achieved":
                return "ok", "Цель уже обеспечена"
            if t["state"] == "reachable":
                return "info", f"Нужно в среднем {t['needed_avg']:g}"
            return "bad", "Цель недостижима"
        if calc["final_known"]:
            return "info", f"Итог: {calc['final']:g}"
        if calc.get("forecast") is not None:
            return "info", f"Прогноз: {calc['forecast']:g}"
        return "none", f"Возможный итог {calc['min_final']:g}–{calc['max_final']:g}"

    def _fill_components(self, parts):
        t = self.g_table
        t.setRowCount(0)
        self._hypo_boxes = {}
        for p in parts:
            i = t.rowCount()
            t.insertRow(i)
            grades = ", ".join(f"{g}" for g in p["grades"]) or "—"
            t.setItem(i, 0, cell(p["name"], p["component_id"], bold=True))
            t.setItem(i, 1, cell(f"{p['weight']:g}%"))
            t.setItem(i, 2, cell(f"{grades}  ({p['count']} из {p['expected']})"))
            t.setItem(i, 3, cell(""))
            if p["done"]:
                t.setItem(i, 4, cell("не требуется"))
            else:
                box = _combo([("не предполагать" if v is None else f"{v:g}", v) for v in HYPO_VALUES])
                cur = self._hypo.get(p["component_id"])
                if cur is not None:
                    box.setCurrentIndex(max(box.findData(cur), 0))
                box.currentIndexChanged.connect(lambda _=0, cid=p["component_id"], b=box: self._hypo_changed(cid, b))
                t.setCellWidget(i, 4, box)
                self._hypo_boxes[p["component_id"]] = box
        self._update_component_results(parts)

    def _update_component_results(self, parts):
        for i, p in enumerate(parts):
            if p["done"]:
                txt = f"{p['mean']:g}"
            else:
                h = self._hypo.get(p["component_id"])
                if h is not None:
                    got = sum(p["grades"]) + h * (p["expected"] - p["count"])
                    txt = f"≈ {got / p['expected']:g} (с предположением)"
                else:
                    txt = f"в процессе: {p['mean']:g}" if p["mean"] is not None else "ожидается"
            it = self.g_table.item(i, 3)
            if it:
                it.setText(txt)

    # ------------------------------------------------------------------ Б. стипендия
    def _build_scholarship(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        c = card(spacing=10)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.s_period, self.s_rule = QComboBox(), QComboBox()
        self.s_use_thr = QCheckBox("Свой порог среднего")
        self.s_thr = QDoubleSpinBox()
        self.s_thr.setRange(GRADE_MIN, GRADE_MAX)
        self.s_thr.setDecimals(2)
        self.s_thr.setSingleStep(0.1)
        self.s_thr.setValue(4.0)
        self.s_thr.setEnabled(False)
        row.addLayout(_field("Учебный период", self.s_period), 2)
        row.addLayout(_field("Правило стипендии", self.s_rule), 3)
        thr = QVBoxLayout()
        thr.setSpacing(3)
        thr.addWidget(self.s_use_thr)
        thr.addWidget(self.s_thr)
        row.addLayout(thr, 1)
        c.layout().addLayout(row)
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        self.s_future = QSpinBox()
        self.s_future.setRange(0, 60)
        self.s_hypo = QLineEdit()
        self.s_hypo.setPlaceholderText("например: 5, 4, 4")
        row2.addLayout(_field("Сколько оценок ещё предстоит", self.s_future), 1)
        row2.addLayout(_field("Что, если: предполагаемые оценки", self.s_hypo), 3)
        c.layout().addLayout(row2)
        v.addWidget(c)
        self.s_period.currentIndexChanged.connect(lambda _: self.refresh_scholarship())
        self.s_rule.currentIndexChanged.connect(self._rule_changed)
        self.s_use_thr.toggled.connect(lambda on: (self.s_thr.setEnabled(on), self.refresh_scholarship()))
        self.s_thr.valueChanged.connect(lambda _: self.refresh_scholarship())
        self.s_future.valueChanged.connect(lambda _: self.refresh_scholarship())
        self.s_hypo.textChanged.connect(lambda _: self.refresh_scholarship())

        res = card(spacing=8)
        self.s_chip = StateChip()
        top = QHBoxLayout()
        top.addWidget(self.s_chip)
        top.addStretch()
        res.layout().addLayout(top)
        self.s_conds = QVBoxLayout()
        self.s_conds.setSpacing(4)
        res.layout().addLayout(self.s_conds)
        self.s_explain = label("", "explain", True)
        res.layout().addWidget(self.s_explain)
        res.layout().addWidget(label("Правила стипендии задаёт администратор (Настройки → Учебный прогноз). "
                                     "Результат — предварительная оценка, а не гарантия.", "small", True))
        v.addWidget(res)
        v.addStretch()
        self._rules = {}
        return w

    def _rule_changed(self, *_):
        if self._loading:
            return
        r = self._rules.get(self.s_rule.currentData())
        if r:                                   # порог берётся из правила; «свой порог» его переопределяет
            self.s_thr.blockSignals(True)
            self.s_thr.setValue(r["min_avg"])
            self.s_thr.blockSignals(False)
        self.refresh_scholarship()

    def refresh_scholarship(self):
        if self._loading or self.sid is None or not self.s_period.count():
            return
        self._clear(self.s_conds)
        if not self.seg_btns[1].isEnabled():
            self.s_chip.set_state("none", "Недоступно")
            self.s_explain.setText("Проверка стипендии недоступна для вашей роли.")
            return
        try:
            future = _parse_grades(self.s_hypo.text())
            res = self.svc.forecast.scholarship_check(
                self.sid, self.s_period.currentData(), self.s_rule.currentData(),
                self.s_thr.value() if self.s_use_thr.isChecked() else None, future, self.s_future.value())
        except (AccessDenied, ValueError) as e:
            self.s_chip.set_state("bad", "Проверьте ввод")
            self.s_explain.setText(str(e))
            return
        self.s_chip.set_state(*{"met": ("ok", "Условия выполнены"), "at_risk": ("warn", "Есть риск невыполнения"),
                                "insufficient_data": ("none", "Недостаточно данных")}[res["status"]])
        mark = {True: ("✓", SUCCESS[1]), False: ("✕", DANGER[1]), None: ("?", WARNING[1])}
        for cnd in res["conditions"]:
            sym, col = mark[cnd["ok"]]
            actual = "нет данных" if cnd["actual"] is None else f"сейчас {cnd['actual']:g}"
            lb = label(f"{sym}  {cnd['label']} — {actual}", None, True)
            lb.setStyleSheet(f"color:{col};font-weight:600;")
            self.s_conds.addWidget(lb)
        self.s_explain.setText(res["explain"])

    # ------------------------------------------------------------------ В. риск задолженности
    def _build_risk(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        c = card(QHBoxLayout(), (14, 12, 14, 12), 12)
        self.r_period = QComboBox()
        c.layout().addLayout(_field("Учебный период", self.r_period), 2)
        c.layout().addStretch(3)
        self.r_period.currentIndexChanged.connect(lambda _: self.refresh_risk())
        v.addWidget(c)

        res = card(spacing=8)
        top = QHBoxLayout()
        self.r_chip = StateChip()
        top.addWidget(self.r_chip)
        top.addStretch()
        res.layout().addLayout(top)
        res.layout().addWidget(label("Причины", "h2"))
        self.r_reasons = QVBoxLayout()
        self.r_reasons.setSpacing(4)
        res.layout().addLayout(self.r_reasons)
        res.layout().addWidget(label("Что сделать", "h2"))
        self.r_actions = QVBoxLayout()
        self.r_actions.setSpacing(4)
        res.layout().addLayout(self.r_actions)
        self.r_index = label("", "small", True)
        res.layout().addWidget(self.r_index)
        v.addWidget(res)
        v.addStretch()
        return w

    def refresh_risk(self):
        if self._loading or self.sid is None or not self.r_period.count():
            return
        self._clear(self.r_reasons)
        self._clear(self.r_actions)
        try:
            r = self.svc.forecast.debt_risk(self.sid, self.r_period.currentData())
        except (AccessDenied, ValueError) as e:
            self.r_chip.set_state("bad", "Расчёт невозможен")
            self._lines(self.r_reasons, [str(e)])
            self.r_index.setText("")
            return
        self.r_chip.set_state(RISK_TONE[r["level"]], f"Риск задолженности: {LEVEL_TEXT[r['level']].lower()}")
        self._lines(self.r_reasons, ["• " + t for t in r["reasons"]])
        self._lines(self.r_actions, ["• " + t for t in r["actions"]] or ["—"])
        idx = r.get("index")
        self.r_index.setText(
            (f"Индекс риска EduPulse (справочно): {idx['score']} из 100. Он считается отдельно по посещаемости, "
             "оценкам и долгам и не смешивается с этим прогнозом." if idx else
             "Общий индекс риска для вашей роли не показывается."))

