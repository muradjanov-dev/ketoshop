"""Kanal postlarida savdo so'zlari yo'q (egasi, 2026-12-02: "kanaldagi postlarda
botda sotib olish yoki sotib olish kabi so'zlarni ishlatma"; o'rniga «Sog'lom
mahsulotlar dunyosini kashf eting: link»). Hech narsa yuborilmaydi."""
import os
import unittest
from datetime import datetime

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiogram.methods import SendMessage, SendPhoto

import channel_features
import channel_link
import channel_posts
import channel_posts_content as content
import channel_signature
import channel_words as w
import gift_campaign
import keto_fakt
import product_of_day
import recipe_channel
from config import REQUIRED_CHANNEL_ID

INVITE = "Соғлом маҳсулотлар дунёсини кашф этинг"


class FindTest(unittest.TestCase):
    def test_selling_words_in_both_scripts_and_russian(self):
        for text in ("🛒 Ботда сотиб олиш", "сотиб олинг", "Харид қилинг", "Буюртма беринг", "саватга қўшинг",
                     "Botda sotib olish", "xarid qiling", "buyurtma bering", "savatga qo'shing", "savatga qoʻshing",
                     "Купить в боте", "Заказать", "оформите заказ"):
            self.assertTrue(w.find(text), text)
        for text in ("Соғлом маҳсулотлар дунёсини кашф этинг", "Дўконни очиш", "Kakao loviyasi pul vazifasini o'tagan",
                     "Buyurtma #5", "заказ №5 доставлен"):
            self.assertFalse(w.find(text), text)

    def test_clean_changes_only_the_words_of_a_link(self):
        text = 'Fakt: odamlar xarid qilishadi.\n\n👉 <b><a href="https://t.me/x?start=prod_1">🛒 Ботда сотиб олиш</a></b> 👈'
        with self.assertLogs("channel_words", "WARNING"):
            out = w.clean(text)
        self.assertIn(f'<a href="https://t.me/x?start=prod_1">🛍 {INVITE}</a>', out)
        self.assertIn("odamlar xarid qilishadi", out)                 # the sentence is only reported
        self.assertIn("Sog'lom", w.clean('<a href="u">Botda sotib olish</a>'))
        self.assertIn("Откройте", w.clean('<a href="u">Купить в боте</a>'))
        self.assertEqual(w.clean('<a href="u">Дўконни очиш</a>'), '<a href="u">Дўконни очиш</a>')
        self.assertIsNone(w.clean(None))

    def test_every_channel_post_is_cleaned_on_the_way_out(self):
        link = '<a href="https://t.me/x">🛒 Ботда сотиб олиш</a>'
        for method in (SendMessage(chat_id=REQUIRED_CHANNEL_ID, text="Post " + link),
                       SendPhoto(chat_id=REQUIRED_CHANNEL_ID, photo="x", caption="Post " + link)):
            out = channel_signature.sign_method(method)
            body = out.text if isinstance(out, SendMessage) else out.caption
            self.assertIn(INVITE, body)
            self.assertFalse(w.find(body))
        private = channel_signature.sign_method(SendMessage(chat_id=5, text="Post " + link))
        self.assertIn("Ботда сотиб олиш", private.text)              # buyers' own chats are not the channel


class PostsTest(unittest.TestCase):
    def test_product_and_shop_links(self):
        line = product_of_day.channel_link_line(7)
        self.assertIn(INVITE, line)
        self.assertFalse(w.find(line))
        self.assertEqual(keto_fakt.PRODUCT_LABEL, channel_link.INVITE)
        self.assertTrue(channel_link.FOOTER_HEAD.startswith(channel_link.INVITE))

    def test_the_post_libraries_say_no_selling_word(self):
        for slug in content.POSTS:
            body = "\n".join(line for line in content.POSTS[slug][1].strip().split("\n")
                             if not line.startswith((*channel_posts._SOURCE_FOOTER, "#")))
            text = channel_posts.finish(body, slug)
            self.assertFalse(w.find(text), slug)
        for fact in keto_fakt.FACTS:
            self.assertFalse(w.find(" ".join(str(x) for x in fact)), fact[0])
        for post in channel_features.POSTS:
            self.assertFalse(w.find(channel_features.post_text(post)), post[1])

    def test_recipe_ending_and_gift_announcement(self):
        for lang in ("uz_cyr", "ru"):
            self.assertFalse(w.find(recipe_channel.caption_cta(lang, "https://x")), lang)
        text = gift_campaign.extension_text("uz_cyr", datetime(2026, 12, 30), channel=True)
        self.assertIn(INVITE, text)
        self.assertFalse(w.find(text))


if __name__ == "__main__":
    unittest.main()
