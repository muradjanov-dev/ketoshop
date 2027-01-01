"""Sof foyda tarkibi hisobotda (egasi, 2027-01-01: "nega minus")."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import foyda_tarkibi as ft

STATS = {"delivered_revenue": 2_010_040, "product_cost": 1_213_000, "expenses": 3_600_000, "profit": -2_802_960}
CATS = [{"name": "Ijara", "total": 3_000_000}, {"name": "📣 Target reklama", "total": 540_000},
        {"name": "🚚 Kuryer", "total": 60_000}]


class PartsTest(unittest.TestCase):
    def test_formula_categories_and_the_warning(self):
        with patch.object(database, "get_expense_totals_by_category", AsyncMock(return_value=CATS)), \
                patch.object(ft, "top_rows", AsyncMock(return_value=[("Ofis ijarasi yanvar", 3_000_000.0)])):
            p = asyncio.run(ft.parts("today", STATS, with_top=True))
        out = "\n".join(ft.lines(p))
        self.assertIn("= savdo 2 010 040 − tannarx 1 213 000 − chiqimlar 3 600 000", out)
        self.assertIn("Chiqimlar: Ijara 3 000 000 · 📣 Target reklama 540 000 · 🚚 Kuryer 60 000", out)
        self.assertIn("• Ofis ijarasi yanvar — 3 000 000 so'm", out)
        self.assertIn("minus shundan", out)
        self.assertEqual(len(ft.lines(p, short=True)), 1)

    def test_no_expenses_one_line(self):
        p = {"revenue": 100, "cost": 50, "expenses": 0, "profit": 50, "cats": [], "top": []}
        self.assertEqual(ft.lines(p), ["   = savdo 100 − tannarx 50 − chiqimlar 0"])


class ReportTest(unittest.TestCase):
    def test_20_00_report_shows_the_breakdown(self):
        import targets
        import inspect
        src = inspect.getsource(targets)
        self.assertIn('foyda_tarkibi.lines(snap["day_parts"])', src)
        self.assertIn('foyda_tarkibi.lines(snap["month_parts"], short=True)', src)


if __name__ == "__main__":
    unittest.main()
