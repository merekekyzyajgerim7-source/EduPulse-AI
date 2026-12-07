from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from .account import ForgotPasswordDialog, RegisterDialog
from .common import btn
from .theme import ON_PRIMARY, PRIMARY, RADIUS
from .widgets import card, label


class LoginWindow(QWidget):
    logged_in = Signal(dict)

    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        self.setObjectName("root")
        self.setWindowTitle("EduPulse AI — вход")
        self.resize(760, 640)
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        c = card(spacing=14, margins=(34, 30, 34, 28))
        c.setFixedWidth(440)
        logo = QLabel("E")
        logo.setFixedSize(46, 46)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(f"background:{PRIMARY};border-radius:{RADIUS + 2}px;font-size:24px;font-weight:700;color:{ON_PRIMARY};")
        row = QHBoxLayout()
        row.addWidget(logo)
        row.addWidget(label("EduPulse AI", "h1"))
        row.addStretch()
        c.layout().addLayout(row)
        c.layout().addWidget(label("Система раннего оповещения об отчислении. АРМ тьютора", "muted", True))
        self.login = QLineEdit()
        self.login.setPlaceholderText("Логин")
        self.password = QLineEdit()
        self.password.setPlaceholderText("Пароль")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for t, w in (("Логин", self.login), ("Пароль", self.password)):
            c.layout().addWidget(label(t, "muted"))
            c.layout().addWidget(w)
            w.returnPressed.connect(self.submit)
        self.error = label("", "error", True)
        c.layout().addWidget(self.error)
        c.layout().addWidget(btn("Войти", None, self.submit))
        links = QHBoxLayout()
        links.addWidget(btn("Забыли пароль?", "link", self.forgot))
        links.addStretch()
        links.addWidget(btn("Регистрация", "link", self.register))
        c.layout().addLayout(links)
        c.layout().addWidget(label("Роли доступа", "muted"))
        chips = QHBoxLayout()
        for r in ("Администратор", "Тьютор", "Преподаватель", "Студент"):
            ch = QLabel(r)
            ch.setObjectName("chip")
            chips.addWidget(ch)
        c.layout().addLayout(chips)
        c.layout().addWidget(label("Демо-доступ: admin / admin123 · tutor / tutor123 · teacher / teacher123 · student / student123", "muted", True))
        outer.addWidget(c)
        self.login.setFocus()

    def submit(self):
        if not self.login.text().strip() or not self.password.text():
            self.error.setText("Введите логин и пароль")
            return
        user = self.svc.login(self.login.text(), self.password.text())
        if not user:
            self.error.setStyleSheet("")
            self.error.setText("Неверный логин или пароль")
            self.password.clear()
            return
        self.logged_in.emit(user)

    def register(self):
        d = RegisterDialog(self.svc, self)
        if d.exec():
            self.login.setText(d.registered_login)
            self.password.clear()
            self.password.setFocus()
            self.error.setStyleSheet("color:#17673F;")
            self.error.setText("Регистрация прошла успешно. Войдите с новым паролем")

    def forgot(self):
        if ForgotPasswordDialog(self.svc, self).exec():
            self.password.clear()
            self.error.setStyleSheet("color:#17673F;")
            self.error.setText("Пароль изменён. Войдите с новым паролем")
