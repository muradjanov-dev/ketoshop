"""Suhbat sotuvgacha yetsin — 2026-12-03 dagi ikki haqiqiy suhbatda ko'rilgan to'siqlar (egasi: "barcha suhbatlar
sotuvgacha yetishi kerak ... ai tomonidan tizim tomonidan hech qanday muammo bo'lmasin")."""
import os
import unittest
from types import SimpleNamespace as NS

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales
import price_order as po
import soft_tone

PAIRS = po.build_pairs([
    {"name": "Steviya 1000g", "price": 150000, "discount_percent": 30, "discount_until": None},
    {"name": "Steviya 2 kg", "price": 300000, "discount_percent": 50, "discount_until": None},
    {"name": "STEVIYA 5kg", "price": 750000, "discount_percent": 52, "discount_until": None}])


class PriceListTest(unittest.TestCase):
    def test_a_list_of_packs_keeps_each_line_right(self):
        reply = ("Steviya bizda bir necha hajmda bor:\n• Steviya 1000g - 150 000 → 105 000 so'm\n"
                 "• Steviya 2 kg - 150 000 so'm\n• STEVIYA 5kg - 360 000 so'm")
        out = po.fix(reply, PAIRS)
        self.assertIn("Steviya 1000g - 150 000 → 105 000 so'm", out)        # «300 000 → 150 000 → 105 000» edi
        self.assertIn("Steviya 2 kg - 300 000 → 150 000 so'm", out)
        self.assertIn("STEVIYA 5kg - 750 000 → 360 000 so'm", out)
        self.assertNotRegex(out, r"→ [\d ]+ →")
        self.assertEqual(po.fix(out, PAIRS), out)                           # ikkinchi marta o'zgarmaydi


class ScriptTest(unittest.TestCase):
    def test_short_cyrillic_message_gets_a_cyrillic_answer(self):
        for customer in ("200 мл", "400 гр", "Олма сиркаси"):
            out = soft_tone.same_script("Savatga qo'shdik 👍\n\nYana nima olamiz? 😊", customer)
            self.assertNotRegex(out, "[A-Za-z]", customer)
            self.assertIn("Саватга", out)

    def test_latin_customers_russian_and_links_stay(self):
        latin = "Savatga qo'shdik 👍 https://t.me/ketoshopbot"
        self.assertEqual(soft_tone.same_script(latin, "200 ml"), latin)
        self.assertEqual(soft_tone.same_script(latin, "Xa"), latin)
        self.assertEqual(soft_tone.same_script("Добавили в корзину 👍", "Олма сиркаси"), "Добавили в корзину 👍")
        self.assertEqual(soft_tone.same_script(latin, "Сколько стоит доставка в Ташкенте"), latin)
        self.assertIn("https://t.me/ketoshopbot", soft_tone.same_script(latin, "200 мл"))

    def test_code_fences_never_reach_the_customer(self):
        self.assertEqual(soft_tone.drop_fences("Саватга солдик 👍\n\nЯна нима оламиз? 😊\n\n```"),
                         "Саватга солдик 👍\n\nЯна нима оламиз? 😊")
        self.assertEqual(soft_tone.apply("Qo'shdik 👍\n```\n"), "Qo'shdik 👍")


class PinTest(unittest.TestCase):
    def test_rejected_location_is_not_put_on_the_card(self):
        for text in ("Notoʻgʻri", "Noto'g'ri", "нотўғри", "Yo'q, noto'g'ri", "Неправильно", "xato joy"):
            self.assertTrue(ai_sales.pin_rejected(text), text)
        for text in ("To'g'ri", "Yashnobod tumani Aviasozlar-2 53a", "ha", ""):
            self.assertFalse(ai_sales.pin_rejected(text), text)
        uid = 991
        ai_sales._session(uid)["location"] = (41.4, 69.4, "📍 Qizil Sharq")
        self.addCleanup(ai_sales._sessions.pop, uid, None)
        ai_sales._heard(NS(from_user=NS(id=uid), text="Notoʻgʻri"))
        self.assertNotIn("location", ai_sales._sessions[uid])
        self.assertIn("lokatsiya noto'g'ri", ai_sales._sessions[uid]["note"])

    def test_go_to_cart_words_are_in_the_rules(self):
        self.assertIn("'Savatga o't'", ai_sales._sales_rules())


if __name__ == "__main__":
    unittest.main()
