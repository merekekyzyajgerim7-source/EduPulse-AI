"""Аккаунт: регистрация, вход, восстановление и смена пароля, профиль, почта, история действий."""
import re
import tempfile
import unittest
from email import message_from_bytes as _mfb, policy
from pathlib import Path

from app.services import init_app

def message_from_bytes(b):
    return _mfb(b, policy=policy.default)


GOOD = {"full_name": "Айжан Лес", "email": "aizhan@example.com", "login": "aizhan", "role": "TUTOR",
        "password": "secret12", "password2": "secret12"}


class AccountTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.svc = init_app(Path(self.tmp.name) / "t.db")
        self.acc = self.svc.account

    def tearDown(self):
        self.svc.db.conn.close()
        self.tmp.cleanup()

    def _code_from_outbox(self, res):
        msg = message_from_bytes(Path(res["path"]).read_bytes())
        body = msg.get_body().get_content()
        return re.search(r"\b(\d{6})\b", body).group(1)

    def test_register_and_login(self):
        uid = self.acc.register(dict(GOOD))
        user = self.svc.login("aizhan", "secret12")
        self.assertEqual(user["user_id"], uid)
        self.assertNotIn("secret12", self.svc.db.val("SELECT password_hash FROM users WHERE user_id=?", (uid,)))
        self.assertTrue(self.svc.db.val("SELECT COUNT(*) FROM tutors WHERE user_id=?", (uid,)))

    def test_register_validation(self):
        bad = dict(GOOD, email="tutor@edupulse.kz")           # почта уже занята демо-тьютором
        with self.assertRaisesRegex(ValueError, "уже зарегистрирован"):
            self.acc.register(bad)
        cases = [({"email": "a@b"}, "email|почты"), ({"password2": "other12"}, "не совпадают"),
                 ({"password": "abc", "password2": "abc"}, "не короче"), ({"login": "admin"}, "логин уже"),
                 ({"full_name": "Айжан"}, "имя и фамилию"), ({"password": "abcdefg", "password2": "abcdefg"}, "цифры")]
        for patch, rx in cases:
            with self.subTest(patch=patch), self.assertRaisesRegex(ValueError, rx):
                self.acc.register(dict(GOOD, **patch))

    def test_wrong_password_and_unauthorized(self):
        self.assertIsNone(self.svc.login("admin", "wrong"))
        self.assertIsNone(self.svc.user)

    def test_reset_password_by_email_code(self):
        res = self.acc.request_reset("tutor@edupulse.kz")
        self.assertEqual(res["mode"], "demo")
        code = self._code_from_outbox(res)
        with self.assertRaisesRegex(ValueError, "Неверный код"):
            self.acc.confirm_reset("tutor@edupulse.kz", "000000" if code != "000000" else "111111", "newpass1", "newpass1")
        self.acc.confirm_reset("tutor@edupulse.kz", code, "newpass1", "newpass1")
        self.assertIsNotNone(self.svc.login("tutor", "newpass1"))
        with self.assertRaisesRegex(ValueError, "устарел"):          # код одноразовый
            self.acc.confirm_reset("tutor@edupulse.kz", code, "newpass2", "newpass2")
        with self.assertRaisesRegex(ValueError, "не найден"):
            self.acc.request_reset("nobody@example.com")

    def test_change_password_and_profile(self):
        user = self.svc.login("teacher", "teacher123")
        with self.assertRaisesRegex(ValueError, "Текущий пароль"):
            self.acc.change_password(user["user_id"], "bad", "teach456", "teach456")
        self.acc.change_password(user["user_id"], "teacher123", "teach456", "teach456")
        self.assertIsNotNone(self.svc.login("teacher", "teach456"))
        p = self.acc.update_profile(user["user_id"], "Бауыржан  Омаров", "b.omarov@example.com")
        self.assertEqual((p["full_name"], p["email"]), ("Бауыржан Омаров", "b.omarov@example.com"))
        with self.assertRaisesRegex(ValueError, "уже зарегистрирован"):
            self.acc.update_profile(user["user_id"], "Бауыржан Омаров", "admin@edupulse.kz")

    def test_send_report_email_demo(self):
        att = Path(self.tmp.name) / "r.xlsx"
        att.write_bytes(b"x")
        res = self.svc.mail.send("boss@example.com", "Отчёт", "Текст", [att])
        msg = message_from_bytes(Path(res["path"]).read_bytes())
        self.assertEqual(msg["To"], "boss@example.com")
        self.assertEqual([a.get_filename() for a in msg.iter_attachments()], ["r.xlsx"])
        for bad in ("", "boss@", "boss example.com"):
            with self.assertRaises(ValueError):
                self.svc.mail.send(bad, "Отчёт", "Текст")
        self.assertTrue(self.svc.db.val("SELECT COUNT(*) FROM integration_log WHERE source='email'"))

    def test_history_logs_session_and_changes(self):
        self.svc.login("tutor", "tutor123")
        sid = self.svc.students.add({"full_name": "Тест Студент", "group_id": 1})
        self.svc.students.delete(sid)
        self.svc.logout()
        self.assertIsNone(self.svc.user)
        acts = [r["action"] for r in self.acc.history()]
        for a in ("Вход в систему", "Добавление студента", "Удаление студента", "Выход из системы"):
            self.assertIn(a, acts)
        found = self.acc.history("Тест Студент")
        self.assertEqual({r["action"] for r in found}, {"Добавление студента", "Удаление студента"})
        with self.assertRaises(ValueError):                         # ошибка — в историю не пишется
            self.svc.students.add({"full_name": "", "group_id": None})
        self.assertEqual(len(self.acc.history("Добавление студента")), 1)


if __name__ == "__main__":
    unittest.main()
