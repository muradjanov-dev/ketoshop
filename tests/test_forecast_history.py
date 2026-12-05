"""«🔮 Prognoz» (egasi, 2026-12-06): /admin/api/forecast-history — haftalik sotuv
tarixi + forecast_config.json. Faqat o'qiydi, bazaga ulanmasdan; matematika
tests/prognoz_check.js da (Node)."""
import asyncio
import json
import os
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiohttp import web

import admin_web
import database

ROOT = Path(__file__).resolve().parent.parent


class _Conn:
    def __init__(self, rows):
        self.rows, self.calls = rows, []

    async def fetch(self, sql, *args):
        self.calls.append((sql, args))
        if "FROM orders" in sql:
            return self.rows
        if "FROM users" in sql:
            return [{"w": date(2026, 11, 9), "n": 12}]
        if "FROM expenses" in sql:
            raise RuntimeError("no expenses table")  # a missing table must not break the forecast
        return []


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return False
        return _Ctx()


class _FixedNow(datetime):
    @classmethod
    def now(cls, tz=None):  # Sunday 2026-12-06 12:00 UTC → 17:00 in Tashkent
        return datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class WeeklySalesTest(unittest.TestCase):
    def run_query(self, rows):
        conn = _Conn(rows)
        with patch.object(database, "pool", _Pool(conn)), patch("datetime.datetime", _FixedNow):
            out = asyncio.run(database.get_weekly_sales())
        return out, conn

    def test_zero_filled_from_first_sale_and_open_week_marked(self):
        rows = [
            {"week": date(2026, 11, 9), "orders": 4, "value": 900_000, "b2b_value": 300_000, "b2b_orders": 1, "internal_value": 50_000},
            {"week": date(2026, 11, 23), "orders": 2, "value": 400_000, "b2b_value": 0, "b2b_orders": 0, "internal_value": 0},
        ]
        out, conn = self.run_query(rows)
        weeks = out["weeks"]
        self.assertEqual([w["week"] for w in weeks], ["2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30"])
        want = {"week": "2026-11-16", "orders": 0, "value": 0, "b2b_value": 0, "b2b_orders": 0, "internal_value": 0,
                "partial": False, "new_users": 0, "blogger_users": 0, "ad_users": 0, "ad_spend": 0}
        self.assertEqual({k: weeks[1].get(k) for k in want}, want)  # extras (forecast_data) may add more keys
        self.assertEqual((weeks[0]["new_users"], weeks[0]["ad_spend"]), (12, 0))
        self.assertTrue(weeks[-1]["partial"])
        self.assertEqual(weeks[0]["b2b_value"], 300_000)
        self.assertEqual((out["today"], out["days_into_week"]), ("2026-12-06", 7))
        sql, args = conn.calls[0]
        # Same money basis as the dashboard, test orders out, internal ids passed in.
        self.assertIn(database.SALE_SQL, sql)
        self.assertIn("<> 'test'", sql)
        self.assertEqual(set(args[1]), set(database.LEADERBOARD_EXCLUDED_USER_IDS))

    def test_no_orders_no_weeks(self):
        out, _ = self.run_query([])
        self.assertEqual(out["weeks"], [])


class ForecastApiTest(unittest.TestCase):
    def call(self, authed=True):
        data = {"weeks": [{"week": "2026-11-30", "value": 1}], "today": "2026-12-06", "days_into_week": 7}
        with patch.object(admin_web, "ADMIN_WEB_PASSWORD", "secret"), \
             patch.object(admin_web, "_authed", lambda request: authed), \
             patch.object(database, "get_weekly_sales", AsyncMock(return_value=data)) as get:
            resp = asyncio.run(admin_web.api_forecast_history(object()))
        return resp, get

    def test_needs_the_admin_password(self):
        resp, get = self.call(authed=False)
        self.assertEqual(resp.status, 401)
        get.assert_not_awaited()

    def test_history_with_config(self):
        with patch("market_signals.for_forecast", AsyncMock(return_value={"signals": []})):
            resp, _ = self.call()
        self.assertEqual(resp.status, 200)
        body = json.loads(resp.body)
        self.assertEqual(body["weeks"][0]["week"], "2026-11-30")
        cfg = body["config"]
        for key in ("industry", "radius", "default_radius", "model", "ramadan", "promos"):
            self.assertIn(key, cfg)
        self.assertIn(cfg["default_radius"], cfg["radius"])

    def test_route_is_registered(self):
        app = web.Application()
        admin_web.setup_admin_routes(app)
        routes = {(r.method, r.resource.canonical) for r in app.router.routes()}
        self.assertIn(("GET", "/admin/api/forecast-history"), routes)


class ConfigAndPageTest(unittest.TestCase):
    def test_config_dates_parse_and_ranges_are_ordered(self):
        cfg = json.loads((ROOT / "forecast_config.json").read_text(encoding="utf-8"))
        for r in cfg["ramadan"] + cfg["promos"]:
            self.assertLess(date.fromisoformat(r["from"]), date.fromisoformat(r["to"]))
        for h in cfg["holidays"]:
            date.fromisoformat(h["date"])
        m = cfg["model"]
        self.assertTrue(0 < m["trend_damping"] <= 1 and m["paths"] >= 500 and m["half_life_weeks"] > 0)

    def test_admin_page_has_the_tab(self):
        html = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
        self.assertIn('data-view="prognoz"', html)
        self.assertIn('id="view-prognoz"', html)
        self.assertIn("'prognoz'", html[html.index("const VIEWS="):][:300])
        self.assertIn("/admin/api/forecast-history", html)
        self.assertIn("/static/prognoz.js", html)


if __name__ == "__main__":
    unittest.main()
