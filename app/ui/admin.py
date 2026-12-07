from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QDoubleSpinBox, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
                               QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget, QGraphicsLineItem)

from ..services import ROLES, fmt_date
from .common import FormDialog, btn, cell, confirm, make_table, page_header, selected_id, status_cell, warn, info
from .forecast_admin import ForecastAdminTab
from .ml_admin import MLAdminTab
from .theme import BORDER_STRONG, CARD, DANGER, INFO, PRIMARY, SUCCESS, SURFACE_ALT, TEXT, TEXT_2, WARNING
from .widgets import card, label

LAYOUT = {  # (колонка, строка) — расположение таблиц как на ER-диаграмме проекта
    "integration_log": (0, 0), "system_settings": (0, 1), "users": (1, 1), "risk_criteria": (1, 2), "students": (3, 0),
    "academic_debts": (2, 1), "grades": (3, 1), "teachers": (2, 2), "teaching_assignments": (2, 3), "groups_": (4, 1),
    "tutors": (4, 2), "alerts": (5, 2), "risk_assessments": (6, 2), "support_actions": (4, 3), "notifications": (5, 3),
    "subjects": (3, 4), "attendance": (4, 4)}


class ERView(QGraphicsView):
    """ER-диаграмма строится автоматически по реальной схеме SQLite (PRAGMA table_info / foreign_key_list)."""

    def __init__(self, db):
        super().__init__()
        self.db = db
        self.scene_ = QGraphicsScene()
        self.setScene(self.scene_)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor(SURFACE_ALT))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.build()

    def build(self):
        self.scene_.clear()
        tables = [r["name"] for r in self.db.all("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        boxes, extra = {}, 0
        for t in sorted(tables):
            cols = self.db.all(f"PRAGMA table_info({t})")
            fks = {f["from"] for f in self.db.all(f"PRAGMA foreign_key_list({t})")}
            col, row = LAYOUT.get(t, (extra % 6, 5 + extra // 6))
            extra += t not in LAYOUT
            x, y = col * 270 + 20, row * 230 + 20
            h = 28 + 18 * len(cols) + 6
            rect = QGraphicsRectItem(QRectF(x, y, 215, h))
            rect.setBrush(QBrush(QColor(CARD)))
            rect.setPen(QPen(QColor(BORDER_STRONG), 1.5))
            rect.setZValue(2)
            self.scene_.addItem(rect)
            head = QGraphicsRectItem(QRectF(x, y, 215, 26))
            head.setBrush(QBrush(QColor(PRIMARY)))
            head.setPen(QPen(Qt.PenStyle.NoPen))
            head.setZValue(3)
            self.scene_.addItem(head)
            title = QGraphicsSimpleTextItem(t)
            title.setBrush(QBrush(QColor("#FFFFFF")))
            f = QFont()
            f.setBold(True)
            title.setFont(f)
            title.setPos(x + 8, y + 4)
            title.setZValue(4)
            self.scene_.addItem(title)
            for i, c in enumerate(cols):
                tag = "PK " if c["pk"] else "FK " if c["name"] in fks else "     "
                tx = QGraphicsSimpleTextItem(f"{tag}{c['name']}  {c['type']}")
                tx.setBrush(QBrush(QColor(WARNING[1] if c["pk"] else INFO[1] if c["name"] in fks else TEXT_2)))
                tx.setPos(x + 8, y + 30 + i * 18)
                tx.setZValue(4)
                self.scene_.addItem(tx)
            boxes[t] = QPointF(x + 107, y + h / 2)
        for t in tables:
            for fk in self.db.all(f"PRAGMA foreign_key_list({t})"):
                if fk["table"] in boxes and t in boxes:
                    ln = QGraphicsLineItem(boxes[t].x(), boxes[t].y(), boxes[fk["table"]].x(), boxes[fk["table"]].y())
                    ln.setPen(QPen(QColor(BORDER_STRONG), 1.4))
                    ln.setZValue(1)
                    self.scene_.addItem(ln)
        self.setSceneRect(self.scene_.itemsBoundingRect().adjusted(-20, -20, 20, 20))

    def wheelEvent(self, e):
        k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(k, k)

    def showEvent(self, e):
        super().showEvent(e)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)


class AdminPage(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(page_header("Администрирование", "Пользователи, критерии риска, журнал событий, схема базы данных и модель ИИ"))
        tabs = QHBoxLayout()
        self.stack, self.tab_btns = QStackedWidget(), []
        for i, name in enumerate(["Пользователи и роли", "Критерии риска", "Журнал и интеграции", "Схема БД", "Учебный прогноз", "Модель ИИ"]):
            b = btn(name, "tab")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.show_tab(i))
            tabs.addWidget(b)
            self.tab_btns.append(b)
        tabs.addStretch()
        lay.addLayout(tabs)
        lay.addWidget(self.stack, 1)
        self._users_tab()
        self._criteria_tab()
        self._log_tab()
        self.er = ERView(svc.db)
        self.stack.addWidget(self.er)
        self.forecast_tab = ForecastAdminTab(svc)
        self.stack.addWidget(self.forecast_tab)
        self.ml_tab = MLAdminTab(svc)
        self.stack.addWidget(self.ml_tab)
        self.show_tab(0)

    def show_tab(self, i):
        self.stack.setCurrentIndex(i)
        for k, b in enumerate(self.tab_btns):
            b.setChecked(k == i)

    # -- пользователи
    def _users_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addStretch()
        for text, kind, slot in (("Сбросить пароль", "ghost", self.reset_pw), ("Изменить", "ghost", self.edit_user),
                                 ("Удалить", "danger", self.del_user), ("+ Пользователь", None, self.add_user)):
            row.addWidget(btn(text, kind, slot))
        v.addLayout(row)
        self.t_users = make_table(["Логин", "ФИО", "Роль", "Активен"])
        v.addWidget(self.t_users, 1)
        self.stack.addWidget(w)

    def add_user(self):
        dlg = FormDialog("Новый пользователь", [
            {"key": "login", "label": "Логин", "required": True}, {"key": "full_name", "label": "ФИО", "required": True},
            {"key": "role", "label": "Роль", "type": "combo", "options": [(r, r) for r in ROLES]},
            {"key": "password", "label": "Пароль", "type": "password", "required": True}], self, ok_text="Создать")
        if dlg.exec():
            v = dlg.values()
            try:
                self.svc.admin.add_user(v["login"], v["password"], v["full_name"], v["role"])
            except ValueError as e:
                return warn(self, str(e))
            self.refresh()

    def edit_user(self):
        uid = selected_id(self.t_users)
        if not uid:
            return warn(self, "Выберите пользователя", "Нет выбора")
        u = next(x for x in self.svc.admin.users() if x["user_id"] == uid)
        dlg = FormDialog("Изменение пользователя", [
            {"key": "full_name", "label": "ФИО", "default": u["full_name"], "required": True},
            {"key": "role", "label": "Роль", "type": "combo", "default": u["role"], "options": [(r, r) for r in ROLES]},
            {"key": "active", "label": "Активен", "type": "combo", "default": u["active"], "options": [(1, "да"), (0, "нет")]}], self)
        if dlg.exec():
            v = dlg.values()
            self.svc.admin.update_user(uid, v["full_name"], v["role"], v["active"])
            self.refresh()

    def reset_pw(self):
        uid = selected_id(self.t_users)
        if not uid:
            return warn(self, "Выберите пользователя", "Нет выбора")
        dlg = FormDialog("Новый пароль", [{"key": "pw", "label": "Пароль", "type": "password", "required": True}], self)
        if dlg.exec():
            try:
                self.svc.admin.reset_password(uid, dlg.values()["pw"])
                info(self, "Пароль изменён")
            except ValueError as e:
                warn(self, str(e))

    def del_user(self):
        uid = selected_id(self.t_users)
        if not uid:
            return warn(self, "Выберите пользователя", "Нет выбора")
        if uid == self.svc.user["user_id"]:
            return warn(self, "Нельзя удалить собственную учётную запись")
        if confirm(self, "Удалить пользователя?"):
            self.svc.admin.delete_user(uid)
            self.refresh()

    # -- критерии
    def _criteria_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        c = card(spacing=12)
        c.layout().addWidget(label("Критерии индекса риска (редактируемые)", "h2"))
        c.layout().addWidget(label("Индекс = Σ(вес × оценка критерия) / Σ весов × 100. Сумма весов должна быть равна 100%.", "muted", True))
        self.crit_rows = {}
        for crit in self.svc.risk.criteria():
            row = QHBoxLayout()
            row.addWidget(label(crit["name"], "h2"), 3)
            ws, ts = QDoubleSpinBox(), QDoubleSpinBox()
            for s, mx in ((ws, 100), (ts, 1000)):
                s.setRange(0, mx)
                s.setDecimals(1)
            ws.setSuffix(" % вес")
            ts.setSuffix(" порог")
            row.addWidget(ws, 1)
            row.addWidget(ts, 1)
            self.crit_rows[crit["code"]] = (ws, ts, None)
            c.layout().addLayout(row)
        lim = QHBoxLayout()
        self.hi, self.med = QDoubleSpinBox(), QDoubleSpinBox()
        for s in (self.hi, self.med):
            s.setRange(1, 100)
            s.setDecimals(0)
        lim.addWidget(label("Порог среднего риска (баллов)", "h2"))
        lim.addWidget(self.med)
        lim.addWidget(label("Порог высокого риска (баллов)", "h2"))
        lim.addWidget(self.hi)
        c.layout().addLayout(lim)
        c.layout().addWidget(label("Порог: для пропусков — %, для оценок подряд — штук, для долгов — штук, для динамики — падение балла.", "muted", True))
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(btn("Сбросить", "ghost", self.load_criteria))
        row.addWidget(btn("Сохранить и пересчитать всех", None, self.save_criteria))
        c.layout().addLayout(row)
        v.addWidget(c)
        v.addStretch()
        self.stack.addWidget(w)

    def load_criteria(self):
        for crit in self.svc.risk.criteria():
            ws, ts, _ = self.crit_rows[crit["code"]]
            ws.setValue(crit["weight"])
            ts.setValue(crit["threshold"])
        hi, med = self.svc.risk.limits()
        self.hi.setValue(hi)
        self.med.setValue(med)

    def save_criteria(self):
        rows = [{"code": k, "weight": ws.value(), "threshold": ts.value()} for k, (ws, ts, _) in self.crit_rows.items()]
        try:
            self.svc.admin.save_criteria(rows, self.hi.value(), self.med.value(), self.svc.user["user_id"])
        except ValueError as e:
            return warn(self, str(e))
        self.svc.notify("Критерии сохранены, индексы всех студентов пересчитаны")

    # -- журнал
    def _log_tab(self):
        self.t_log = make_table(["Дата", "Источник", "Событие", "Статус", "Сообщение"])
        self.stack.addWidget(self.t_log)

    def refresh(self):
        self.t_users.setRowCount(0)
        for u in self.svc.admin.users():
            i = self.t_users.rowCount()
            self.t_users.insertRow(i)
            for c, it in enumerate((cell(u["login"], u["user_id"], bold=True), cell(u["full_name"]), cell(u["role"]),
                                    cell("да" if u["active"] else "нет", color=SUCCESS[1] if u["active"] else DANGER[1]))):
                self.t_users.setItem(i, c, it)
        self.load_criteria()
        self.forecast_tab.refresh()
        self.ml_tab.refresh()
        self.t_log.setRowCount(0)
        for r in self.svc.admin.log():
            i = self.t_log.rowCount()
            self.t_log.insertRow(i)
            for c, it in enumerate((cell(fmt_date(r["created_at"])), cell(r["source"]), cell(r["event"]),
                                    cell(r["status"], color=SUCCESS[1] if r["status"] == "ok" else DANGER[1], bold=True), cell(r["message"]))):
                self.t_log.setItem(i, c, it)
