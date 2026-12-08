"""Uzun tavsif: admin saytida 10 000 belgigacha, kanalda 5000+ tavsifning asosiy
qismi yig'iladigan iqtibosda (egasi, 2026-12-08). Haqiqiy xabar yuborilmaydi."""
import asyncio
import os
import re
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")
os.environ.setdefault("ADMIN_WEB_PASSWORD", "test")

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import SendMessage, SendPhoto
from aiogram.types import Message

import admin_web
import channel_signature
import long_description as ld
import post_ask
import product_card
import product_of_day
from tg_safety import strip_markup

ROOT = Path(__file__).parent.parent


def long_text(n_paras=40):
    return "\n\n".join(f"{i}-band. Bodom uni & kokos <yog'i> haqida 🌰 batafsil gap. " * 4 for i in range(n_paras))


class SplitTest(unittest.TestCase):
    def test_short_text_is_not_folded(self):
        self.assertFalse(ld.needs_fold("a" * 5000))
        self.assertTrue(ld.needs_fold("a" * 5001))
        self.assertTrue(ld.needs_fold("🌰" * 2501))                 # counted as Telegram does
        self.assertEqual(ld.split_lead("Qisqa."), ("Qisqa.", ""))

    def test_lead_ends_at_a_paragraph_and_nothing_is_lost(self):
        text = "Birinchi band.\n\n" + "x " * 400
        lead, rest = ld.split_lead(text, 100)
        self.assertEqual(lead, "Birinchi band.")
        self.assertEqual(rest, ("x " * 400).strip())

    def test_one_long_paragraph_is_cut_at_a_sentence(self):
        text = "Bu jumla. " * 100
        lead, rest = ld.split_lead(text, 55)
        self.assertTrue(lead.endswith("jumla. …") or lead.endswith("jumla. …".strip()), lead)
        self.assertEqual(re.sub(r"\s+", " ", lead[:-2] + " " + rest).strip(), text.strip())

    def test_folded_messages_fit_telegram_and_keep_every_character(self):
        rest = long_text()
        msgs = ld.folded_messages(rest, "uz_cyr")
        self.assertGreater(len(msgs), 1)
        for i, m in enumerate(msgs):
            self.assertLessEqual(ld.tg_len(strip_markup(m)), 4096)
            self.assertIn("<blockquote expandable>", m)
            self.assertEqual(m.startswith("📖"), i == 0)               # the header only once
        self.assertIn("&lt;yog'i&gt;", msgs[0])                       # buyer text is escaped
        quoted = [strip_markup(re.search(r"<blockquote expandable>(.*)</blockquote>", m, re.S).group(1))
                  for m in msgs]
        self.assertEqual(re.sub(r"\s+", "", "".join(quoted)), re.sub(r"\s+", "", rest))


class PlainPostsTest(unittest.TestCase):
    def test_no_signature_or_ask_line_on_the_folded_rest(self):
        with patch.object(channel_signature, "REQUIRED_CHANNEL_ID", -100), \
                patch("config.BOT_USERNAME", "ketoshopbot", create=True):
            m = SendMessage(chat_id=-100, text="<blockquote expandable>x</blockquote>")
            self.assertIn(channel_signature._MARK, channel_signature.sign_method(m).text)
            with channel_signature.plain_posts():
                self.assertEqual(channel_signature.sign_method(m).text, m.text)
                self.assertEqual(asyncio.run(post_ask.add_line(m)).text, m.text)
            self.assertFalse(channel_signature.is_plain())


class Session(BaseSession):
    def __init__(self):
        super().__init__()
        self.requests = []

    async def close(self):
        pass

    async def stream_content(self, *a, **k):
        raise AssertionError("no downloads")
        yield

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)
        field, limit = ("caption", 1024) if isinstance(method, SendPhoto) else ("text", 4096)
        text = getattr(method, field, None) or ""
        if len(strip_markup(text).encode("utf-16-le")) // 2 > limit:
            raise AssertionError("message is too long")
        return Message.model_validate({"message_id": len(self.requests), "date": 0,
                                       "chat": {"id": -100, "type": "channel"}}, context={"bot": bot})


class ChannelPostTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.session = Session()
        self.bot = Bot("1:test", session=self.session)
        self.bot.session.middleware(post_ask.PostAskMiddleware())
        self.bot.session.middleware(channel_signature.ChannelSignatureMiddleware())
        for p in (
            patch.object(product_of_day, "REQUIRED_CHANNEL_ID", -100),
            patch.object(channel_signature, "REQUIRED_CHANNEL_ID", -100),
            patch("config.BOT_USERNAME", "ketoshopbot", create=True),
            patch("channel_cap.claim", AsyncMock(return_value=True)),
            patch("channel_voice.rewrite", AsyncMock(side_effect=lambda text, *a, **k: text)),
            patch.object(product_of_day, "with_price", AsyncMock(side_effect=lambda c, p: c)),
            patch.object(product_of_day, "_extra", return_value=None),
            patch.object(product_of_day, "channel_link_line", return_value="🔗 havola"),
            patch.object(product_card, "get_product_rating", AsyncMock(return_value=(0, 0))),
            patch.object(product_card, "WEBAPP_URL", "https://keto.example", create=True),
            patch("gamification.is_enabled", AsyncMock(return_value=False)),
            patch("bot_discount.reminder", AsyncMock(return_value=None)),
            patch("gift_campaign.card_line", AsyncMock(return_value=None)),
            patch("promotions.get_active", AsyncMock(return_value=None)),
            patch("bot_discount.display_price", AsyncMock(return_value=None)),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addAsyncCleanup(self.bot.session.close)

    def product(self, desc):
        return {"id": 7, "name": "Bodom uni", "name_ru": "Миндальная мука", "description": desc,
                "description_ru": None, "price": 150000., "quantity": 5., "unit": "kg", "category": "un",
                "discount_percent": 0, "discount_until": None, "is_active": 1, "photo_id": None,
                "image_url": "/img/7"}

    async def test_long_description_folds_under_the_card(self):
        desc = long_text(40)
        self.assertTrue(ld.needs_fold(desc))
        self.assertTrue(await product_of_day.post_to_channel(self.bot, self.product(desc)))
        sent = self.session.requests
        photo, folded = sent[0], [m for m in sent[1:] if "<blockquote expandable>" in (m.text or "")]
        self.assertIsInstance(photo, SendPhoto)
        card_text = photo.caption or sent[1].text
        self.assertIn("0-", strip_markup(card_text))                         # the beginning on the card (Cyrillic)
        self.assertNotIn("39-", strip_markup(card_text))                     # the bulk is not
        self.assertGreaterEqual(len(folded), 2)
        self.assertTrue(all(m.reply_parameters.message_id == 1 for m in folded))
        self.assertIn("39-", folded[-1].text)
        signed = [m for m in sent if channel_signature._MARK in ((getattr(m, "caption", None) or "")
                                                                + (getattr(m, "text", None) or ""))]
        self.assertEqual(len(signed), 1)                                     # one signature for the post
        self.assertFalse(any(post_ask._MARK_CHANNEL in (m.text or "") for m in folded))

    async def test_ordinary_description_is_posted_as_before(self):
        self.assertTrue(await product_of_day.post_to_channel(self.bot, self.product("Qisqa tavsif.")))
        self.assertFalse(any("blockquote" in (getattr(m, "text", None) or "") for m in self.session.requests))


class AdminLimitTest(unittest.TestCase):
    def test_ten_thousand_in_form_and_server(self):
        self.assertEqual(admin_web.DESCRIPTION_MAX, 10_000)
        self.assertEqual(len(admin_web._clean_str("a" * 9999, admin_web.DESCRIPTION_MAX)), 9999)
        src = (ROOT / "admin_web.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r'description(_ru)?"\]?\)?, 2000\)')
        page = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r'<textarea name="description(?:_ru)?" rows="4" maxlength="10000"', page)), 3)
        self.assertIn("function descCount(t)", page)


if __name__ == "__main__":
    unittest.main()
