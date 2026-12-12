"""🎁 Sovg'a kampaniyasi sozlamalari (gift_campaign.py, egasi 2026-12-11): admin o'zgartiradi, standart — eski
qiymatlar. Bazasiz, hech narsa yuborilmaydi."""
import asyncio
import os
import unittest
from datetime import date, datetime
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database  # noqa: E402
import gift_campaign as g  # noqa: E402
import retention  # noqa: E402

STEVIA = {"id": 124, "name": "Steviya 1000g", "quantity": 86.0, "unit": "kg", "photo_id": None, "is_active": 1}
ERIT = {"id": 7, "name": "Eritritol 100gr", "quantity": 40.0, "unit": "dona", "photo_id": None, "is_active": 1}
ROW = {"announced_at": datetime(2026, 9, 17, 4), "ends_at": datetime(2026, 12, 30, 18, 59), "ended_notified_at": None}
LINES = [{"price": 150_000, "quantity": 1}]


def run(coro):
    return asyncio.run(coro)


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.saved = dict(g._cfg)
        g._cfg.clear()
        g._product_cache = (0.0, None)
        self.addCleanup(lambda: (g._cfg.clear(), g._cfg.update(self.saved), setattr(g, "_product_cache", (0.0, None))))
        for p in (patch.object(g, "_state", AsyncMock(return_value=ROW)), patch.object(g, "paused", lambda: False),
                  patch.object(retention, "active_offer", AsyncMock(return_value=None)),
                  patch.object(database, "find_products_by_name_fragment", AsyncMock(return_value=[STEVIA])),
                  patch.object(database, "get_product", AsyncMock(side_effect=lambda pid: {7: ERIT, 124: STEVIA}.get(pid)))):
            p.start()
            self.addCleanup(p.stop)

    def test_defaults_are_the_old_constants(self):
        self.assertEqual((g.min_order(), g.gift_kg(), g.gift_value(), g.gift_name("uz"), g.gift_name("ru")),
                         (g.MIN_ORDER, g.GIFT_KG, g.GIFT_VALUE, g.GIFT_NAME["uz"], g.GIFT_NAME["ru"]))
        self.assertEqual(run(g.gift_lines(5, LINES)), [])                  # 150 000 < 200 000
        line = run(g.gift_lines(5, [{"price": 250_000, "quantity": 1}]))[0]
        self.assertEqual((line["product_id"], line["stock_quantity"], line["bonus_value"]), (124, 0.1, 25_000))

    def test_admin_changes_apply(self):
        g._cfg.update(product_id=7, kg=1, name_uz="Eritritol 100 gr", name_ru="Эритрит 100 г", value=15_000, min_order=100_000)
        line = run(g.gift_lines(5, LINES))[0]
        self.assertEqual((line["product_id"], line["stock_quantity"], line["bonus_value"], line["name"], line["name_ru"]),
                         (7, 1.0, 15_000, "Eritritol 100 gr", "Эритрит 100 г"))
        self.assertIn("100 000", run(g.card_line("uz")))
        self.assertIn("Eritritol 100gr dan", run(g.ai_line()))

    def test_switched_off(self):
        g._cfg.update(enabled=False)
        self.assertFalse(run(g.is_active()))
        self.assertEqual(run(g.gift_lines(5, [{"price": 300_000, "quantity": 1}])), [])
        self.assertEqual(run(g.card_line("uz")), "")

    def test_clean(self):
        today = date(2026, 12, 12)
        data, ends = g.clean_settings({"enabled": True, "product_id": "7", "kg": "0,2", "value": "20 000", "min_order": "150000",
                                       "name_uz": " Sovg'a ", "ends_on": "2027-01-15"}, today)
        self.assertEqual((data["product_id"], data["kg"], data["value"], data["min_order"], data["name_uz"]),
                         (7, 0.2, 20_000, 150_000, "Sovg'a"))
        self.assertEqual(data["name_ru"], g.GIFT_NAME["ru"])               # bo'sh — standart
        self.assertEqual(ends, datetime(2027, 1, 15, 18, 59))                # Toshkent 23:59 → UTC
        for bad in ({"kg": "0"}, {"kg": "abc"}, {"ends_on": "2026-12-01"}, {"value": "-5"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                g.clean_settings(bad, today)


class WiringTest(unittest.TestCase):
    def test_wired(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()  # noqa: E731
        aw = read("admin_web.py")
        self.assertIn('"/admin/api/gift-settings", api_gift_settings_save', aw)
        html = read("webapp/admin.html")
        self.assertIn('id="gsCard"', html)
        self.assertIn('id="dpCard"', html)
        self.assertIn("await load_settings()", read("gift_campaign.py"))


if __name__ == "__main__":
    unittest.main()
