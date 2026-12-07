"""Тесты учебного прогноза: расчёты, права доступа, миграция, изоляция сценариев."""
import os, sqlite3, sys, tempfile, unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.db import SCHEMA_VERSION, Database
from app.forecast import (ALL_TIME, AccessDenied, assess_debt_risk, calc_subject, check_scholarship)
from app.services import init_app

TODAY = date.today()


def comps(current=(), midterm=(), exam=()):
    """Схема 30/30/40: текущий контроль (3 оценки), рубежный (1), экзамен (1)."""
    return [{"component_id": 1, "name": "Текущий", "kind": "current", "weight": 30, "expected_count": 3, "grades": list(current)},
            {"component_id": 2, "name": "Рубежный", "kind": "midterm", "weight": 30, "expected_count": 1, "grades": list(midterm)},
            {"component_id": 3, "name": "Экзамен", "kind": "exam", "weight": 40, "expected_count": 1, "grades": list(exam)}]


class CalcTests(unittest.TestCase):
    """Чистые функции расчёта (без БД)."""

    def test_required_grade_is_weighted_not_plain_average(self):
        r = calc_subject(comps([4, 4, 4], [3]), target=4.0)
        # (4.0*100 − (30*4 + 30*3)) / 40 = 4.75; простое среднее дало бы другой ответ
        self.assertEqual(r["target"]["state"], "reachable")
        self.assertAlmostEqual(r["target"]["needed_avg"], 4.75)
        self.assertEqual(r["target"]["needed_grade"], 5)
        self.assertEqual(r["pending_weight"], 40)

    def test_target_already_achieved(self):
        r = calc_subject(comps([4, 4, 4], [3]), target=2.5)
        self.assertEqual(r["target"]["state"], "achieved")

    def test_target_unreachable(self):
        r = calc_subject(comps([4, 4, 4], [3]), target=5.0)
        self.assertEqual(r["target"]["state"], "unreachable")
        self.assertAlmostEqual(r["max_final"], 4.1)   # даже одни «5» на экзамене дадут 4.1

    def test_zero_remaining_weight(self):
        done = comps([5, 5, 5], [4], [4])               # итог = (150 + 120 + 160) / 100 = 4.3
        hi = calc_subject(done, target=4.5)
        lo = calc_subject(done, target=4.0)
        self.assertTrue(hi["final_known"])
        self.assertAlmostEqual(hi["final"], 4.3)
        self.assertEqual(hi["target"]["state"], "unreachable")
        self.assertIsNone(hi["target"]["needed_avg"])    # без деления на ноль
        self.assertEqual(lo["target"]["state"], "achieved")

    def test_partial_component_uses_remaining_count(self):
        # текущий контроль: 1 из 3 оценок получена (5), остальные две неизвестны
        r = calc_subject(comps([5], [4], [4]), target=4.0)
        # fixed = 30*5/3 + 30*4 + 40*4 = 330; pending = 30*2/3 = 20; need = (400-330)/20 = 3.5
        self.assertAlmostEqual(r["pending_weight"], 20)
        self.assertAlmostEqual(r["target"]["needed_avg"], 3.5)

    def test_what_if_forecast(self):
        r = calc_subject(comps([5, 5, 5], [3]), hypo={3: 4})
        self.assertAlmostEqual(r["forecast"], 4.0)       # (150 + 90 + 160) / 100; простое среднее было бы 4.4
        self.assertEqual(calc_subject(comps([5, 5, 5], [3]), hypo={})["hypo_missing"], [3])

    def test_no_scheme_and_bad_weights(self):
        self.assertEqual(calc_subject([])["state"], "no_scheme")
        bad = comps()
        bad[0]["weight"] = 20
        self.assertEqual(calc_subject(bad)["state"], "bad_weights")

    def test_range_validation(self):
        with self.assertRaises(ValueError):
            calc_subject(comps(), target=6)
        with self.assertRaises(ValueError):
            calc_subject(comps(), hypo={1: 7, 2: 4, 3: 4})

    def test_pass_state(self):
        self.assertEqual(calc_subject(comps([4, 4, 4], [4]), pass_score=3)["pass"]["state"], "secured")
        self.assertEqual(calc_subject(comps([2, 2, 2], [2]), pass_score=4.5)["pass"]["state"], "unreachable")
        # для 3.5 нужен экзамен выше текущего уровня (текущее среднее 3)
        r = calc_subject(comps([3, 3, 3], [3]), pass_score=3.5)
        self.assertEqual(r["pass"]["state"], "harder_than_now")

    def test_scholarship_rule_conditions(self):
        rule = {"name": "Базовая", "min_avg": 4.0, "max_open_debts": 0, "max_absence_pct": 20, "min_grade": 3}
        ok = check_scholarship([5, 4, 4], rule, None, 0, 10.0)
        self.assertEqual(ok["status"], "met")
        bad = check_scholarship([5, 5, 2], rule, None, 1, 10.0)
        self.assertEqual(bad["status"], "at_risk")
        self.assertEqual({c["code"] for c in bad["conditions"] if c["ok"] is False}, {"debts", "min_grade"})
        # посещаемость не передана → условие не проверить
        self.assertEqual(check_scholarship([5, 4, 4], rule, None, 0, None)["status"], "insufficient_data")

    def test_scholarship_optional_conditions_only_if_set(self):
        r = check_scholarship([4, 4], {"name": "Только балл", "min_avg": 4.0})
        self.assertEqual(len(r["conditions"]), 1)
        self.assertEqual(r["status"], "met")

    def test_scholarship_needs_threshold_and_grades(self):
        self.assertEqual(check_scholarship([4, 5])["status"], "insufficient_data")      # ни правила, ни порога
        self.assertEqual(check_scholarship([], threshold=4.0)["status"], "insufficient_data")

    def test_scholarship_required_future(self):
        r = check_scholarship([4, 4, 4], threshold=4.5, n_future=3)
        # (4.5*6 − 12) / 3 = 5.0
        self.assertEqual(r["future"]["state"], "reachable")
        self.assertAlmostEqual(r["future"]["needed_avg"], 5.0)
        self.assertEqual(check_scholarship([4, 4, 4], threshold=4.9, n_future=1)["future"]["state"], "unreachable")
        self.assertEqual(check_scholarship([5, 5, 5], threshold=3.0, n_future=1)["future"]["state"], "achieved")
        self.assertAlmostEqual(check_scholarship([4, 4], threshold=4.0, future=[5, 5])["projected_avg"], 4.5)

    def test_debt_risk_levels(self):
        past, soon = (TODAY - timedelta(days=3)).isoformat(), (TODAY + timedelta(days=9)).isoformat()
        self.assertEqual(assess_debt_risk([{"subject": "БД", "debt_type": "Экзамен", "deadline": past}], [])["level"], "high")
        self.assertEqual(assess_debt_risk([{"subject": "БД", "debt_type": "Экзамен", "deadline": soon}], [])["level"], "medium")
        self.assertEqual(assess_debt_risk([], [])["level"], "no_data")
        unreachable = [{"subject": "Физика", "state": "ok", "pass": {"state": "unreachable", "score": 3}}]
        self.assertEqual(assess_debt_risk([], unreachable)["level"], "high")
        fine = [{"subject": "Физика", "state": "ok", "pass": {"state": "secured", "score": 3}}]
        self.assertEqual(assess_debt_risk([], fine)["level"], "low")


