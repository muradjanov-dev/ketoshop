"""📦 Prognoz uchun tizimdan olinadigan ma'lumot (egasi, 2026-12-06): ombor tarixi, aksiya
(buyurtmalardagi chegirma), sovg'a, tovar tugashi, Meta, dashboard marjasi. Bazasiz."""
import asyncio
import json
import os
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import admin_web
import forecast_data as fd


def week_of(ts):
    d = ts.date()
    return d - timedelta(days=d.weekday())


class OrderStatsTest(unittest.TestCase):
    def test_discount_gift_and_product_revenue(self):
        orders = [
            {"created_at": datetime(2026, 11, 30, 10), "items": json.dumps([
                {"product_id": 1, "price": 90000, "original_price": 100000, "quantity": 2},      # 10% aksiya
                {"product_id": 2, "price": 50000, "quantity": 1},                                  # no original_price → no discount
                {"product_id": 3, "price": 0, "quantity": 0.1, "is_gift": True}])},
            {"created_at": datetime(2026, 12, 2, 10), "items": [{"set_id": 7, "is_set": True, "price": 100000, "original_price": 100000, "quantity": 1}]},
            {"created_at": datetime(2026, 12, 3, 10), "items": "not json"},
        ]
        weeks, rev = fd.order_week_stats(orders, week_of)
        w = weeks[date(2026, 11, 30)]
        self.assertEqual(w["orders"], 3)
        self.assertEqual(w["gift_orders"], 1)
        self.assertAlmostEqual(w["disc"], 20000)
        self.assertAlmostEqual(w["gross"], 200000 + 50000 + 100000)
        self.assertEqual(rev, {1: 180000.0, 2: 50000.0})  # sets and gifts are not products' sales

    def test_out_days_prefers_logged_days(self):
        iv = [(datetime(2026, 11, 2, 15), datetime(2026, 11, 4, 9))]
        self.assertEqual(fd.out_days(iv, {}, date(2026, 11, 3)), 1.0)
        self.assertAlmostEqual(fd.out_days(iv, {}, date(2026, 11, 2)), 9 / 24)   # out from 15:00
        self.assertEqual(fd.out_days(iv, {}, date(2026, 11, 5)), 0.0)
        self.assertEqual(fd.out_days(iv, {date(2026, 11, 3): 0.25}, date(2026, 11, 3)), 0.25)


class FakeConn:
    def __init__(self, orders, waitlist, logged, products, meta):
        self.orders, self.waitlist, self.logged, self.products, self.meta = orders, waitlist, logged, products, meta

    async def fetch(self, sql, *a):
        if "FROM orders" in sql:
            return self.orders
        if "FROM restock_waitlist" in sql:
            return self.waitlist
        if "FROM product_stock_daily" in sql:
            return self.logged
        if "FROM products" in sql:
            return self.products
        if "FROM meta_insights_daily" in sql:
            return self.meta
        return []


