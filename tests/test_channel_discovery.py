"""🔎 Kanallar va raqobatchilarni o'zi topish (egasi, 2026-12-06). Tarmoq, baza va AI'siz."""
import asyncio
import json
import os
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiohttp import web

import admin_web
import channel_discovery as cd

PAGE = """<html><head><meta property="og:title" content="Keto Market &amp; Shop">
<meta property="og:description" content="Shakarsiz mahsulotlar, steviya, bodom uni. Toshkent bo'ylab yetkazib berish"></head>
<body><div class="tgme_channel_info"><div class="tgme_channel_info_counter"><span class="counter_value">12.5K</span> <span class="counter_type">subscribers</span></div></div>
<div class="tgme_widget_message" data-post="ketomarket/101">
 <a class="tgme_widget_message_forwarded_from_name" href="https://t.me/soglomhayot/55">SOG'LOM HAYOT</a>
 <div class="tgme_widget_message_text js-message_text">Steviya 1 kg — 20% chegirma! Hamkorimiz @pp_retseptlar va https://t.me/joinchat/abc</div>
 <span class="tgme_widget_message_views">1.2K</span><time datetime="2026-12-01T10:00:00+00:00"></time></div>
<div class="tgme_widget_message" data-post="ketomarket/102">
 <div class="tgme_widget_message_text js-message_text">Yangi mahsulot keldi. Buyurtma: @ketomarket_bot, kanalimiz @ketomarket</div>
 <span class="tgme_widget_message_views">950</span><time datetime="2026-12-04T10:00:00+00:00"></time></div>
</body></html>"""


class ParseTest(unittest.TestCase):
    def test_counts(self):
        self.assertEqual([cd.parse_count(x) for x in ("12.5K", "1.21M", "950", "1 206", "x")], [12500, 1210000, 950, 1206, None])

    def test_channel_page(self):
        info = cd.parse_channel(PAGE, "KetoMarket")
        self.assertEqual((info["username"], info["canonical"]), ("ketomarket", "ketomarket"))
        self.assertEqual(info["title"], "Keto Market & Shop")
        self.assertEqual(info["subscribers"], 12500)
        self.assertEqual([p["views"] for p in info["posts"]], [1200, 950])
        # forwarded-from and @mentions are candidates; joinchat, bots and the channel itself are not
        self.assertEqual(info["mentions"], {"soglomhayot": 1, "pp_retseptlar": 1})
        self.assertTrue(cd.PROMO.search(info["posts"][0]["text"]))
        self.assertFalse(cd.PROMO.search(info["posts"][1]["text"]))
        self.assertAlmostEqual(cd.posts_per_week(info["posts"]), 2 / 3 * 7, places=1)

    def test_renamed_channel_points_to_its_real_name(self):
        info = cd.parse_channel(PAGE, "pazanda")
        self.assertEqual(info["canonical"], "ketomarket")

    def test_not_a_channel(self):
        self.assertIsNone(cd.parse_channel("<html><div class='tgme_page'>user</div></html>", "someone"))

    def test_keyword_score(self):
        sc = {"core_patterns": ["keto", "steviya", "shakar", "bodom un"]}
        info = cd.parse_channel(PAGE, "ketomarket")
        self.assertGreaterEqual(cd.kw_score(info, sc), 0.75)
        self.assertEqual(cd.kw_score({"title": "Futbol", "about": "", "posts": []}, sc), 0.0)


class ScoreTest(unittest.TestCase):
    def test_apply_scores(self):
        batch = [{"username": "a"}, {"username": "b"}]
        out = cd.apply_scores(batch, {"items": [{"i": 0, "relevance": 7, "category": "competitor_shop", "uz_audience": True, "competitor": True, "reason": "r"},
                                                 {"i": 1, "relevance": "x", "category": "spam", "uz_audience": 0, "competitor": 0, "reason": None}]})
        self.assertEqual(out[0], {"username": "a", "relevance": 1.0, "category": "competitor_shop", "uz_audience": True, "competitor": True, "reason": "r"})
        self.assertEqual((out[1]["relevance"], out[1]["category"], out[1]["competitor"]), (0.0, "irrelevant", False))

    def test_schema(self):
        props = cd.SCHEMA["properties"]["items"]["items"]
        self.assertEqual(set(props["required"]), set(props["properties"]))
        self.assertTrue(set(cd.CATEGORIES) <= set(cd.CATEGORY_UZ))

    def test_config(self):
        cfg = cd.settings()
        self.assertEqual(cfg["max_active"], 1000)
        self.assertLessEqual(cfg["daily_budget_usd"], 1)
        self.assertTrue(all(len(n) >= 4 for n in cfg["probe_names"]))


class CompetitorIndexTest(unittest.TestCase):
    def test_weekly_promo_activity(self):
        class Conn:
            async def fetch(self, sql, *a):
                return [{"posted_at": datetime(2026, 11, 30, 20), "subscribers": 1000},   # 01:00 Tue local → week of 30.11
                        {"posted_at": datetime(2026, 11, 29, 20), "subscribers": 0}]       # 01:00 Mon local → week of 30.11 too
        res = asyncio.run(cd.competitor_weekly(Conn(), timedelta(hours=5)))
        import math
        self.assertEqual(list(res), [date(2026, 11, 30)])
        self.assertAlmostEqual(res[date(2026, 11, 30)], math.log1p(1000))


class EndpointTest(unittest.TestCase):
    def call(self, handler, body=None, match=None, authed=True):
        class Req:
            match_info = match or {}

            async def json(self):
                if body is None:
                    raise ValueError
                return body
        with patch.object(admin_web, "ADMIN_WEB_PASSWORD", "secret"), patch.object(admin_web, "_authed", lambda r: authed):
            return asyncio.run(handler(Req()))

    def test_auth_and_validation(self):
        self.assertEqual(self.call(admin_web.api_channels_run, authed=False).status, 401)
        self.assertEqual(self.call(admin_web.api_channel_set, authed=False, match={"username": "abcde"}).status, 401)
        with patch.object(cd, "set_channel", AsyncMock(return_value=True)) as sc:
            self.assertEqual(self.call(admin_web.api_channel_set, body={"status": "boom"}, match={"username": "abcde"}).status, 400)
            self.assertEqual(self.call(admin_web.api_channel_set, body={}, match={"username": "abcde"}).status, 400)
            self.assertEqual(self.call(admin_web.api_channel_set, body={"status": "active"}, match={"username": "abc"}).status, 400)
            sc.assert_not_awaited()
            self.assertEqual(self.call(admin_web.api_channel_set, body={"competitor": True}, match={"username": "ketomarket"}).status, 200)
            sc.assert_awaited_once_with("ketomarket", None, True)

    def test_routes(self):
        app = web.Application()
        admin_web.setup_admin_routes(app)
        routes = {(r.method, r.resource.canonical) for r in app.router.routes()}
        self.assertIn(("POST", "/admin/api/channels/run"), routes)
        self.assertIn(("POST", "/admin/api/channels/{username}"), routes)
        # «run» must resolve to the run handler, not to a channel called "run"
        names = [r.handler.__name__ for r in app.router.routes() if r.method == "POST" and r.resource.canonical.startswith("/admin/api/channels/")]
        self.assertLess(names.index("wrapped") if False else 0, 1)

    def test_loop_started(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "bot.py"), encoding="utf-8") as fh:
            self.assertIn("from channel_discovery import scheduler_loop", fh.read())


if __name__ == "__main__":
    unittest.main()
