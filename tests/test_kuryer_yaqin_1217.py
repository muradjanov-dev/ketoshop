"""Kuryer manzilda: qaysi buyurtma, kim, telefon (egasi, 2026-12-17)."""
import asyncio
import json
import unittest
from pathlib import Path
from unittest import mock

import admin_web

ROOT = Path(__file__).resolve().parent.parent
ADMIN = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
NAV = (ROOT / "webapp" / "nav.html").read_text(encoding="utf-8")

CARD = {"id": 1471, "customer_name": "Sanjarbek", "phone": "+998901112233", "secondary_phone": None,
        "address": "Olmaliq", "address_note": "", "status": "shipped", "payment_method": "cash",
        "card_state": None, "total": 569000.0, "latitude": 40.85, "longitude": 69.6}


class StopsTests(unittest.TestCase):
    def test_stop_info_cash_and_card(self):
        self.assertEqual(admin_web.stop_info(CARD)["collect"], 569000)
        card = admin_web.stop_info({**CARD, "card_state": "unpaid"})
        self.assertEqual(card["collect"], 0)
        self.assertEqual(card["card_wait"], "unpaid")
        self.assertTrue(admin_web.stop_info({**CARD, "payment_method": "online"})["paid"])

    def test_api_matches_nearest_order_per_point(self):
        snap = {"columns": [{"cards": [CARD, {**CARD, "id": 9, "latitude": 41.3, "longitude": 69.2}]}]}

        class Req(dict):
            headers = {}
            cookies = {}
            query = {"p": "40.8501,69.6001~41.0,69.0"}
        with mock.patch.object(admin_web, "_authed", return_value=True), \
             mock.patch.object(admin_web.courier_board, "board_snapshot", mock.AsyncMock(return_value=snap)):
            res = asyncio.run(admin_web.api_courier_stops(Req()))
        stops = json.loads(res.text)["stops"]
        self.assertEqual(stops[0]["id"], 1471)
        self.assertEqual(stops[0]["phone"], "+998901112233")
        self.assertIsNone(stops[1])


class PageTests(unittest.TestCase):
    def test_panel_near_banner(self):
        self.assertIn("function kbNearSync", ADMIN)
        self.assertIn("KB_NEAR_M=300", ADMIN)
        self.assertIn("Siz <b>#${c.id}</b> yonidasiz", ADMIN)

    def test_nav_lists_stops(self):
        self.assertIn('id="stops"', NAV)
        self.assertIn("/admin/api/courier/stops?p=", NAV)
        self.assertIn("'kuryer '+decodeURIComponent", NAV)


if __name__ == "__main__":
    unittest.main()
