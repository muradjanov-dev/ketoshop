"""📣 Oylik savat — kanal progrevi (egasi, 2026-12-18: "kanalda ham progrev qilish kerak").
Nothing is sent; the bot and the database are mocks."""
import asyncio
import os
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import oylik_kanal as k
import oylik_progrev


class PlanTest(unittest.TestCase):
    def test_every_two_days_then_stops(self):
        n = len(k.posts())
        self.assertEqual(n, len(oylik_progrev.ANGLES) + 1)
        self.assertEqual(k.due_step(k.START), 0)
        self.assertIsNone(k.due_step(k.START + timedelta(days=1)))
        self.assertEqual(k.due_step(k.START + timedelta(days=2)), 1)
        self.assertIsNone(k.due_step(k.START - timedelta(days=2)))

    def test_fewer_posts_from_slow_date(self):
        # 18, 20, 22, 24, 26.12 — 0..4 chiqdi; 27.12 dan har 6 kunda bitta: 02.01 → 5, 08.01 → 6 ...
        n = len(k.posts())
        self.assertEqual(k.due_step(date(2026, 12, 26)), 4)
        steps = {}
        day = k.SLOW_FROM
        while day < k.SLOW_FROM + timedelta(days=80):
            st = k.due_step(day)
            if st is not None:
                steps[day] = st
            day += timedelta(days=1)
        self.assertEqual(sorted(steps.values()), list(range(5, n)))
        self.assertEqual(steps.get(date(2027, 1, 2)), 5)
        gaps = sorted(steps)
        self.assertTrue(all((b - a).days == k.SLOW_EVERY for a, b in zip(gaps, gaps[1:])))

    def test_intro_tells_the_real_terms(self):
        intro = k.posts()[0]
        for need in ("300 000", "400 000", "1 000 000", "Toshkent", "−5%"):
            self.assertIn(need, intro)
        for text in k.posts():
            self.assertNotIn("{", text)
            self.assertIn("#oylik_savat", text)

    def test_button_opens_the_bot(self):
        url = k.keyboard().inline_keyboard[0][0].url
        self.assertTrue(url.endswith("?start=oylik_savat"), url)

    def test_channel_text_is_cyrillic(self):
        self.assertNotIn("Oylik savat", k.to_channel(k.posts()[0]))


class TickTest(unittest.TestCase):
    def _run(self, now, claim=True, cap=True):
        bot = MagicMock()
        bot.send_message = AsyncMock()
        import channel_cap
        with patch.object(k, "ENABLED_BY_ENV", True), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=claim)), \
                patch.object(database, "release_release_notes", AsyncMock()) as rel, \
                patch.object(oylik_progrev, "is_enabled", AsyncMock(return_value=True)), \
                patch.object(channel_cap, "claim", AsyncMock(return_value=cap)):
            ok = asyncio.run(k.tick(bot, now))
        return ok, bot.send_message, rel

    def test_off_by_default_since_30_december(self):
        # Egasi, 2026-12-30: "oylik savat haqida post chiqmasin".
        self.assertFalse(k.ENABLED_BY_ENV)
        bot = MagicMock(); bot.send_message = AsyncMock()
        day = datetime.combine(date(2027, 1, 2), datetime.min.time()).replace(hour=14, tzinfo=k.TZ)
        self.assertFalse(asyncio.run(k.tick(bot, day)))
        bot.send_message.assert_not_called()

    def test_posts_on_its_day_in_hours(self):
        day = datetime.combine(k.START + timedelta(days=2), datetime.min.time()).replace(hour=14, tzinfo=k.TZ)
        ok, send, _ = self._run(day)
        self.assertTrue(ok)
        self.assertEqual(send.await_count, 1)

    def test_quiet_off_day_night_and_full_channel(self):
        day = datetime.combine(k.START + timedelta(days=1), datetime.min.time()).replace(hour=14, tzinfo=k.TZ)
        self.assertFalse(self._run(day)[0])
        night = datetime.combine(k.START, datetime.min.time()).replace(hour=22, tzinfo=k.TZ)
        self.assertFalse(self._run(night)[0])
        full = datetime.combine(k.START, datetime.min.time()).replace(hour=14, tzinfo=k.TZ)
        ok, send, rel = self._run(full, cap=False)
        self.assertFalse(ok)
        send.assert_not_awaited()
        rel.assert_awaited()                     # the key comes back: tried again later today


if __name__ == "__main__":
    unittest.main()
