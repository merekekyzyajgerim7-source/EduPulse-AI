from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..services import ALERT_STATUSES, fmt_date
from .common import btn, cell, info, make_table, page_header, selected_id, status_cell
from .widgets import card, label


class AlertsPage(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc, self.rows = svc, []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(page_header("Оповещения и уведомления", "Каналы: система и email · статусы доставки"), 1)
        self.f_channel, self.f_status = QComboBox(), QComboBox()
        for w, items in ((self.f_channel, [("", "Все каналы"), ("система", "система"), ("email", "email")]),
                         (self.f_status, [("", "Все статусы"), ("ожидает", "ожидает"), ("отправлено", "отправлено"), ("ошибка", "ошибка")])):
            for v, t in items:
                w.addItem(t, v)
            w.currentIndexChanged.connect(self.refresh)
            head.addWidget(w)
        lay.addLayout(head)
        body = QHBoxLayout()
        body.setSpacing(14)
        self.table = make_table(["Студент", "Сообщение", "Канал", "Отправка", "Дата"])
        self.table.itemSelectionChanged.connect(self.show_detail)
        body.addWidget(self.table, 3)
        self.drawer = card()
        self.drawer.setMinimumWidth(330)
        self.drawer.layout().addWidget(label("Детали уведомления", "h2"))
        self.d_name = label("Выберите уведомление", "h1", True)
        self.d_msg = label("", "muted", True)
        self.d_meta = label("", None, True)
        for w in (self.d_name, self.d_msg, self.d_meta):
            self.drawer.layout().addWidget(w)
        self.drawer.layout().addWidget(label("Статус оповещения", "muted"))
        self.status = QComboBox()
        for s in ALERT_STATUSES:
            self.status.addItem(s, s)
        self.status.activated.connect(self.set_status)
        self.drawer.layout().addWidget(self.status)
        self.drawer.layout().addStretch()
        self.b_send = btn("Отправить студенту", None, self.send)
        self.b_tutor = btn("Уведомить тьютора", "ghost", self.notify_tutor)
        self.drawer.layout().addWidget(self.b_send)
        self.drawer.layout().addWidget(self.b_tutor)
        body.addWidget(self.drawer, 2)
        lay.addLayout(body, 1)

    def refresh(self):
        self.rows = self.svc.alerts.list(self.f_channel.currentData() or None, self.f_status.currentData() or None)
        self.table.setRowCount(0)
        for r in self.rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            self.table.setItem(i, 0, cell(f"{r['full_name']} · {r['group_code']}", r["notification_id"], bold=True))
            self.table.setItem(i, 1, cell(r["message"]))
            self.table.setItem(i, 2, cell(r["channel"] + (" (тьютору)" if r["recipient"] == "tutor" else "")))
            self.table.setItem(i, 3, status_cell(r["nstatus"]))
            self.table.setItem(i, 4, cell(fmt_date(r["created_at"])))
        self.show_detail()

    def _current(self):
        nid = selected_id(self.table)
        return next((r for r in self.rows if r["notification_id"] == nid), None)

    def show_detail(self):
        r = self._current()
        for b in (self.b_send, self.b_tutor, self.status):
            b.setEnabled(bool(r))
        if not r:
            self.d_name.setText("Выберите уведомление")
            self.d_msg.setText("")
            self.d_meta.setText("")
            return
        self.d_name.setText(f"{r['full_name']}, {r['group_code']}")
        self.d_msg.setText(r["message"])
        self.d_meta.setText(f"Канал: {r['channel']}\nПолучатель: {'тьютор' if r['recipient'] == 'tutor' else 'студент'}\n"
                            f"Создано: {fmt_date(r['created_at'])}\nОтправлено: {fmt_date(r['sent_at']) or '—'}\nСтатус отправки: {r['nstatus']}")
        self.status.setCurrentIndex(max(self.status.findData(r["astatus"]), 0))
        self.b_send.setEnabled(r["nstatus"] != "отправлено")

    def set_status(self):
        r = self._current()
        if r:
            self.svc.alerts.set_alert_status(r["alert_id"], self.status.currentData())
            self._keep(r["notification_id"])
            self.svc.notify("Статус оповещения обновлён")

    def send(self):
        r = self._current()
        if r and self.svc.alerts.send(r["notification_id"]):
            self._keep(r["notification_id"])
            self.svc.notify("Уведомление отправлено")

    def notify_tutor(self):
        r = self._current()
        if r:
            self.svc.alerts.notify_tutor(r["alert_id"])
            self.refresh()
            self.svc.notify("Тьютор уведомлён")

    def _keep(self, nid):
        self.refresh()
        for i in range(self.table.rowCount()):
            if self.table.item(i, 0).data(Qt.ItemDataRole.UserRole) == nid:
                self.table.selectRow(i)
                break