class ServiceBase(unittest.TestCase):
    def setUp(self):
        self.svc = init_app(os.path.join(tempfile.mkdtemp(), "f.db"))
        self.db = self.svc.db
        self.users = {u["login"]: u for u in self.db.all("SELECT * FROM users")}
        self.studs = {r["full_name"]: r["student_id"] for r in self.db.all("SELECT * FROM students")}
        self.me = self.studs["Алмас Сериков"]            # привязан к учётной записи student
        self.other = self.studs["Динара Касымова"]
        self.subj = {s["name"]: s["subject_id"] for s in self.svc.students.subjects()}
        self.as_user("admin")

    def as_user(self, login):
        self.svc.user = self.users[login] if login else None

    def configure(self, subject="Базы данных"):
        """Период + схема 30/30/40, проходной балл 3."""
        self.as_user("admin")
        self.pid = self.svc.forecast.add_period("Осень", (TODAY - timedelta(days=120)).isoformat(),
                                                (TODAY + timedelta(days=60)).isoformat(), True)
        self.sid_scheme = self.svc.forecast.save_scheme(self.subj[subject], self.pid, 3.0, [
            {"name": "Текущий", "kind": "current", "weight": 30, "expected_count": 3},
            {"name": "Рубежный", "kind": "midterm", "weight": 30, "expected_count": 1},
            {"name": "Экзамен", "kind": "exam", "weight": 40, "expected_count": 1}])
        self.cid = {c["name"]: c["component_id"] for c in self.svc.forecast.schemes()[0]["components"]}

    def grade(self, student, subject, value, comp=None, days_ago=1):
        self.svc.records.add("grades", {"student_id": student, "subject_id": self.subj[subject], "value": value,
                                        "date": (TODAY - timedelta(days=days_ago)).isoformat(),
                                        "component_id": self.cid.get(comp) if comp else None})

    def snapshot(self):
        tables = ["grades", "attendance", "academic_debts", "risk_assessments", "alerts", "students"]
        return {t: self.db.all(f"SELECT * FROM {t} ORDER BY 1") for t in tables}, self.db.conn.total_changes


