"""EduPulse Desktop — точка входа. Запуск: python main.py"""
import sys

from app import i18n

i18n.install()   # перевод интерфейса (қазақша / русский) — ставится ДО импорта окон

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton

from app.services import init_app
from app.ui.cabinet import CabinetWindow
from app.ui.login import LoginWindow
from app.ui.main_window import MainWindow
from app.ui.theme import QSS


class EduPulseApp:
    def __init__(self):
        self.qt = QApplication(sys.argv)
        self.qt.setApplicationName("EduPulse AI")
        self.qt.setStyle("Fusion")
        self.qt.setStyleSheet(QSS)
        i18n.apply_locale()
        self.svc = init_app()
        self.win = None
        self.show_login()

    def show_login(self):
        self.svc.logout()          # сеанс завершён: запись в историю, доступ к данным закрыт
        win = LoginWindow(self.svc)
        win.logged_in.connect(self.on_login)
        self._swap(win)

    def on_login(self, user):
        self.svc.user = user
        win = CabinetWindow(self.svc) if user["role"] == "STUDENT" else MainWindow(self.svc)
        win.logout.connect(self.show_login)
        self._swap(win)

    def _lang_button(self):
        """Кнопка переключения языка: показывает язык, на который можно переключиться."""
        b = QPushButton("Русский" if i18n.get_lang() == "kk" else "Қазақша")
        b.setProperty("kind", "ghost")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda: QTimer.singleShot(0, self.toggle_lang))
        return b

    def toggle_lang(self):
        i18n.set_lang("ru" if i18n.get_lang() == "kk" else "kk")
        i18n.apply_locale()
        if self.svc.user:
            self.on_login(self.svc.user)      # окно пересобирается на новом языке
        else:
            self.show_login()

    def _swap(self, win):
        if isinstance(win, QMainWindow):
            win.statusBar().addPermanentWidget(self._lang_button())
        elif win.layout() is not None:
            win.layout().addWidget(self._lang_button(), 0, Qt.AlignmentFlag.AlignCenter)
        old, self.win = self.win, win
        win.show()
        if old:
            old.close()

    def run(self):
        return self.qt.exec()


if __name__ == "__main__":
    sys.exit(EduPulseApp().run())
