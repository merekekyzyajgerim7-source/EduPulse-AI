import json
import unittest

from app.grade_model import predict_next_grade
from app.mobile_export import scenario_export
from app.services import init_app


class GradeModelTests(unittest.TestCase):
    def test_three_grade_histories(self):
        for grades, expected in [([2, 3, 4, 5], 5), ([5, 4, 3, 2], 2), ([4, 4, 4, 4], 4)]:
            with self.subTest(grades=grades):
                result = predict_next_grade(grades)
                self.assertEqual(result["prediction"], expected)
                self.assertEqual(result["count"], 4)
                self.assertEqual(result["last_error"], 0)

    def test_requires_enough_observations(self):
        self.assertIsNone(predict_next_grade([4, 3, 2]))


class MobileExportTests(unittest.TestCase):
    def test_account_scope_and_latest_two_grades(self):
        svc = init_app(":memory:")
        self.addCleanup(svc.db.conn.close)
        user = svc.auth.login("student", "student123")
        payload = json.loads(scenario_export(svc.db, user["user_id"]))
        self.assertEqual(payload["format"], "edupulse-scenarios-v1")
        self.assertTrue(payload["scenarios"])
        for scenario in payload["scenarios"]:
            grades = svc.db.all(
                "SELECT g.value FROM grades g JOIN students s USING(student_id) "
                "JOIN subjects p USING(subject_id) WHERE s.user_id=? AND p.name=? "
                "ORDER BY g.grade_date DESC, g.grade_id DESC LIMIT 2",
                (user["user_id"], scenario["subject"]),
            )
            self.assertEqual([scenario["second"], scenario["first"]], [g["value"] for g in grades])
        self.assertIn('"scenarios": []', scenario_export(svc.db, -1))
