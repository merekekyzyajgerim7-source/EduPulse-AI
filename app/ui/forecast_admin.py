"""Настройки учебного прогноза (вкладка администратора): периоды, схемы оценивания, правила стипендии.

В коде нет универсальных правил: всё, что нужно для расчётов, задаёт администратор конкретного вуза.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QLineEdit, QScrollArea, QSpinBox, QTableWidget, QVBoxLayout, QWidget, QAbstractItemView, QHeaderView)

from ..forecast import GRADE_MAX, GRADE_MIN, KINDS, AccessDenied
from .common import FormDialog, btn, cell, confirm, make_table, selected_id, warn
from .widgets import card, label


class SchemeDialog(QDialog):
    """Схема оценивания дисциплины: проходной балл и компоненты с весами (сумма — 100%)."""

    def __init__(self, svc, parent=None, scheme=None):
        super().__init__(parent)
        self.setWindowTitle("Схема оценивания")
        self.setMinimumWidth(720)
        self.svc = svc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label("Схема оценивания дисциплины", "h1"))
        form = QFormLayout()
        form.setSpacing(10)
        self.subject, self.period = QComboBox(), QComboBox()
        for s in svc.students.subjects():
            self.subject.addItem(s["name"], s["subject_id"])
        for p in svc.forecast.periods():
            self.period.addItem(p["name"], p["period_id"])
        self.pass_score = QDoubleSpinBox()
        self.pass_score.setRange(GRADE_MIN, GRADE_MAX)
        self.pass_score.setDecimals(1)
        self.pass_score.setSingleStep(0.1)
        self.pass_score.setValue(3.0)
        form.addRow("Дисциплина", self.subject)
        form.addRow("Учебный период", self.period)
        form.addRow("Проходной балл (шкала 2–5)", self.pass_score)
        lay.addLayout(form)
        lay.addWidget(label("Компоненты оценивания: вес в итоговой оценке и сколько оценок ожидается по компоненту. "
                            "Оценки привязываются к компонентам при внесении в «Успеваемость».", "muted", True))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Название", "Тип", "Вес, %", "Оценок"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setMinimumHeight(190)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        row.addWidget(btn("+ Компонент", "ghost", lambda: self._add_row()))
        row.addWidget(btn("Удалить выбранный", "ghost", self._del_row))
        row.addStretch()
        self.total = label("", "h2")
        row.addWidget(self.total)
        lay.addLayout(row)
        self.error = label("", "error", True)
        lay.addWidget(self.error)
        bb = QDialogButtonBox()
        ok = bb.addButton("Сохранить", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = bb.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)
        cancel.setProperty("kind", "ghost")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        ok.setDefault(True)

        if scheme:
            self.subject.setCurrentIndex(max(self.subject.findData(scheme["subject_id"]), 0))
            self.period.setCurrentIndex(max(self.period.findData(scheme["period_id"]), 0))
            self.subject.setEnabled(False)       # ключ схемы не меняется: для другой дисциплины — новая схема
            self.period.setEnabled(False)
            self.pass_score.setValue(scheme["pass_score"])
            for c in scheme["components"]:
                self._add_row(c)
        else:
            self._add_row()
        self._update_total()

    def _add_row(self, c=None):
        t = self.table
        i = t.rowCount()
        t.insertRow(i)
        t.setRowHeight(i, 42)
        name = QLineEdit(c["name"] if c else "")
        name.setPlaceholderText("например: Рубежный контроль")
        kind = QComboBox()
        for k, v in KINDS.items():
            kind.addItem(v, k)
        weight = QDoubleSpinBox()
        weight.setRange(0, 100)
        weight.setDecimals(1)
        cnt = QSpinBox()
        cnt.setRange(1, 100)
        if c:
            kind.setCurrentIndex(max(kind.findData(c["kind"]), 0))
            weight.setValue(c["weight"])
            cnt.setValue(c["expected_count"])
        weight.valueChanged.connect(lambda _: self._update_total())
        for col, w in enumerate((name, kind, weight, cnt)):
            t.setCellWidget(i, col, w)

    def _del_row(self):
        i = self.table.currentRow()
        if i >= 0:
            self.table.removeRow(i)
            self._update_total()

    def _components(self):
        out = []
        for i in range(self.table.rowCount()):
            out.append({"name": self.table.cellWidget(i, 0).text().strip(), "kind": self.table.cellWidget(i, 1).currentData(),
                        "weight": self.table.cellWidget(i, 2).value(), "expected_count": self.table.cellWidget(i, 3).value()})
        return out

    def _update_total(self):
        total = sum(c["weight"] for c in self._components())
        ok = abs(total - 100) <= 0.01
        self.total.setText(f"Сумма весов: {total:g}% " + ("✓" if ok else "— должно быть 100%"))

    def values(self):
        return (self.subject.currentData(), self.period.currentData(), self.pass_score.value(), self._components())

    def _accept(self):
        if self.subject.currentData() is None or self.period.currentData() is None:
            self.error.setText("Сначала добавьте учебный период и убедитесь, что есть дисциплины")
            return
        self.accept()


class RuleDialog(QDialog):
    """Правило стипендии: порог среднего и необязательные условия (проверяются, только если включены)."""

    def __init__(self, parent=None, rule=None):
        super().__init__(parent)
        self.setWindowTitle("Правило стипендии")
        self.setMinimumWidth(480)
        r = rule or {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label("Правило стипендии", "h1"))
        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit(r.get("name", ""))
        self.name.setPlaceholderText("например: Базовая стипендия")
        self.min_avg = QDoubleSpinBox()
        self.min_avg.setRange(GRADE_MIN, GRADE_MAX)
        self.min_avg.setDecimals(2)
        self.min_avg.setSingleStep(0.1)
        self.min_avg.setValue(r.get("min_avg", 4.0))
        form.addRow("Название *", self.name)
        form.addRow("Средний балл не ниже *", self.min_avg)
        lay.addLayout(form)
        lay.addWidget(label("Дополнительные условия — включайте только те, что есть в положении вуза:", "muted", True))
        self.debts, self.debts_v = QCheckBox("Открытых долгов не больше"), QSpinBox()
        self.absence, self.absence_v = QCheckBox("Пропусков не больше, %"), QDoubleSpinBox()
        self.mingr, self.mingr_v = QCheckBox("Ни одной оценки ниже"), QSpinBox()
        self.debts_v.setRange(0, 20)
        self.absence_v.setRange(0, 100)
        self.absence_v.setDecimals(1)
        self.mingr_v.setRange(GRADE_MIN, GRADE_MAX)
        self.mingr_v.setValue(3)
        for chk, spin, val in ((self.debts, self.debts_v, r.get("max_open_debts")),
                               (self.absence, self.absence_v, r.get("max_absence_pct")),
                               (self.mingr, self.mingr_v, r.get("min_grade"))):
            row = QHBoxLayout()
            row.addWidget(chk, 3)
            row.addWidget(spin, 1)
            spin.setEnabled(val is not None)
            chk.setChecked(val is not None)
            if val is not None:
                spin.setValue(val)
            chk.toggled.connect(spin.setEnabled)
            lay.addLayout(row)
        self.active = QCheckBox("Правило действует")
        self.active.setChecked(bool(r.get("active", 1)))
        lay.addWidget(self.active)
        self.error = label("", "error", True)
        lay.addWidget(self.error)
        bb = QDialogButtonBox()
        ok = bb.addButton("Сохранить", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = bb.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)
        cancel.setProperty("kind", "ghost")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        ok.setDefault(True)

    def values(self):
        return {"name": self.name.text().strip(), "min_avg": self.min_avg.value(),
                "max_open_debts": self.debts_v.value() if self.debts.isChecked() else None,
                "max_absence_pct": self.absence_v.value() if self.absence.isChecked() else None,
                "min_grade": self.mingr_v.value() if self.mingr.isChecked() else None,
                "active": self.active.isChecked()}

    def _accept(self):
        if not self.name.text().strip():
            self.error.setText("Укажите название правила")
            return
        self.accept()


class ForecastAdminTab(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(14)
        v.addWidget(label("Правила для учебного прогноза задаются здесь. Пока они не заданы, расчёты честно сообщают "
                          "«недостаточно данных» и ничего не придумывают.", "muted", True))

        c1 = card(spacing=8)
        c1.layout().addLayout(self._head("Учебные периоды", (("Сделать текущим", "ghost", self.make_current),
                                                              ("Удалить", "danger", self.del_period),
                                                              ("+ Период", None, self.add_period))))
        self.t_periods = make_table(["Название", "Начало", "Конец", "Текущий"], empty="Периоды не заданы — добавьте первый")
        self.t_periods.setMinimumHeight(140)
        c1.layout().addWidget(self.t_periods)
        v.addWidget(c1)

        c2 = card(spacing=8)
        c2.layout().addLayout(self._head("Схемы оценивания", (("Удалить", "danger", self.del_scheme),
                                                               ("Изменить", "ghost", self.edit_scheme),
                                                               ("+ Схема", None, self.add_scheme))))
        self.t_schemes = make_table(["Дисциплина", "Период", "Проходной балл", "Компоненты"],
                                    empty="Схемы не заданы — калькулятор оценок покажет «нет схемы оценивания»")
        self.t_schemes.setMinimumHeight(170)
        c2.layout().addWidget(self.t_schemes)
        v.addWidget(c2)

        c3 = card(spacing=8)
        c3.layout().addLayout(self._head("Правила стипендии", (("Удалить", "danger", self.del_rule),
                                                                ("Изменить", "ghost", self.edit_rule),
                                                                ("+ Правило", None, self.add_rule))))
        self.t_rules = make_table(["Название", "Средний балл ≥", "Долгов ≤", "Пропусков ≤", "Оценка ≥", "Статус"],
                                  empty="Правила не заданы — студенты смогут проверить только свой порог")
        self.t_rules.setMinimumHeight(150)
        c3.layout().addWidget(self.t_rules)
        v.addWidget(c3)
        v.addStretch()

    @staticmethod
    def _head(title, buttons):
        row = QHBoxLayout()
        row.addWidget(label(title, "h2"))
        row.addStretch()
        for text, kind, slot in buttons:
            row.addWidget(btn(text, kind, slot))
        return row

    def _guard(self, fn):
        try:
            return fn()
        except (ValueError, AccessDenied) as e:
            warn(self, str(e))
        return None

    def refresh(self):
        f = self.svc.forecast
        self.t_periods.setRowCount(0)
        for p in f.periods():
            i = self.t_periods.rowCount()
            self.t_periods.insertRow(i)
            for c, it in enumerate((cell(p["name"], p["period_id"], bold=True), cell(p["start_date"]), cell(p["end_date"]),
                                    cell("✓ да" if p["is_current"] else "—"))):
                self.t_periods.setItem(i, c, it)
        self.schemes = f.schemes()
        self.t_schemes.setRowCount(0)
        for s in self.schemes:
            i = self.t_schemes.rowCount()
            self.t_schemes.insertRow(i)
            comps = "; ".join(f"{c['name']} {c['weight']:g}%" for c in s["components"])
            for c, it in enumerate((cell(s["subject"], s["scheme_id"], bold=True), cell(s["period"]),
                                    cell(f"{s['pass_score']:g}"), cell(comps))):
                self.t_schemes.setItem(i, c, it)
        self.rules = f.rules(active_only=False)
        self.t_rules.setRowCount(0)
        for r in self.rules:
            i = self.t_rules.rowCount()
            self.t_rules.insertRow(i)
            dash = lambda v, fmt="{:g}": "—" if v is None else fmt.format(v)
            for c, it in enumerate((cell(r["name"], r["rule_id"], bold=True), cell(f"{r['min_avg']:g}"), cell(dash(r["max_open_debts"])),
                                    cell(dash(r["max_absence_pct"], "{:g}%")), cell(dash(r["min_grade"])),
                                    cell("действует" if r["active"] else "отключено"))):
                self.t_rules.setItem(i, c, it)

    # -- периоды
    def add_period(self):
        dlg = FormDialog("Новый учебный период", [
            {"key": "name", "label": "Название", "required": True, "placeholder": "например: Осенний семестр 2026/27"},
            {"key": "start", "label": "Начало", "type": "date"}, {"key": "end", "label": "Конец", "type": "date"},
            {"key": "cur", "label": "Текущий", "type": "combo", "default": 0, "options": [(1, "да"), (0, "нет")]}], self, ok_text="Добавить")
        if dlg.exec():
            v = dlg.values()
            if self._guard(lambda: self.svc.forecast.add_period(v["name"], v["start"], v["end"], bool(v["cur"]))):
                self.refresh()
                self.svc.notify("Учебный период добавлен")

    def make_current(self):
        pid = selected_id(self.t_periods)
        if not pid:
            return warn(self, "Выберите период", "Нет выбора")
        self._guard(lambda: self.svc.forecast.set_current_period(pid))
        self.refresh()

    def del_period(self):
        pid = selected_id(self.t_periods)
        if not pid:
            return warn(self, "Выберите период", "Нет выбора")
        if confirm(self, "Удалить период и все схемы оценивания этого периода? Оценки студентов останутся."):
            self._guard(lambda: self.svc.forecast.delete_period(pid))
            self.refresh()

    # -- схемы
    def _scheme_dialog(self, scheme=None):
        if not self.svc.forecast.periods():
            warn(self, "Сначала добавьте учебный период", "Нет периодов")
            return
        dlg = SchemeDialog(self.svc, self, scheme)
        if dlg.exec():
            subject_id, period_id, pass_score, comps = dlg.values()
            if self._guard(lambda: self.svc.forecast.save_scheme(subject_id, period_id, pass_score, comps)):
                self.refresh()
                self.svc.notify("Схема оценивания сохранена")

    def add_scheme(self):
        self._scheme_dialog()

    def edit_scheme(self):
        sid = selected_id(self.t_schemes)
        sc = next((s for s in getattr(self, "schemes", []) if s["scheme_id"] == sid), None)
        if not sc:
            return warn(self, "Выберите схему", "Нет выбора")
        self._scheme_dialog(sc)

    def del_scheme(self):
        sid = selected_id(self.t_schemes)
        if not sid:
            return warn(self, "Выберите схему", "Нет выбора")
        if confirm(self, "Удалить схему оценивания? Оценки студентов останутся, но потеряют привязку к компонентам."):
            self._guard(lambda: self.svc.forecast.delete_scheme(sid))
            self.refresh()

    # -- правила стипендии
    def add_rule(self):
        self._rule_dialog()

    def edit_rule(self):
        rid = selected_id(self.t_rules)
        r = next((x for x in getattr(self, "rules", []) if x["rule_id"] == rid), None)
        if not r:
            return warn(self, "Выберите правило", "Нет выбора")
        self._rule_dialog(r)

    def _rule_dialog(self, rule=None):
        dlg = RuleDialog(self, rule)
        if dlg.exec():
            v = dlg.values()
            if self._guard(lambda: self.svc.forecast.save_rule(rule_id=rule["rule_id"] if rule else None, **v)):
                self.refresh()
                self.svc.notify("Правило стипендии сохранено")

    def del_rule(self):
        rid = selected_id(self.t_rules)
        if not rid:
            return warn(self, "Выберите правило", "Нет выбора")
        if confirm(self, "Удалить правило стипендии?"):
            self._guard(lambda: self.svc.forecast.delete_rule(rid))
            self.refresh()
