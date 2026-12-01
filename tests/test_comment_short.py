"""Izohga qisqa javob (comment_short.py, egasi 2026-12-01)."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import comment_ai
import comment_short as s


class TrimTest(unittest.TestCase):
    def test_simple_comments_seen_live(self):
        for text, category, before, after in (
                ("бодом унини нархи канча?", "narx",
                 "Ассалому алайкум 🌿 Бодом уни бизда 200 гр — 43 000 сўм, 500 гр — 87 000 сўм, 1000 гр — 170 000 сўм. "
                 "Хоҳласангиз, пп ва кето рецептларни Телеграмда «ketoshop_uz» деб қидириб, «Рецептлар» бўлимидан ҳам оласиз.",
                 "Ассалому алайкум! Бодом уни бизда 200 гр — 43 000 сўм, 500 гр — 87 000 сўм, 1000 гр — 170 000 сўм."),
                ("Псилиум", "mavjudlik",
                 "Салом! Ҳа, псиллиум бизда бор: шелуха ва уни варианти ҳам бор 🌿 Кичик миқдорда ишлатиб бошлаш қулай — "
                 "ичимликка ёки хамирга қўшса бўлади.",
                 None),
                ("Кепакли ун ларингиз неч пул", "narx",
                 "Ассалому алайкум! Кепакли буғдой уни 10 000 сўм, «Кепак» эса 10 000 сўм. Хамирга озроқ псиллиум қўшсангиз, "
                 "тузилиши яхшироқ чиқади 🌿",
                 "Ассалому алайкум! Кепакли буғдой уни 10 000 сўм, «Кепак» эса 10 000 сўм."),
                ("Кепак Уни борми?кг нечпул", "mavjudlik",
                 "Ассалому алайкум, бор ✅ Кепак. — 10 000 сўм. Хоҳласангиз, соғлом маҳсулотларимизнинг катта ассортименти "
                 "Telegram ботимиз ва сайтимизда ҳам бор.",
                 "Ассалому алайкум! Бор ✅ Кепак. — 10 000 сўм."),
                ("Жавоб учун рахмат", "rahmat",
                 "Ва алайкум ассалом, раҳмат сизга 🙂 Сайтимизда фойдали ПП ва кето ретсептлар ҳам бор — бепул, Телеграмда "
                 "«ketoshop_uz» деб қидириб, кўрсангиз бўлади.", None),
                ("Ok", "boshqa", "Tushunarli 🌿 Steviya va eritritolni tarkibiga qarab tanlasangiz bo'ladi.", "😊🌿"),
                ("Бу стевиями узи", "boshqa", "Ассалому алайкум! Ҳа, бу СТЕВИЯ 2 кг 😊", "Ассалому алайкум! Бу СТЕВИЯ 2 кг 😊")):
            out = s.trim(text, before, category)
            if after is not None:
                self.assertEqual(out, after)
            self.assertLessEqual(len(out), len(before))

    def test_order_path_stays_when_there_is_no_price(self):
        path = ("Ассалому алайкум! Нархлари билан барча маҳсулотларимиз бор. Телеграмда «ketoshop_uz» деб қидирсангиз чиқади, "
                "ёки Директга ёзсангиз ҳаволасини юборамиз 🌿")
        self.assertIn("ketoshop_uz", s.trim("Узумдаям борми сотувда?", path, "mavjudlik"))

    def test_complex_answers_untouched(self):
        long = ("Тушунамиз, шекердан воз кечиш осон эмас, шунинг учун стевияни оз-оздан бошлаган яхши. Шифокор билан "
                "маслаҳатлашсангиз ҳам бўлади. Кўп солинса таъми аччиқлашади.")
        self.assertEqual(s.trim("Сахарни оширмасми", long, "salomatlik"), long)
        self.assertEqual(s.trim("Yoqmadi", long, "shikoyat"), long)
        self.assertIn("аччиқлашади", s.trim("Буни қандай ишлатилади", long, "boshqa"))

    def test_certificates_are_never_invented(self):
        reply = "Тушунамиз, сифат биз учун ҳам муҳим. Бу маҳсулотлар сертификатли партиялардан келади."
        self.assertEqual(s.without_certificates(reply, "manzil"), "Тушунамиз, сифат биз учун ҳам муҳим.")
        self.assertEqual(s.without_certificates(reply, "Halol sertifikat bor"), reply)


class WiringTest(unittest.TestCase):
    def test_draft_is_trimmed(self):
        draft = comment_ai.Draft("narx", "Assalomu alaykum! Kepak 10 000 so'm. Xamirga ozroq psillium qo'shsangiz, tuzilishi "
                                         "ancha yaxshi chiqadi va non yumshoq bo'ladi 🌿", True, "m", "")
        with patch.object(comment_ai, "_draft", AsyncMock(return_value=draft)):
            out = asyncio.run(comment_ai.draft({"text": "Kepak nechpul"}, {}))
        self.assertEqual(out.reply, "Assalomu alaykum! Kepak 10 000 so'm.")


if __name__ == "__main__":
    unittest.main()
