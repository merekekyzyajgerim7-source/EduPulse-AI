import os
import tempfile
import unittest

from app.services import init_app


class IntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.db_path = os.path.join(tempfile.mkdtemp(), "integration.db")
        cls.svc = init_app(cls.db_path)

    def test_login_and_user_data(self):
        user = self.svc.auth.login("tutor", "tutor123")

        self.assertIsNotNone(user)
        self.assertEqual(user["role"], "TUTOR")

        students = self.svc.students.list()
        self.assertGreater(len(students), 0)

    def test_student_crud_and_database(self):
        group = self.svc.students.groups()[0]["group_id"]

        student_id = self.svc.students.add({
            "full_name": "Integration Test Student",
            "group_id": group,
            "email": "integration@test.kz",
            "enroll_year": 2024
        })

        student = self.svc.students.get(student_id)

        self.assertIsNotNone(student)
        self.assertEqual(student["full_name"], "Integration Test Student")

        self.svc.students.update(
            student_id,
            {
                "full_name": "Updated Integration Student",
                "group_id": group,
                "email": "integration@test.kz",
                "enroll_year": 2024
            }
        )

        updated = self.svc.students.get(student_id)

        self.assertEqual(
            updated["full_name"],
            "Updated Integration Student"
        )

        self.svc.students.delete(student_id)

        self.assertIsNone(
            self.svc.students.get(student_id)
        )

    def test_debt_and_risk_integration(self):
        students = self.svc.students.list()
        student_id = students[-1]["student_id"]

        before = self.svc.students.get(student_id)["score"]

        subject_id = self.svc.students.subjects()[0]["subject_id"]

        self.svc.records.add(
            "debts",
            {
                "student_id": student_id,
                "subject_id": subject_id,
                "debt_type": "экзамен",
                "date": "2030-01-01"
            }
        )

        after = self.svc.students.get(student_id)["score"]

        self.assertGreater(after, before)

    def test_alert_and_notification_integration(self):
        alerts_before = self.svc.alerts.new_count()

        self.assertGreater(alerts_before, 0)

        notifications = self.svc.alerts.list()

        self.assertGreater(len(notifications), 0)

        notification_id = notifications[0]["notification_id"]

        result = self.svc.alerts.send(notification_id)

        self.assertTrue(result)

    def test_reports_and_database_integration(self):
        total = self.svc.stats.dashboard()["total"]

        self.assertEqual(total, 10)

        for kind in self.svc.reports.KINDS:
            headers, rows = self.svc.reports.build(kind)

            self.assertGreater(len(headers), 0)
            self.assertIsInstance(rows, list)


if __name__ == "__main__":
    unittest.main()