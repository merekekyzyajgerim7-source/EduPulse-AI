"""Окна аккаунта: регистрация, «Забыли пароль?», смена пароля, профиль, отправка отчёта на почту, история."""
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QStackedWidget, QTextEdit, QVBoxLayout, QWidget)

from ..i18n import get_lang, tr
from ..services import export_xlsx, fmt_date
from .common import btn, cell, make_table, page_header
from .widgets import card, label

ROLE_RU = {"ADMIN": "Администратор", "TUTOR": "Тьютор", "TEACHER": "Преподаватель", "STUDENT": "Студент"}


def _line(placeholder="", password=False, text=""):
    w = QLineEdit(text)
    w.setPlaceholderText(placeholder)
    if password:
        w.setEchoMode(QLineEdit.EchoMode.Password)
    return w


class _Dialog(QDialog):
    """Общий каркас: заголовок, форма, строка ошибки (красная) / успеха (зелёная), кнопки."""

    def __init__(self, title, parent=None, width=480):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(26, 22, 26, 20)
        self.lay.setSpacing(12)
        self.lay.addWidget(label(title, "h1"))
        self.msg = label("", "error", True)

    def form(self, rows):
        f = QFormLayout()
        f.setSpacing(10)
        for text, w in rows:
            f.addRow(text, w)
        self.lay.addLayout(f)
        return f

    def buttons(self, ok_text, slot, cancel_text="Отмена"):
        self.lay.addWidget(self.msg)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(btn(cancel_text, "ghost", self.reject))
        ok = btn(ok_text, None, slot)
        ok.setDefault(True)
        row.addWidget(ok)
        self.lay.addLayout(row)
        return ok

    def error(self, text):
        self.msg.setObjectName("error")
        self.msg.setStyleSheet("")
        self.msg.setText(text)

    def success(self, text):
        self.msg.setStyleSheet("color:#17673F;font-weight:600;")
        self.msg.setText(text)


# --------------------------------------------------------------------------- регистрация
class RegisterDialog(_Dialog):
    def __init__(self, svc, parent=None):
        super().__init__("Регистрация", parent)
        self.svc = svc
        self.lay.addWidget(label("Создайте учётную запись сотрудника. Поля со * обязательны.", "muted", True))
        self.full_name = _line("Например: Айжан Лес")
        self.email = _line("name@example.com")
        self.login = _line("латинские буквы и цифры")
        self.role = QComboBox()
        for code in ("TUTOR", "TEACHER"):
            self.role.addItem(ROLE_RU[code], code)
        self.password = _line("не короче 6 символов, буквы и цифры", True)
        self.password2 = _line("повторите пароль", True)
        self.form([("Имя и фамилия *", self.full_name), ("Электронная почта *", self.email), ("Логин *", self.login),
                   ("Роль *", self.role), ("Пароль *", self.password), ("Повторите пароль *", self.password2)])
        self.buttons("Зарегистрироваться", self.submit)

    def data(self):
        return {"full_name": self.full_name.text(), "email": self.email.text(), "login": self.login.text(),
                "role": self.role.currentData(), "password": self.password.text(), "password2": self.password2.text()}

    def submit(self):
        d = self.data()
        if not all(str(v).strip() for v in d.values()):
            self.error("Заполните все обязательные поля")
            return
        try:
            self.svc.account.register(d)
        except ValueError as e:
            self.error(str(e))
            return
        self.registered_login = d["login"].strip()
        self.accept()


