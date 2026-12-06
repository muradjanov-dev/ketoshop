"""Izohlar AI sikli (2026-12-07): o'z javobimizga AI yozmaydi, bloklangan javob AI siz qayta yuboriladi,
soatlik AI chegarasi. Tarmoqsiz va bazasiz."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import meta_comments as mc


class OwnTest(unittest.TestCase):
    def test_authorless_ig_reply_is_ours(self):
        ident = {"ig_id": "999", "ig_username": "ketoshop_uz"}
        self.assertTrue(mc.is_own({"platform": "ig", "from_id": None, "username": None, "text": "Arzimaydi 🌿"}, ident))
        self.assertTrue(mc.is_own({"platform": "ig", "from_id": "999", "username": None}, ident))
        self.assertFalse(mc.is_own({"platform": "ig", "from_id": "123", "username": "ali"}, ident))
        self.assertFalse(mc.is_own({"platform": "ig", "from_id": None, "username": "ali"}, ident))

    def test_listing_drops_our_authorless_replies(self):
        data = {"data": [{"id": "1", "text": "Narxi qancha?", "username": "ali", "from": {"id": "123"},
                          "replies": {"data": [{"id": "2", "text": "Arzimaydi 🌿"}]}}]}
        out = mc.comments_from_listing({"platform": "ig", "object": "m1"}, data, {"ig_id": "999"})
        self.assertEqual([c["comment_id"] for c, _ in out], ["1"])
        self.assertEqual(out[0][1], "Arzimaydi 🌿")          # bizning javob sifatida tanildi


class LoopTest(unittest.TestCase):
    def setUp(self):
        mc._drafted.clear()
        self.addCleanup(mc._drafted.clear)

    def test_blocked_send_keeps_the_draft(self):
        src = open(mc.__file__, encoding="utf-8").read()
        block = src.split("if guarded(e):", 1)[1].split("return", 1)[0]
        self.assertNotIn("ai_confident=None", block)           # AI qayta chaqirilmaydi

    def test_resend_uses_no_ai(self):
        rows = [{"id": 1, "comment_id": "c1"}, {"id": 2, "comment_id": "c2"}]
        send = AsyncMock()
        with patch.object(database, "list_meta_comments_ready", AsyncMock(return_value=rows)), \
             patch.object(mc, "auto_send", send):
            self.assertEqual(asyncio.run(mc.resend_ready(None)), 2)
        self.assertEqual([c.args[1] for c in send.await_args_list], [1, 2])

    def test_hourly_draft_budget(self):
        self.assertEqual(mc.draft_budget_left(1000.0), mc.DRAFTS_PER_HOUR)
        mc._drafted.extend([1000.0] * mc.DRAFTS_PER_HOUR)
        self.assertEqual(mc.draft_budget_left(1001.0), 0)
        self.assertEqual(mc.draft_budget_left(1000.0 + 3601), mc.DRAFTS_PER_HOUR)   # bir soatdan keyin

    def test_catch_up_stops_at_the_budget(self):
        mc._drafted.extend([__import__("time").time()] * mc.DRAFTS_PER_HOUR)
        rows = [{"id": i, "comment_id": f"c{i}", "from_id": str(i), "media_id": "m", "text": f"t{i}"} for i in range(3)]
        route = AsyncMock(return_value="auto")
        with patch("ig_guard.writable", AsyncMock(return_value=True)), \
             patch.object(mc, "resend_ready", AsyncMock(return_value=0)), \
             patch.object(database, "list_meta_comments_unchecked", AsyncMock(side_effect=[rows, []])), \
             patch.object(mc, "route", route):
            stats = asyncio.run(mc.catch_up(None))
        route.assert_not_awaited()
        self.assertEqual(stats["budget"], 3)


if __name__ == "__main__":
    unittest.main()
