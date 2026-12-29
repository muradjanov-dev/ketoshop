"""🌿 Toza steviya katta hajm (egasi, 2026-12-29): 70 g × n = 1 kg narxi, ulgurji 130–150 $, telefon."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import toza_steviya as ts

PRODUCTS = [
    {"id": 1, "name": "Toza Steviya 20gr", "price": 75000, "quantity": 9},
    {"id": 2, "name": "Toza Steviya 40gr", "price": 135000, "quantity": 4},
    {"id": 3, "name": "Toza Steviya 70gr", "price": 220000, "quantity": 3},
    {"id": 4, "name": "Steviya 1000g", "price": 150000, "discount_percent": 30, "quantity": 50},
]


class TozaSteviyaTest(unittest.TestCase):
    def test_detects_pure_stevia_weight(self):
        self.assertEqual(ts.wanted_grams("Тоза стевия 1 кг борми нечи пул?"), 1000)
        self.assertEqual(ts.wanted_grams("toza steviya 500 gr kerak"), 500)
        self.assertIsNone(ts.wanted_grams("Steviya 1 kg bormi"))          # oddiy steviya — boshqa
        self.assertIsNone(ts.wanted_grams("toza steviya 40gr narxi"))     # kichik — oddiy savol

    def test_biggest_pack_times_n_and_bulk_price(self):
        text = ts.hint_for(PRODUCTS, "Тоза стевия 1 кг борми нечи пул?")
        self.assertIn("70 g × 15 ta = 1050 g", text)
        self.assertIn("15 × 220 000 = 3 300 000 so'm", text)
        self.assertIn("130–150 $", text)
        self.assertIn("+998", text)
        self.assertIn("BOSHQA mahsulot", text)
        self.assertIn("Omborda hozir 3 ta bor", text)

    def test_nothing_for_other_questions(self):
        self.assertEqual(ts.hint_for(PRODUCTS, "Salom, steviya 1000g bormi?"), "")
        with patch.object(database, "admin_list_products", AsyncMock(return_value=PRODUCTS)):
            self.assertIn("1050 g", asyncio.run(ts.hint("toza steviya 1kg")))
            self.assertEqual(asyncio.run(ts.hint("bodom uni 1kg")), "")


class TayyorJavobTest(unittest.TestCase):
    def test_500g_answer_has_the_math_and_phone(self):
        # Egasi skrinshoti: «500gr toza stevia nechpul, bo'ladi» — AI «yo'q, eng katta 40 g» deb to'xtagan edi.
        text = ts.answer_for(PRODUCTS, "500gr toza stevia nechpul, bo'ladi", "uz")
        self.assertIn("eng katta qadog'imiz 70 g", text)
        self.assertIn("70 g × 8 ta = 560 g", text)
        self.assertIn("jami 1 760 000 so'm", text)
        self.assertIn("130–150 $", text)
        self.assertIn("+998", text)
        self.assertNotIn("Steviya 1000", text)

    def test_inactive_70g_still_counts(self):
        products = PRODUCTS[:2] + [dict(PRODUCTS[2], is_active=0, quantity=0)]
        with patch.object(database, "admin_list_products", AsyncMock(return_value=products)) as m:
            text = asyncio.run(ts.answer("toza steviya 1 kg", "uz"))
        self.assertEqual(m.await_args.kwargs.get("include_inactive"), True)
        self.assertIn("70 g × 15 ta = 1050 g", text)
        self.assertIn("Omborda hozir 0 ta bor", text)

    def test_cyrillic_and_russian(self):
        self.assertIn("Тоза стевия", ts.answer_for(PRODUCTS, "Тоза стевия 1 кг борми нечи пул?", "uz_cyr").replace(
            "Тоза стевиянинг", "Тоза стевия"))
        self.assertIn("1050 г", ts.answer_for(PRODUCTS, "чистая стевия 1 кг", "ru"))

    def test_bot_reply_is_replaced(self):
        import ai_sales
        msg = type("M", (), {})()
        msg.text = "500gr toza stevia nechpul"
        msg.from_user = type("U", (), {"id": 5})()
        with patch.object(ai_sales, "_respond_model", AsyncMock(return_value="Toza steviya 500 g yo'q, eng katta 40 g.")), \
                patch.object(ai_sales, "_lang", AsyncMock(return_value="uz")), \
                patch.object(database, "admin_list_products", AsyncMock(return_value=PRODUCTS)):
            reply = asyncio.run(ai_sales._respond(None, msg, msg.text))
        self.assertIn("70 g × 8 ta = 560 g", reply)
        with patch.object(ai_sales, "_respond_model", AsyncMock(return_value="Salom!")):
            msg.text = "salom"
            self.assertEqual(asyncio.run(ai_sales._respond(None, msg, msg.text)), "Salom!")


if __name__ == "__main__":
    unittest.main()
