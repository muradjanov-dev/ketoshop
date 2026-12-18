import unittest

import order_1500_gift as g


class TextsTest(unittest.TestCase):
    def test_customer_texts_show_gift_and_options_separately(self):
        for lang in ("uz", "ru", "uz_cyr"):
            t = g.customer_text(1500, lang)
            self.assertIn("100 000", t)
            self.assertIn("#1500", t)
            self.assertIn("🎁", t)
            self.assertIn("✨", t)
            self.assertLess(t.index("🎁"), t.index("✨"))

    def test_channel_text_has_cta_and_rate(self):
        t = g.channel_text(1512)
        self.assertIn("1 Keto = 1 so'm", t)
        self.assertIn("#1512", t)
        self.assertIn("start=keto1500", g.channel_keyboard().inline_keyboard[0][0].url)

    def test_admin_card(self):
        from datetime import datetime
        cands = [{"id": 1512, "user_id": 5, "customer_name": "A<b>", "total": 300000, "status": "delivered",
                  "created_at": datetime(2026, 12, 1, 10, 0), "source": "bot", "why": "x"},
                 {"id": 1500, "user_id": None, "customer_name": None, "total": 0, "status": "delivered",
                  "created_at": datetime(2026, 11, 1, 10, 0), "source": "manual", "why": "y"}]
        text, kb = g.admin_card(cands)
        self.assertIn("A&lt;b&gt;", text)
        self.assertIn("⚠️", text)
        self.assertEqual([r[0].callback_data for r in kb.inline_keyboard], ["o1500:give:1512"])