class ForecastServiceTests(ServiceBase):
    def test_grade_forecast_end_to_end(self):
        self.configure()
        for v in (4, 4, 4):
            self.grade(self.me, "Базы данных", v, "Текущий")
        self.grade(self.me, "Базы данных", 3, "Рубежный")
        r = self.svc.forecast.grade_forecast(self.me, self.subj["Базы данных"], target=4.0)
        self.assertEqual(r["calc"]["target"]["state"], "reachable")
        self.assertAlmostEqual(r["calc"]["target"]["needed_avg"], 4.75)
        self.assertIn("взвешенное среднее", r["explain"])

    def test_no_scheme_gives_honest_message_not_average(self):
        self.configure()
        r = self.svc.forecast.grade_forecast(self.me, self.subj["Физика"], target=4.0)   # схема есть только для БД
        self.assertEqual(r["calc"]["state"], "no_scheme")
        self.assertNotIn("target", r["calc"])
        self.assertIn("не заданы", r["explain"])

    def test_no_periods_configured(self):
        r = self.svc.forecast.grade_forecast(self.me, self.subj["Физика"], target=4.0)
        self.assertTrue(r["no_period"])
        self.assertEqual(r["calc"]["state"], "no_scheme")

    def test_unlinked_grades_are_reported_not_counted(self):
        self.configure()
        self.grade(self.me, "Базы данных", 5)   # без компонента
        r = self.svc.forecast.grade_forecast(self.me, self.subj["Базы данных"])
        self.assertGreaterEqual(r["unlinked"], 1)
        self.assertIsNone(r["calc"]["current_avg"])

    def test_scenarios_do_not_touch_real_data(self):
        self.configure()
        self.grade(self.me, "Базы данных", 4, "Текущий")
        before = self.snapshot()
        for _ in range(3):
            self.svc.forecast.grade_forecast(self.me, self.subj["Базы данных"], target=4.5, hypo={self.cid["Текущий"]: 5, self.cid["Рубежный"]: 2, self.cid["Экзамен"]: 5})
            self.svc.forecast.scholarship_check(self.me, ALL_TIME, threshold=4.0, future=[5, 5, 2], n_future=3)
            self.svc.forecast.debt_risk(self.me)
        self.assertEqual(self.snapshot(), before)            # ни одной записи и ни одного изменения

    def test_scholarship_with_rule(self):
        self.configure()
        rid = self.svc.forecast.save_rule("Базовая", 4.0, max_open_debts=0, max_absence_pct=50, min_grade=3)
        r = self.svc.forecast.scholarship_check(self.me, ALL_TIME, rule_id=rid)
        # у Алмаса оценки «2» и открытые долги → риск, а не «гарантия»
        self.assertEqual(r["status"], "at_risk")
        self.assertIn("Предварительная", r["note"])
        r2 = self.svc.forecast.scholarship_check(self.studs["Нұрлан Кенжебаев"], ALL_TIME, rule_id=rid)
        self.assertEqual(r2["status"], "met")
        self.assertNotIn("гарант", r2["explain"].lower().replace("не гарантия", ""))

    def test_scholarship_without_rules_requires_threshold(self):
        r = self.svc.forecast.scholarship_check(self.me, ALL_TIME)
        self.assertEqual(r["status"], "insufficient_data")

    def test_period_filters_grades(self):
        self.configure()
        old = (TODAY - timedelta(days=400)).isoformat()
        self.svc.records.add("grades", {"student_id": self.me, "subject_id": self.subj["Физика"], "value": 5, "date": old})
        all_t = self.svc.forecast.scholarship_check(self.me, ALL_TIME, threshold=3.0)
        cur = self.svc.forecast.scholarship_check(self.me, self.pid, threshold=3.0)
        self.assertEqual(all_t["count"], cur["count"] + 1)

    def test_debt_risk_uses_existing_index_and_debts(self):
        self.configure()
        r = self.svc.forecast.debt_risk(self.me)
        expected = self.svc.risk.calculate(self.me, save=False)
        self.assertEqual(r["index"], {"score": expected["score"], "level": expected["level"]})
        self.assertEqual(len(r["open_debts"]), 2)
        self.assertIn(r["level"], ("medium", "high"))
        self.assertTrue(any("задолженность" in x for x in r["reasons"]))

    def test_debt_risk_unreachable_pass_score(self):
        self.configure()
        for v in (2, 2, 2):
            self.grade(self.other, "Базы данных", v, "Текущий")
        self.grade(self.other, "Базы данных", 2, "Рубежный")
        self.grade(self.other, "Базы данных", 2, "Экзамен")
        r = self.svc.forecast.debt_risk(self.other)
        self.assertEqual(r["level"], "high")
        self.assertTrue(any("недостижим" in x for x in r["reasons"]))

    def test_new_forecast_does_not_change_risk_index(self):
        n = self.db.val("SELECT COUNT(*) FROM risk_assessments")
        self.svc.forecast.debt_risk(self.me)
        self.assertEqual(self.db.val("SELECT COUNT(*) FROM risk_assessments"), n)


