"""📦 Zaxira — prognozga asoslangan buyurtma tavsiyasi (decision_intel.stock_alert_lines, kategoriya bo'yicha yetkazib
kelish muddati) va 08:00 xabaridagi blok. Bazasiz, hech narsa yuborilmaydi."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ.setdefault("BOT_TOKEN", "123456:CI-TOKEN")

import decision_intel as di  # noqa: E402


def row(name, stock, rate, p_out, cover, order_qty, rev_day, below=False, lead=7, src="taxmin", unit="piece"):
    return {"id": hash(name) % 1000, "name": name, "unit": unit, "stock": stock, "rate": rate, "p_out": p_out,
            "cover": cover, "order_qty": order_qty, "rev_day": rev_day, "below_rop": below, "lead": lead, "lead_src": src}


class LinesTest(unittest.TestCase):
    def test_need_out_and_noise(self):
        inv = {"review_days": 14, "rows": [
            row("Himalay tuz 1000gr", 7, 1.07, .5, 6.5, 23, 30_000, True, unit="kg"),
            row("Zaytun yog'i 5 l", 1, .04, .25, 28, 1, 12_000, True),          # 28 kunga yetadi — shovqin
            row("Olma sirkasi 500ml", 1, .09, .18, 11, 3, 6_000, True),
            row("Tabiiy GHEE 1000ml", 0, .33, 1.0, 0, 10, 44_000, unit="liter"),
            row("Arzimas", 0, .001, 1.0, 0, 1, 300),                             # kuniga 300 so'm — ko'rsatilmaydi
            row("Sekin", 9, .1, .01, 90, 0, 1_000),
        ]}
        text = "\n".join(di.stock_alert_lines(inv))
        self.assertIn("Himalay tuz 1000gr — 7 ta qoldi", text)
        self.assertIn("<b>23 ta</b>", text)
        self.assertIn("Olma sirkasi", text)
        self.assertNotIn("Zaytun", text)
        self.assertIn("Tabiiy GHEE 1000ml — tugagan, kuniga ~44 000 so'm", text)
        self.assertNotIn("Arzimas", text)
        self.assertNotIn("Sekin", text)
        self.assertIn("taxminiy (7 kun)", text)

    def test_no_footnote_when_lead_known(self):
        inv = {"review_days": 14, "rows": [row("A 1kg", 2, 1, .6, 2, 5, 5_000, True, lead=3, src="admin", unit="kg")]}
        text = "\n".join(di.stock_alert_lines(inv))
        self.assertIn("yetkazib kelish 3 kun,", text)
        self.assertNotIn("taxminiy", text)
        self.assertEqual(di.stock_alert_lines({"rows": []}), [])


class LeadTimeTest(unittest.TestCase):
    def _inv(self, overrides, spells=None):
        products = {1: {"name": "Bodom uni 1000gr", "quantity": 4, "cost_price": 100, "price": 150, "unit": "kg",
                        "is_active": 1, "b2b_only": False, "category": "keto_flour"}}
        daily = {1: [1, 0, 2, 1, 0, 1, 1] * 8}
        return di.inventory(products, daily, {}, spells or {}, {"lead_time_days": 7}, 0, lead_overrides=overrides)["rows"][0]

    def test_admin_lead_beats_guess_history_beats_admin(self):
        self.assertEqual((self._inv(None)["lead"], self._inv(None)["lead_src"]), (7, "taxmin"))
        r = self._inv({"keto_flour": 3})
        self.assertEqual((r["lead"], r["lead_src"]), (3, "admin"))
        r = self._inv({"keto_flour": 3}, {1: [10, 12]})
        self.assertEqual((r["lead"], r["lead_src"]), (11, "ombor tarixi"))
        self.assertLess(self._inv({"keto_flour": 3})["rop"], self._inv({"keto_flour": 14})["rop"])


class ReportTest(unittest.TestCase):
    def test_block_and_no_duplicate_risks(self):
        import forecast_report as fr
        rep = {"ready": False, "stock_lines": ["🛒 X — 1 ta qoldi"]}
        di_res = {"risks": {"risks": [{"title": "X: 7 kunda tugashi mumkin", "action": "buyurtma", "priority": "yuqori", "key": "stock:1"},
                                      {"title": "Sotuv pasaymoqda", "action": "tekshiring", "priority": "yuqori", "key": "sales"}]}}
        adv = fr.advice(rep, di_res)
        self.assertFalse(any("tugashi mumkin" in a for a in adv))
        self.assertTrue(any("Sotuv pasaymoqda" in a for a in adv))
        self.assertTrue(any("tugashi mumkin" in a for a in fr.advice({"ready": False}, di_res)))   # blok yo'q — risk qoladi

    def test_wired(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()  # noqa: E731
        self.assertIn("decision_intel.stock_alert_lines(di.get(\"inventory\")", read("forecast_report.py"))
        self.assertIn('"/admin/api/bi/lead-time", api_bi_lead_time', read("admin_web.py"))
        self.assertIn("pzLtSave", read("webapp/prognoz.js"))


if __name__ == "__main__":
    unittest.main()
