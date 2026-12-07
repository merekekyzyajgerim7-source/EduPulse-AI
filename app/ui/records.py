from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..services import ATT_RU, export_xlsx, fmt_date
from .theme import DANGER, SUCCESS, WARNING
from .common import FormDialog, btn, cell, confirm, info, make_table, page_header, status_cell, warn

CFG = {
    "attendance": ("Посещаемость", "Отметки о присутствии и пропусках", ["Студент", "Группа", "Предмет", "Дата", "Статус"]),
    "grades": ("Успеваемость", "Оценки по предметам (шкала 2–5)", ["Студент", "Группа", "Предмет", "Дата", "Оценка", "Преподаватель"]),
    "debts": ("Задолженности", "Академические долги и сроки пересдач", ["Студент", "Группа", "Предмет", "Тип", "Статус", "Срок"]),
}


class RecordsPage(QWidget):
    def __init__(self, svc, kind):
        super().__init__()
        self.svc, self.kind, self.rows = svc, kind, []
        title, sub, headers = CFG[kind]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(page_header(title, sub), 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по ФИО или группе…")
        self.search.setMinimumWidth(260)
        self.search.textChanged.connect(self.refresh)
        head.addWidget(self.search)
        if kind == "debts":
            head.addWidget(btn("Отметить погашенным", "ghost", self.close_debt))
        head.addWidget(btn("Удалить", "danger", self.delete))
        head.addWidget(btn("+ Добавить", None, self.add))
        lay.addLayout(head)
        self.table = make_table(headers)
        lay.addWidget(self.table, 1)

    def refresh(self):
        self.rows = self.svc.records.list(self.kind, self.search.text().strip())
        self.table.setRowCount(0)
        for r in self.rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            if self.kind == "attendance":
                vals = [cell(r["full_name"], r["id"], bold=True), cell(r["group_code"]), cell(r["subject"]), cell(fmt_date(r["date"])),
                        cell(ATT_RU[r["value"]], color={0: DANGER[1], 2: WARNING[1]}.get(r["value"], SUCCESS[1]), bold=True)]
            elif self.kind == "grades":
                vals = [cell(r["full_name"], r["id"], bold=True), cell(r["group_code"]), cell(r["subject"]), cell(fmt_date(r["date"])),
                        cell(r["value"], color=DANGER[1] if r["value"] <= 2 else None, bold=True), cell(r["teacher"] or "—")]
            else:
                vals = [cell(r["full_name"], r["id"], bold=True), cell(r["group_code"]), cell(r["subject"]), cell(r["debt_type"]),
                        status_cell(r["status"]), cell(fmt_date(r["date"]))]
            for c, it in enumerate(vals):
                self.table.setItem(i, c, it)

    def _row(self):
        i = self.table.currentRow()
        if i < 0:
            warn(self, "Выберите запись в таблице", "Нет выбора")
            return None
        return self.rows[i]

    def add(self):
        studs = self.svc.students.list()
        subs = self.svc.students.subjects()
        fields = [{"key": "student_id", "label": "Студент", "type": "combo", "required": True,
                   "options": [(s["student_id"], f"{s['full_name']} · {s['group_code']}") for s in studs]},
                  {"key": "subject_id", "label": "Предмет", "type": "combo", "required": True,
                   "options": [(s["subject_id"], s["name"]) for s in subs]},
                  {"key": "date", "label": "Дата" if self.kind != "debts" else "Срок пересдачи", "type": "date"}]
        if self.kind == "attendance":
            fields.append({"key": "value", "label": "Статус", "type": "combo", "options": [(k, v) for k, v in ATT_RU.items()], "default": 0})
        elif self.kind == "grades":
            fields.append({"key": "value", "label": "Оценка", "type": "int", "min": 2, "max": 5, "default": 4})
            comps = self.svc.forecast.components_for_entry()      # необязательная привязка к компоненту оценивания
            if comps:
                fields.append({"key": "component_id", "label": "Компонент (для прогноза)", "type": "combo",
                               "options": [(None, "— не указан —")] + [(c["component_id"], c["title"]) for c in comps]})
        else:
            fields.append({"key": "debt_type", "label": "Тип долга", "type": "combo",
                           "options": [(t, t) for t in ("Экзамен", "Курсовая работа", "Лабораторная работа")]})
        dlg = FormDialog("Новая запись: " + CFG[self.kind][0].lower(), fields, self, ok_text="Добавить")
        if dlg.exec():
            try:
                self.svc.records.add(self.kind, dlg.values())
            except ValueError as e:
                return warn(self, str(e))
            self.refresh()
            self.svc.notify("Запись добавлена, индекс риска студента пересчитан")

    def delete(self):
        r = self._row()
        if r and confirm(self, f"Удалить запись студента «{r['full_name']}»?"):
            self.svc.records.delete(self.kind, r["id"], r["student_id"])
            self.refresh()
            self.svc.notify("Запись удалена, индекс пересчитан")

    def close_debt(self):
        r = self._row()
        if r:
            self.svc.records.close_debt(r["id"], r["student_id"])
            self.refresh()
            self.svc.notify("Долг отмечен погашенным")


class ReportsPage(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc, self.headers, self.rows = svc, [], []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(page_header("Отчёты", "Выберите отчёт, просмотрите и выгрузите в Excel"), 1)
        self.kind = QComboBox()
        for k in svc.reports.KINDS:
            self.kind.addItem(k)
        self.kind.currentIndexChanged.connect(self.refresh)
        head.addWidget(self.kind)
        head.addWidget(btn("Экспорт в Excel", None, self.export))
        head.addWidget(btn("Отправить на почту", "ghost", self.send_mail))
        lay.addLayout(head)
        self.table = make_table(["—"])
        lay.addWidget(self.table, 1)

    def refresh(self):
        self.headers, self.rows = self.svc.reports.build(self.kind.currentText())
        t = self.table
        t.setColumnCount(len(self.headers))
        t.setHorizontalHeaderLabels(self.headers)
        t.setRowCount(0)
        for r in self.rows:
            i = t.rowCount()
            t.insertRow(i)
            for c, v in enumerate(r):
                t.setItem(i, c, cell(v))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт отчёта", "report.xlsx", "Excel (*.xlsx)")
        if path:
            try:
                export_xlsx(path, self.kind.currentText(), self.headers, self.rows)
            except OSError as e:
                warn(self, f"Не удалось сохранить файл: {e}")
                return
            self.svc.account.log("Экспорт отчёта", f"{self.kind.currentText()} → {path}")
            info(self, f"Отчёт сохранён:\n{path}")

    def send_mail(self):
        from .account import SendReportDialog
        SendReportDialog(self.svc, self.kind.currentText(), self.headers, self.rows, self).exec()