class AccessTests(ServiceBase):
    def test_student_only_own(self):
        self.configure()
        self.as_user("student")
        self.assertIsNotNone(self.svc.forecast.grade_forecast(self.me, self.subj["Базы данных"]))
        self.assertIsNotNone(self.svc.forecast.scholarship_check(self.me, ALL_TIME, threshold=4))
        self.assertIsNotNone(self.svc.forecast.debt_risk(self.me))
        for call in (lambda: self.svc.forecast.grade_forecast(self.other, self.subj["Базы данных"]),
                     lambda: self.svc.forecast.scholarship_check(self.other, ALL_TIME, threshold=4),
                     lambda: self.svc.forecast.debt_risk(self.other),
                     lambda: self.svc.forecast.subjects_for(self.other)):
            with self.assertRaises(AccessDenied):
                call()

    def test_denied_for_unknown_student_and_anonymous(self):
        self.as_user("student")
        with self.assertRaises(AccessDenied):
            self.svc.forecast.debt_risk(99999)
        self.as_user(None)
        with self.assertRaises(AccessDenied):
            self.svc.forecast.debt_risk(self.me)

    def test_student_without_card_has_no_access(self):
        # у студента без user_id нельзя «угадать» доступ через пустое сравнение
        self.as_user("student")
        self.assertFalse(self.svc.forecast.can_view(self.other))

    def test_teacher_limited_to_own_subjects_and_no_scholarship(self):
        self.configure()
        self.as_user("teacher")                     # ведёт «Базы данных» и «Программирование»
        self.assertIsNotNone(self.svc.forecast.grade_forecast(self.me, self.subj["Базы данных"]))
        with self.assertRaises(AccessDenied):
            self.svc.forecast.grade_forecast(self.me, self.subj["Физика"])
        with self.assertRaises(AccessDenied):
            self.svc.forecast.scholarship_check(self.me, ALL_TIME, threshold=4)
        r = self.svc.forecast.debt_risk(self.me)
        self.assertIsNone(r["index"])               # общий индекс риска преподавателю не раскрывается
        self.assertTrue(all(s["subject_id"] in (self.subj["Базы данных"], self.subj["Программирование"]) for s in r["subjects"]))
        self.assertTrue(all(d["subject_id"] in (self.subj["Базы данных"], self.subj["Программирование"]) for d in r["open_debts"]))
        self.assertEqual({s["name"] for s in self.svc.forecast.subjects_for(self.me)} - {"Базы данных", "Программирование"}, set())

    def test_tutor_only_own_groups(self):
        self.as_user("tutor")
        self.assertIsNotNone(self.svc.forecast.debt_risk(self.me))
        self.svc.forecast.scholarship_check(self.me, ALL_TIME, threshold=4)
        # второй тьютор без групп
        self.as_user("admin")
        self.svc.admin.add_user("tutor2", "secret1", "Другой Тьютор", "TUTOR")
        self.users = {u["login"]: u for u in self.db.all("SELECT * FROM users")}
        self.as_user("tutor2")
        with self.assertRaises(AccessDenied):
            self.svc.forecast.debt_risk(self.me)

    def test_only_admin_changes_settings(self):
        for login in ("student", "teacher", "tutor"):
            self.as_user(login)
            with self.assertRaises(AccessDenied):
                self.svc.forecast.add_period("X", "2026-01-01", "2026-06-01")
            with self.assertRaises(AccessDenied):
                self.svc.forecast.save_rule("X", 4.0)
            with self.assertRaises(AccessDenied):
                self.svc.forecast.save_scheme(1, 1, 3, [{"name": "a", "weight": 100}])


