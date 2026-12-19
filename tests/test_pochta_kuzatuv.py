import unittest
from datetime import datetime, timedelta

import pochta_kuzatuv as pk


class PochtaTest(unittest.TestCase):
    def test_clean_track(self):
        self.assertEqual(pk.clean_track(" ab 123456 uz "), "AB 123456 UZ")
        self.assertEqual(pk.clean_track("RR123456789UZ"), "RR123456789UZ")
        self.assertIsNone(pk.clean_track("salom"))
        self.assertIsNone(pk.clean_track("12"))
        self.assertIsNone(pk.clean_track("<b>123456</b>"))

    def test_texts_all_langs(self):
        row = {"order_id": 1500, "method": "bts", "track": "AB1234", "asks": 0,
               "shipped_at": datetime.utcnow() - timedelta(days=3)}
        for lang in ("uz", "ru", "uz_cyr"):
            self.assertIn("AB1234", pk.track_text(1500, "bts", "AB1234", lang))
            self.assertIn("bts.uz", pk.track_text(1500, "bts", "AB1234", lang))
            self.assertNotIn("http", pk.track_text(1500, "emu", "AB1234", lang))
            t = pk.ask_text(row, lang)
            self.assertIn("#1500", t)
            self.assertIn("AB1234", t)
            t2 = pk.ask_text({**row, "asks": 1, "track": None}, lang)
            self.assertIn("#1500", t2)
            kb = pk.ask_keyboard(1500, lang)
            self.assertEqual([r[0].callback_data for r in kb.inline_keyboard],
                             ["pkz:got:1500", "pkz:not:1500", "pkz:nonews:1500"])

    def test_line(self):
        row = {"order_id": 7, "method": "uzpost", "track": "X<1", "customer_name": "A&B",
               "last_answer": "not", "shipped_at": datetime.utcnow() - timedelta(days=8)}
        s = pk.line(row)
        self.assertIn("8 kun", s)
        self.assertIn("A&amp;B", s)
        self.assertIn("X&lt;1", s)
        self.assertIn("hali olmagan", s)
