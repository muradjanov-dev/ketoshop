"""Avvalgi buyurtmalar: tarix va statistika kod hisoblaydi, AI eslab o'tadi (egasi, 2026-12-05). Bazasiz."""
import asyncio
import json
import os
import unittest
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_memory
import ai_sales
import order_history as oh

NOW = datetime(2026, 12, 5, 7, 0)


def o(id_, when, total, status="delivered", items=(("Bodom uni 500gr", 1),), delivered=None):
    return {"id": id_, "user_id": 555, "created_at": when, "total": total, "status": status,
            "delivered_at": delivered, "source": "bot",
            "items": json.dumps([{"name": n, "quantity": q, "product_id": 1} for n, q in items]
                                + [{"name": "Steviya 100 gr", "quantity": 1, "is_gift": True}])}


ORDERS = [  # yangisi birinchi, created_at — UTC
    o(30, datetime(2026, 12, 1, 20, 0), 300000, items=(("Bodom uni 500gr", 2), ("Steviya 1000g", 1)),
      delivered=datetime(2026, 12, 2, 9, 0)),
    o(20, datetime(2026, 11, 10, 8, 0), 150000, status="cancelled"),
    o(10, datetime(2026, 11, 3, 8, 0), 100000, delivered=datetime(2026, 11, 4, 9, 0)),
]


class HistoryTextTest(unittest.TestCase):
    def test_numbers_are_computed_not_guessed(self):
        text = oh.history_text(ORDERS, now=NOW)
        self.assertIn("Buyurtmalar: 2 ta (yetkazilgan 2 ta, bekor qilingan 1 ta hisobga kirmagan)", text)
        # Toshkent vaqti: 01.12 20:00 UTC = 02.12
        self.assertIn("Birinchisi: 03.11.2026 (#10), oxirgisi: 02.12.2026 (#30, 3 kun oldin)", text)
        self.assertIn("Jami summa: 400 000 so'm · o'rtacha: 200 000 so'm · eng kattasi: 300 000 so'm (#30", text)
        self.assertIn("2026-11: 1 ta, 100 000 so'm; 2026-12: 1 ta, 300 000 so'm", text)
        self.assertIn("Bodom uni 500gr — 2 ta buyurtmada, jami 3 dona", text)
        self.assertNotIn("Steviya 100 gr", text)       # sovg'a xarid emas
        self.assertIn("#20 · bekor qilingan", text)

    def test_period_and_empty(self):
        nov = oh.history_text(ORDERS, "2026-11", now=NOW)
        self.assertIn("(2026-11 davrida)", nov)
        self.assertIn("Buyurtmalar: 1 ta", nov)
        self.assertNotIn("#30", nov)
        self.assertIn("buyurtma yo'q", oh.history_text(ORDERS, "2025", now=NOW))
        self.assertIn("Buyurtmalar: 2 ta", oh.history_text(ORDERS, "noto'g'ri", now=NOW))  # bad period = all

    def test_remember_line(self):
        line = oh.remember_line([x for x in ORDERS if x["status"] != "cancelled"], now=NOW)
        self.assertIn("2 marta xarid", line)
        self.assertIn("02.12.2026 (2 kun oldin) — Bodom uni 500gr, Steviya 1000g", line)
        self.assertIn("ko'pi bilan bir marta", line)
        self.assertEqual(oh.remember_line([o(1, NOW, 1, status="shipped")]), "")

    def test_profile_carries_the_remember_line(self):
        text = ai_memory.profile_text({"full_name": "X"}, "uz", ORDERS, [], None, None)
        self.assertIn("ESLAB QOLGANINGNI SEZDIR", text)
        new = ai_memory.profile_text({"full_name": "X"}, "uz", [], [], None, None)
        self.assertNotIn("ESLAB QOLGANINGNI SEZDIR", new)


class ToolTest(unittest.TestCase):
    def test_tool_is_offered_and_answers_for_this_buyer_only(self):
        self.assertIn("buyurtmalar_tarixi", [t.name for t in ai_sales.TOOLS])
        import site_assistant
        self.assertIn("buyurtmalar_tarixi", [t.name for t in site_assistant.WEB_TOOLS])
        message = NS(from_user=NS(id=555))
        with patch.object(oh, "orders_for", AsyncMock(return_value=ORDERS)) as get:
            out = asyncio.run(ai_sales._run_tool(None, message, "buyurtmalar_tarixi", {"davr": "2026-12"}))
        get.assert_awaited_once_with(555)
        self.assertIn("(2026-12 davrida)", out)
        self.assertIn("300 000", out)


if __name__ == "__main__":
    unittest.main()
