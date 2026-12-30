"""Eng ko'p tanlangan mahsulot — kanalda qisqa poll (egasi, 2026-12-30)."""
import asyncio
import json
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import channel_cap
import database
import tanlov_poll as tp

TK = timezone(timedelta(hours=5))


def pool_with(rows):
    conn = MagicMock(fetch=AsyncMock(return_value=rows))
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return pool


class QuestionTest(unittest.TestCase):
    def test_big_number_first_and_the_question(self):
        q = tp.question("Steviya 40gr", 1240, 830)
        self.assertTrue(q.startswith("🔥 1 240 та!"))
        self.assertIn("Стевия 40гр", q)
        self.assertIn("Сиз ҳам Keto shop'нинг бу маҳсулотидан татиб кўрганмисиз?", q)
        self.assertLessEqual(len(q), 300)

    def test_long_name_still_fits(self):
        self.assertLessEqual(len(tp.question("Ж" * 400, 5000, 100)), 300)

    def test_days_every_two_alternating(self):
        import keto_fakt
        self.assertTrue(tp.is_day(date(2026, 12, 30)))
        self.assertFalse(tp.is_day(date(2026, 12, 31)))
        self.assertTrue(keto_fakt.is_fact_day(date(2026, 12, 30)))      # faktning o'rnini oladi
        self.assertEqual([tp.kind_of(date(2026, 12, 30) + timedelta(days=2 * i)) for i in range(4)],
                         ["pain", "tanlov", "pain", "tanlov"])

    def test_pain_polls_fit_telegram(self):
        for q, opts in tp.PAINS:
            self.assertLessEqual(len(q) + 60, 300)
            self.assertTrue(2 <= len(opts) <= 10)
            self.assertTrue(all(len(o) <= 100 for o in opts))
        self.assertNotEqual(tp.pain_for(date(2026, 12, 30))[0], tp.pain_for(date(2027, 1, 3))[0])


class TotalsTest(unittest.TestCase):
    def test_all_time_packs_and_orders_without_gifts(self):
        rows = [{"items": json.dumps([{"product_id": 1, "quantity": 3, "price": 10},
                                      {"product_id": 1, "quantity": 2, "price": 10},
                                      {"product_id": 2, "quantity": 9, "price": 0}])},
                {"items": [{"product_id": 1, "quantity": 1, "price": 10, "is_gift": True}]},
                {"items": [{"product_id": 1, "quantity": 4, "price": 10}]}]
        with patch.object(database, "pool", pool_with(rows)):
            out = asyncio.run(tp.totals([1, 2]))
        self.assertEqual(out, {1: (9.0, 2)})


class PostTest(unittest.TestCase):
    def run_post(self, top, counts, claim=True):
        bot = MagicMock(send_poll=AsyncMock())
        with patch.object(tp, "REQUIRED_CHANNEL_ID", -100), \
                patch.object(database, "get_channel_bestsellers", AsyncMock(return_value=top)), \
                patch.object(tp, "totals", AsyncMock(return_value=counts)), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=claim)), \
                patch.object(database, "release_release_notes", AsyncMock()), \
                patch.object(channel_cap, "claim", AsyncMock(return_value=True)):
            ok = asyncio.run(tp._tick(bot, datetime(2027, 1, 1, 15, 5, tzinfo=TK)))
        return ok, bot

    def test_sends_one_poll_with_button(self):
        ok, bot = self.run_post([{"id": 7, "name": "Kepak"}], {7: (2300.0, 900)})
        self.assertTrue(ok)
        args, kw = bot.send_poll.await_args
        self.assertEqual(args[0], -100)
        self.assertIn("2 300", args[1])
        self.assertEqual(len(args[2]), 4)
        self.assertTrue(kw["is_anonymous"])
        self.assertIn("t.me/", kw["reply_markup"].inline_keyboard[0][0].url)

    def test_small_numbers_are_skipped(self):
        ok, bot = self.run_post([{"id": 7, "name": "Kepak"}], {7: (2.0, 2)})
        self.assertFalse(ok)
        bot.send_poll.assert_not_called()

    def test_once_a_day(self):
        ok, bot = self.run_post([{"id": 7, "name": "Kepak"}], {7: (2300.0, 900)}, claim=False)
        self.assertFalse(ok)
        bot.send_poll.assert_not_called()

    def test_pain_day_sends_a_pain_poll(self):
        bot = MagicMock(send_poll=AsyncMock())
        with patch.object(tp, "REQUIRED_CHANNEL_ID", -100), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=True)), \
                patch.object(channel_cap, "claim", AsyncMock(return_value=True)):
            self.assertTrue(asyncio.run(tp._tick(bot, datetime(2026, 12, 30, 15, 0, tzinfo=TK))))
        args, kw = bot.send_poll.await_args
        self.assertIn("Кетода энг қийини", args[1])
        self.assertIsNone(kw["reply_markup"])

    def test_quiet_outside_hours(self):
        bot = MagicMock(send_poll=AsyncMock())
        with patch.object(tp, "REQUIRED_CHANNEL_ID", -100):
            self.assertFalse(asyncio.run(tp._tick(bot, datetime(2027, 1, 1, 9, 0, tzinfo=TK))))
            self.assertFalse(asyncio.run(tp._tick(bot, datetime(2027, 1, 2, 15, 0, tzinfo=TK))))


if __name__ == "__main__":
    unittest.main()
