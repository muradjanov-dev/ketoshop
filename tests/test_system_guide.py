"""AI tizim bilimi (egasi, 2026-12-08): har bo'lim koddagi haqiqiy qiymatdan, AI vositasi ulangan. Bazasiz."""
import asyncio
import os
import unittest
from types import SimpleNamespace as NS

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales
import database
import gamification
import referral_program
import system_guide as sg


class GuideTest(unittest.TestCase):
    def test_every_topic_has_text(self):
        for topic in sg.TOPICS:
            self.assertGreater(len(sg.section(topic)), 80, topic)

    def test_numbers_follow_the_code(self):
        self.assertIn(f"{database.RESERVE_HOURS} soat", sg.section("bron"))
        self.assertIn(f"{referral_program.CASHBACK_PERCENT}%", sg.section("referal"))
        keto = sg.section("keto")
        for lvl in gamification.LEVELS:
            self.assertIn(lvl["label"]["uz"], keto)
        self.assertIn("«🎁 Bepul xarid qilish»", sg.section("menyu"))

    def test_retired_delivery_methods_are_gone(self):
        text = sg.section("yetkazish")
        self.assertNotIn("EMU", text)                       # 2026-12-03 dan taklif qilinmaydi
        self.assertNotIn("Yandex Market", text)             # 2026-09-18 dan taklif qilinmaydi
        self.assertIn("UzPost", text)
        self.assertNotIn("<b>", text)

    def test_tool_is_wired(self):
        self.assertIn("tizim_haqida", [t.name for t in ai_sales.TOOLS])
        import site_assistant
        self.assertIn("tizim_haqida", [t.name for t in site_assistant.WEB_TOOLS])
        self.assertIn("TIZIM HAQIDA", ai_sales._sales_rules())
        out = asyncio.run(ai_sales._run_tool(None, NS(from_user=NS(id=5)), "tizim_haqida", {"mavzu": "referal"}))
        self.assertIn("REFERAL", out)
        self.assertIn("to'qima", out)
        self.assertIn("SAVAT BRONI", sg.answer("noma'lum"))  # noma'lum mavzu — hammasi


if __name__ == "__main__":
    unittest.main()
