"""Katta qadoqlar qoldig'i kg'da (stock_units.py): kiritish kg → qadoq, ko'rinish qadoq → kg, bir martalik o'tkazish."""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ.setdefault("BOT_TOKEN", "123456:CI-TOKEN")

import stock_units as su  # noqa: E402

STEVIYA5 = {"name": "Steviya 5kg", "unit": "kg"}


class UnitsTest(unittest.TestCase):
    def test_only_packs_bigger_than_one_kilo(self):
        self.assertEqual(su.kg_per_pack("Steviya 5kg", "kg"), 5.0)
        self.assertEqual(su.kg_per_pack("Kokos yog'i 3 l", "liter"), 3.0)
        self.assertEqual(su.kg_per_pack("Steviya 5 кг", "dona"), 5.0)
        for name, unit in (("Eritritol 1000gr", "kg"), ("Bodom uni 500gr", "kg"), ("Eritritol 1kg", "kg"),
                           ("Kungaboqar urug'i", "kg"), ("Shokolad", "dona"), ("", None)):
            self.assertIsNone(su.kg_per_pack(name, unit), name)

    def test_round_trip(self):
        self.assertAlmostEqual(su.from_kg(684, STEVIYA5), 136.8)
        self.assertAlmostEqual(su.to_kg(136.8, STEVIYA5), 684)
        # bitta qadoq sotilsa (qadoq soni −1) — 5 kg kamayadi
        self.assertAlmostEqual(su.to_kg(136.8 - 1, STEVIYA5), 679)
        small = {"name": "Bodom uni 500gr", "unit": "kg"}
        self.assertEqual(su.from_kg(20, small), 20)
        self.assertEqual(su.to_kg(20, small), 20)

    def test_text(self):
        self.assertEqual(su.stock_text({**STEVIYA5, "quantity": 136.8}), "684 kg (136 qadoq)")
        self.assertEqual(su.stock_text({**STEVIYA5, "quantity": 1}, "ru"), "5 кг (1 уп.)")
        self.assertIsNone(su.stock_text({"name": "Eritritol 1000gr", "unit": "kg", "quantity": 3983}))


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *e):
        return False


class FakeConn:
    def __init__(self, products):
        self.products = products
        self.keys = set()

    def transaction(self):
        return _Tx()

    async def fetchval(self, sql, key):
        if key in self.keys:
            return None
        self.keys.add(key)
        return key

    async def fetch(self, sql):
        return [dict(p) for p in self.products]

    async def execute(self, sql, qty, pid):
        for p in self.products:
            if p["id"] == pid:
                p["quantity"] = qty


class MigrationTest(unittest.TestCase):
    def test_converts_big_packs_once(self):
        conn = FakeConn([
            {"id": 1, "name": "Steviya 5kg", "unit": "kg", "quantity": 684.0},
            {"id": 2, "name": "Eritritol 1000gr", "unit": "kg", "quantity": 3983.0},
            {"id": 3, "name": "Bodom uni 500gr", "unit": "kg", "quantity": 20.0},
            {"id": 4, "name": "Steviya 5kg (eski)", "unit": "kg", "quantity": 0.0},
        ])
        changed = asyncio.run(su.migrate(conn))
        self.assertEqual(changed, [("Steviya 5kg", 684.0, 136.8)])
        self.assertEqual([p["quantity"] for p in conn.products], [136.8, 3983.0, 20.0, 0.0])
        self.assertEqual(asyncio.run(su.migrate(conn)), [])            # ikkinchi marta bo'linmaydi
        self.assertEqual(conn.products[0]["quantity"], 136.8)


class WiringTest(unittest.TestCase):
    def test_inputs_and_displays_use_kg(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()
        self.assertIn("stock_units.migrate(", read("bot.py"))
        aw = read("admin_web.py")
        self.assertEqual(aw.count("stock_units.from_kg("), 3)           # yaratish, tahrirlash, bonus
        self.assertIn('p["quantity_kg"]', aw)
        self.assertIn("p.kg_per_pack", read("webapp/admin.html"))
        seller = read("handlers/seller.py")
        self.assertEqual(seller.count("stock_units.from_kg("), 2)       # bot: qo'shish, tahrirlash
        self.assertIn("stock_units.stock_text(", read("stock_alerts.py"))

    def test_alert_shows_kg(self):
        import stock_alerts
        self.assertEqual(stock_alerts._left({**STEVIYA5, "quantity": 3}, "uz"), "15 kg (3 qadoq)")


if __name__ == "__main__":
    unittest.main()
