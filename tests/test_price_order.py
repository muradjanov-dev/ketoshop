"""Chegirmada avval asl narx, keyin chegirmali (price_order.py, egasi 2026-12-02)."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import price_order as po
import soft_tone

PRODUCTS = [{"name": "Steviya 2 kg", "price": 300000, "discount_percent": 50, "discount_until": None},
            {"name": "STEVIYA 5kg", "price": 750000, "discount_percent": 52, "discount_until": None},
            {"name": "Bodom uni 1000gr", "price": 170000, "discount_percent": 0, "discount_until": None},
            {"name": "Optom steviya", "price": 100000, "discount_percent": 50, "discount_until": None, "b2b_only": True}]
PAIRS = po.build_pairs(PRODUCTS)


class FixTest(unittest.TestCase):
    def test_replies_seen_live_get_the_old_price_first(self):
        for before, after in (
                ("Steviya 2 kg hozir 150 000 so'm, asl narxi 300 000 so'm edi, aksiya bilan tushgan 😊",
                 "Steviya 2 kg hozir 300 000 → 150 000 so'm, aksiya bilan tushgan 😊"),
                ("Steviya 2 kg hozir 50% chegirmada, bir qadoq narxi 150 000 so'm 😊",
                 "Steviya 2 kg hozir 50% chegirmada, bir qadoq narxi 300 000 → 150 000 so'm 😊"),
                ("Стевия 2 кг аксияда 150 000 сўм (300 000 эмас)", "Стевия 2 кг аксияда 300 000 → 150 000 сўм"),
                ("Стевия 2 кг ҳозир 150 000 сўм — аввал 300 000 сўм эди, яъни −50%. 5кг ҳам акцияда: 360 000 сўм (−52%).",
                 "Стевия 2 кг ҳозир 300 000 → 150 000 сўм, яъни −50%. 5кг ҳам акцияда: 750 000 → 360 000 сўм (−52%)."),
                ("• STEVIYA 5kg - 360000 so'm", "• STEVIYA 5kg - 750 000 → 360000 so'm")):
            self.assertEqual(po.fix(before, PAIRS), after)

    def test_right_order_other_products_and_bigger_numbers_stay(self):
        for text in ("Steviya 2 kg: 300 000 so'm emas, 150 000 so'm, −50% 🌿", "Steviya 2kg: <s>300 000</s> → <b>150 000 so'm</b>",
                     "Bodom uni 150 000 so'm turadi.", "Steviya 1 150 000 so'mlik buyurtma", "Steviya bor 😊", ""):
            self.assertEqual(po.fix(text, PAIRS), text)
        self.assertEqual(len(PAIRS), 2)                                  # optom (b2b) narxi tegilmaydi

    def test_every_ai_channel_goes_through_it(self):
        with patch.dict(po._cache, {"pairs": PAIRS}):
            self.assertIn("300 000 → 150 000", soft_tone.apply("Steviya 2 kg — 150 000 so'm 🌿"))
        self.assertEqual(po.fix("Steviya 2 kg — 150 000 so'm"), "Steviya 2 kg — 150 000 so'm")   # kesh bo'sh — tegmaydi

    def test_refresh_reads_the_live_catalog(self):
        import database
        with patch.object(database, "admin_list_products", AsyncMock(return_value=PRODUCTS)), patch.dict(po._cache, {}):
            asyncio.run(po.refresh())
            self.assertEqual([p["old"] for p in po._cache["pairs"]], [300000.0, 750000.0])


class TemplatesTest(unittest.TestCase):
    def test_ai_catalogs_and_rules_put_the_old_price_first(self):
        import ai_sales
        import comment_ai
        import ig_direct
        p = {"name": "Steviya 2 kg", "price": 300000, "discount_percent": 50, "discount_until": None}
        self.assertEqual(comment_ai.shown_price(p, "150 000"), "300 000 → 150 000")
        self.assertEqual(comment_ai.shown_price(dict(p, discount_percent=0), "300 000"), "300 000")
        for rules in (ai_sales._sales_rules(), comment_ai.RULES, ig_direct.rules()):
            self.assertIn("NARX TARTIBI", rules)
        self.assertNotIn("150 000 сўм (300 000 эмас)", comment_ai.RULES)

    def test_bot_and_site_templates(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()      # noqa: E731
        self.assertIn("price=(f\"<s>{int(product['price']):,}</s> → <b>", read("product_card.py"))
        self.assertIn("<s>{int(p['price']):,}</s> → ", read("handlers/search.py"))
        self.assertIn("<s>{_fmt(product['price'])}</s> → <b>", read("daily_interest.py"))
        self.assertIn("'<s>' + formatPrice(c.original_price) + '</s> → ' + som(c.price)", read("webapp/index.html"))


if __name__ == "__main__":
    unittest.main()
