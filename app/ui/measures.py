from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..services import ACTION_STATUSES, fmt_date
from .common import FormDialog, btn, confirm, page_header, warn
from .profile import action_dialog
from .theme import DANGER, INFO, NEUTRAL, SUCCESS
from .widgets import card, label

DOTS = {"Запланировано": NEUTRAL[1], "В процессе": INFO[1], "Выполнено": SUCCESS[1], "Отменено": DANGER[1]}


class KanbanList(QListWidget):
    dropped = Signal()

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSpacing(2)

    def dropEvent(self, e):
        super().dropEvent(e)
        self.dropped.emit()


class MeasuresPage(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc, self.status_of = svc, {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(page_header("Меры поддержки", "Перетаскивайте карточки между колонками, чтобы менять статус"), 1)
        head.addWidget(btn("Изменить", "ghost", self.edit))
        head.addWidget(btn("Удалить", "danger", self.delete))
        head.addWidget(btn("+ Новая мера", None, self.add))
        lay.addLayout(head)
        cols = QHBoxLayout()
        cols.setSpacing(12)
        self.lists, self.titles = {}, {}
        for st in ACTION_STATUSES:
            c = card()
            self.titles[st] = label(st, "h2")
            self.titles[st].setStyleSheet(f"color:{DOTS[st]};")
            c.layout().addWidget(self.titles[st])
            lw = KanbanList()
            lw.dropped.connect(self.sync)
            lw.itemDoubleClicked.connect(lambda *_: self.edit())
            lw.itemClicked.connect(lambda _, cur=lw: self._select(cur))
            self.lists[st] = lw
            c.layout().addWidget(lw, 1)
            cols.addWidget(c, 1)
        lay.addLayout(cols, 1)

    def _select(self, current):
        for lw in self.lists.values():
            if lw is not current:
                lw.clearSelection()

    def refresh(self):
        self.status_of = {}
        for st, lw in self.lists.items():
            lw.clear()
        for a in self.svc.support.list():
            st = a["status"] if a["status"] in self.lists else "Запланировано"
            it = QListWidgetItem(f"{a['full_name']}\n{a['action_type']}\nСрок: {fmt_date(a['deadline'])} · {a['responsible'] or '—'}")
            it.setData(Qt.ItemDataRole.UserRole, a["action_id"])
            self.lists[st].addItem(it)
            self.status_of[a["action_id"]] = st
        for st, lw in self.lists.items():
            self.titles[st].setText(f"{st}  ·  {lw.count()}")

    def sync(self):
        for st, lw in self.lists.items():
            for i in range(lw.count()):
                aid = lw.item(i).data(Qt.ItemDataRole.UserRole)
                if self.status_of.get(aid) != st:
                    self.svc.support.update(aid, status=st)
                    self.status_of[aid] = st
        for st, lw in self.lists.items():
            self.titles[st].setText(f"{st}  ·  {lw.count()}")
        self.svc.notify("Статус меры обновлён")

    def _selected(self):
        for lw in self.lists.values():
            it = lw.currentItem()
            if it and it.isSelected():
                return it.data(Qt.ItemDataRole.UserRole)
        return None

    def add(self):
        dlg = action_dialog(self.svc, self)
        if dlg.exec():
            v = dlg.values()
            self.svc.support.create(v["student_id"], v["action_type"], v["deadline"], v["responsible"], v["status"])
            self.refresh()
            self.svc.notify("Мера поддержки добавлена")

    def edit(self):
        aid = self._selected()
        if not aid:
            return warn(self, "Выберите карточку", "Нет выбора")
        a = next(x for x in self.svc.support.list() if x["action_id"] == aid)
        fields = [{"key": "action_type", "label": "Вид меры", "default": a["action_type"], "required": True},
                  {"key": "deadline", "label": "Срок", "type": "date", "default": a["deadline"]},
                  {"key": "responsible", "label": "Ответственный", "default": a["responsible"]},
                  {"key": "status", "label": "Статус", "type": "combo", "default": a["status"], "options": [(s, s) for s in ACTION_STATUSES]}]
        dlg = FormDialog(f"Мера: {a['full_name']}", fields, self)
        if dlg.exec():
            self.svc.support.update(aid, **dlg.values())
            self.refresh()

    def delete(self):
        aid = self._selected()
        if not aid:
            return warn(self, "Выберите карточку", "Нет выбора")
        if confirm(self, "Удалить выбранную меру поддержки?"):
            self.svc.support.delete(aid)
            self.refresh()
