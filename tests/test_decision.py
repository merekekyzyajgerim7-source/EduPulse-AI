"""Проверка выбора меры поддержки: взвешенная сумма, TOPSIS, чувствительность, связь с ИИ и БД."""
import unittest

from app import decision as D
from app.services import init_app


def alt(name, fit, effect, hours, weeks):
    return {"name": name, "values": {"fit": fit, "effect": effect, "hours": hours, "weeks": weeks}}


class MethodTests(unittest.TestCase):
    def test_dominating_option_wins_both_methods(self):
        alts = [alt("A", 9, 9, 1, 1), alt("B", 5, 5, 5, 5), alt("C", 3, 4, 8, 6)]
        r = D.decide(alts, D.DEFAULT_WEIGHTS)
        self.assertEqual(r["best"]["name"], "A")
        self.assertAlmostEqual(r["best"]["saw"], 100.0)
        self.assertTrue(r["methods_agree"])
        self.assertTrue(r["sensitivity"]["stable"])

    def test_saw_hand_calculation(self):
        # B: fit 5/10, effect 10/10, hours 1/2, weeks 1/1 -> (40*0.5 + 30*1 + 15*0.5 + 15*1) / 100 * 100 = 72.5
        alts = [alt("A", 10, 5, 1, 2), alt("B", 5, 10, 2, 1)]
        scores, _ = D.saw(alts, {"fit": 40, "effect": 30, "hours": 15, "weeks": 15})
        self.assertAlmostEqual(scores[1], 72.5)
        self.assertAlmostEqual(scores[0], 40 + 15 + 15 + 7.5)

    def test_weights_change_decision(self):
        alts = [alt("Дёшево", 5, 3, 1, 1), alt("Сильно", 5, 10, 10, 4)]
        cheap = D.decide(alts, {"fit": 0, "effect": 10, "hours": 45, "weeks": 45})
        strong = D.decide(alts, {"fit": 0, "effect": 90, "hours": 5, "weeks": 5})
        self.assertEqual(cheap["best"]["name"], "Дёшево")
        self.assertEqual(strong["best"]["name"], "Сильно")

    def test_sensitivity_detects_close_tie(self):
        alts = [alt("A", 5, 6, 2, 2), alt("B", 5, 5.9, 1.9, 2)]
        self.assertFalse(D.decide(alts, D.DEFAULT_WEIGHTS)["sensitivity"]["stable"])

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            D.decide([alt("A", 1, 1, 1, 1)], D.DEFAULT_WEIGHTS)
        with self.assertRaises(ValueError):
            D.decide([alt("A", 1, 1, 1, 1), alt("B", 1, 1, 1, 1)], {"fit": 0, "effect": 0, "hours": 0, "weeks": 0})
        with self.assertRaises(ValueError):
            D.decide([alt("A", 1, 1, 0, 1), alt("B", 1, 1, 1, 1)], D.DEFAULT_WEIGHTS)

    def test_fit_follows_student_problems(self):
        option = {"fit_absence": 1, "fit_fails": 0, "fit_debts": 0, "fit_dynamics": 0}
        self.assertEqual(D.fit_score(option, {"absence": 1, "fails_streak": 0, "debts": 0, "dynamics": 0}), 10)
        self.assertEqual(D.fit_score(option, {"absence": 0, "fails_streak": 1, "debts": 0, "dynamics": 0}), 0)
        self.assertEqual(D.fit_score(option, {"absence": 0, "fails_streak": 0, "debts": 0, "dynamics": 0}), 0)

    def test_ai_raises_effect_weight(self):
        self.assertEqual(D.apply_ai(D.DEFAULT_WEIGHTS, 1.0)["effect"], 2 * D.DEFAULT_WEIGHTS["effect"])
        self.assertEqual(D.apply_ai(D.DEFAULT_WEIGHTS, None), D.DEFAULT_WEIGHTS)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.svc = init_app(":memory:")
        self.addCleanup(self.svc.db.conn.close)
        self.rows = self.svc.students.list()

    def test_options_stored_in_db(self):
        self.assertEqual(len(self.svc.decision.options()), len(D.DEFAULT_OPTIONS))

    def test_three_students_get_explained_decision(self):
        """Высокий, средний и низкий риск: у каждого — рейтинг всех мер и лучший вариант."""
        picks = {}
        for r in (self.rows[0], self.rows[4], self.rows[-1]):
            d = self.svc.decision.compare(r["student_id"])
            self.assertEqual(len(d["rows"]), len(D.DEFAULT_OPTIONS))
            self.assertEqual(d["rows"][0]["name"], d["best"]["name"])
            self.assertGreaterEqual(d["margin"], 0)
            picks[r["full_name"]] = d["best"]["name"]
        self.assertEqual(picks[self.rows[0]["full_name"]], "Дополнительные занятия")
        self.assertEqual(picks[self.rows[-1]["full_name"]], "Беседа с тьютором")

    def test_ai_can_change_decision(self):
        sid = next(r["student_id"] for r in self.rows if r["full_name"] == "Руслан Ахметов")
        without = self.svc.decision.compare(sid, use_ai=False)["best"]["name"]
        with_ai = self.svc.decision.compare(sid, use_ai=True)["best"]["name"]
        self.assertNotEqual(without, with_ai)

    def test_option_crud_and_validation(self):
        new = {"name": "Психолог", "effect": 7, "hours": 2, "weeks": 2,
               "fit_absence": 0.5, "fit_fails": 0.2, "fit_debts": 0.1, "fit_dynamics": 0.6}
        oid = self.svc.decision.save_option(new)
        self.assertIn("Психолог", [o["name"] for o in self.svc.decision.options()])
        self.svc.decision.save_option(dict(new, effect=9), oid)
        self.assertEqual(next(o for o in self.svc.decision.options() if o["option_id"] == oid)["effect"], 9)
        with self.assertRaises(ValueError):
            self.svc.decision.save_option(dict(new, name="X", effect=11))
        self.svc.decision.delete_option(oid)
        self.assertNotIn("Психолог", [o["name"] for o in self.svc.decision.options()])

    def test_cannot_delete_below_two_options(self):
        opts = self.svc.decision.options()
        for o in opts[:-2]:
            self.svc.decision.delete_option(o["option_id"])
        with self.assertRaises(ValueError):
            self.svc.decision.delete_option(opts[-1]["option_id"])


if __name__ == "__main__":
    unittest.main()
