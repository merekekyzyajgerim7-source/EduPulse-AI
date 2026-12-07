from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .account import HistoryPage, UserProfileDialog
from .admin import AdminPage
from .alerts import AlertsPage
from .common import btn
from .dashboard import DashboardPage
from .measures import MeasuresPage
from .profile import ProfilePage
from .records import RecordsPage, ReportsPage
from .students import StudentsPage
from .theme import SIDE_ACTIVE, SIDEBAR_W, SP
from .widgets import label

NAV = [("dashboard", "Дашборд"), ("students", "Студенты группы риска"), ("attendance", "Посещаемость"),
       ("grades", "Успеваемость"), ("debts", "Задолженности"), ("alerts", "Уведомления"),
       ("measures", "Меры поддержки"), ("reports", "Отчёты"), ("history", "История действий"), ("admin", "Настройки")]
ALL = [k for k, _ in NAV]
# группы навигации: подпись группы показывается перед первым доступным ролью пунктом
SECTION_OF = {"dashboard": "ОБЗОР", "students": "СТУДЕНТЫ", "attendance": "СТУДЕНТЫ", "grades": "СТУДЕНТЫ",
              "debts": "СТУДЕНТЫ", "alerts": "СОПРОВОЖДЕНИЕ", "measures": "СОПРОВОЖДЕНИЕ", "reports": "СИСТЕМА", "history": "СИСТЕМА", "admin": "СИСТЕМА"}
ROLE_PAGES = {"ADMIN": ALL, "TUTOR": [k for k in ALL if k != "admin"],
              "TEACHER": ["dashboard", "students", "attendance", "grades", "debts", "reports", "history"]}
ROLE_RU = {"ADMIN": "Администратор", "TUTOR": "Тьютор", "TEACHER": "Преподаватель"}


class MainWindow(QMainWindow):
    logout = Signal()

    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        role = svc.user["role"]
        self.allowed = ROLE_PAGES.get(role, ["dashboard"])
        can_edit = role in ("ADMIN", "TUTOR")
        self.setWindowTitle("EduPulse AI — АРМ тьютора")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(SIDEBAR_W)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 16, 14, 14)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(6, 4, 6, 10)
        brand.setSpacing(10)
        mark = QLabel("E")
        mark.setFixedSize(32, 32)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(f"background:{SIDE_ACTIVE};color:#FFFFFF;border-radius:8px;font-size:17px;font-weight:700;")
        logo = QLabel("EduPulse AI")
        logo.setStyleSheet("font-size:16px;font-weight:700;")
        brand.addWidget(mark)
        brand.addWidget(logo, 1)
        sl.addLayout(brand)
        self.group = QButtonGroup(self)
        self.nav = {}
        last_section = None
        for key, title in NAV:
            if key in self.allowed:
                if SECTION_OF[key] != last_section:
                    last_section = SECTION_OF[key]
                    sl.addWidget(label(last_section, "navsection"))
                b = QPushButton(title)
                b.setProperty("kind", "nav")
                b.setCheckable(True)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, k=key: self.show_page(k))
                self.group.addButton(b)
                self.nav[key] = b
                sl.addWidget(b)
        sl.addStretch()
        who = label(f"{svc.user['full_name']}\n{ROLE_RU.get(role, role)}", "muted", True)
        self.who = who
        sl.addWidget(who)
        acc = QHBoxLayout()
        acc.setSpacing(6)
        acc.addWidget(btn("Профиль", "ghost", self.open_profile))
        acc.addWidget(btn("Выйти", "ghost", self.logout.emit))
        sl.addLayout(acc)
        h.addWidget(side)

        right = QVBoxLayout()
        right.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        top.setFixedHeight(64)
        tl = QHBoxLayout(top)
        tl.setContentsMargins(24, 0, 24, 0)
        self.title = label("", "h1")
        tl.addWidget(self.title)
        tl.addSpacing(20)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск студента, группы…  (Enter)")
        self.search.setFixedWidth(340)
        self.search.returnPressed.connect(self.global_search)
        tl.addWidget(self.search)
        tl.addStretch()
        self.bell = btn("Оповещения: 0", "ghost", lambda: self.show_page("alerts") if "alerts" in self.allowed else None)
        tl.addWidget(self.bell)
        right.addWidget(top)

        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        h.addLayout(right, 1)

        self.pages = {
            "dashboard": DashboardPage(svc), "students": StudentsPage(svc, can_edit), "profile": ProfilePage(svc, can_edit),
            "attendance": RecordsPage(svc, "attendance"), "grades": RecordsPage(svc, "grades"), "debts": RecordsPage(svc, "debts"),
            "alerts": AlertsPage(svc), "measures": MeasuresPage(svc), "reports": ReportsPage(svc), "history": HistoryPage(svc),
            "admin": AdminPage(svc)}
        for p in self.pages.values():
            self.stack.addWidget(p)
        d, s, pr = self.pages["dashboard"], self.pages["students"], self.pages["profile"]
        d.open_student.connect(self.show_profile)
        d.goto.connect(self.show_page)
        s.open_student.connect(self.show_profile)
        pr.back.connect(lambda: self.show_page("students"))
        pr.changed.connect(self.update_bell)
        svc.notify = self.notify
        self.titles = dict(NAV, profile="Профиль студента")
        self.show_page(self.allowed[0])

    def open_profile(self):
        UserProfileDialog(self.svc, self).exec()
        role = self.svc.user["role"]
        self.who.setText(f"{self.svc.user['full_name']}\n{ROLE_RU.get(role, role)}")

    def notify(self, text):
        self.statusBar().showMessage(text, 6000)
        self.update_bell()

    def update_bell(self):
        self.bell.setText(f"Оповещения: {self.svc.alerts.new_count()}")

    def show_page(self, key):
        if key not in self.pages or (key != "profile" and key not in self.allowed):
            return
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.title.setText(self.titles[key])
        nav_key = "students" if key == "profile" else key
        if nav_key in self.nav:
            self.nav[nav_key].setChecked(True)
        if hasattr(page, "refresh") and key != "profile":
            page.refresh()
        self.update_bell()

    def show_profile(self, sid):
        self.pages["profile"].load(sid)
        self.show_page("profile")

    def global_search(self):
        self.pages["students"].set_search(self.search.text().strip())
        self.show_page("students")
