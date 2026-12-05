"""🌍 Tashqi signallar (egasi, 2026-12-06): manbalarni o'qish, saralash, AI bahosini
tozalash va admin endpointlar. Tarmoq, baza va AI'siz."""
import asyncio
import json
import os
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiohttp import web

import admin_web
import market_signals as ms

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>Shakar narxi oshdi</title><link>https://kun.uz/1</link><description>&lt;p&gt;Bozorda &lt;b&gt;shakar&lt;/b&gt;&lt;/p&gt;</description>
<pubDate>Fri, 05 Dec 2026 10:00:00 +0500</pubDate></item>
<item><title>Futbol</title><link>https://kun.uz/2</link><pubDate>Fri, 05 Dec 2026 11:00:00 +0500</pubDate></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">
<entry><title>Keto retsept</title><link rel="alternate" href="https://youtube.com/watch?v=1"/>
<published>2026-12-01T08:00:00+00:00</published><media:group><media:description>bodom uni bilan</media:description></media:group></entry>
</feed>"""

TG = """<div class="tgme_widget_message" data-post="kanal/10"><div class="tgme_widget_message_text js-message_text" dir="auto">Keto <b>non</b><br>retsepti</div>
<time datetime="2026-12-05T19:39:48+00:00"></time></div>
<div class="tgme_widget_message" data-post="kanal/11"><div class="tgme_widget_message_photo"></div><time datetime="2026-12-05T20:00:00+00:00"></time></div>"""


class ParseTest(unittest.TestCase):
    def test_rss_items_dates_and_clean_text(self):
        items = ms.parse_feed(RSS, "Kun.uz", "news")
        self.assertEqual([i["url"] for i in items], ["https://kun.uz/1", "https://kun.uz/2"])
        self.assertEqual(items[0]["body"], "Bozorda shakar")
        self.assertEqual(items[0]["published_at"], datetime(2026, 12, 5, 5, 0))  # stored as naive UTC

    def test_atom_youtube(self):
        items = ms.parse_feed(ATOM, "YouTube @x", "video")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://youtube.com/watch?v=1")
        self.assertEqual(items[0]["body"], "bodom uni bilan")

    def test_telegram_posts_without_text_are_skipped(self):
        items = ms.parse_telegram(TG, "kanal")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://t.me/kanal/10")
        self.assertEqual(items[0]["body"], "Keto non retsepti")
        self.assertEqual(items[0]["published_at"], datetime(2026, 12, 5, 19, 39, 48))

    def test_prefilter_only_our_topics(self):
        cfg = ms.settings()
        items = [{"title": "Şakar narxi kötarildi", "body": "", "law": False},                       # new alphabet → shakar
                 {"title": "Кето-диета помогла уменьшить жир в печени", "body": "", "law": False},
                 {"title": "Olimlar: shakar va fastfud diabet xavfini oshiradi", "body": "", "law": False},
                 {"title": "Dunyoga mashhur bloger Toshkentga keldi", "body": "", "law": False},        # owner's example
                 {"title": "Uylarni isitish mavsumi boshlandi", "body": "Qanday tayyorlanish kerak", "law": False},
                 {"title": "Benzin narxi oshdi", "body": "shakar ham", "law": False},                   # excluded topic in title
                 {"title": "Qanday qilib yaxshi dam olish mumkin", "body": "", "law": False},           # "qand" ≠ "qanday"
                 {"title": "Жаникулова Лобар Шакарбаевна диссертацияси", "body": "", "law": False},     # surname ≠ shakar
                 {"title": "Instagram ИИ-контент без маркировки", "body": "", "law": False},
                 {"title": "“Reklama toʻgʻrisida”gi qonunga oʻzgartirish", "body": "", "law": True},
                 {"title": "Soliq kodeksiga o'zgartish", "body": "", "law": True}]
        kept = [i["title"] for i in ms.prefilter(items, cfg)]
        self.assertEqual(kept, ["Şakar narxi kötarildi", "Кето-диета помогла уменьшить жир в печени",
                                "Olimlar: shakar va fastfud diabet xavfini oshiradi", "“Reklama toʻgʻrisida”gi qonunga oʻzgartirish"])

    def test_two_topic_words_in_body_are_enough(self):
        cfg = ms.settings()
        self.assertTrue(ms.is_on_topic("Yangi tadqiqot", "Shakarsiz ovqat va diabet bo'yicha", cfg))
        self.assertFalse(ms.is_on_topic("Yangi tadqiqot", "diabet haqida", cfg))

    def test_rules_name_irrelevant_examples(self):
        for w in ("benzin", "isitish", "bloger", "ZARARLARI", "relevant = false"):
            self.assertIn(w, ms.RULES)

    def test_every_configured_rss_and_query_is_sane(self):
        cfg = ms.settings()
        self.assertTrue(all(r["url"].startswith("https://") for r in cfg["rss"]))
        self.assertTrue(cfg["google_news"] and cfg["telegram"])
        self.assertLessEqual(cfg["daily_budget_usd"], 2)


class ScoreTest(unittest.TestCase):
    def test_scores_are_clamped_and_missing_answers_left_alone(self):
        batch = [{"id": 1, "title": "a"}, {"id": 2, "title": "b"}, {"id": 3, "title": "c"}]
        data = {"items": [
            {"i": 0, "relevant": True, "topic": "prices", "direction": -3, "strength": 2, "confidence": 0.8, "horizon_weeks": 99, "note": "n"},
            {"i": 2, "relevant": False, "topic": "nonsense", "direction": "x", "strength": None, "confidence": -1, "horizon_weeks": 0, "note": ""},
            {"i": 7, "relevant": True},
        ]}
        out = ms.apply_scores(batch, data)
        self.assertEqual([o["id"] for o in out], [1, 3])
        self.assertEqual((out[0]["direction"], out[0]["strength"], out[0]["horizon_weeks"]), (-1.0, 1.0, 26))
        self.assertEqual((out[1]["topic"], out[1]["direction"], out[1]["confidence"], out[1]["horizon_weeks"]), ("other", 0.0, 0.0, 1))
        self.assertEqual(ms.apply_scores(batch, None), [])

    def test_schema_matches_topics(self):
        props = ms.SCHEMA["properties"]["items"]["items"]
        self.assertEqual(props["properties"]["topic"]["enum"], ms.TOPICS)
        self.assertEqual(set(props["required"]), set(props["properties"]))
        self.assertTrue(set(ms.TOPICS) <= set(ms.TOPIC_UZ))

    def test_budget_counts_only_this_module(self):
        rows = [{"model": "gpt-5.4-mini · signallar", "cost_usd": 0.2}, {"model": "gpt-5.4-mini", "cost_usd": 5.0}]
        with patch.object(ms.database, "get_ai_usage_today", AsyncMock(return_value=rows)):
            self.assertAlmostEqual(asyncio.run(ms.spent_today()), 0.2)


class SourceInputTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(ms.normalize_source("telegram", "https://t.me/s/keto_uz"), "keto_uz")
        self.assertEqual(ms.normalize_source("telegram", "@keto_uz"), "keto_uz")
        self.assertEqual(ms.normalize_source("youtube", "https://www.youtube.com/@ketochef"), "@ketochef")
        self.assertEqual(ms.normalize_source("google", " keto Toshkent "), "keto Toshkent")
        for kind, value in (("telegram", "a b"), ("rss", "ftp://x"), ("youtube", "x y"), ("google", "a"), ("instagram", "x")):
            with self.assertRaises(ValueError, msg=(kind, value)):
                ms.normalize_source(kind, value)


class EndpointTest(unittest.TestCase):
    def call(self, handler, authed=True, body=None, match=None):
        class Req:
            match_info = match or {}

            async def json(self):
                if body is None:
                    raise ValueError("no body")
                return body
        with patch.object(admin_web, "ADMIN_WEB_PASSWORD", "secret"), \
             patch.object(admin_web, "_authed", lambda request: authed):
            return asyncio.run(handler(Req()))

    def test_all_need_the_admin_password(self):
        for h in (admin_web.api_market_signal_status, admin_web.api_market_signals_run,
                  admin_web.api_market_source_add, admin_web.api_market_source_delete):
            self.assertEqual(self.call(h, authed=False).status, 401, h.__name__)

    def test_status_is_validated(self):
        with patch.object(ms, "set_status", AsyncMock(return_value=True)) as st:
            self.assertEqual(self.call(admin_web.api_market_signal_status, body={"status": "boom"}, match={"id": "5"}).status, 400)
            st.assert_not_awaited()
            resp = self.call(admin_web.api_market_signal_status, body={"status": "accepted"}, match={"id": "5"})
            self.assertEqual(resp.status, 200)
            st.assert_awaited_once_with(5, "accepted")

    def test_bad_source_gets_uzbek_error(self):
        resp = self.call(admin_web.api_market_source_add, body={"kind": "telegram", "value": "a b"})
        self.assertEqual(resp.status, 400)
        self.assertIn("Telegram", json.loads(resp.body)["error"])

    def test_run_starts_in_background(self):
        with patch.object(ms, "start_background", return_value=True):
            body = json.loads(self.call(admin_web.api_market_signals_run).body)
        self.assertEqual((body["started"], body["busy"]), (True, False))

    def test_routes_registered(self):
        app = web.Application()
        admin_web.setup_admin_routes(app)
        routes = {(r.method, r.resource.canonical) for r in app.router.routes()}
        for path in ("/admin/api/market-signals/run", "/admin/api/market-signals/sources",
                     "/admin/api/market-signals/sources/{id}/delete", "/admin/api/market-signals/{id}"):
            self.assertIn(("POST", path), routes)

    def test_history_carries_signals(self):
        with patch.object(admin_web.database, "get_weekly_sales", AsyncMock(return_value={"weeks": []})), \
             patch.object(ms, "for_forecast", AsyncMock(return_value={"signals": [{"id": 1}]})):
            body = json.loads(self.call(admin_web.api_forecast_history).body)
        self.assertEqual(body["signals"]["signals"], [{"id": 1}])
        self.assertIn("signals", body["config"])


class ScheduleTest(unittest.TestCase):
    def test_loop_is_started_by_the_bot(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "bot.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("from market_signals import scheduler_loop", src)


if __name__ == "__main__":
    unittest.main()
