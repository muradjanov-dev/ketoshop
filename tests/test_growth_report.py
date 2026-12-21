import unittest
from datetime import date, datetime

import growth_report


class GrowthTests(unittest.TestCase):
    def test_text(self):
        data = {"months": [
            {"m": date(2026, 1, 1), "orders": 31, "revenue": 31_000_000, "buyers": 25},
            {"m": date(2026, 12, 1), "orders": 210, "revenue": 105_000_000, "buyers": 150}],
            "users": {date(2026, 12, 1): 400},
            "last30": {"orders": 300, "revenue": 150_000_000, "buyers": 200}}
        t = growth_report.text_for(data, datetime(2026, 12, 21, 12))
        self.assertIn("Yanvar", t)
        self.assertIn("Dekabr</b> (shu kungacha)", t)
        self.assertIn("5.0 karra</b> (+400%)", t)       # 1 mln/kun → 5 mln/kun
        self.assertIn("buyurtmalar <b>10.0 karra", t)   # 1 → 10 per day (Dekabr)
        self.assertIn("136 000 000 so'm", t)
        self.assertIn("+400 yangi foydalanuvchi", t)

    def test_who(self):
        self.assertEqual(growth_report._who("Abdurrahmon", None, None), "Abdurrahman aka")
        self.assertEqual(growth_report._who("Abduraxmon", "aka", None), "Abdurrahman aka")
        self.assertEqual(growth_report._who("Nodirbek", "Murodjonov", None), "Nodirbek")
        self.assertIsNone(growth_report._who("Sanjar", None, "sanjar1"))

    def test_no_data(self):
        self.assertIn("savdo yo'q", growth_report.text_for({"months": [], "users": {}, "last30": {}},
                                                          datetime(2026, 12, 21)))


if __name__ == "__main__":
    unittest.main()
