"""🤖📣 AI va target sarfi «Chiqimlar»ga avtomatik (auto_costs.py): toza hisob, himoya, ulanishlar — bazasiz."""
import asyncio
import os
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")
os.environ.setdefault("ADMIN_WEB_PASSWORD", "test-password")

import auto_costs as ac
import database

ROOT = Path(__file__).resolve().parent.parent


class PlanTest(unittest.TestCase):
    def test_one_row_per_finished_day_and_kind(self):
        today = date(2026, 12, 11)
        ai = {date(2026, 12, 9): (0.8, ["elevenlabs", "openai"]), date(2026, 12, 10): (1.25, ["openai"]),
              date(2026, 12, 11): (9.0, ["openai"])}                   # bugun — tugamagan, yozilmaydi
        meta = {date(2026, 12, 10): 12.5, date(2026, 11, 30): 40.0}      # START dan oldin — yozilmaydi
        rows = ac.plan(today, ai, meta, 12650.0)
        keys = [r["auto_key"] for r in rows]
        self.assertEqual(keys, ["ai:2026-12-09", "ai:2026-12-10", "target:2026-12-10"])
        r = {x["auto_key"]: x for x in rows}
        self.assertEqual(r["ai:2026-12-10"]["amount"], round(1.25 * 12650))
        self.assertEqual(r["target:2026-12-10"]["amount"], round(12.5 * 12650))
        self.assertIn("OpenAI", r["ai:2026-12-10"]["name"])
        self.assertIn("ElevenLabs, OpenAI", r["ai:2026-12-09"]["name"])
        self.assertIn("$12.50", r["target:2026-12-10"]["name"])
        self.assertEqual(r["ai:2026-12-10"]["kind"], "ai")
        self.assertEqual(r["target:2026-12-10"]["kind"], "target")

    def test_booked_at_end_of_its_tashkent_day(self):
        # 10.12 23:59:59 Toshkent = 10.12 18:59:59 UTC
        self.assertEqual(ac.day_end_utc(date(2026, 12, 10)), datetime(2026, 12, 10, 18, 59, 59))

    def test_only_recent_days_are_rechecked(self):
        today = date(2026, 12, 20)
        ai = {date(2026, 12, d): (1.0, ["openai"]) for d in range(1, 20)}
        rows = {r["auto_key"]: r for r in ac.plan(today, ai, {}, 12000.0)}
        self.assertTrue(rows["ai:2026-12-19"]["update"])
        self.assertTrue(rows["ai:2026-12-16"]["update"])
        self.assertFalse(rows["ai:2026-12-15"]["update"])
        self.assertFalse(rows["ai:2026-12-01"]["update"])

    def test_zero_days_skipped(self):
        self.assertEqual(ac.plan(date(2026, 12, 5), {date(2026, 12, 2): (0.0, [])}, {date(2026, 12, 3): 0.0}, 12000.0), [])


class GuardTest(unittest.TestCase):
    def test_ai_and_target_are_automatic_only(self):
        self.assertIn("ai", database.EXPENSE_KINDS)
        self.assertIn("target", database.EXPENSE_KINDS)
        self.assertNotIn("ai", database.EXPENSE_KINDS_MANUAL)
        self.assertNotIn("target", database.EXPENSE_KINDS_MANUAL)
        self.assertIsNone(database._manual_kind("ai"))
        self.assertEqual(database._manual_kind("kuryer"), "kuryer")
        with self.assertRaises(ValueError):
            asyncio.run(database.book_auto_expense("x:1", "kuryer", "n", 1, datetime(2026, 12, 1), False))

    def test_totals_line_and_list_label(self):
        self.assertEqual(database.expense_category_key({"kind": "ai", "auto_key": "ai:2026-12-10"}), "auto:ai")
        self.assertEqual(database.expense_kind_name("auto:target"), "📣 Target reklama")
        self.assertIn("auto_key IS NULL", database._MANUAL_EXPENSE)

    def test_site_and_voice_cannot_pick_them_by_hand(self):
        import admin_web
        with self.assertRaises(ValueError):
            admin_web._expense_fields({"name": "x", "amount": 5, "category_id": "auto:ai"})
        self.assertEqual(admin_web._expense_fields({"name": "x", "amount": 5, "category_id": "auto:kuryer"})[3], "kuryer")
        import voice_expense
        with mock.patch.object(database, "get_expense_categories", mock.AsyncMock(return_value=[])):
            ids = [c["id"] for c in asyncio.run(voice_expense.categories())]
        self.assertEqual(ids, ["auto:kuryer", "auto:sovga", "auto:aksiya"])


class WiringTest(unittest.TestCase):
    def test_loop_started_and_filters_shown(self):
        self.assertIn("asyncio.create_task(auto_costs.loop(bot))", (ROOT / "bot.py").read_text(encoding="utf-8"))
        html = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
        self.assertIn("['auto:ai',", html)
        self.assertIn("['auto:target',", html)
        self.assertIn("EXP_AUTO_FILTERS.concat(EXP_AUTO_ONLY)", html)

    def test_migration_adds_unique_auto_key(self):
        src = (ROOT / "database.py").read_text(encoding="utf-8")
        self.assertIn("ADD COLUMN IF NOT EXISTS auto_key TEXT", src)
        self.assertIn("ON expenses(auto_key) WHERE auto_key IS NOT NULL", src)


if __name__ == "__main__":
    unittest.main()
