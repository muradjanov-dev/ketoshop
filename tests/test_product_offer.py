"""Mahsulot so'ralganda narx bilan taklif (egasi, 2026-12-08: «Selnozernovoy muka» — AI retsept berdi)."""
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import product_offer as po

PRODUCTS = [{"name": "Kepakli bug'doy uni"}, {"name": "Kepakli bug'doy uni 500g «Кудесница»"},
            {"name": "Javdar uni 1kg"}, {"name": "Eritritol 1000gr"}, {"name": "Un"}]
RECIPE_REPLY = ("Kepakli bug'doy unidan non yaxshi chiqadi, unga ozgina javdar uni qo'shsangiz ham bo'ladi 😊\n"
                "• Kepakli bug'doy uni - 150 g\n• Javdar uni - 250 g\n1. Solodni damlang…")


class OfferTest(unittest.TestCase):
    def test_the_real_case_is_caught(self):
        names = po.unpriced(RECIPE_REPLY, "Selnozernovoy muka", PRODUCTS)
        self.assertIn("Kepakli bug'doy uni", names)
        self.assertIn("Javdar uni 1kg", names)
        self.assertNotIn("Eritritol 1000gr", names)
        self.assertIn("narxi bilan", po.fix_text(names))

    def test_no_fix_when_priced_or_recipe_asked_or_long(self):
        priced = RECIPE_REPLY + "\n• Kepakli bug'doy uni — 10 000 so'm"
        self.assertEqual(po.unpriced(priced, "Selnozernovoy muka", PRODUCTS), [])
        self.assertEqual(po.unpriced(RECIPE_REPLY, "kepakli undan non retsepti bering", PRODUCTS), [])
        self.assertEqual(po.unpriced(RECIPE_REPLY, "как испечь хлеб из цельнозерновой муки", PRODUCTS), [])
        self.assertEqual(po.unpriced(RECIPE_REPLY, "x" * 120, PRODUCTS), [])
        self.assertEqual(po.unpriced("Salom! Nima kerak edi?", "salom", PRODUCTS), [])

    def test_rule_and_guard_are_wired(self):
        import ai_sales
        self.assertIn("MAHSULOT SO'RALSA — TAKLIF", ai_sales._sales_rules())
        src = open(ai_sales.__file__, encoding="utf-8").read()
        self.assertIn('"offer" not in corrected', src)
        self.assertIn("not product_offer_skip(done)", src)
        self.assertTrue(ai_sales.product_offer_skip({"savatga_qoshish"}))
        self.assertTrue(ai_sales.product_offer_skip({"buyurtma_holati"}))
        self.assertFalse(ai_sales.product_offer_skip({"mahsulot_haqida"}))


if __name__ == "__main__":
    unittest.main()
