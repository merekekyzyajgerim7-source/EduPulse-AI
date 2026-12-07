import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.services import init_app


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = init_app(os.path.join(tempfile.mkdtemp(), "t.db"))

    def test_login(self):
        self.assertIsNotNone(self.svc.auth.login("tutor", "tutor123"))
        self.assertIsNone(self.svc.auth.login("tutor", "bad"))

    def test_risk_levels(self):
        rows = self.svc.students.list()
        self.assertEqual(len(rows), 10)
        scores = [r["score"] for r in rows]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(rows[0]["level"], "high")
        self.assertEqual(rows[-1]["level"], "low")

    def test_crud_student(self):
        g = self.svc.students.groups()[0]["group_id"]
        sid = self.svc.students.add({"full_name": "Тест Студент", "group_id": g, "email": "t@u.kz", "enroll_year": 2024})
        self.assertIsNotNone(self.svc.students.get(sid))
        self.svc.students.update(sid, {"full_name": "Тест Изменён", "group_id": g, "email": "t@u.kz", "enroll_year": 2024})
        self.assertEqual(self.svc.students.get(sid)["full_name"], "Тест Изменён")
        self.svc.students.delete(sid)
        self.assertIsNone(self.svc.students.get(sid))

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.svc.students.add({"full_name": "", "group_id": None})

    def test_debts_change_risk(self):
        sid = self.svc.students.list()[-1]["student_id"]
        before = self.svc.students.get(sid)["score"]
        sub = self.svc.students.subjects()[0]["subject_id"]
        for _ in range(3):
            self.svc.records.add("debts", {"student_id": sid, "subject_id": sub, "debt_type": "Экзамен", "date": "2030-01-01"})
        self.assertGreater(self.svc.students.get(sid)["score"], before)

    def test_alerts_and_support(self):
        self.assertGreater(self.svc.alerts.new_count(), 0)
        n = self.svc.alerts.list()[0]["notification_id"]
        self.assertTrue(self.svc.alerts.send(n))
        sid = self.svc.students.list()[0]["student_id"]
        aid = self.svc.support.create(sid, "Беседа", "2030-01-01", "Тьютор")
        self.svc.support.update(aid, status="Выполнено")
        self.assertEqual([a for a in self.svc.support.list() if a["action_id"] == aid][0]["status"], "Выполнено")

    def test_stats_and_reports(self):
        self.assertEqual(self.svc.stats.dashboard()["total"], 10)
        labels, high, med = self.svc.stats.dynamics()
        self.assertEqual(len(labels), 6)
        for k in self.svc.reports.KINDS:
            h, rows = self.svc.reports.build(k)
            self.assertTrue(h)

    def test_criteria_validation(self):
        rows = [{"code": c["code"], "weight": c["weight"], "threshold": c["threshold"]} for c in self.svc.risk.criteria()]
        rows[0]["weight"] += 5
        with self.assertRaises(ValueError):
            self.svc.admin.save_criteria(rows, 70, 40, 1)


if __name__ == "__main__":
    unittest.main()
