"""«Bepul xarid qilish» = referal dasturi (egasi, 2026-12-08): AI hamma joyda bilsin, raqamlar haqiqiy qoidadan."""
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import referral_program as rp


class ReferralRuleTest(unittest.TestCase):
    def test_numbers_come_from_the_program(self):
        rule = rp.ai_rule()
        self.assertIn(f"{rp.CASHBACK_PERCENT}%", rule)
        self.assertIn(f"{rp.WELCOME_KETO} Keto", rule)
        self.assertIn("BIRINCHI marta", rule)
        self.assertIn("ADASHTIRMA", rule)
        self.assertIn("pochta", rule)                  # yetkazish bepulmi — bu emas
        self.assertIn("@ketoshopbot", rp.ai_rule(instagram=True))

    def test_every_ai_knows_it(self):
        import ai_sales
        import comment_ai
        import ig_direct
        for text in (ai_sales._sales_rules(), ig_direct.rules(), comment_ai.RULES):
            self.assertIn("«BEPUL XARID QILISH» — BU REFERAL DASTURIMIZ", text)


if __name__ == "__main__":
    unittest.main()
