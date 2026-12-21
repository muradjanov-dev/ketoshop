import unittest

import lost_demand


class LostDemandTests(unittest.TestCase):
    def test_estimate_and_text(self):
        out = [{"id": 1, "name": "Uy kuvi saryog'i 800gr", "price": 150000, "cost_price": 110000},
               {"id": 2, "name": "Olma sirkasi 500ml", "price": 30000, "cost_price": 0},
               {"id": 3, "name": "Hech kim kutmaydi", "price": 10000, "cost_price": 5000}]
        waiting = {1: 5, 2: 5}
        s30 = {1: {"qty": 20, "orders": 10, "revenue": 3_000_000, "cost": 2_200_000, "profit": 800_000,
                   "per_day": 0.7, "cost_known": True}}
        rows = lost_demand.estimate_rows(out, waiting, s30, {})
        self.assertEqual([r["id"] for r in rows], [1, 2])
        self.assertEqual(rows[0]["packs"], 2.0)
        self.assertEqual(rows[0]["revenue"], 5 * 2 * 150000)
        self.assertEqual(rows[0]["profit"], 5 * 2 * 40000)
        self.assertIsNone(rows[1]["profit"])
        text = lost_demand.text_for(rows)
        self.assertIn("1 500 000 so'm", text)
        self.assertIn("Jami: <b>~1 650 000 so'm</b>", text)
        self.assertIn("tannarx yo'q", text)
        self.assertIn("har kuni", text)

    def test_in_night_list(self):
        import stock_alerts
        prods = [{"id": 1, "name": "Uy kuvi saryog'i 800gr", "quantity": 0, "unit": "dona", "low_stock_threshold": None}]
        rows = [{"id": 1, "name": "x", "waiting": 5, "packs": 1.0, "price": 150000, "revenue": 750000,
                 "profit": 200000, "per_day_revenue": 0, "per_day_profit": 0}]
        text = stock_alerts.summary_text(prods, {1: 5}, rows)
        self.assertIn("🔔 <b>5 kishi kutyapti</b> · 150 000 × 5 = <b>750 000 so'm</b>", text)
        self.assertIn("💰 <b>Umumiy: 750 000 so'm</b>", text)
        self.assertIn("<b>~750 000 so'm</b> savdo va <b>~200 000 so'm</b> foyda", text)
        self.assertNotIn("💰", stock_alerts.summary_text(prods, {1: 5}))

    def test_empty(self):
        self.assertEqual(lost_demand.text_for([]), "")


if __name__ == "__main__":
    unittest.main()
