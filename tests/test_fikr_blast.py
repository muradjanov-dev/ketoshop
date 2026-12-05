"""Mahsulot fikri so'rovi (egasi, 2026-12-05). Hech narsa yuborilmaydi, bazaga ulanmaydi."""
import asyncio
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import fikr_blast as fb


def line(pid, name, days, times=1, open_=True):
    return {"product_id": pid, "name": name, "days_ago": days, "times": times, "open": open_}


class NameTest(unittest.TestCase):
    def test_weight_is_dropped(self):
        for raw, want in (("Bodom uni 500gr", "Bodom uni"), ("Bodom uni 1000gr", "Bodom uni"),
                          ("STEVIYA 5kg", "Steviya"), ("Steviya 2 kg", "Steviya"),
                          ("Kepak. -o‘rtacha kattalikda (sredniy)", "Kepak"),
                          ("Lasos baliq tushonkasi 750ml", "Lasos baliq tushonkasi"),
                          ("Табиий ҳамиртуруш— закваска", "Табиий ҳамиртуруш"),
                          ("Psillium sheluxa 150gr", "Psillium sheluxa"), ("Javdar uni", "Javdar uni"),
                          ("Himalay tuz 1000gr", "Himalay tuz")):
            self.assertEqual(fb.base_name(raw), want, raw)


class PickTest(unittest.TestCase):
    def test_each_buyer_gets_their_own_most_bought_product(self):
        a = fb.pick([line(1, "Bodom uni 500gr", 10), line(2, "Bodom uni 1000gr", 6),
                     line(3, "Himalay tuz 1000gr", 5, times=1)])
        self.assertEqual(a, {"name": "Bodom uni", "product_ids": [1, 2]})       # 500 + 1000 together
        b = fb.pick([line(4, "Steviya 2 kg", 8, times=3), line(1, "Bodom uni 500gr", 9)])
        self.assertEqual(b["name"], "Steviya")

    def test_at_least_four_days_and_only_open_lines(self):
        self.assertIsNone(fb.pick([line(1, "Bodom uni 500gr", 3), line(2, "Chia", 40, open_=False)]))
        self.assertEqual(fb.pick([line(1, "Chia", 400)])["name"], "Chia")        # no upper limit

    def test_tie_goes_to_the_newest(self):
        self.assertEqual(fb.pick([line(1, "Chia", 30), line(2, "Kunjut", 5)])["name"], "Kunjut")


class TextTest(unittest.TestCase):
    def test_approved_text_in_the_buyers_language(self):
        uz = fb.message_text("Bodom uni", "uz")
        self.assertTrue(uz.startswith("Assalomu alaykum! 😊 Bizdan olgan «Bodom uni» sizga ma'qul keldimi?"))
        self.assertIn("\n\n😊 ", uz)                                              # the mood line
        self.assertIn("Вам понравился «Bodom uni»", fb.message_text("Bodom uni", "ru"))
        self.assertTrue(fb.message_text("Bodom uni", "uz_cyr").startswith("Ассалому алайкум"))


class RunTest(unittest.TestCase):
    def test_everyone_gets_their_own_product_once(self):
        report = {"customers": [
            {"user_id": 1, "products": [line(10, "Bodom uni 500gr", 6)]},
            {"user_id": 2, "products": [line(20, "STEVIYA 5kg", 9, times=2), line(10, "Bodom uni 500gr", 9)]},
            {"user_id": 3, "products": [line(30, "Chia", 2)]}]}           # too fresh — not asked
        bot = MagicMock(send_message=AsyncMock())
        claim = AsyncMock(return_value=True)
        with patch.object(fb, "_now_tk", return_value=datetime(2026, 12, 5, 13)), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=True)), \
                patch("feedback_coverage.report", AsyncMock(return_value=report)), \
                patch.object(database, "get_user_languages", AsyncMock(return_value={2: "ru"})), \
                patch.object(fb, "_claim", claim), patch.object(fb, "_delivered", AsyncMock()), \
                patch.object(fb, "_mark", AsyncMock()) as mark, patch.object(fb, "ADMIN_IDS", [99]), \
                patch.object(fb, "SEND_DELAY", 0):
            stats = asyncio.run(fb.run_once(bot))
        self.assertEqual((stats["planned"], stats["sent"]), (2, 2))
        sent = {c.args[0]: c.args[1] for c in bot.send_message.await_args_list}
        self.assertIn("«Bodom uni»", sent[1])
        self.assertIn("«Steviya»", sent[2])
        self.assertIn("Здравствуйте", sent[2])
        self.assertIn("Mahsulot fikri so'rovi yuborildi", sent[99])
        self.assertEqual(mark.await_args_list[1].args[1], {"name": "Steviya", "product_ids": [20]})

    def test_once_and_only_in_the_day(self):
        bot = MagicMock(send_message=AsyncMock())
        with patch.object(fb, "_now_tk", return_value=datetime(2026, 12, 5, 22)):
            self.assertIsNone(asyncio.run(fb.run_once(bot)))
        with patch.object(fb, "_now_tk", return_value=datetime(2026, 12, 5, 13)), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=False)):
            self.assertIsNone(asyncio.run(fb.run_once(bot)))
        with patch.object(fb, "_now_tk", return_value=datetime(2026, 12, 7, 13)):
            self.assertIsNone(asyncio.run(fb.run_once(bot)))
        bot.send_message.assert_not_awaited()


