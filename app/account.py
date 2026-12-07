"""Аккаунт пользователя: регистрация, восстановление и смена пароля, профиль, почта, история действий.

* Пароли хранятся только как хеш PBKDF2-SHA256 с солью (app/db.py: hash_password).
* Код восстановления — 6 цифр, хранится в БД тоже в виде хеша, действует 15 минут, одноразовый.
* Почта (EmailService): если заданы переменные окружения EDUPULSE_SMTP_HOST / _PORT / _USER / _PASSWORD,
  письмо уходит через настоящий SMTP-сервер (например, smtp.gmail.com:587 с паролем приложения).
  Если SMTP не настроен — демо-режим: письмо сохраняется файлом .eml в папку ~/.edupulse/outbox,
  и его можно открыть в любом почтовом клиенте. Каждая отправка пишется в журнал integration_log.
* История действий (user_actions): вход, выход, регистрация, изменения данных, экспорт, отправка писем.
"""
import os
import re
import secrets
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from .db import check_password, hash_password

EMAIL_RX = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)*\.[A-Za-z]{2,}$")
LOGIN_RX = re.compile(r"^[A-Za-z0-9_.]{3,30}$")
CODE_TTL_MIN = 15
MIN_PASSWORD = 6
SELF_ROLES = ("TUTOR", "TEACHER")          # роли, которые можно выбрать при самостоятельной регистрации


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def valid_email(email):
    return bool(EMAIL_RX.match((email or "").strip()))


def check_new_password(pw, pw2):
    """Общие правила пароля — для регистрации, смены и восстановления."""
    if len(pw) < MIN_PASSWORD:
        return f"Пароль — не короче {MIN_PASSWORD} символов"
    if not re.search(r"\d", pw) or not re.search(r"[A-Za-zА-Яа-яЁёӘәІіҢңҒғҮүҰұҚқӨөҺһ]", pw):
        return "Пароль должен содержать буквы и цифры"
    if pw != pw2:
        return "Пароли не совпадают"
    return None


# --------------------------------------------------------------------------- почта
class EmailService:
    def __init__(self, db, outbox=None):
        self.db = db
        self.outbox = Path(outbox) if outbox else Path(db.path).parent / "outbox"

    @staticmethod
    def config():
        host = os.environ.get("EDUPULSE_SMTP_HOST", "").strip()
        if not host:
            return None
        return {"host": host, "port": int(os.environ.get("EDUPULSE_SMTP_PORT", "587")),
                "user": os.environ.get("EDUPULSE_SMTP_USER", ""), "password": os.environ.get("EDUPULSE_SMTP_PASSWORD", ""),
                "sender": os.environ.get("EDUPULSE_SMTP_SENDER") or os.environ.get("EDUPULSE_SMTP_USER", "")}

    def _log(self, status, msg):
        self.db.run("INSERT INTO integration_log(source,event,status,message,created_at) VALUES('email',?,?,?,?)",
                    ("Отправка письма", status, msg, _now()))

    def send(self, to, subject, body, attachments=()):
        """Возвращает {"mode": "smtp"|"demo", "path": файл .eml в демо-режиме}. Ошибки — ValueError с понятным текстом."""
        to = (to or "").strip()
        if not valid_email(to):
            raise ValueError("Некорректный адрес электронной почты")
        if not subject.strip():
            raise ValueError("Укажите тему письма")
        cfg = self.config()
        msg = EmailMessage()
        msg["From"] = (cfg or {}).get("sender") or "edupulse@localhost"
        msg["To"], msg["Subject"] = to, subject
        msg.set_content(body)
        for path in attachments:
            p = Path(path)
            if not p.exists():
                raise ValueError(f"Файл вложения не найден: {p.name}")
            msg.add_attachment(p.read_bytes(), maintype="application", subtype="octet-stream", filename=p.name)
        if cfg:
            try:
                with smtplib.SMTP(cfg["host"], cfg["port"], timeout=15) as s:
                    s.starttls()
                    if cfg["user"]:
                        s.login(cfg["user"], cfg["password"])
                    s.send_message(msg)
            except (OSError, smtplib.SMTPException) as e:
                self._log("error", f"{to}: {e}")
                raise ValueError(f"Не удалось отправить письмо: {e}") from e
            self._log("ok", f"Письмо отправлено: {to}")
            return {"mode": "smtp", "path": None}
        self.outbox.mkdir(parents=True, exist_ok=True)
        path = self.outbox / f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}.eml"
        path.write_bytes(bytes(msg))
        self._log("ok", f"Демо-режим: письмо для {to} сохранено в {path.name}")
        return {"mode": "demo", "path": str(path)}