# --------------------------------------------------------------------------- «Забыли пароль?»
class ForgotPasswordDialog(_Dialog):
    """Шаг 1 — email, на него уходит код. Шаг 2 — ввод кода и нового пароля."""

    def __init__(self, svc, parent=None):
        super().__init__("Восстановление пароля", parent)
        self.svc = svc
        self.stack = QStackedWidget()
        self.lay.addWidget(self.stack)
        # шаг 1
        p1 = QWidget()
        l1 = QVBoxLayout(p1)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.addWidget(label("Укажите почту, указанную при регистрации. Мы отправим на неё 6-значный код.", "muted", True))
        self.email = _line("name@example.com")
        l1.addWidget(self.email)
        l1.addWidget(btn("Отправить код", None, self.send_code))
        self.stack.addWidget(p1)
        # шаг 2
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(0, 0, 0, 0)
        self.sent = label("", "muted", True)
        l2.addWidget(self.sent)
        self.code = _line("000000")
        self.code.setMaxLength(6)
        self.new = _line("новый пароль", True)
        self.new2 = _line("повторите новый пароль", True)
        l2.setSpacing(12)
        f = QFormLayout()
        f.setSpacing(12)
        for t, w in (("Код подтверждения", self.code), ("Новый пароль", self.new), ("Повторите пароль", self.new2)):
            f.addRow(t, w)
        l2.addLayout(f)
        row = QHBoxLayout()
        row.addWidget(btn("Отправить код повторно", "ghost", self.send_code))
        row.addStretch()
        row.addWidget(btn("Сменить пароль", None, self.confirm))
        l2.addLayout(row)
        self.stack.addWidget(p2)
        self.lay.addWidget(self.msg)
        self.lay.addWidget(btn("Закрыть", "ghost", self.reject), 0, Qt.AlignmentFlag.AlignRight)

    def send_code(self):
        try:
            res = self.svc.account.request_reset(self.email.text())
        except ValueError as e:
            self.error(str(e))
            return
        where = ("Код отправлен на почту" if res["mode"] == "smtp"
                 else f"Демо-режим (SMTP не настроен): письмо с кодом сохранено в файл {Path(res['path']).name}")
        self.sent.setText(f"{where}. Адрес: {self.email.text().strip()}")
        self.last_mail = res
        self.msg.setText("")
        self.stack.setCurrentIndex(1)

    def confirm(self):
        try:
            self.svc.account.confirm_reset(self.email.text(), self.code.text(), self.new.text(), self.new2.text())
        except ValueError as e:
            self.error(str(e))
            return
        self.accept()


# --------------------------------------------------------------------------- смена пароля
class ChangePasswordDialog(_Dialog):
    def __init__(self, svc, parent=None):
        super().__init__("Смена пароля", parent)
        self.svc = svc
        self.old, self.new, self.new2 = _line("", True), _line("не короче 6 символов, буквы и цифры", True), _line("", True)
        self.form([("Текущий пароль", self.old), ("Новый пароль", self.new), ("Повторите пароль", self.new2)])
        self.buttons("Сохранить", self.submit)

    def submit(self):
        try:
            self.svc.account.change_password(self.svc.user["user_id"], self.old.text(), self.new.text(), self.new2.text())
        except ValueError as e:
            self.error(str(e))
            return
        self.accept()


# --------------------------------------------------------------------------- профиль пользователя
class UserProfileDialog(_Dialog):
    def __init__(self, svc, parent=None):
        super().__init__("Мой профиль", parent, 520)
        self.svc = svc
        p = svc.account.profile(svc.user["user_id"])
        head = QHBoxLayout()
        av = QLabel("".join(x[0] for x in p["full_name"].split()[:2]).upper())
        av.setFixedSize(56, 56)
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setStyleSheet("background:#DCEFEB;color:#0B6B63;border-radius:28px;font-size:20px;font-weight:700;")
        head.addWidget(av)
        col = QVBoxLayout()
        self.title = label(p["full_name"], "h2")
        col.addWidget(self.title)
        col.addWidget(label(ROLE_RU.get(p["role"], p["role"]), "muted"))
        head.addLayout(col, 1)
        self.lay.addLayout(head)
        self.full_name = _line(text=p["full_name"])
        self.email = _line("name@example.com", text=p["email"] or "")
        self.login = _line(text=p["login"])
        self.login.setReadOnly(True)
        self.role = _line(text=ROLE_RU.get(p["role"], p["role"]))
        self.role.setReadOnly(True)
        self.form([("Имя и фамилия", self.full_name), ("Электронная почта", self.email), ("Логин", self.login),
                   ("Роль", self.role)])
        self._editing(False)
        self.lay.addWidget(self.msg)
        row = QHBoxLayout()
        row.addWidget(btn("Сменить пароль", "ghost", self.change_password))
        row.addStretch()
        self.edit_btn = btn("Изменить профиль", None, self.toggle)
        row.addWidget(self.edit_btn)
        row.addWidget(btn("Закрыть", "ghost", self.reject))
        self.lay.addLayout(row)

    def _editing(self, on):
        self.editing = on
        for w in (self.full_name, self.email):
            w.setReadOnly(not on)

    def toggle(self):
        if not self.editing:
            self._editing(True)
            self.edit_btn.setText("Сохранить изменения")
            self.msg.setText("")
            self.full_name.setFocus()
            return
        try:
            p = self.svc.account.update_profile(self.svc.user["user_id"], self.full_name.text(), self.email.text())
        except ValueError as e:
            self.error(str(e))
            return
        self.svc.user.update(full_name=p["full_name"], email=p["email"])
        self.title.setText(p["full_name"])
        self._editing(False)
        self.edit_btn.setText("Изменить профиль")
        self.success("Профиль сохранён")

    def change_password(self):
        if ChangePasswordDialog(self.svc, self).exec():
            self.success("Пароль изменён")


