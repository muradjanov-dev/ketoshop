"""Kechki savollar (owner, 2026-11-30). Nothing is sent."""
import asyncio
import os
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiogram.methods import SendMessage

import channel_cap
import channel_posts as cp
import channel_questions as cq
import channel_signature
import database
import post_ask

CH = -1001


class TextTest(unittest.TestCase):
    def test_ten_days_in_the_caps_window(self):
        days = sorted(cq.QUESTIONS)
        self.assertEqual(days, [date(2026, 12, 1) + timedelta(days=i) for i in range(10)])
        self.assertEqual(days[-1], channel_cap.UNTIL)
        self.assertIn("Бизни қаердан туриб кузатиб боряпсиз?", cq.QUESTIONS[date(2026, 12, 4)])

    def test_only_the_signature_is_added(self):
        for text in cq.QUESTIONS.values():
            async def go():
                with patch.object(channel_signature, "REQUIRED_CHANNEL_ID", CH):
                    return channel_signature.sign_method(await post_ask.add_line(SendMessage(chat_id=CH, text=text))).text
            self.assertEqual(asyncio.run(go()), text + "\n\n" + post_ask.mood_line("uz_cyr") + "\n\n"     # 😊 since 2026-12-04
                             + channel_signature.SHARE + "\n" + channel_signature.SIGNATURE)


class TickTest(unittest.TestCase):
    def tick(self, now, send=None, last=None):
        bot = MagicMock(send_message=send or AsyncMock(return_value=MagicMock(message_id=9)))
        advance, normal, claim, release = AsyncMock(), AsyncMock(return_value=None), AsyncMock(return_value=True), AsyncMock()
        state = {"enabled": True, "last_sent_date": last, "position": 33, "cycle": 0}
        with patch.object(cp, "_now_tk", return_value=now), patch.object(cp, "REQUIRED_CHANNEL_ID", CH), \
                patch.object(cp, "ADMIN_IDS", []), patch.object(cp, "send_today", normal), \
                patch.object(database, "get_channel_post_state", AsyncMock(return_value=state)), \
                patch.object(database, "advance_channel_post", advance), \
                patch.object(channel_cap, "claim", claim), patch.object(channel_cap, "release", release):
            asyncio.run(cp._tick(bot))
        return bot, advance, normal, claim, release

    def test_question_replaces_the_post_and_the_queue_stays(self):
        bot, advance, normal, *_ = self.tick(datetime(2026, 12, 4, 19, 47))
        self.assertEqual(bot.send_message.await_args.args, (CH, cq.QUESTIONS[date(2026, 12, 4)]))
        normal.assert_not_awaited()
        slug, pos, cycle, mid, new_pos, new_cycle, day = advance.await_args.args
        self.assertEqual((pos, new_pos, mid, day), (33, 33, 9, date(2026, 12, 4)))

    def test_once_a_day_and_not_before_the_hour(self):
        for kw in ({"now": datetime(2026, 12, 4, 19, 46)}, {"now": datetime(2026, 12, 4, 20), "last": date(2026, 12, 4)}):
            bot, *_ = self.tick(**kw)
            bot.send_message.assert_not_awaited()

    def test_a_failed_send_gives_the_place_back(self):
        _, advance, _, _, release = self.tick(datetime(2026, 12, 4, 19, 47), send=AsyncMock(side_effect=RuntimeError("net")))
        advance.assert_not_awaited()
        release.assert_awaited_once_with("kontent")

    def test_after_the_tenth_day_the_content_goes_on(self):
        _, _, normal, *_ = self.tick(datetime(2026, 12, 11, 19, 47))
        normal.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
