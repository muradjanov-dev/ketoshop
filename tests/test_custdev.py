"""CustDev — guruhlar, matnlar va tasdiqsiz hech narsa yuborilmasligi (egasi, 2027-01-01)."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import custdev as cd
import database


class SegmentTest(unittest.TestCase):
    def test_groups(self):
        self.assertEqual(cd.segment_of(0, None, 10), "yangi")
        self.assertIsNone(cd.segment_of(0, None, 1))            # kecha qo'shildi — hali erta
        self.assertEqual(cd.segment_of(1, 40, 90), "bir_marta")
        self.assertIsNone(cd.segment_of(1, 5, 90))              # yaqinda birinchi marta oldi
        self.assertEqual(cd.segment_of(4, 90, 300), "uzoq")
        self.assertEqual(cd.segment_of(4, 10, 300), "doimiy")


class TextTest(unittest.TestCase):
    def test_every_segment_every_language_fits_telegram(self):
        for seg in cd.SEGMENTS:
            for lang in ("uz", "uz_cyr", "ru"):
                q, opts = cd.question(seg, lang)
                self.assertTrue(q and len(opts) >= 5)
                self.assertTrue(all(len(o) <= 64 for o in opts))
                kb = cd.keyboard(seg, lang)
                self.assertTrue(all(len(b[0].callback_data) <= 64 for b in kb.inline_keyboard))
        self.assertIn("Кето", cd.question("yangi", "uz_cyr")[0])
        self.assertTrue(cd.question("uzoq", "ru")[0].startswith("Здравствуйте"))
        self.assertTrue(cd.keyboard("yangi", "uz", preview=True).inline_keyboard[0][0].callback_data.startswith("cdp:"))


class GateTest(unittest.TestCase):
    def test_nothing_is_sent_before_approval(self):
        self.assertFalse(cd.APPROVED)
        bot = MagicMock(send_message=AsyncMock())
        with patch.object(database, "claim_release_notes", AsyncMock(return_value=True)) as claim:
            self.assertIsNone(asyncio.run(cd.run_once(bot)))
        claim.assert_not_called()
        bot.send_message.assert_not_called()

    def test_approved_round_sends_each_group_its_question(self):
        groups = {"yangi": [{"user_id": 1, "language": "uz"}], "bir_marta": [], "uzoq": [{"user_id": 2, "language": "ru"}],
                  "doimiy": []}
        bot = MagicMock(send_message=AsyncMock())
        noon = cd.datetime(2027, 1, 2, 7, 0)                     # 12:00 Toshkent
        with patch.object(cd, "APPROVED", True), patch.object(cd, "_now_tk", return_value=noon + cd.TZ), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=True)), \
                patch.object(cd, "audience", AsyncMock(return_value=groups)), \
                patch.object(cd, "_claim", AsyncMock(return_value=True)), \
                patch.object(cd, "_delivered", AsyncMock()), patch.object(cd, "_remember", AsyncMock()), \
                patch.object(cd, "SEND_DELAY", 0), patch.object(cd, "ADMIN_IDS", [99]):
            stats = asyncio.run(cd.run_once(bot))
        self.assertEqual(stats["yangi"]["sent"], 1)
        self.assertEqual(stats["uzoq"]["sent"], 1)
        to = [c.args[0] for c in bot.send_message.await_args_list]
        self.assertEqual(to, [1, 2, 99])
        self.assertIn("nima to'xtatdi", bot.send_message.await_args_list[0].args[1])
        self.assertIn("перестали покупать", bot.send_message.await_args_list[1].args[1])


class ResultsTest(unittest.TestCase):
    def test_text(self):
        res = {s: {"delivered": 0, "answered": 0, "choices": [], "texts": []} for s in cd.SEGMENTS}
        res["yangi"] = {"delivered": 100, "answered": 20, "choices": [("💸 Narxlar qimmat tuyuldi", 15), ("🙂 x", 5)],
                        "texts": ["Yetkazish qimmat"]}
        out = cd.results_text(res)
        self.assertIn("yetdi 100, javob berdi 20", out)
        self.assertIn("— 15 (75%)", out)
        self.assertIn("«Yetkazish qimmat»", out)


if __name__ == "__main__":
    unittest.main()