# --------------------------------------------------------------------------- отправка отчёта на почту
class SendReportDialog(_Dialog):
    def __init__(self, svc, kind, headers, rows, parent=None):
        super().__init__("Отправка отчёта на почту", parent, 540)
        self.svc, self.kind, self.headers, self.rows = svc, kind, headers, rows
        self.to = _line("получатель@example.com", text=(svc.user or {}).get("email") or "")
        self.subject = _line(text=f"EduPulse AI: {tr(kind)}")
        self.body = QTextEdit()
        me = (svc.user or {}).get("full_name", "")
        if get_lang() == "kk":
            text = f"Қайырлы күн!\n\nEduPulse AI жүйесінен «{tr(kind)}» есебін жіберемін ({len(rows)} жол).\n\n{me}"
        else:
            text = f"Добрый день!\n\nНаправляю отчёт «{kind}» ({len(rows)} строк) из EduPulse AI.\n\n{me}"
        self.body.setPlainText(text)
        self.body.setFixedHeight(110)
        self.attach = QCheckBox("Приложить отчёт файлом Excel")
        self.attach.setChecked(True)
        self.form([("Кому", self.to), ("Тема", self.subject), ("Текст", self.body), ("", self.attach)])
        self.buttons("Отправить отчёт", self.submit)

    def submit(self):
        files = []
        try:
            if self.attach.isChecked():
                path = Path(tempfile.gettempdir()) / "EduPulse-report.xlsx"
                export_xlsx(str(path), self.kind, self.headers, self.rows)
                files.append(path)
            res = self.svc.mail.send(self.to.text(), self.subject.text(), self.body.toPlainText(), files)
        except ValueError as e:
            self.error(str(e))
            return
        self.svc.account.log("Отправка отчёта на почту", f"{self.kind} → {self.to.text().strip()}")
        self.result_info = res
        self.success("Отчёт отправлен" if res["mode"] == "smtp"
                     else f"Демо-режим: письмо сохранено в {Path(res['path']).name} (папка outbox)")


# --------------------------------------------------------------------------- история действий
class HistoryPage(QWidget):
    def __init__(self, svc):
        super().__init__()
        self.svc = svc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(page_header("История действий", "Кто, когда и что сделал в системе"))
        bar = QHBoxLayout()
        self.search = _line("Поиск по описанию или пользователю…")
        self.search.returnPressed.connect(self.refresh)
        bar.addWidget(self.search, 1)
        self.action = QComboBox()
        self.action.currentIndexChanged.connect(lambda _=0: self.refresh())
        bar.addWidget(self.action)
        self.mine = QCheckBox("Только мои действия")
        self.mine.toggled.connect(lambda _=False: self.refresh())
        self.mine.setVisible(bool(svc.user) and svc.user["role"] == "ADMIN")   # остальные видят только свои действия
        bar.addWidget(self.mine)
        bar.addWidget(btn("Показать", None, self.refresh))
        bar.addWidget(btn("Сбросить", "ghost", self.reset))
        lay.addLayout(bar)
        c = card()
        self.count = label("", "muted")
        c.layout().addWidget(self.count)
        self.table = make_table(["Дата и время", "Пользователь", "Действие", "Описание"], empty="История пока пуста")
        c.layout().addWidget(self.table)
        lay.addWidget(c, 1)

    def _fill_actions(self):
        cur = self.action.currentData()
        self.action.blockSignals(True)
        self.action.clear()
        self.action.addItem("Все действия", None)
        for a in self.svc.account.action_types():
            self.action.addItem(a, a)
        i = self.action.findData(cur)
        self.action.setCurrentIndex(max(i, 0))
        self.action.blockSignals(False)

    def reset(self):
        self.search.clear()
        self.mine.setChecked(False)
        self.action.setCurrentIndex(0)
        self.refresh()

    def refresh(self):
        self._fill_actions()
        uid = self.svc.user["user_id"] if (self.mine.isChecked() or self.svc.user["role"] not in ("ADMIN",)) else None
        rows = self.svc.account.history(self.search.text(), self.action.currentData(), uid)
        t = self.table
        t.setRowCount(0)
        for r in rows:
            i = t.rowCount()
            t.insertRow(i)
            t.setItem(i, 0, cell(f"{fmt_date(r['created_at'])} {r['created_at'][11:16]}"))
            t.setItem(i, 1, cell(r["user_name"]))
            t.setItem(i, 2, cell(r["action"], bold=True))
            t.setItem(i, 3, cell(r["details"]))
        self.count.setText(f"Найдено записей: {len(rows)}")
