"""How channel posts end, and the price in the product post (owner, 2026-11-30).
Nothing is sent."""
import asyncio
import datetime
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ["CHANNEL_CAP"] = "0"          # the 2-a-day limit has its own tests
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiogram.methods import SendMessage

import bot_discount
import channel_posts
import channel_posts_content as content
import channel_signature
import channel_voice
import post_ask
import product_card
import product_of_day

CHANNEL = -1001
ENDING = ("🛍 Соғлом маҳсулотлар дунёсини кашф этинг:\n"
          "https://t.me/ketoshopbot/shop\n\n"
          "📞 Мурожаат учун: +998993641343\n\n"
          "💚 @ketoshop_uz — Сизнинг Кето дўконингиз")


def run(coro):
    return asyncio.run(coro)


def through_middlewares(text):
    async def go():
        with patch.object(channel_signature, "REQUIRED_CHANNEL_ID", CHANNEL):
            m = await post_ask.add_line(SendMessage(chat_id=CHANNEL, text=text))
            return channel_signature.sign_method(m).text
    return run(go())


class EndingTest(unittest.TestCase):
    def test_every_post_ends_the_same_with_one_shop_link(self):
        for slug in content.ORDER:
            text = through_middlewares(channel_posts.finish(channel_posts.build_text(slug), slug))
            self.assertTrue(text.endswith(ENDING), slug)
            self.assertEqual(text.count("t.me/ketoshopbot/shop"), 1, slug)
            self.assertEqual(text.count("Сизнинг Кето дўконингиз"), 1, slug)
            self.assertEqual(text.count("Мурожаат учун"), 1, slug)
            self.assertNotIn("Дўконни очиш", text)
            self.assertEqual(text.count("💬 Саволингиз бўлса, @ketoshopbot"), 1, slug)
            self.assertLess(text.index("💬 Саволингиз бўлса"), text.index("🛍 Соғлом"))

    def test_the_text_and_hashtag_stay(self):
        text = channel_posts.finish(channel_posts.build_text("mif-1"), "mif-1")
        self.assertIn("Кето — углеводни анча камайтириб", text)
        self.assertIn("#МифВаҲақиқат\n\n🛍", text)

    def test_the_ai_never_sees_the_ending_and_the_sent_post_has_it(self):
        bot = MagicMock(send_message=AsyncMock(return_value=MagicMock(message_id=5)))
        rewrite = AsyncMock(return_value="Янги матн")
        with patch.object(channel_voice, "rewrite", rewrite), \
                patch.object(channel_posts, "REQUIRED_CHANNEL_ID", CHANNEL), \
                patch.object(bot_discount, "channel_footer", AsyncMock(return_value="\n\nЧегирма\n👉 @x")):
            self.assertEqual(run(channel_posts.post_to_channel(bot, "mif-1")), 5)
        self.assertNotIn("Мурожаат", rewrite.await_args.args[0])
        self.assertNotIn("t.me", rewrite.await_args.args[0])
        sent = bot.send_message.await_args.args[1]
        self.assertTrue(sent.startswith("Янги матн\n\nЧегирма"))
        self.assertTrue(sent.endswith(ENDING))

    def test_ask_line_is_short_and_once_on_other_posts(self):
        self.assertLess(len(post_ask.channel_line()), 60)
        text = through_middlewares("Кето факт")
        self.assertTrue(text.startswith("Кето факт\n\n😊 "))                 # the mood line first (2026-12-04)
        self.assertIn("\n\n💬 Саволингиз бўлса", text)
        self.assertTrue(text.endswith("Сизнинг Кето дўконингиз"))


class PriceTest(unittest.TestCase):
    P = {"id": 46, "name": "Oq zig'ir uni 500gr", "price": 30000, "discount_percent": 0, "discount_until": None}

    def priced(self, caption, **kw):
        with patch.object(bot_discount, "display_price", AsyncMock(return_value=None)):
            return run(product_of_day.with_price(caption, dict(self.P, **kw)))

    def test_dropped_price_is_put_back(self):
        out = self.priced("📦 Оқ зиғир уни 500гр\n\n🎁 +150 Кето")
        self.assertTrue(out.endswith("💰 Нархи: <b>30 000 сўм</b>"))

    def test_kept_price_is_not_repeated(self):
        for said in ("нархи <b>30 000</b> сўм", "30000 сўм", "💰 Нархи: 30 000 сўм"):
            self.assertEqual(self.priced(said), said)

    def test_a_promise_or_a_longer_number_is_not_the_price(self):
        self.assertIn("💰 Нархи: <b>400 000 сўм</b>", self.priced("400 000 сўмдан совға", price=400000))
        self.assertIn("💰 Нархи", self.priced("130 000 сўм"))

    def test_discount_shows_both(self):
        out = self.priced("Матн", discount_percent=15)
        self.assertIn("💰 Нархи: <s>30 000</s> → <b>25 500 сўм</b> (−15%)", out)

    def test_bot_price_wins(self):
        with patch.object(bot_discount, "display_price", AsyncMock(return_value=27000)):
            out = run(product_of_day.with_price("Матн", dict(self.P)))
        self.assertIn("<b>27 000 сўм</b> (−10%)", out)

    def test_channel_post_has_the_price_after_the_rewrite(self):
        sent = AsyncMock()
        with patch.object(product_of_day, "REQUIRED_CHANNEL_ID", CHANNEL), \
                patch.object(product_card, "build_caption", AsyncMock(return_value="шаблон")), \
                patch.object(channel_voice, "rewrite", AsyncMock(return_value="қисқа матн")), \
                patch.object(product_card, "send_product_message", sent), \
                patch.object(bot_discount, "display_price", AsyncMock(return_value=None)), \
                patch("gamification.is_enabled", AsyncMock(return_value=False)), \
                patch("product_ideas.recipe_block", MagicMock(return_value=None)):
            self.assertTrue(run(product_of_day.post_to_channel(MagicMock(), dict(self.P), datetime.date(2026, 10, 16))))   # not winter
        caption = sent.await_args.args[3]
        self.assertIn("қисқа матн\n\n💰 Нархи: <b>30 000 сўм</b>\n\n👉", caption)


if __name__ == "__main__":
    unittest.main()
