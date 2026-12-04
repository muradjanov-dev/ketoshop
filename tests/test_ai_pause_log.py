"""AI to'xtatilganini suhbat yozuviga yozish (egasi, 2026-12-04: "AI to'xtatilganini yozib boradigan qil")."""
import asyncio
import os
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales


class PauseLogTest(unittest.TestCase):
    def setUp(self):
        for uid in (501, 502):
            ai_sales.resume(uid)
            self.addCleanup(ai_sales.resume, uid)

    def test_who_and_why_is_kept_and_cleared_on_resume(self):
        ai_sales.pause_for_human(501, 3600, why="«⏸ AI to'xtasin» bosildi", by="Ali")
        line = ai_sales.pause_line(501)
        self.assertIn("«⏸ AI to'xtasin» bosildi (Ali)", line)
        self.assertIn("gacha", line)
        ai_sales.resume(501)
        self.assertIsNone(ai_sales.pause_line(501))

    def test_expired_pause_says_nothing(self):
        ai_sales.pause_for_human(502, 1, why="test")
        ai_sales._paused[502] = time.time() - 1
        self.assertIsNone(ai_sales.pause_line(502))

    def test_relayed_message_carries_the_reason(self):
        ai_sales.pause_for_human(501, 3600, why="admin «↩️ Javob berish» ni bosdi", by="Vali")
        logged = AsyncMock(return_value=True)
        with patch.object(ai_sales, "log_conversation", logged):
            asyncio.run(ai_sales.log_customer_message(object(), NS(id=501), "Yashnobod 53a"))
        entry = logged.await_args.args[2]
        self.assertIn("operatorlarga yuborildi — AI to'xtatilgan: admin «↩️ Javob berish» ni bosdi (Vali)", entry)

    def test_other_reasons(self):
        with patch.object(ai_sales, "_ready", AsyncMock(return_value=False)):
            self.assertIn("o'chiq", asyncio.run(ai_sales.why_not_ai(503)))
        with patch.object(ai_sales, "_ready", AsyncMock(return_value=True)), \
                patch.object(ai_sales, "_allowed", AsyncMock(return_value=True)):
            self.assertIn("formasi", asyncio.run(ai_sales.why_not_ai(503)))
        logged = AsyncMock(return_value=True)
        with patch.object(ai_sales, "log_conversation", logged):
            asyncio.run(ai_sales.log_customer_message(object(), NS(id=503), "x", "AI javob bera olmadi (xato)"))
        self.assertIn("AI javob bera olmadi", logged.await_args.args[2])

    def test_pause_button_writes_to_the_log(self):
        cb = NS(from_user=NS(id=1, full_name="Ali"), data="aipause:501", bot=object(), answer=AsyncMock(),
                message=NS(edit_reply_markup=AsyncMock()))
        logged = AsyncMock(return_value=True)
        with patch.object(ai_sales, "ADMIN_IDS", [1]), patch.object(ai_sales, "log_conversation", logged), \
                patch.object(ai_sales.database, "get_user", AsyncMock(return_value={"full_name": "Mijoz"})):
            asyncio.run(ai_sales.cb_pause(cb))
        self.assertTrue(ai_sales._is_paused(501))
        self.assertIn("«⏸ AI to'xtasin» bosildi (Ali)", logged.await_args.args[2])

    def test_every_pause_has_a_reason(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ("customer_notice.py", "review_blast.py", "review_followup.py", "handlers/support_relay.py"):
            text = open(os.path.join(root, name), encoding="utf-8").read()
            for call in text.split("pause_for_human(")[1:]:
                self.assertIn("why", "\n".join(call.split("\n")[:2]), name)


if __name__ == "__main__":
    unittest.main()
