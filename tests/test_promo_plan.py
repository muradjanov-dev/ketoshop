"""📅 Rejadagi aksiyalar (promo_plan.py) va ularning prognozga ta'siri. Bazasiz, hech narsa yuborilmaydi."""
import math
import os
import random
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ.setdefault("BOT_TOKEN", "123456:CI-TOKEN")

import promo_plan as pp  # noqa: E402

TODAY = date(2026, 12, 11)


class ValidateTest(unittest.TestCase):
    def ok(self, **kw):
        return pp.validate({"name": "Yangi yil", "start": "2026-12-20", "end": "2026-12-31", "pct": "10", **kw}, TODAY)

    def test_good_entry(self):
        e = self.ok(pct="12,5", note="  hamma mahsulotga  ")
        self.assertEqual((e["start"], e["end"], e["pct"], e["note"]), (date(2026, 12, 20), date(2026, 12, 31), 12.5, "hamma mahsulotga"))
        self.assertEqual(self.ok(end="")["end"], date(2026, 12, 20))          # bir kunlik

    def test_bad_entries(self):
        for kw in ({"name": " "}, {"start": "20.12.2026"}, {"end": "2026-12-19"}, {"start": "2026-12-01", "end": "2026-12-05"},
                   {"pct": "0"}, {"pct": "60"}, {"pct": "abc"}, {"end": "2027-04-30"}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.ok(**kw)


class UnitsTest(unittest.TestCase):
    def test_units_match_history_scale(self):
        self.assertAlmostEqual(pp.units(10), 1.0)           # 10% chegirma = bitta to'liq aksiya (discount_unit 0.1)
        self.assertAlmostEqual(pp.units(5), 0.5)
        self.assertEqual(pp.units(40), 1.5)                 # tarixdagi chegara

    def test_day_and_week(self):
        plan = [{"start": "2026-12-16", "end": "2026-12-18", "pct": 10}, {"start": "2026-12-18", "end": "2026-12-18", "pct": 20}]
        self.assertEqual(pp.day_units(plan, date(2026, 12, 15)), 0)
        self.assertEqual(pp.day_units(plan, date(2026, 12, 18)), 1.5)        # qoplansa — kattasi, qo'shilmaydi
        self.assertAlmostEqual(pp.week_units(plan, date(2026, 12, 14)), (1 + 1 + 1.5) / 7)


class WeeklyModelTest(unittest.TestCase):
    def test_future_weeks_take_the_plan(self):
        import forecast_engine as fe
        from tests.test_forecast_engine import synth
        data = synth()
        last = date.fromisoformat([w["week"] for w in data["weeks"] if not w.get("partial")][-1])
        start = last + timedelta(days=14)
        base = fe.run(data, dict(fe.DEFAULT_P), 1)
        data["promo_plan"] = [{"start": start.isoformat(), "end": (start + timedelta(days=6)).isoformat(), "pct": 15}]
        withp = fe.run(data, dict(fe.DEFAULT_P), 1)
        h = next(i for i, w in enumerate(withp["fut"]) if w["week"] == start.isoformat())
        self.assertAlmostEqual(withp["fut"][h]["planned"], 1.5)
        self.assertAlmostEqual(withp["fut"][h]["promo"], max(base["fut"][h]["promo"], 1.5))
        others = [i for i in range(len(withp["fut"])) if i != h]
        self.assertTrue(all(withp["fut"][i]["promo"] == base["fut"][i]["promo"] for i in others))


def _days(n=200, promo_every=40, seed=4):
    """Kuniga ~10 buyurtma; har promo_every kunda 6 kunlik 15% aksiya — sotuv ×1.6."""
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        d = date(2026, 5, 1) + timedelta(days=i)
        on = i % promo_every >= promo_every - 6 and i > 60
        orders = max(1, int(rnd.gauss(10 * (1.6 if on else 1.0), 2)))
        out.append({"day": d, "value": orders * 300_000.0, "orders": orders, "large_value": 0.0, "large_orders": 0,
                    "promo": 1.5 if on else 0.2})
    return out


class DailyEngineTest(unittest.TestCase):
    def test_effect_is_measured_and_applied(self):
        import forecast_daily as fd
        S = fd.series(_days())
        n = len(S["ret"])
        pts = fd.walk(S, 3, first=n, plan=[1.5, 1.5, 1.5])
        self.assertGreater(pts[n]["promo_beta"], .15)
        self.assertGreater(pts[n]["promo_lift"], 1.2)
        plain = fd.walk(S, 3, first=n, plan=[0.2, 0.2, 0.2])[n]
        self.assertGreater(pts[n]["p50"], plain["p50"] * 1.15)

    def test_promo_improves_walk_forward(self):
        import forecast_daily as fd
        days = _days()

        def wape(dd):
            pts = fd.walk(fd.series(dd), 3)
            ev = [p for o, p in pts.items() if o >= 120 and p["actual"] is not None]
            return sum(abs(p["actual"] - p["p50"]) for p in ev) / sum(p["actual"] for p in ev)
        self.assertLess(wape(days), wape([{**d, "promo": 0} for d in days]))

    def test_no_promo_data_is_unchanged(self):
        import forecast_daily as fd
        days = [{k: v for k, v in d.items() if k != "promo"} for d in _days()]
        pts = fd.walk(fd.series(days), 7)
        self.assertTrue(all(p["promo_beta"] == 0 and p["promo_lift"] == 1.0 for p in pts.values()))


class WiringTest(unittest.TestCase):
    def test_routes_panel_and_data(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()  # noqa: E731
        aw = read("admin_web.py")
        self.assertIn('"/admin/api/forecast/promo-plan", api_promo_plan_add', aw)
        self.assertIn("api_promo_plan_delete", aw)
        self.assertIn('data["promo_plan"] = await forecast_engine.load_promo_plan()', aw)
        self.assertIn('"promo_plan": await load_promo_plan()', read("forecast_engine.py"))
        js = read("webapp/prognoz.js")
        self.assertIn('id="pzPlanCard"', js)
        self.assertIn("/admin/api/forecast/promo-plan", js)
        self.assertIn("plan = await _plan(conn, today)", read("forecast_report.py"))


if __name__ == "__main__":
    unittest.main()
