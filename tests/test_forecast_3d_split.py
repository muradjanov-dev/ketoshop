"""⏱ 3 kunlik prognoz va 🧩 buyurtmalar soni × o'rtacha chek (egasi, 2026-12-06). Bazasiz."""
import asyncio
import math
import os
import unittest
from datetime import date, datetime, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_3d as f3
import forecast_engine as fe
import forecast_split as fs
import forecast_zoo as fz
from tests.test_forecast_engine import synth


def days_series(n=120, seed=3, dow=True, start=date(2026, 8, 3)):
    r = fe.rng(seed)
    out = []
    for i in range(n):
        d = start + timedelta(days=i)
        base = 4e6 * (1 + 0.004 * i)
        f = (1.6 if d.weekday() in (5, 6) else 0.8) if dow else 1.0   # strong weekend effect
        out.append({"day": d, "value": base * f * math.exp(0.15 * fe.gauss(r)), "orders": 10, "large_value": 0.0, "large_orders": 0})
    return out


class ThreeDayTest(unittest.TestCase):
    def test_models_and_weekday_effect(self):
        days = days_series()
        bt = f3.backtest(days)
        self.assertEqual(set(bt), set(f3.BASE + f3.ENS))
        self.assertGreaterEqual(bt["dow4"]["n"], 25)
        # with a strong weekend pattern the weekday models must beat "last 3 days"
        self.assertLess(bt["dowlevel"]["wape"], bt["naive3"]["wape"])
        self.assertLess(bt["dow4"]["wape"], bt["naive3"]["wape"])

    def test_evaluate_window_starts_today_and_has_range(self):
        days = days_series(n=100)
        today = days[-1]["day"]                      # today's partial day is in the list but not learnt from
        res = f3.evaluate(days, [], today)
        self.assertTrue(res["ready"])
        self.assertEqual(res["window_start"], today.isoformat())
        self.assertEqual(res["window_end"], (today + timedelta(days=2)).isoformat())
        self.assertTrue(res["p10"] <= res["p50"] <= res["p90"])
        self.assertEqual(res["leaderboard"][0]["rank"], 1)

    def test_short_history_not_ready(self):
        self.assertFalse(f3.evaluate(days_series(n=20), [], date(2026, 8, 22))["ready"])

    def test_live_errors_and_blend(self):
        rows = [{"model": "mean7", "p50": 90, "actual": 100}, {"model": "mean7", "p50": 120, "actual": 100}]
        self.assertEqual(f3.live_errors(rows)["mean7"], {"wape": .15, "n": 2})

    def test_predict_uses_only_past(self):
        y = [1.0] * 50
        a = f3.predict(y, 0)
        b = f3.predict(y + [1e9], 0)  # a huge "future" value would change everything if it leaked
        self.assertNotEqual(a["naive3"], b["naive3"])
        self.assertEqual(f3.predict(y, 0)["mean7"], 3.0)


class SplitTest(unittest.TestCase):
    def test_daily_weekly_and_decompose(self):
        class Conn:
            async def fetch(self, sql, *a):
                return [{"created_at": datetime(2026, 11, 30, 6), "total": 300000, "source": "bot"},
                        {"created_at": datetime(2026, 11, 30, 7), "total": 2000000, "source": "manual"},   # large
                        {"created_at": datetime(2026, 12, 1, 6), "total": 500000, "source": "b2b"}]       # B2B = large
        days = asyncio.run(fs.daily(Conn(), 1_500_000))
        self.assertEqual(days[date(2026, 11, 30)], {"value": 2300000.0, "orders": 2, "large_value": 2000000.0, "large_orders": 1})
        wk = fs.weekly(days)[date(2026, 11, 30)]
        self.assertEqual(wk, {"retail_value": 300000, "retail_orders": 1, "large_value": 2500000, "large_orders": 2})
        weeks = [{"week": f"w{i}", "retail_value": 100 * n, "retail_orders": n, "large_value": 50, "large_orders": 1}
                 for i, n in enumerate([10, 10, 10, 10, 20, 20, 20, 20])]
        dec = fs.decompose(weeks)
        self.assertEqual((dec["orders_prev4"], dec["orders_last4"]), (40, 80))
        self.assertEqual(dec["delta_from_orders"], 40 * 100)      # all growth came from more orders, check unchanged
        self.assertEqual(dec["delta_from_aov"], 0)
        self.assertFalse(fs.decompose(weeks[:5])["ready"])

    def test_split_models_join_the_zoo(self):
        data = synth(weeks=34)
        for w in data["weeks"]:
            w.update({"retail_orders": max(1, w["orders"]), "retail_value": w["value"] * .8, "large_value": w["value"] * .2, "large_orders": 1})
        res = fe.run(data, {**fe.DEFAULT_P, "rad": "uz"}, 1, paths=200)
        zoo = fz.evaluate(data, res, [])
        models = {r["model"] for r in zoo["leaderboard"]}
        self.assertTrue({"split_ses", "split_holt", "split_mean4"} <= models)
        self.assertTrue(all(r["bt_mape"] is not None for r in zoo["leaderboard"] if r["model"].startswith("split_")))


if __name__ == "__main__":
    unittest.main()
