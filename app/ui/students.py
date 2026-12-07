from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ..services import LEVEL_RU, STUDENT_STATUSES, export_xlsx, fmt_date
from .common import FormDialog, btn, cell, confirm, info, level_cell, make_table, page_header, selected_id, status_cell, warn
from .theme import DANGER, SUCCESS, WARNING
from .widgets import card, label

PAGE = 10
COLS = [("full_name", "ФИО"), ("group_code", "Группа"), ("course", "Курс"), ("absence", "% пропусков"),
        ("debts", "Долги"), ("score", "Индекс ▼"), ("ml_prob", "ИИ: риск долга"), ("level", "Уровень"), ("alert_status", "Оповещение")]


def student_dialog(svc, parent, student=None):
    groups = svc.students.groups()
    d = student or {}
    fields = [
        {"key": "full_name", "label": "ФИО", "required": True, "default": d.get("full_name"), "placeholder": "Фамилия Имя Отчество"},
        {"key": "group_id", "label": "Группа", "type": "combo", "required": True, "default": d.get("group_id"),
         "options": [(g["group_id"], f"{g['group_code']} ({g['course']} курс)") for g in groups]},
        {"key": "enroll_year", "label": "Год поступления", "type": "int", "min": 2010, "max": 2035, "default": d.get("enroll_year") or 2024},
        {"key": "email", "label": "Email", "default": d.get("email"), "placeholder": "student@university.kz"},
        {"key": "status", "label": "Статус", "type": "combo", "default": d.get("status", "Обучается"),
         "options": [(s, s) for s in STUDENT_STATUSES]},
    ]
    extra = ["% пропусков, долги, средний балл и индекс риска рассчитываются автоматически из посещаемости, оценок и задолженностей."]
    if d:
        extra.insert(0, f"Сейчас: пропуски {d['absence']:.0f}% · долги {d['debts']} · средний балл {d['avg_grade']} · "
                        f"индекс {d['score']} ({LEVEL_RU[d['level']]})")
    dlg = FormDialog("Редактирование студента" if d else "Добавление студента", fields, parent, extra=extra)
    dlg.validator = lambda v: "; ".join(svc.students.validate(v)) or None
    return dlg