class FakeConn:
    def __init__(self, ask, got):
        self.ask, self.got, self.inserted = ask, got, []

    async def fetchrow(self, sql, *a):
        return self.ask if "fikr_blast_sends" in sql else self.got

    async def execute(self, sql, *a):
        self.inserted.append(a)


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False
        return Ctx()


def message(text, uid=5):
    m = MagicMock()
    m.text, m.caption = text, None
    m.chat.type = "private"
    m.from_user.id, m.from_user.full_name, m.from_user.username = uid, "Aziza", "aziza"
    return m


class ReplyTest(unittest.TestCase):
    ASK = {"product_name": "Bodom uni", "product_ids": [1, 2], "sent_at": datetime.utcnow() - timedelta(hours=2)}

    def run_reply(self, text, ask=ASK, got=None, uid=5):
        conn = FakeConn(ask, got or {"n": 0, "first": None})
        bot = MagicMock(send_message=AsyncMock())
        with patch.object(database, "pool", FakePool(conn)), patch.object(fb, "ADMIN_IDS", [99]):
            ok = asyncio.run(fb.record_reply(bot, message(text, uid)))
        return ok, conn, bot

    def test_answer_is_kept_with_its_product_and_sent_to_admins(self):
        ok, conn, bot = self.run_reply("Juda yoqdi, keto non pishirdim")
        self.assertTrue(ok)
        self.assertEqual(conn.inserted[0], (5, "Bodom uni", [1, 2], "Juda yoqdi, keto non pishirdim"))
        admin, text = bot.send_message.await_args.args[:2]
        self.assertEqual(admin, 99)
        self.assertIn("🗣 <b>Mijoz fikri</b> — «Bodom uni»", text)
        self.assertIn("Juda yoqdi", text)

    def test_not_an_answer(self):
        self.assertFalse(self.run_reply("Juda yoqdi", ask=None)[0])                         # not asked
        self.assertFalse(self.run_reply("/start")[0])                                        # a command
        self.assertFalse(self.run_reply("ok", got={"n": 3, "first": datetime.utcnow()})[0])  # enough
        late = {"n": 1, "first": datetime.utcnow() - timedelta(hours=2)}
        self.assertFalse(self.run_reply("yana", got=late)[0])                                # a new talk
        self.assertFalse(self.run_reply("Juda yoqdi", uid=99)[0])                            # an admin

    def test_middleware_always_lets_the_message_through(self):
        handler = AsyncMock(return_value="done")
        with patch.object(database, "pool", MagicMock()), \
                patch.object(fb, "record_reply", AsyncMock(side_effect=RuntimeError("db"))):
            out = asyncio.run(fb.ReplyMiddleware()(handler, message("Juda yoqdi"), {"bot": MagicMock()}))
        self.assertEqual(out, "done")
        handler.assert_awaited_once()


class WiringTest(unittest.TestCase):
    def test_bot_and_admin_site(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bot_src = open(os.path.join(root, "bot.py"), encoding="utf-8").read()
        self.assertIn("dp.message.outer_middleware(fikr_blast.ReplyMiddleware())", bot_src)
        self.assertIn("asyncio.create_task(fikr_blast_loop(bot))", bot_src)
        admin = open(os.path.join(root, "admin_web.py"), encoding="utf-8").read()
        self.assertIn('add_get("/admin/api/fikr-blast", api_fikr_blast)', admin)
        i = admin.index("async def api_fikr_blast")
        self.assertIn("@require_auth", admin[i - 20:i])


if __name__ == "__main__":
    unittest.main()
