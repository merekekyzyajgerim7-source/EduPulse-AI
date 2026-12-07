"""Вкладка профиля «Выбор меры»: сравнение мер поддержки методом взвешенной суммы с проверкой TOPSIS."""
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QHeaderView, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from ..decision import CRITERIA, DEFAULT_WEIGHTS, FACTOR_RU
from .common import FormDialog, btn, cell, confirm, make_table, selected_id, warn
from .theme import CHART, SUCCESS
from .widgets import BarChart, card, label

SHORT = {"Беседа с тьютором": "Беседа", "Консультация по предмету": "Консультация", "Дополнительные занятия": "Доп. занятия",
         "График пересдач": "Пересдачи", "Связь с родителями": "Родители", "Пересмотр графика": "График"}


def option_dialog(parent, o=None):
    o = o or {}
    f = lambda key, lab, mn, mx, dv: {"key": key, "label": lab, "type": "float", "min": mn, "max": mx,
                                      "default": o.get(key, dv)}
    fields = [{"key": "name", "label": "Название меры", "required": True, "default": o.get("name")},
              f("effect", "Ожидаемый эффект (1–10)", 1, 10, 5), f("hours", "Затраты времени, ч", 0.1, 500, 1),
              f("weeks", "Время до результата, недель", 0.1, 52, 1),
              f("fit_absence", "Помогает при пропусках (0–1)", 0, 1, 0), f("fit_fails", "Помогает при двойках (0–1)", 0, 1, 0),
              f("fit_debts", "Помогает при долгах (0–1)", 0, 1, 0),
              f("fit_dynamics", "Помогает при падении успеваемости (0–1)", 0, 1, 0)]
    dlg = FormDialog("Мера поддержки" if o else "Новая мера поддержки", fields, parent,
                     extra=["Экспертные оценки используются при сравнении мер. Направленность: 0 — не помогает, "
                            "1 — помогает максимально."])
    for k in ("fit_absence", "fit_fails", "fit_debts", "fit_dynamics"):
        dlg.widgets[k].setDecimals(2)
        dlg.widgets[k].setSingleStep(0.1)
    return dlg


class OptionsEditor(QWidget):
    """Справочник мер (альтернатив): добавление, изменение, удаление."""
    changed = Signal()

    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(label("Справочник мер поддержки (альтернативы)", "h2"))
        row.addStretch()
        for text, kind, slot in (("Изменить", "ghost", self.edit), ("Удалить", "danger", self.delete),
                                 ("+ Мера", None, self.add)):
            row.addWidget(btn(text, kind, slot))
        v.addLayout(row)
        self.table = make_table(["Мера", "Эффект", "Часы", "Недели", "Пропуски", "Двойки", "Долги", "Падение"])
        self.table.setMinimumHeight(330)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        v.addWidget(self.table)

    def refresh(self):
        self.table.setRowCount(0)
        for o in self.svc.decision.options():
            i = self.table.rowCount()
            self.table.insertRow(i)
            vals = [cell(o["name"], o["option_id"], bold=True)] + [cell(f"{o[k]:g}") for k in
                    ("effect", "hours", "weeks", "fit_absence", "fit_fails", "fit_debts", "fit_dynamics")]
            for c, it in enumerate(vals):
                self.table.setItem(i, c, it)

    def _save(self, dlg, oid=None):
        dlg.validator = lambda v: "; ".join(self.svc.decision.validate_option(v)) or None
        if dlg.exec():
            try:
                self.svc.decision.save_option(dlg.values(), oid)
            except Exception as e:          # ValueError или нарушение UNIQUE в БД
                warn(self, "Мера с таким названием уже есть" if "UNIQUE" in str(e) else str(e))
                return
            self.refresh()
            self.changed.emit()

    def add(self):
        self._save(option_dialog(self))

    def edit(self):
        oid = selected_id(self.table)
        if not oid:
            warn(self, "Выберите меру в таблице", "Нет выбора")
            return
        o = next(x for x in self.svc.decision.options() if x["option_id"] == oid)
        self._save(option_dialog(self, o), oid)

    def delete(self):
        oid = selected_id(self.table)
        if not oid:
            warn(self, "Выберите меру в таблице", "Нет выбора")
            return
        if confirm(self, "Удалить меру из справочника?"):
            try:
                self.svc.decision.delete_option(oid)
            except ValueError as e:
                warn(self, str(e))
                return
            self.refresh()
            self.changed.emit()