class WeeklyExtrasTest(unittest.TestCase):
    def test_shares_stockouts_and_meta(self):
        orders = [{"created_at": datetime(2026, 11, 3, 6), "items": json.dumps([
                       {"product_id": 1, "price": 80000, "original_price": 100000, "quantity": 3},
                       {"product_id": 2, "price": 100000, "quantity": 1}])},
                  {"created_at": datetime(2026, 11, 10, 6), "items": json.dumps([{"product_id": 1, "price": 100000, "quantity": 1},
                                                                                  {"product_id": 9, "price": 0, "quantity": 1, "is_bonus": True}])}]
        # product 1 (most of the sales) sold out 10.11 → 12.11 per the waitlist; product 2 logged out half of 11.11
        waitlist = [{"product_id": 1, "created_at": datetime(2026, 11, 10, 0), "notified_at": datetime(2026, 11, 12, 0)}]
        logged = [{"day": date(2026, 11, 11), "product_id": 2, "samples": 4, "out_samples": 2}]
        products = [{"id": 1, "q": 5}, {"id": 2, "q": 0}]
        meta = [{"day": date(2026, 11, 11), "spend_usd": 12.5, "impressions": 3000}, {"day": date(2026, 11, 12), "spend_usd": 7.5, "impressions": 1000}]
        fd._tables_ready = True
        try:
            res = asyncio.run(fd.weekly_extras(FakeConn(orders, waitlist, logged, products, meta), date(2026, 11, 2), date(2026, 11, 9)))
        finally:
            fd._tables_ready = False
        w1, w2 = res["weeks"][date(2026, 11, 2)], res["weeks"][date(2026, 11, 9)]
        self.assertAlmostEqual(w1["disc_share"], 60000 / 400000, places=4)
        self.assertEqual((w1["gift_share"], w2["gift_share"]), (0.0, 1.0))
        self.assertEqual(w1["oos_share"], 0.0)
        share1, share2 = 340000 / 440000, 100000 / 440000
        # product 1 out 48 h (10.11 05:00 → 12.11 05:00 local) = 2 days, product 2 half of 11.11
        self.assertAlmostEqual(w2["oos_share"], round(share1 * 2 / 7 + share2 * 0.5 / 7, 5), places=4)
        self.assertEqual((w2["meta_impr"], w2["meta_spend_usd"]), (4000, 20.0))
        self.assertEqual(res["product_share"][1], 340000.0)

    def test_broken_part_does_not_break_others(self):
        class Bad(FakeConn):
            async def fetch(self, sql, *a):
                if "FROM orders" in sql:
                    raise RuntimeError("boom")
                return await super().fetch(sql, *a)
        fd._tables_ready = True
        try:
            res = asyncio.run(fd.weekly_extras(Bad([], [], [], [], [{"day": date(2026, 11, 3), "spend_usd": 1, "impressions": 5}]),
                                               date(2026, 11, 2), date(2026, 11, 2)))
        finally:
            fd._tables_ready = False
        self.assertEqual(res["weeks"][date(2026, 11, 2)]["meta_impr"], 5)


class MarginAndApiTest(unittest.TestCase):
    def test_margin_is_the_dashboards(self):
        stats = {"net_margin_pct": 12.4, "gross_margin_pct": 31.0, "revenue": 1, "profit": 1, "expenses": 1, "missing_cost_products": ["a"]}
        with patch.object(fd.database, "get_admin_stats", AsyncMock(return_value=stats)) as st:
            m = asyncio.run(fd.margin())
        self.assertEqual((m["net_pct"], m["missing_cost"], m["days"]), (12.4, 1, 90))
        period = st.await_args.args[0]
        self.assertAlmostEqual((period["end_utc"] - period["start_utc"]).days, 90)

    def test_history_carries_stock_margin_campaigns(self):
        weekly = {"weeks": [], "product_rev": {1: 5.0}}
        with patch.object(admin_web, "ADMIN_WEB_PASSWORD", "secret"), patch.object(admin_web, "_authed", lambda r: True), \
             patch.object(admin_web.database, "get_weekly_sales", AsyncMock(return_value=weekly)), \
             patch("market_signals.for_forecast", AsyncMock(return_value={"signals": []})), \
             patch("forecast_engine.load_tuning", AsyncMock(return_value={})), \
             patch("forecast_engine.for_panel", AsyncMock(return_value={})), \
             patch.object(fd, "stock_now", AsyncMock(return_value=[{"id": 1, "name": "Steviya", "share": 0.2}])) as sn, \
             patch.object(fd, "margin", AsyncMock(return_value={"net_pct": 11.0})), \
             patch.object(fd, "campaigns", AsyncMock(return_value=[{"name": "x"}])):
            body = json.loads(asyncio.run(admin_web.api_forecast_history(object())).body)
        sn.assert_awaited_once_with({1: 5.0})
        self.assertNotIn("product_rev", body)
        self.assertEqual((body["stock_now"][0]["name"], body["margin"]["net_pct"], len(body["campaigns"])), ("Steviya", 11.0, 1))

    def test_loops_started_by_bot(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "bot.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("from forecast_data import stock_loop", src)


if __name__ == "__main__":
    unittest.main()
