"""💡 Kun maslahati (mahsulot tarixi, foydasi, stereotip) va har postdagi 😊 kayfiyat
qatori (egasi, 2026-12-04). Bazasiz, hech narsa yuborilmaydi."""
import asyncio
import os
import unittest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiogram.methods import SendMessage

import broadcast
import channel_signature
import channel_words
import kun_maslahati as km
import post_ask


def run(coro):
    return asyncio.run(coro)


class ContentTest(unittest.TestCase):
    def test_every_tip_has_all_parts_and_the_doctor_line(self):
        self.assertGreaterEqual(len(km.TIPS), 15)
        for tip in km.TIPS:
            for part in ("💡 **Kun maslahati:", "📜 **Tarixi.**", "💪 **Organizmga foydasi.**", "🤔 **Stereotip:**",
                         "✅ **Aslida:**", "🍽 **Qanday ishlatiladi:**", km.DOCTOR):
                self.assertIn(part, tip)
            self.assertLess(len(tip), 1500)
            self.assertEqual(channel_words.find(tip), [])
            for promise in ("davolaydi", "shifo beradi", "kasallikni yo'q", "qandni tushiradi"):
                self.assertNotIn(promise, tip.lower())
        self.assertEqual(len({i[0] for i in km.ITEMS}), len(km.ITEMS))


class SendTest(unittest.TestCase):
    def test_new_tips_go_first_then_the_old_queue_where_it_stopped(self):
        sent = []
        state = {"next_index": 40, "enabled": True, "last_sent_at": None, "last_warn_date": None}
        idx = {"k": 0}

        async def kun():
            return idx["k"]

        async def set_kun(n):
            idx["k"] = n

        async def to_all(bot, texts):
            sent.append(texts["uz"])
            return 3, 0
        with patch.object(broadcast, "_kun_index", kun), patch.object(broadcast, "_set_kun_index", set_kun), \
                patch.object(broadcast, "_broadcast_to_all", to_all), patch.object(broadcast, "_notify_admins", AsyncMock()), \
                patch.object(broadcast, "localized_tip", AsyncMock(side_effect=lambda raw, lang: raw)), \
                patch.object(broadcast.database, "get_broadcast_state", AsyncMock(return_value=state)), \
                patch.object(broadcast.database, "advance_broadcast", AsyncMock()) as advance:
            run(broadcast.send_next_tip(MagicMock()))
            self.assertIn("Kun maslahati: Bodom uni", sent[-1])
            advance.assert_awaited_with(40)                                # the old queue keeps its place
            idx["k"] = len(km.TIPS)
            run(broadcast.send_next_tip(MagicMock()))
            self.assertEqual(sent[-1], broadcast.TIPS[40])
            advance.assert_awaited_with(41)


class MoodTest(unittest.TestCase):
    def test_line_rotates_and_speaks_the_language(self):
        lines = {post_ask.mood_line("uz", date(2026, 12, d)) for d in range(1, 4)}
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(x.startswith("😊") for x in lines))
        self.assertIn("кайфият", post_ask.mood_line("uz_cyr"))
        self.assertIn("настроени", post_ask.mood_line("ru"))

    def test_on_every_channel_post_once(self):
        async def go(text):
            with patch.object(channel_signature, "REQUIRED_CHANNEL_ID", -1001), patch.object(post_ask._rng, "random", lambda: 0.9):
                return channel_signature.sign_method(await post_ask.add_line(SendMessage(chat_id=-1001, text=text))).text
        out = run(go("Fakt"))
        self.assertEqual(out.count("😊"), 1)
        self.assertNotIn("💬 Саволингиз", out)            # egasi, 2026-12-29: bu qator olib tashlandi
        self.assertEqual(run(go(out)).count("😊"), 1)

    def test_on_scheduled_messages_to_buyers_but_not_replies(self):
        async def go(text, scheduled, lang="ru"):
            with patch.object(post_ask, "_lang", AsyncMock(return_value=lang)):
                if scheduled:
                    post_ask.mark(55)
                return (await post_ask.add_line(SendMessage(chat_id=55, text=text))).text
        self.assertIn("настроени", run(go("Совет дня", True)))
        self.assertEqual(run(go("Заказ #5 принят", False)), "Заказ #5 принят")


if __name__ == "__main__":
    unittest.main()
