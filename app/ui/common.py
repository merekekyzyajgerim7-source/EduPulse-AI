"""Вспомогательные функции интерфейса: таблицы, диалоги, генератор форм."""
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..services import LEVEL_RU
from .theme import LEVEL_COLORS, LEVEL_GLYPH, MUTED, NEUTRAL, STATUS_COLORS


def btn(text, kind=None, slot=None):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class DataTable(QTableWidget):
    """Таблица с понятным пустым состоянием: вместо белой пустоты показывает подсказку."""

    def __init__(self, rows, cols, empty="Нет данных для отображения"):
        super().__init__(rows, cols)
        self.empty_text = empty

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.rowCount() == 0 and self.empty_text:
            p = QPainter(self.viewport())
            p.setPen(QColor(MUTED))
            p.drawText(self.viewport().rect().adjusted(0, 24, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                       self.empty_text)


def make_table(headers, resize_last=False, empty="Нет данных для отображения"):
    t = DataTable(0, len(headers), empty)
    t.setAlternatingRowColors(True)
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(40)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setShowGrid(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.horizontalHeader().setHighlightSections(False)
    return t


def cell(text, uid=None, color=None, bold=False):
    it = QTableWidgetItem("" if text is None else str(text))
    if uid is not None:
        it.setData(Qt.ItemDataRole.UserRole, uid)
    if color:
        it.setForeground(QColor(color))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    return it


def level_cell(level):
    return cell(f"{LEVEL_GLYPH[level]} {LEVEL_RU[level]}", color=LEVEL_COLORS[level][1], bold=True)


def status_cell(status):
    return cell(status, color=STATUS_COLORS.get(status, NEUTRAL[:2])[1], bold=True)


def selected_id(table, col=0):
    row = table.currentRow()
    if row < 0:
        return None
    it = table.item(row, col)
    return it.data(Qt.ItemDataRole.UserRole) if it else None


def confirm(parent, text):
    box = QMessageBox(parent)
    box.setWindowTitle("Подтверждение")
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    yes = box.addButton("Да", QMessageBox.ButtonRole.YesRole)
    box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() == yes


def warn(parent, text, title="Ошибка"):
    QMessageBox.warning(parent, title, text)


def info(parent, text, title="Готово"):
    QMessageBox.information(parent, title, text)


class FormDialog(QDialog):
    """Диалог по описанию полей: text, combo, date, int, float, password, readonly."""

    def __init__(self, title, fields, parent=None, ok_text="Сохранить", extra=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        self.fields, self.widgets = fields, {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        head = QLabel(title)
        head.setObjectName("h1")
        lay.addWidget(head)
        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        for f in fields:
            w = self._make(f)
            self.widgets[f["key"]] = w
            form.addRow(f["label"] + (" *" if f.get("required") else ""), w)
        lay.addLayout(form)
        for text in extra or []:
            lb = QLabel(text)
            lb.setObjectName("muted")
            lb.setWordWrap(True)
            lay.addWidget(lb)
        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setWordWrap(True)
        lay.addWidget(self.error)
        bb = QDialogButtonBox()
        ok = bb.addButton(ok_text, QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = bb.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)
        cancel.setProperty("kind", "ghost")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        ok.setDefault(True)

    def _make(self, f):
        t = f.get("type", "text")
        if t == "combo":
            w = QComboBox()
            for val, text in f["options"]:
                w.addItem(text, val)
            if f.get("default") is not None:
                i = w.findData(f["default"])
                w.setCurrentIndex(max(i, 0))
        elif t == "date":
            w = QDateEdit()
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy")
            d = f.get("default") or date.today().isoformat()
            w.setDate(QDate.fromString(d[:10], "yyyy-MM-dd"))
        elif t == "int":
            w = QSpinBox()
            w.setRange(f.get("min", 0), f.get("max", 100000))
            w.setValue(int(f.get("default") or f.get("min", 0)))
        elif t == "float":
            w = QDoubleSpinBox()
            w.setRange(f.get("min", 0), f.get("max", 100000))
            w.setDecimals(1)
            w.setValue(float(f.get("default") or 0))
        else:
            w = QLineEdit(str(f.get("default") or ""))
            if t == "password":
                w.setEchoMode(QLineEdit.EchoMode.Password)
            if t == "readonly":
                w.setReadOnly(True)
            if f.get("placeholder"):
                w.setPlaceholderText(f["placeholder"])
        return w

    def values(self):
        out = {}
        for f in self.fields:
            w, t = self.widgets[f["key"]], f.get("type", "text")
            if t == "combo":
                out[f["key"]] = w.currentData()
            elif t == "date":
                out[f["key"]] = w.date().toString("yyyy-MM-dd")
            elif t in ("int", "float"):
                out[f["key"]] = w.value()
            else:
                out[f["key"]] = w.text().strip()
        return out

    def _accept(self):
        vals = self.values()
        for f in self.fields:
            if f.get("required") and vals[f["key"]] in ("", None):
                self.error.setText(f"Заполните поле «{f['label']}»")
                return
        validator = getattr(self, "validator", None)
        if validator:
            msg = validator(vals)
            if msg:
                self.error.setText(msg)
                return
        self.accept()


def page_header(title, subtitle=""):
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("h1")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        lay.addWidget(s)
    return w
