"""🔮 Prognoz aniqligi boshidan hozirgacha (egasi, 2026-12-18). Pure functions only."""
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_progress as fp


class CompareTest(unittest.TestCase):
    def test_first_and_last_windows(self):
        s = [("2026-11-0%d" % i, 100.0, 100.0 + e) for i, e in enumerate((40, 30, 20, 10, 5, 5), 1)]
        c = fp.compare(s, 2)
        self.assertAlmostEqual(c["err0"], 0.35)
        self.assertAlmostEqual(c["err1"], 0.05)
        self.assertEqual((c["n"], c["k"], c["first_from"], c["last_to"]), (6, 2, "2026-11-01", "2026-11-06"))

    def test_too_few_points(self):
        self.assertIsNone(fp.compare([("2026-11-01", 100.0, 90.0)], 7))
        self.assertIsNone(fp.compare([], 7))
        c = fp.compare([("a", 100.0, 80.0), ("b", 100.0, 95.0), ("c", 100.0, 99.0)], 7)
        self.assertEqual(c["k"], 1)                     # halves never overlap

    def test_backtest_change(self):
        self.assertIsNone(fp.backtest_change([("2026-11-01", 0.3)]))
        b = fp.backtest_change([("2026-12-01", 0.2), ("2026-11-01", 0.3), ("2026-11-15", None)])
        self.assertEqual((b["first_day"], b["err0"], b["err1"], b["days"]), ("2026-11-01", 0.3, 0.2, 2))


class WeeklyTest(unittest.TestCase):
    def test_one_forecast_per_week_made_before_it(self):
        rows = [{"target_week": "2026-12-07", "made_on": "2026-12-01", "h": 1, "p50": 50.0, "actual": 100.0},
                {"target_week": "2026-12-07", "made_on": "2026-12-06", "h": 1, "p50": 90.0, "actual": 100.0},
                {"target_week": "2026-12-07", "made_on": "2026-12-08", "h": 1, "p50": 10.0, "actual": 100.0},
                {"target_week": "2026-11-30", "made_on": "2026-11-29", "h": 1, "p50": 80.0, "actual": 100.0}]
        self.assertEqual(fp.weekly_points(rows), [("2026-11-30", 100.0, 80.0), ("2026-12-07", 100.0, 90.0)])

    def test_bias_direction(self):
        self.assertAlmostEqual(fp.bias([("a", 100.0, 80.0)]), -0.2)
        self.assertIn("past", fp._dir(-0.2))
        self.assertIn("yuqori", fp._dir(0.2))


class TextTest(unittest.TestCase):
    def test_report_says_points_and_never_invents(self):
        r = {"weekly": fp.compare([("2026-11-02", 100.0, 70.0), ("2026-12-07", 100.0, 90.0)], 2),
             "d3": None, "backtest": {"first_day": "2026-11-20", "last_day": "2026-12-18", "err0": .3, "err1": .2, "days": 20}}
        text = fp.report_text(r)
        self.assertIn("70%", text)
        self.assertIn("90%", text)
        self.assertIn("+20 foiz punkt", text)
        self.assertIn("xato 67% ga kamaydi", text)
        self.assertIn("yetarli tugagan oyna yo'q", text)
        self.assertIn("+10 foiz punkt", text)


if __name__ == "__main__":
    unittest.main()
