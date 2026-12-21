"""Egasi, 2026-12-21: «steviya 25 kg qadoqdagisi necha pul» — qadoqlarni qo'shib narx, katta hajmda raqam."""
import asyncio
import unittest
from unittest import mock

import ai_sales
import customer_notice

PACKS = [{"id": 173, "name": "STEVIYA 5kg", "unit": "dona", "quantity": 10, "price": 360000.0},
         {"id": 174, "name": "STEVIYA 2kg", "unit": "dona", "quantity": 10, "price": 160000.0}]


class KattaHajmTests(unittest.TestCase):
    def test_bigger_than_biggest_pack_counts_packs_and_gives_phone(self):
        note = ai_sales._big_volume_note(PACKS, 25000)
        self.assertIn("tayyor qadoq YO'Q", note)
        self.assertIn("KATTA HAJM", note)
        self.assertIn(ai_sales.SUPPORT_PHONES, note)

    def test_small_order_no_note(self):
        self.assertEqual(ai_sales._big_volume_note(PACKS, 2000), "")

    def test_short_stock_is_named(self):
        packs = [{**PACKS[0], "quantity": 2}]
        note = ai_sales._big_volume_note(packs, 25000)
        self.assertIn("2 dona bor, 5 kerak", note)
        self.assertIn("KATTA HAJM", note)

    def test_tool_output_has_combination_and_total(self):
        product = {**PACKS[0], "is_active": True, "discount_percent": None, "discount_until": None}
        with mock.patch.object(ai_sales.database, "get_product", mock.AsyncMock(return_value=product)), \
             mock.patch.object(ai_sales.database, "get_all_products_paginated",
                               mock.AsyncMock(return_value=([product], 1))):
            out = asyncio.run(ai_sales._tool_pack_options({"mahsulot_id": 173, "miqdor": 25, "birlik": "kg"}))
        self.assertIn("× 5 dona", out)
        self.assertIn("1 800 000", out)
        self.assertIn("KATTA HAJM", out)

    def test_focus_hint_for_kg(self):
        self.assertIn("qadoq_tanlash", ai_sales.message_focus_hint("steviya 25 kg qadoqdagisi neçpul"))

    def test_customer_notice(self):
        key, uid, text = customer_notice.NOTICES[-1]
        self.assertEqual(uid, 8795793674)
        self.assertIn("1 800 000", text)
        self.assertIn(customer_notice.SUPPORT_PHONES, text)
        self.assertIn("opa", text)


if __name__ == "__main__":
    unittest.main()
