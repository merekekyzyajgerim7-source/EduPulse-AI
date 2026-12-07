"""Проверка ИИ-модуля: обучение, качество на трёх наборах данных, объяснение, работа с данными БД."""
import unittest

from app import ml_model as M
from app.services import init_app


class DatasetTests(unittest.TestCase):
    def test_generator_is_reproducible_and_valid(self):
        a, b = M.generate_dataset(n=200, seed=7), M.generate_dataset(n=200, seed=7)
        self.assertEqual(a, b)
        for r in a:
            self.assertTrue(0 <= r["absence_pct"] <= 100)
            self.assertTrue(2 <= r["avg_grade"] <= 5)
            self.assertIn(r["outcome"], (0, 1))
        share = sum(r["outcome"] for r in a) / len(a)
        self.assertTrue(0.1 < share < 0.6, share)

    def test_too_few_rows_rejected(self):
        with self.assertRaises(ValueError):
            M.train_models(M.generate_dataset(n=20))

    def test_single_class_rejected(self):
        rows = [dict(r, outcome=0) for r in M.generate_dataset(n=100)]
        with self.assertRaises(ValueError):
            M.train_models(rows)


class ThreeDatasetsTests(unittest.TestCase):
    """Требование: функция ИИ проверена минимум на трёх разных наборах данных."""

    @classmethod
    def setUpClass(cls):
        cls.results = M.evaluate_datasets()

    def test_three_datasets(self):
        self.assertEqual(len(self.results), 3)

    def test_quality_better_than_guessing(self):
        for r in self.results:
            with self.subTest(dataset=r["name"]):
                majority = max(r["positive_share"], 1 - r["positive_share"])
                self.assertGreater(r["f1"], 0.4)
                # на чистых наборах модель лучше, чем «всегда отвечать самым частым классом»
                if "случайных" not in r["name"]:
                    self.assertGreaterEqual(r["accuracy"], majority - 0.02)

    def test_noisy_dataset_is_hardest(self):
        noisy = next(r for r in self.results if "случайных" in r["name"])
        self.assertEqual(noisy["f1"], min(r["f1"] for r in self.results))

    def test_both_algorithms_compared(self):
        for r in self.results:
            self.assertEqual(set(r["comparison"]), {"logreg", "forest"})


class ExplainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = M.train_models(M.generate_dataset())

    def _f(self, **kw):
        base = {"absence_pct": 10, "avg_grade": 4.5, "fails_streak": 0, "open_debts": 0, "grade_drop": 0, "course": 2}
        base.update(kw)
        return base

    def test_risky_student_gets_higher_probability(self):
        good = M.explain(self.t, self._f())
        bad = M.explain(self.t, self._f(absence_pct=45, avg_grade=2.8, fails_streak=3, open_debts=3, grade_drop=1.5))
        self.assertLess(good["probability"], bad["probability"])
        self.assertEqual(bad["level"], "high")
        self.assertEqual(good["level"], "low")

    def test_explanation_names_main_factor(self):
        r = M.explain(self.t, self._f(open_debts=4))
        self.assertEqual(len(r["contributions"]), len(M.FEATURES))
        self.assertEqual(r["contributions"][0]["feature"], "open_debts")
        self.assertGreater(r["contributions"][0]["delta"], 0)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.svc = init_app(":memory:")
        self.addCleanup(self.svc.db.conn.close)

    def test_training_data_stored_in_db(self):
        self.assertGreaterEqual(self.svc.db.val("SELECT COUNT(*) FROM ml_training_data"), M.MIN_ROWS)

    def test_prediction_uses_student_data_from_db(self):
        rows = self.svc.students.list()
        top, bottom = rows[0], rows[-1]                 # список отсортирован по индексу риска
        p_top, p_bottom = self.svc.ml.predict(top["student_id"]), self.svc.ml.predict(bottom["student_id"])
        self.assertEqual(p_top["state"], "ok")
        self.assertGreater(p_top["probability"], p_bottom["probability"])
        self.assertEqual(p_top["features"]["open_debts"], top["debts"])

    def test_new_student_without_data(self):
        gid = self.svc.students.groups()[0]["group_id"]
        sid = self.svc.students.add({"full_name": "Тест Тестов", "group_id": gid})
        self.assertEqual(self.svc.ml.predict(sid)["state"], "no_data")
        self.assertIsNone(self.svc.ml.probabilities([sid])[sid])

    def test_retrain_logs_event(self):
        self.svc.ml.train()
        self.assertTrue(self.svc.db.val("SELECT COUNT(*) FROM integration_log WHERE source='ml'"))


if __name__ == "__main__":
    unittest.main()
