"""💰 Tizim foydasi (system_value.py) va Keto sovg'a nazorat guruhi (keto_gift.in_control). Bazasiz, hech narsa
yuborilmaydi."""
import os
import random
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ.setdefault("BOT_TOKEN", "123456:CI-TOKEN")

import keto_gift  # noqa: E402
import system_value as sv  # noqa: E402

NOW = datetime(2026, 12, 30, 12)
GIFT = datetime(2026, 12, 1, 9)


def _orders(n_users=300, seed=3):
    """Har mijoz o'tmishda 2–4 marta, ~20 kun oraliq bilan xarid qilgan; oxirgisi 30–60 kun oldin."""
    rnd = random.Random(seed)
    out = []
    for uid in range(1, n_users + 1):
        t = GIFT - timedelta(days=rnd.randint(30, 60))
        for _ in range(rnd.randint(2, 4)):
            out.append({"user_id": uid, "created_at": t, "total": 300_000})
            t -= timedelta(days=rnd.randint(10, 30))
    return out


class CampaignTest(unittest.TestCase):
    def test_control_group_gives_proven_difference(self):
        orders = _orders()
        gifted = {u: GIFT for u in range(1, 201)}
        control = {u: GIFT for u in range(201, 301)}
        # sovg'a olganlarning 40% i, nazoratdagilarning 20% i qaytadi
        for u in range(1, 81):
            orders.append({"user_id": u, "created_at": GIFT + timedelta(days=5), "total": 400_000})
        for u in range(201, 221):
            orders.append({"user_id": u, "created_at": GIFT + timedelta(days=6), "total": 400_000})
        r = sv.campaign_effect(orders, gifted, control, .3, keto_used=200_000, now=NOW)
        self.assertEqual((r["method"], r["returned"], r["control_returned"]), ("isbotlangan", 80, 20))
        self.assertAlmostEqual(r["extra_customers"], 200 * (.4 - .2), places=1)     # 40 qo'shimcha mijoz
        self.assertEqual(r["profit"], round(40 * 400_000 * .3 - 200_000))
        self.assertLess(r["extra_low"], r["extra_customers"])
        self.assertGreater(r["extra_high"], r["extra_customers"])

    def test_model_estimate_without_control(self):
        orders = _orders()
        gifted = {u: GIFT for u in range(1, 201)}
        for u in range(1, 61):
            orders.append({"user_id": u, "created_at": GIFT + timedelta(days=4), "total": 350_000})
        r = sv.campaign_effect(orders, gifted, None, .3, keto_used=0, now=NOW)
        self.assertEqual(r["method"], "model bahosi")
        self.assertEqual(r["returned"], 60)
        self.assertGreaterEqual(r["expected"], 0)
        self.assertAlmostEqual(r["extra_customers"], 60 - r["expected"], places=0)

    def test_window_is_capped_and_partial(self):
        orders = _orders()
        r = sv.campaign_effect(orders, {1: NOW - timedelta(days=3)}, None, .3, 0, NOW)
        self.assertAlmostEqual(r["days"], 3.0, places=0)


class StockoutTest(unittest.TestCase):
    def test_lost_sales(self):
        weeks = [{"week": f"2026-10-{i:02d}", "value": 10_000_000, "oos_share": .0 if i < 5 else .2} for i in range(1, 10)]
        weeks.append({"week": "x", "value": 1, "oos_share": .5, "partial": True})
        r = sv.stockout_loss(weeks)
        self.assertEqual(r["last4"], round(4 * 10_000_000 * .2 / .8))
        self.assertEqual(r["prev4"], round(1 * 10_000_000 * .2 / .8))
        self.assertIsNone(sv.stockout_loss(weeks[:5]))


class HoldoutTest(unittest.TestCase):
    def test_stable_and_share(self):
        ids = range(1, 5001)
        ctrl = [u for u in ids if keto_gift.in_control("c1", u, .2)]
        self.assertTrue(900 < len(ctrl) < 1100, len(ctrl))
        self.assertEqual(ctrl, [u for u in ids if keto_gift.in_control("c1", u, .2)])     # barqaror
        self.assertFalse(any(keto_gift.in_control("c1", u, 0) for u in ids))


class TextTest(unittest.TestCase):
    def test_text_names_the_method(self):
        rep = {"sections": {"retention": [{"campaign": "xavf_5000", "recipients": 18, "returned": 4, "expected": 2.1,
                                           "days": 12.0, "extra_customers": 1.9, "extra_low": -0.6, "extra_high": 4.4,
                                           "profit": 120_000, "profit_low": -50_000, "profit_high": 300_000,
                                           "method": "model bahosi"}],
                            "stockout": {"last4": 1_000_000, "prev4": 2_000_000, "change": -1_000_000},
                            "decisions": {"done": 0}, "cost": {"ai_usd_30d": 3.5, "ai_som_30d": 45_000}},
               "roi": {"ratio": 2.7, "benefit": 120_000, "cost": 45_000}}
        t = sv.text(rep)
        for part in ("Tizim foydasi", "model bahosi", "Tovar tugashi", "ROI", "2.7×"):
            self.assertIn(part, t)
        early = dict(rep, roi={"ratio": None, "pending": [{"campaign": "xavf_5000", "days_left": 18}]})
        self.assertIn("hali erta", sv.text(early))
        self.assertIn("18 kundan keyin", sv.text(early))


class WiringTest(unittest.TestCase):
    def test_wired(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()  # noqa: E731
        self.assertIn('"/admin/api/system-value", api_system_value', read("admin_web.py"))
        self.assertIn("system_value_loop(bot)", read("bot.py"))
        self.assertIn('id="pzValueCard"', read("webapp/prognoz.js"))
        self.assertIn("keto_gift.give(request.app[\"bot\"], segment, amount, campaign, holdout)", read("admin_web.py"))


if __name__ == "__main__":
    unittest.main()