class StudentsPage(QWidget):
    open_student = Signal(int)

    def __init__(self, svc, can_edit=True):
        super().__init__()
        self.svc, self.can_edit = svc, can_edit
        self.rows, self.page, self.sort_key, self.sort_rev = [], 0, "score", True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(page_header("Студенты группы риска", "Поиск, фильтры, добавление и редактирование записей"), 1)
        head.addWidget(btn("Экспорт в Excel", "ghost", self.export))
        if can_edit:
            head.addWidget(btn("+ Добавить студента", None, self.add))
        lay.addLayout(head)

        fc = card(QHBoxLayout(), (14, 12, 14, 12), 12)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по ФИО или группе…")
        self.group, self.course, self.level, self.alert = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for lbl, w in (("Поиск", self.search), ("Группа", self.group), ("Курс", self.course),
                       ("Уровень риска", self.level), ("Оповещение", self.alert)):
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(label(lbl, "muted"))
            col.addWidget(w)
            fc.layout().addLayout(col, 2 if w is self.search else 1)
        fc.layout().addWidget(btn("Сбросить", "ghost", self.reset))
        lay.addWidget(fc)
        self._fill_filters()
        self.search.textChanged.connect(self._filters_changed)
        for w in (self.group, self.course, self.level, self.alert):
            w.currentIndexChanged.connect(self._filters_changed)

        self.table = make_table([c[1] for c in COLS])
        self.table.horizontalHeader().sectionClicked.connect(self._sort)
        self.table.cellDoubleClicked.connect(lambda *_: self.open_selected())
        lay.addWidget(self.table, 1)

        foot = QHBoxLayout()
        self.info = QLabel("")
        self.info.setObjectName("muted")
        foot.addWidget(self.info)
        foot.addStretch()
        self.prev, self.next = btn("‹ Назад", "ghost", lambda: self._go(-1)), btn("Вперёд ›", "ghost", lambda: self._go(1))
        foot.addWidget(self.prev)
        foot.addWidget(self.next)
        foot.addSpacing(18)
        foot.addWidget(btn("Открыть профиль", None, self.open_selected))
        if can_edit:
            foot.addWidget(btn("Изменить", "ghost", self.edit))
            foot.addWidget(btn("Удалить", "danger", self.delete))
        lay.addLayout(foot)

    def _fill_filters(self):
        for w, items in ((self.group, [("", "Все группы")] + [(g["group_code"], g["group_code"]) for g in self.svc.students.groups()]),
                         (self.course, [("", "Все курсы")] + [(str(i), f"{i} курс") for i in range(1, 5)]),
                         (self.level, [("", "Все уровни")] + [(k, v) for k, v in LEVEL_RU.items()]),
                         (self.alert, [("", "Любой статус"), ("новое", "новое"), ("просмотрено", "просмотрено"),
                                       ("в работе", "в работе"), ("закрыто", "закрыто"), ("нет", "нет оповещений")])):
            w.blockSignals(True)
            cur = w.currentData()
            w.clear()
            for val, text in items:
                w.addItem(text, val)
            i = w.findData(cur)
            w.setCurrentIndex(max(i, 0))
            w.blockSignals(False)

    def set_search(self, text):
        self.search.setText(text)

    def reset(self):
        self.search.clear()
        for w in (self.group, self.course, self.level, self.alert):
            w.setCurrentIndex(0)

    def _filters_changed(self):
        self.page = 0
        self.refresh(keep_filters=True)

    def _sort(self, col):
        key = COLS[col][0]
        self.sort_rev = not self.sort_rev if key == self.sort_key else key in ("score", "ml_prob", "absence", "debts")
        self.sort_key = key
        self._render()

    def refresh(self, keep_filters=False):
        if not keep_filters:
            self._fill_filters()
        self.rows = self.svc.students.list(self.search.text().strip(), self.group.currentData() or None,
                                           self.course.currentData() or None, self.level.currentData() or None,
                                           self.alert.currentData() or None)
        try:                                   # вероятность задолженности от модели ИИ (scikit-learn)
            probs = self.svc.ml.probabilities([r["student_id"] for r in self.rows])
        except Exception:
            probs = {}
        for r in self.rows:
            r["ml_prob"] = probs.get(r["student_id"])
        self._render()

    def _render(self):
        rows = sorted(self.rows, key=lambda r: (r[self.sort_key] is None, r[self.sort_key] if r[self.sort_key] is not None else 0), reverse=self.sort_rev)
        pages = max(1, -(-len(rows) // PAGE))
        self.page = min(self.page, pages - 1)
        chunk = rows[self.page * PAGE:(self.page + 1) * PAGE]
        self.table.setRowCount(0)
        for r in chunk:
            i = self.table.rowCount()
            self.table.insertRow(i)
            vals = [cell(r["full_name"], r["student_id"], bold=True), cell(r["group_code"]), cell(r["course"]),
                    cell(f"{r['absence']:.0f}%", color=DANGER[1] if r["absence"] >= 30 else None), cell(r["debts"]),
                    cell(r["score"], bold=True), self._ml_cell(r.get("ml_prob")), level_cell(r["level"]), status_cell(r["alert_status"])]
            for c, it in enumerate(vals):
                self.table.setItem(i, c, it)
        a = self.page * PAGE + 1 if rows else 0
        self.info.setText(f"Показано {a}–{self.page * PAGE + len(chunk)} из {len(rows)} · страница {self.page + 1}/{pages}")
        self.prev.setEnabled(self.page > 0)
        self.next.setEnabled(self.page < pages - 1)
        if not rows:
            self.info.setText("Ничего не найдено — измените условия поиска или сбросьте фильтры")

    @staticmethod
    def _ml_cell(p):
        if p is None:
            return cell("—")
        color = DANGER[1] if p >= 0.6 else WARNING[1] if p >= 0.3 else SUCCESS[1]
        return cell(">99%" if p > 0.99 else "<1%" if p < 0.01 else f"{round(p * 100)}%", color=color, bold=True)

    def _go(self, d):
        self.page += d
        self._render()

    def open_selected(self):
        sid = selected_id(self.table)
        if sid:
            self.open_student.emit(sid)
        else:
            warn(self, "Выберите студента в таблице", "Нет выбора")

    def add(self):
        dlg = student_dialog(self.svc, self)
        if dlg.exec():
            try:
                self.svc.students.add(dlg.values())
            except ValueError as e:
                warn(self, str(e))
                return
            self.refresh()
            self.svc.notify("Студент добавлен, индекс риска рассчитан")

    def edit(self):
        sid = selected_id(self.table)
        if not sid:
            return warn(self, "Выберите студента в таблице", "Нет выбора")
        dlg = student_dialog(self.svc, self, self.svc.students.get(sid))
        if dlg.exec():
            try:
                self.svc.students.update(sid, dlg.values())
            except ValueError as e:
                return warn(self, str(e))
            self.refresh()
            self.svc.notify("Изменения сохранены")

    def delete(self):
        sid = selected_id(self.table)
        if not sid:
            return warn(self, "Выберите студента в таблице", "Нет выбора")
        st = self.svc.students.get(sid)
        if confirm(self, f"Удалить студента «{st['full_name']}» и все связанные записи?"):
            self.svc.students.delete(sid)
            self.refresh()
            self.svc.notify("Запись удалена")

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт в Excel", "students.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        rows = [[r["full_name"], r["group_code"], r["course"], round(r["absence"], 1), r["debts"], r["avg_grade"],
                 r["score"], LEVEL_RU[r["level"]], r["alert_status"]] for r in self.rows]
        export_xlsx(path, "Студенты", ["ФИО", "Группа", "Курс", "% пропусков", "Долги", "Ср. балл", "Индекс", "Уровень", "Оповещение"], rows)
        info(self, f"Файл сохранён:\n{path}")
