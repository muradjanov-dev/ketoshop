import unittest

import targets


class DeliveryMixTest(unittest.TestCase):
    def test_mix_lines(self):
        mix = [{"method": "self", "orders": 6, "customers": 5, "sum": 1200000},
               {"method": "bts", "orders": 3, "customers": 3, "sum": 900000},
               {"method": "pickup", "orders": 1, "customers": 1, "sum": 100000}]
        lines = targets.mix_lines("T", mix)
        self.assertEqual(lines[0], "T")
        self.assertIn("🚚 Kuryer — 6 ta (5 mijoz) · 1 200 000 so'm · 60%", lines[1])
        self.assertIn("📦 BTS — 3 ta", lines[2])
        self.assertIn("🏪 Olib ketish", lines[3])
        self.assertEqual(targets.mix_lines("T", []), [])
