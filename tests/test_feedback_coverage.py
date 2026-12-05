"""Fikr qamrovi (egasi, 2026-12-05): kim nima oldi, nima so'raldi, keyingi so'rov.
Bazasiz, faqat hisob."""
import json
import os
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import admin_web
import feedback_coverage as fc

NOW = datetime(2026, 12, 5, 12)


def order(uid, days, *items):
    return {"user_id": uid, "delivered_at": NOW - timedelta(days=days), "created_at": NOW - timedelta(days=days + 1),
            "items": json.dumps([{"product_id": p, "name": n} for p, n in items] + [{"product_id": 9, "name": "Sovg'a", "is_gift": True}])}


class BuildTest(unittest.TestCase):
    def setUp(self):
        orders = [order(1, 5, (10, "Bodom uni"), (20, "Steviya")), order(1, 30, (10, "Bodom uni")),
                  order(2, 20, (20, "Steviya")), order(3, 70, (30, "Chia")), order(4, 4, (20, "Steviya"))]
        notes = [{"user_id": 1, "kind": "asked", "product_id": 10}]
        reviews = [{"user_id": 2, "product_id": 20, "rating": 5}]
        blasts = {3: NOW - timedelta(days=11)}
        users = {1: {"full_name": "Aziza"}, 2: {"full_name": "Bek"}}
        self.r = fc.build(orders, notes, reviews, blasts, users, NOW)

    def test_per_customer(self):
        c = {x["user_id"]: x for x in self.r["customers"]}
        one = {p["product_id"]: p for p in c[1]["products"]}
        self.assertEqual((one[10]["asked"], one[10]["times"], one[20]["asked"], one[20]["open"]), ("AI so'radi", 2, None, True))
        self.assertNotIn(9, one)                                         # gifts are not purchases
        self.assertEqual(c[2]["products"][0]["rating"], 5)
        self.assertFalse(c[2]["products"][0]["open"])
        self.assertEqual(c[3]["products"][0]["asked"], "umumiy so'rov (24.11)")    # delivered before the 24.11 message
        self.assertEqual(c[4]["name"], "—")

    def test_products_and_the_next_one(self):
        p = {x["product_id"]: x for x in self.r["products"]}
        self.assertEqual((p[20]["buyers"], p[20]["rated"], p[20]["open"], p[20]["open_fresh"]), (3, 1, 2, 2))
        self.assertEqual(self.r["next"]["product_id"], 20)               # most buyers not yet asked, recent enough
        self.assertEqual(self.r["totals"], {"customers": 4, "lines": 5, "asked": 2, "rated": 1, "open": 2})

    def test_endpoint_is_read_only_and_behind_the_password(self):
        src = open(admin_web.__file__, encoding="utf-8").read()
        self.assertIn('add_get("/admin/api/feedback-coverage", api_feedback_coverage)', src)
        i = src.index("async def api_feedback_coverage")
        self.assertIn("@require_auth", src[i - 20:i])
        body = open(fc.__file__, encoding="utf-8").read()
        for verb in ("INSERT", "UPDATE", "DELETE", "send_message"):
            self.assertNotIn(verb, body)


if __name__ == "__main__":
    unittest.main()