class DecisionPanel(QScrollArea):
    assign_measure = Signal(str)

    def __init__(self, svc, can_edit=True):
        super().__init__()
        self.svc, self.can_edit, self.sid, self.result = svc, can_edit, None, None
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)

        top = card()
        top.layout().addWidget(label("Выбор меры поддержки: сравнение альтернатив", "h2"))
        top.layout().addWidget(label(
            "Метод взвешенной суммы: каждое значение нормализуется (выгода — x/max, затраты — min/x), умножается на вес "
            "критерия и суммируется; балл 0–100. Результат проверяется методом TOPSIS (близость к идеальному решению).",
            "muted", True))
        wr = QHBoxLayout()
        self.spins = {}
        for c in CRITERIA:
            col = QVBoxLayout()
            col.addWidget(label(f"{c['name']} ({'больше — лучше' if c['kind'] == 'benefit' else 'меньше — лучше'})", "muted", True))
            sp = QSpinBox()
            sp.setRange(0, 100)
            sp.setSuffix(" %")
            sp.setValue(DEFAULT_WEIGHTS[c["code"]])
            sp.valueChanged.connect(self.recalc)
            self.spins[c["code"]] = sp
            col.addWidget(sp)
            wr.addLayout(col, 1)
        top.layout().addLayout(wr)
        r2 = QHBoxLayout()
        self.use_ai = QCheckBox("Учитывать прогноз ИИ (при высоком риске важнее сильный эффект)")
        self.use_ai.setChecked(True)
        self.use_ai.toggled.connect(self.recalc)
        r2.addWidget(self.use_ai)
        r2.addStretch()
        r2.addWidget(btn("Сбросить веса", "ghost", self.reset))
        top.layout().addLayout(r2)
        self.weights_info = label("", "muted", True)
        top.layout().addWidget(self.weights_info)
        v.addWidget(top)

        tc = card()
        tc.layout().addWidget(label("Матрица решений и рейтинг", "h2"))
        self.table = make_table(["Место", "Мера поддержки", "Соответствие", "Эффект", "Часы", "Недели",
                                 "Балл (взв. сумма)", "TOPSIS", "Место TOPSIS"])
        self.table.setMinimumHeight(290)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        tc.layout().addWidget(self.table)
        v.addWidget(tc)

        bot = QHBoxLayout()
        bot.setSpacing(12)
        cc = card()
        cc.layout().addWidget(label("Итоговые баллы", "h2"))
        self.chart = BarChart("")
        cc.layout().addWidget(self.chart)
        bot.addWidget(cc, 2)
        self.expl = card()
        self.expl.setProperty("tone", "info")
        self.expl.layout().addWidget(label("Рекомендуемое решение", "h2"))
        self.expl_box = QVBoxLayout()
        self.expl.layout().addLayout(self.expl_box)
        self.expl.layout().addStretch()
        self.assign_btn = btn("Назначить выбранную меру", None, self._assign)
        self.assign_btn.setVisible(can_edit)
        self.expl.layout().addWidget(self.assign_btn)
        bot.addWidget(self.expl, 3)
        v.addLayout(bot)

        if can_edit:
            ed = card()
            self.editor = OptionsEditor(svc)
            self.editor.changed.connect(self.recalc)
            ed.layout().addWidget(self.editor)
            v.addWidget(ed)
        else:
            self.editor = None
        v.addStretch()
        self.setWidget(body)

    def load(self, sid):
        self.sid = sid
        if self.editor:
            self.editor.refresh()
        self.recalc()

    def reset(self):
        for c in CRITERIA:
            self.spins[c["code"]].blockSignals(True)
            self.spins[c["code"]].setValue(DEFAULT_WEIGHTS[c["code"]])
            self.spins[c["code"]].blockSignals(False)
        self.use_ai.setChecked(True)
        self.recalc()

    @staticmethod
    def _clear(box):
        while box.count():
            it = box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def recalc(self, *_):
        if not self.sid:
            return
        weights = {k: sp.value() for k, sp in self.spins.items()}
        self.table.setRowCount(0)
        self._clear(self.expl_box)
        try:
            r = self.result = self.svc.decision.compare(self.sid, weights, self.use_ai.isChecked())
        except ValueError as e:
            self.result = None
            self.weights_info.setText("")
            self.chart.set_data([])
            self.expl_box.addWidget(label(str(e), "error", True))
            self.assign_btn.setEnabled(False)
            return
        self.assign_btn.setEnabled(True)
        total = sum(r["weights"].values())
        eff = "; ".join(f"{c['name']} — {100 * r['weights'][c['code']] / total:.0f}%" for c in CRITERIA)
        pr = r["probability"] * 100 if r["probability"] is not None else 0
        pr_txt = ">99" if pr > 99 else "<1" if pr < 1 else f"{pr:.0f}"
        ai = (f"Прогноз ИИ: вероятность задолженности {pr_txt}% — вес эффекта увеличен."
              if r["probability"] is not None and self.use_ai.isChecked() else "Прогноз ИИ не учитывается.")
        self.weights_info.setText(f"Итоговые веса: {eff}. {ai}")
        for row in r["rows"]:
            i = self.table.rowCount()
            self.table.insertRow(i)
            best = row["rank"] == 1
            vals = [cell(row["rank"], bold=True), cell(row["name"], bold=best),
                    cell(f"{row['values']['fit']:.1f}"), cell(f"{row['values']['effect']:g}"),
                    cell(f"{row['values']['hours']:g}"), cell(f"{row['values']['weeks']:g}"),
                    cell(f"{row['saw']:.1f}", color=SUCCESS[1] if best else None, bold=True),
                    cell(f"{row['topsis']:.3f}"), cell(row["topsis_rank"])]
            for c, it in enumerate(vals):
                if best:
                    it.setBackground(QColor(SUCCESS[0]))
                self.table.setItem(i, c, it)
        self.chart.set_data([(SHORT.get(x["name"], x["name"][:12]), x["saw"],
                              CHART["primary"] if x["rank"] == 1 else "#B8C7BF") for x in r["rows"]])
        self._explain(r)

    def _explain(self, r):
        b, s = r["best"], r["second"]
        add = lambda t, kind=None: self.expl_box.addWidget(label(t, kind, True))
        add(f"Лучшая мера: «{b['name']}» — {b['saw']:.1f} балла, на {r['margin']:.1f} больше, чем «{s['name']}».")
        sev = sorted(((v, k) for k, v in r["severity"].items() if v > 0), reverse=True)
        if sev:
            add("Проблемы студента (из индекса риска): " + "; ".join(f"{FACTOR_RU[k]} — {v * 100:.0f}%" for v, k in sev[:3]) + ".", "muted")
        else:
            add("Выраженных проблем нет — выбирается самая лёгкая и быстрая мера.", "muted")
        if r["advantages"]:
            add("Преимущества перед второй мерой: " + "; ".join(f"{n} — +{d:g}" for n, d in r["advantages"]) + ".")
        if r["weaknesses"]:
            add("Уступает по: " + "; ".join(f"{n} — {d:g}" for n, d in r["weaknesses"]) + ".", "muted")
        if r["methods_agree"]:
            add("✓ TOPSIS подтверждает выбор — решение не зависит от метода.")
        else:
            t1 = next(x for x in r["rows"] if x["topsis_rank"] == 1)
            add(f"! TOPSIS ставит первой «{t1['name']}» — варианты близки, решение принимает тьютор.")
        sens = r["sensitivity"]
        if sens["stable"]:
            add("✓ Устойчиво: при изменении любого веса на ±25% лучшая мера не меняется.")
        else:
            ch = sens["changes"][0]
            add(f"! Чувствительно: если вес «{ch['criterion']}» изменить на {round((ch['factor'] - 1) * 100):+d}%, "
                f"лучшей станет «{ch['new_leader']}».")
        self.assign_btn.setText(f"Назначить «{b['name']}»")

    def _assign(self):
        if self.result:
            self.assign_measure.emit(self.result["best"]["name"])