class ConfigTests(ServiceBase):
    def test_scheme_validation(self):
        pid = self.svc.forecast.add_period("П", "2026-01-01", "2026-06-01")
        bad = [{"name": "A", "weight": 60}, {"name": "B", "weight": 30}]
        with self.assertRaises(ValueError):
            self.svc.forecast.save_scheme(1, pid, 3, bad)                       # сумма 90
        with self.assertRaises(ValueError):
            self.svc.forecast.save_scheme(1, pid, 3, [{"name": "A", "weight": 50}, {"name": "A", "weight": 50}])
        with self.assertRaises(ValueError):
            self.svc.forecast.save_scheme(1, pid, 7, [{"name": "A", "weight": 100}])
        with self.assertRaises(ValueError):
            self.svc.forecast.add_period("Плохой", "2026-06-01", "2026-01-01")

    def test_resaving_scheme_keeps_grade_links(self):
        self.configure()
        self.grade(self.me, "Базы данных", 4, "Текущий")
        self.svc.forecast.save_scheme(self.subj["Базы данных"], self.pid, 3.0, [
            {"name": "Текущий", "kind": "current", "weight": 50, "expected_count": 4},
            {"name": "Экзамен", "kind": "exam", "weight": 50, "expected_count": 1}])
        linked = self.db.val("SELECT COUNT(*) FROM grades WHERE component_id=?", (self.cid["Текущий"],))
        self.assertEqual(linked, 1)

    def test_component_must_match_subject(self):
        self.configure()
        with self.assertRaises(ValueError):
            self.svc.records.add("grades", {"student_id": self.me, "subject_id": self.subj["Физика"], "value": 4,
                                            "date": TODAY.isoformat(), "component_id": self.cid["Текущий"]})

    def test_deleting_component_keeps_grade(self):
        self.configure()
        self.grade(self.me, "Базы данных", 4, "Текущий")
        n = self.db.val("SELECT COUNT(*) FROM grades")
        self.svc.forecast.delete_scheme(self.sid_scheme)
        self.assertEqual(self.db.val("SELECT COUNT(*) FROM grades"), n)     # оценка осталась, привязка снята
        self.assertEqual(self.db.val("SELECT COUNT(*) FROM grades WHERE component_id IS NOT NULL", default=0), 0)

    def test_rule_validation(self):
        with self.assertRaises(ValueError):
            self.svc.forecast.save_rule("", 4.0)
        with self.assertRaises(ValueError):
            self.svc.forecast.save_rule("X", 1.5)
        rid = self.svc.forecast.save_rule("A", 4.0, max_absence_pct=25)
        self.svc.forecast.save_rule("A", 4.2, rule_id=rid)                  # переименование в себя допустимо
        with self.assertRaises(ValueError):
            self.svc.forecast.save_rule("A", 4.0)


class MigrationTests(unittest.TestCase):
    def test_legacy_database_is_migrated_without_data_loss(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE subjects(subject_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE);
            CREATE TABLE students(student_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, group_id INTEGER,
                                  full_name TEXT NOT NULL, email TEXT, enroll_year INTEGER, status TEXT NOT NULL DEFAULT 'Обучается');
            CREATE TABLE grades(grade_id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, subject_id INTEGER NOT NULL,
                                teacher_id INTEGER, value INTEGER NOT NULL CHECK(value BETWEEN 2 AND 5), grade_date TEXT NOT NULL);
            INSERT INTO subjects(name) VALUES('Физика');
            INSERT INTO students(full_name) VALUES('Старый Студент');
            INSERT INTO grades(student_id,subject_id,value,grade_date) VALUES(1,1,5,'2025-01-10'),(1,1,3,'2025-01-17');
        """)
        con.close()
        db = Database(path)
        self.assertEqual(db.all("SELECT value, component_id FROM grades ORDER BY grade_id"),
                         [{"value": 5, "component_id": None}, {"value": 3, "component_id": None}])
        self.assertEqual(db.val("PRAGMA user_version"), SCHEMA_VERSION)
        for t in ("academic_periods", "grading_schemes", "assessment_components", "scholarship_rules"):
            self.assertEqual(db.val(f"SELECT COUNT(*) FROM {t}"), 0)
        Database(path)                                                      # повторный запуск безопасен
        self.assertEqual(db.val("SELECT COUNT(*) FROM grades"), 2)


if __name__ == "__main__":
    unittest.main()