# --------------------------------------------------------------------------- аккаунт и история
class AccountService:
    def __init__(self, db, mail, current_user=lambda: None):
        self.db, self.mail, self.current_user = db, mail, current_user

    # ---- история действий
    def log(self, action, details="", user_id=None):
        if user_id is None:
            u = self.current_user()
            user_id = u["user_id"] if u else None
        self.db.run("INSERT INTO user_actions(user_id,action,details,created_at) VALUES(?,?,?,?)",
                    (user_id, action, details, _now()))

    def history(self, text="", action=None, user_id=None, limit=500):
        sql = ("SELECT a.action_id, a.created_at, a.action, a.details, COALESCE(u.full_name,'—') AS user_name, a.user_id "
               "FROM user_actions a LEFT JOIN users u ON u.user_id=a.user_id WHERE 1=1")
        p = []
        if user_id is not None:
            sql += " AND a.user_id=?"
            p.append(user_id)
        if action:
            sql += " AND a.action=?"
            p.append(action)
        if text.strip():
            sql += " AND (a.details LIKE ? OR a.action LIKE ? OR u.full_name LIKE ?)"
            p += [f"%{text.strip()}%"] * 3
        return self.db.all(sql + " ORDER BY a.action_id DESC LIMIT ?", p + [limit])

    def action_types(self):
        return [r["action"] for r in self.db.all("SELECT DISTINCT action FROM user_actions ORDER BY action")]

    # ---- регистрация
    def validate_registration(self, d):
        errs = []
        if len(d.get("full_name", "").split()) < 2:
            errs.append("Укажите имя и фамилию")
        email = d.get("email", "").strip().lower()
        if not valid_email(email):
            errs.append("Некорректный адрес электронной почты")
        elif self.db.val("SELECT COUNT(*) FROM users WHERE lower(email)=?", (email,), 0):
            errs.append("Этот email уже зарегистрирован")
        login = d.get("login", "").strip()
        if not LOGIN_RX.match(login):
            errs.append("Логин: 3–30 латинских букв, цифр, «_» или «.»")
        elif self.db.val("SELECT COUNT(*) FROM users WHERE login=?", (login,), 0):
            errs.append("Такой логин уже существует")
        if d.get("role") not in SELF_ROLES:
            errs.append("Выберите роль")
        pw_err = check_new_password(d.get("password", ""), d.get("password2", ""))
        if pw_err:
            errs.append(pw_err)
        return errs

    def register(self, d):
        errs = self.validate_registration(d)
        if errs:
            raise ValueError("; ".join(errs))
        uid = self.db.run("INSERT INTO users(login,password_hash,full_name,role,email) VALUES(?,?,?,?,?)",
                          (d["login"].strip(), hash_password(d["password"]), " ".join(d["full_name"].split()),
                           d["role"], d["email"].strip().lower()))
        self.db.run(f"INSERT INTO {'tutors' if d['role'] == 'TUTOR' else 'teachers'}(user_id) VALUES(?)", (uid,))
        self.log("Регистрация", f"Новый пользователь: {d['login'].strip()}", uid)
        return uid

    # ---- профиль
    def profile(self, uid):
        return self.db.one("SELECT user_id, login, full_name, role, email, active FROM users WHERE user_id=?", (uid,))

    def update_profile(self, uid, full_name, email):
        full_name, email = " ".join(full_name.split()), email.strip().lower()
        if len(full_name.split()) < 2:
            raise ValueError("Укажите имя и фамилию")
        if not valid_email(email):
            raise ValueError("Некорректный адрес электронной почты")
        if self.db.val("SELECT COUNT(*) FROM users WHERE lower(email)=? AND user_id<>?", (email, uid), 0):
            raise ValueError("Этот email уже зарегистрирован")
        self.db.run("UPDATE users SET full_name=?, email=? WHERE user_id=?", (full_name, email, uid))
        self.log("Изменение профиля", f"{full_name}, {email}", uid)
        return self.profile(uid)

    # ---- пароль
    def change_password(self, uid, old, new, new2):
        stored = self.db.val("SELECT password_hash FROM users WHERE user_id=?", (uid,))
        if not stored or not check_password(old, stored):
            raise ValueError("Текущий пароль указан неверно")
        err = check_new_password(new, new2)
        if err:
            raise ValueError(err)
        if new == old:
            raise ValueError("Новый пароль должен отличаться от текущего")
        self.db.run("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(new), uid))
        self.log("Смена пароля", "Пароль изменён", uid)

    def request_reset(self, email):
        """Создаёт одноразовый код и отправляет его на почту. Возвращает результат EmailService.send."""
        email = (email or "").strip().lower()
        if not valid_email(email):
            raise ValueError("Некорректный адрес электронной почты")
        u = self.db.one("SELECT user_id, full_name FROM users WHERE lower(email)=? AND active=1", (email,))
        if not u:
            raise ValueError("Пользователь с таким email не найден")
        code = f"{secrets.randbelow(10 ** 6):06d}"
        exp = (datetime.now() + timedelta(minutes=CODE_TTL_MIN)).strftime("%Y-%m-%d %H:%M:%S")
        self.db.run("UPDATE password_resets SET used=1 WHERE user_id=? AND used=0", (u["user_id"],))
        self.db.run("INSERT INTO password_resets(user_id,code_hash,expires_at,created_at) VALUES(?,?,?,?)",
                    (u["user_id"], hash_password(code), exp, _now()))
        res = self.mail.send(email, "EduPulse AI: құпиясөзді қалпына келтіру коды / код восстановления пароля",
                             f"Сәлеметсіз бе, {u['full_name']}!\nҚұпиясөзді қалпына келтіру коды: {code}\n"
                             f"Код {CODE_TTL_MIN} минут жарамды. Сұрау жібермеген болсаңыз, хатты елемеңіз.\n\n"
                             f"Здравствуйте, {u['full_name']}!\nВаш код восстановления пароля: {code}\n"
                             f"Код действует {CODE_TTL_MIN} минут. Если вы не запрашивали восстановление, "
                             "просто проигнорируйте это письмо.")
        self.log("Запрос восстановления пароля", f"Код отправлен на {email}", u["user_id"])
        return res

    def confirm_reset(self, email, code, new, new2):
        email = (email or "").strip().lower()
        u = self.db.one("SELECT user_id FROM users WHERE lower(email)=?", (email,))
        if not u:
            raise ValueError("Пользователь с таким email не найден")
        r = self.db.one("SELECT * FROM password_resets WHERE user_id=? AND used=0 ORDER BY reset_id DESC LIMIT 1",
                        (u["user_id"],))
        if not r or r["expires_at"] < _now():
            raise ValueError("Код устарел — запросите новый")
        if not re.fullmatch(r"\d{6}", (code or "").strip()) or not check_password(code.strip(), r["code_hash"]):
            raise ValueError("Неверный код подтверждения")
        err = check_new_password(new, new2)
        if err:
            raise ValueError(err)
        self.db.run("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(new), u["user_id"]))
        self.db.run("UPDATE password_resets SET used=1 WHERE reset_id=?", (r["reset_id"],))
        self.log("Восстановление пароля", "Пароль изменён по коду из письма", u["user_id"])
