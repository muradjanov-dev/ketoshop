"""🏭 Ichki tizimlar va 🎯 o'sish nuqtalari (egasi, 2026-12-06). Bazasiz."""
import json
import os
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import internal_analytics as ia

NOW = datetime(2026, 12, 7, 12, 0)          # Monday 17:00 Tashkent → 12 finished weeks below
START = datetime(2026, 9, 14, 6, 0)          # Monday


def orders():
    out, oid = [], 0
    for w in range(12):
        for k in range(3 + w):                # steviya grows every week
            oid += 1
            out.append({"id": oid, "user_id": 100 + (oid % 7), "phone": f"+99890{1000000 + oid % 7}", "total": 150000,
                        "items": json.dumps([{"product_id": 1, "price": 150000, "quantity": 1}]), "status": "delivered",
                        "created_at": START + timedelta(days=7 * w, hours=k), "delivered_at": START + timedelta(days=7 * w, hours=k + 20),
                        "delivery_method": "self" if k % 2 else "uzpost", "address": "Toshkent, Chilonzor", "latitude": None, "longitude": None,
                        "payment_method": "cash", "source": "bot", "origin": json.dumps({"placed": "webapp" if k % 3 else "bot",
                                                                                          "touch": {"kind": "instagram"} if k == 0 else None})})
        oid += 1                               # bodom uni shrinks
        out.append({"id": oid, "user_id": 999, "phone": "", "total": 90000 * max(1, 6 - w // 2),
                    "items": json.dumps([{"product_id": 2, "price": 90000, "quantity": max(1, 6 - w // 2)},
                                         {"product_id": 3, "price": 0, "quantity": 1, "is_gift": True}]),
                    "status": "cancelled" if w == 11 else "delivered", "created_at": START + timedelta(days=7 * w, hours=30),
                    "delivered_at": None, "delivery_method": "pickup", "address": "", "latitude": None, "longitude": None,
                    "payment_method": "online", "source": "manual", "origin": None})
    return out


PRODUCTS = {1: {"name": "Steviya 1 kg", "cost_price": 100000, "quantity": 8, "category": "s", "is_active": 1},
            2: {"name": "Bodom uni", "cost_price": None, "quantity": 50, "category": "u", "is_active": 1}}


class AnalyseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = ia.analyse(orders(), PRODUCTS, {}, NOW)

    def test_weeks_and_ops(self):
        r = self.res
        self.assertEqual(len(r["weeks"]), 12)
        last = r["ops"][-1]
        self.assertEqual(last["orders"], 14)                           # 14 steviya orders, the bodom one cancelled
        self.assertAlmostEqual(last["cancel_rate"], 1 / 15, places=4)
        self.assertEqual(last["delivery_hours"], 20.0)                 # every fixture order is delivered 20 h later
        self.assertGreater(last["repeat_share"], .9)                   # 7 phones keep coming back

    def test_segments(self):
        seg = self.res["segments"]
        names = {d: {r["name"] for r in rows} for d, rows in seg.items()}
        self.assertTrue({"Toshkent kuryeri", "Pochta (UzPost/BTS)", "Olib ketish"} <= names["delivery"])
        self.assertTrue({"Bot", "Sayt (Mini App)", "Qo'lda (admin)"} <= names["channel"])
        self.assertIn("Instagram", names["touch"])
        self.assertIn("Admin kiritgan", names["touch"])
        self.assertAlmostEqual(sum(r["share"] for r in seg["delivery"]), 1.0, places=6)

    def test_products_margin_stock_and_direction(self):
        p = {r["id"]: r for r in self.res["products"]}
        self.assertAlmostEqual(p[1]["margin"], 1 - 100000 / 150000, places=4)
        self.assertIsNone(p[2]["margin"])                              # no cost price → no made-up margin
        self.assertNotIn(3, p)                                         # gifts are not products' sales
        self.assertLess(p[1]["days_left"], 10)                         # 8 left, ~14 a week
        self.assertGreater(p[1]["p_up"], .65)
        self.assertLess(p[2]["p_up"], .35)

    def test_growth_points_have_fact_probability_action(self):
        gp = self.res["growth_points"]
        self.assertTrue(gp)
        for g in gp:
            self.assertTrue(g["fact"] and g["action"] and 0 <= g["p"] <= 1)
        titles = " | ".join(g["title"] for g in gp)
        self.assertIn("Steviya 1 kg", titles)
        self.assertTrue(any("qoldiq" in g["title"] or "zaxira" in g["title"] for g in gp), titles)
        self.assertEqual([g["score"] for g in gp], sorted((g["score"] for g in gp), reverse=True))

    def test_probability_is_deterministic_and_needs_data(self):
        up = [1e6 * 1.1 ** i for i in range(12)]
        self.assertEqual(ia.growth_probability(up), ia.growth_probability(up))
        self.assertGreaterEqual(ia.growth_probability(up)["p_up"], .85)
        self.assertIsNone(ia.growth_probability([0, 0, 0, 0, 0, 1e6])["p_up"])
        down = list(reversed(up))
        self.assertLessEqual(ia.growth_probability(down)["p_up"], .15)
        import math
        fe = __import__("forecast_engine")
        ps = []
        for seed in range(5, 45):  # pure noise: on average about a coin flip, never near-certain
            r = fe.rng(seed)
            ps.append(ia.growth_probability([1e6 * math.exp(0.15 * fe.gauss(r)) for _ in range(12)])["p_up"])
        self.assertTrue(.3 < sum(ps) / len(ps) < .7, ps)
        self.assertLessEqual(max(ps), .9)
        self.assertGreaterEqual(min(ps), .1)
        self.assertLessEqual(sum(1 for p in ps if p >= .85 or p <= .15), 10)  # few strong claims on pure noise

    def test_empty(self):
        self.assertEqual(ia.analyse([], {}, {}, NOW), {"empty": True})


if __name__ == "__main__":
    unittest.main()
