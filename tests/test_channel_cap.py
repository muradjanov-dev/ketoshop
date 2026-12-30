"""Kanalga kuniga ko'pi bilan 2 ta post, 10 kun (owner, 2026-11-30). Nothing is
sent. With GAMES_PG_URL set the counting runs on a real Postgres."""
import asyncio
import os
import unittest
import uuid
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiogram.methods import SendMessage, SendPhoto

import channel_cap as cc
import channel_signature
import database

PG_URL = os.getenv("GAMES_PG_URL")
ROOT = Path(__file__).resolve().parents[1]
CH = -1001


def setUpModule():
    os.environ["CHANNEL_CAP"] = "1"


def tearDownModule():
    os.environ["CHANNEL_CAP"] = "0"


class PlanTest(unittest.TestCase):
    def test_ten_full_days_and_at_most_two_kinds_a_day(self):
        self.assertEqual((cc.UNTIL - cc.FIRST).days, 10)
        kinds = ("top10", "fakt", "retsept", "fikr", "kontent", "mahsulot", "imkoniyat")
        for i in range(1, 11):
            day = cc.FIRST + timedelta(days=i)
            todays = [k for k in kinds if cc.planned(k, day)]
            self.assertEqual(len(todays), 2, day)
            self.assertIn("kontent", todays)

    def test_the_planned_kind_is_due_that_day(self):
        import channel_bestsellers
        import keto_fakt
        import mijozlar_fikri
        import recipe_channel
        due = {"fakt": keto_fakt.is_fact_day, "fikr": mijozlar_fikri.is_day, "retsept": recipe_channel.is_new_day,
               "top10": lambda d: (d - channel_bestsellers.START).days % channel_bestsellers.EVERY_DAYS == 0}
        for day, kind in cc.DAYTIME.items():
            self.assertTrue(due[kind](day), (day, kind))

    def test_open_before_the_rule(self):
        with patch.object(cc, "_today", return_value=date(2026, 11, 29)):
            self.assertTrue(asyncio.run(cc.claim("mahsulot")))

    def test_the_daily_product_was_outside_the_two_a_day_limit(self):
        """2026-12-06: "kunlik top mahsulotlar qoidadan tashqarida bo'lsin" — no DB row, always out."""
        with patch.object(cc, "_today", return_value=date(2026, 12, 6)), \
                patch.object(database, "pool", MagicMock(acquire=MagicMock(side_effect=AssertionError("no count")))):
            self.assertTrue(asyncio.run(cc.claim("mahsulot")))

    def test_unplanned_and_a_broken_database_stay_quiet(self):
        with patch.object(cc, "_today", return_value=date(2026, 12, 2)):
            self.assertFalse(asyncio.run(cc.claim("retsept")))
            with patch.object(database, "pool", MagicMock(acquire=MagicMock(side_effect=RuntimeError("down")))):
                self.assertFalse(asyncio.run(cc.claim("fakt")))

    def test_every_automatic_poster_asks(self):
        for module, kind in (("channel_bestsellers", "top10"), ("channel_features", "imkoniyat"), ("keto_fakt", "fakt"),
                             ("recipe_channel", "retsept"), ("channel_posts", "kontent"),
                             ("product_of_day", "mahsulot"), ("mijozlar_fikri", "fikr")):
            src = (ROOT / f"{module}.py").read_text(encoding="utf-8")
            self.assertIn(f'channel_cap.claim("{kind}")', src, module)
            if module != "channel_bestsellers":
                self.assertIn(f'channel_cap.release("{kind}")', src, module)


class FakeConn:
    """channel_cap rows of one day, in memory."""

    def __init__(self, kinds=()):
        self.kinds = set(kinds)

    async def execute(self, sql, *args):
        if sql.startswith("INSERT INTO channel_cap"):
            self.kinds.add(args[1])

    async def fetch(self, sql, *args):
        return [{"kind": k} for k in self.kinds]

    def transaction(self):
        class Tx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *exc):
                return False
        return Tx()


def fake_pool(conn):
    class Ctx:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *exc):
            return False
    return MagicMock(acquire=MagicMock(side_effect=lambda: Ctx()))


class ThreeToFiveTest(unittest.TestCase):
    """2026-12-07: "kuniga 3-5 tagcha post yuborishni joriy qil kanalga"."""

    def claims(self, kinds, already=()):
        conn = FakeConn(already)
        out = []
        with patch.object(cc, "_today", return_value=date(2026, 12, 7)), \
                patch.object(database, "pool", fake_pool(conn)), patch.object(cc, "_table_ready", True):
            for kind in kinds:
                out.append(asyncio.run(cc.claim(kind)))
        return out, conn.kinds

    def test_a_usual_day_all_go(self):
        out, kinds = self.claims(["retsept", "mahsulot", "fikr", "kontent"])
        self.assertEqual(out, [True, True, True, True])
        self.assertEqual(kinds, {"retsept", "mahsulot", "fikr", "kontent"})

    def test_at_most_five_and_the_core_keeps_its_place(self):
        # 10:00 TOP-10, 11:00 retsept, 11:05 fikr — then 17:30 «Saytda nima bor?» has no room:
        # the 13:00 product and 19:47 evening post were kept for.
        out, kinds = self.claims(["top10", "retsept", "fikr", "mahsulot", "imkoniyat", "kontent"])
        self.assertEqual(out, [True, True, True, True, False, True])
        self.assertEqual(len(kinds), 5)

    def test_manual_posts_take_room_but_never_the_core(self):
        out, _ = self.claims(["fakt", "mahsulot", "kontent"], already={"qo'lda-1", "qo'lda-2", "qo'lda-3"})
        self.assertEqual(out, [False, True, True])

    def test_not_twice_a_day(self):
        out, _ = self.claims(["fakt", "fakt", "kontent", "kontent"])
        self.assertEqual(out, [True, False, True, False])

    def test_a_broken_database_lets_only_the_core_out(self):
        with patch.object(cc, "_today", return_value=date(2026, 12, 7)), \
                patch.object(database, "pool", MagicMock(acquire=MagicMock(side_effect=RuntimeError("down")))):
            self.assertTrue(asyncio.run(cc.claim("mahsulot")))
            self.assertFalse(asyncio.run(cc.claim("fakt")))

    def test_three_a_day_from_30_december(self):
        conn = FakeConn(())
        out = []
        with patch.object(cc, "_today", return_value=date(2026, 12, 30)), \
                patch.object(database, "pool", fake_pool(conn)), patch.object(cc, "_table_ready", True):
            for kind in ["retsept", "fikr", "mahsulot", "imkoniyat", "kontent"]:
                out.append(asyncio.run(cc.claim(kind)))
        self.assertEqual(out, [True, False, True, False, True])
        self.assertEqual(len(conn.kinds), 3)

    def test_switch_off(self):
        with patch.dict(os.environ, {"CHANNEL_CAP": "0"}), patch.object(cc, "_today", return_value=date(2026, 12, 7)):
            self.assertTrue(asyncio.run(cc.claim("imkoniyat")))


class MiddlewareTest(unittest.TestCase):
    def run_one(self, method, claimed=False, day=date(2026, 12, 2)):
        async def go():
            if claimed:
                import time
                cc._claimed_at.set(time.monotonic())
            return await cc.ChannelCapMiddleware()(AsyncMock(return_value="sent"), MagicMock(), method)
        note = AsyncMock()
        with patch.object(channel_signature, "REQUIRED_CHANNEL_ID", CH), patch.object(cc, "note_manual", note), \
                patch.object(cc, "_today", return_value=day):
            self.assertEqual(asyncio.run(go()), "sent")
        return note.await_count

    def test_a_privileged_post_is_not_counted(self):
        """2026-12-04: "buni imtiyozli shoshilinch post qilib chiqaraver"."""
        async def go():
            cc.privileged()
            mw = cc.ChannelCapMiddleware()
            with patch.object(channel_signature, "REQUIRED_CHANNEL_ID", CH), patch.object(cc, "note_manual", note), \
                    patch.object(cc, "_today", return_value=date(2026, 12, 4)):
                await mw(AsyncMock(return_value="ok"), object(), SendPhoto(chat_id=CH, photo="f", caption="E'lon"))
        note = AsyncMock()
        asyncio.run(go())
        note.assert_not_awaited()

    def test_counts_manual_channel_posts_only(self):
        self.assertEqual(self.run_one(SendMessage(chat_id=CH, text="x")), 1)
        self.assertEqual(self.run_one(SendPhoto(chat_id=CH, photo="f"), claimed=True), 0)
        self.assertEqual(self.run_one(SendMessage(chat_id=5, text="x")), 0)
        self.assertEqual(self.run_one(SendMessage(chat_id=CH, text="x"), day=date(2026, 12, 20)), 1)  # 3–5 too
        with patch.dict(os.environ, {"CHANNEL_CAP": "0"}):
            self.assertEqual(self.run_one(SendMessage(chat_id=CH, text="x"), day=date(2026, 12, 20)), 0)


@unittest.skipUnless(PG_URL, "GAMES_PG_URL is not set")
class StorageTest(unittest.TestCase):
    def test_two_a_day_then_no_more(self):
        import asyncpg
        schema = "cap_" + uuid.uuid4().hex[:8]

        async def go():
            admin = await asyncpg.connect(PG_URL)
            await admin.execute(f"CREATE SCHEMA {schema}")
            pool = await asyncpg.create_pool(PG_URL, min_size=1, max_size=4, server_settings={"search_path": schema})
            cc._table_ready = False
            try:
                with patch.object(database, "pool", pool):
                    with patch.object(cc, "_today", return_value=date(2026, 11, 30)):
                        self.assertFalse(await cc.claim("kontent"))            # today's two are out already
                    with patch.object(cc, "_today", return_value=date(2026, 12, 2)):
                        self.assertTrue(await cc.claim("fakt"))
                        self.assertFalse(await cc.claim("fakt"))               # not twice
                        self.assertTrue(await cc.claim("kontent"))
                        await cc.release("kontent")                            # it failed — the place is back
                        await cc.note_manual()                                 # an admin posted meanwhile
                        await cc.note_manual()                                 # its second part
                        self.assertFalse(await cc.claim("kontent"))            # fakt + manual = 2
                    with patch.object(cc, "_today", return_value=date(2026, 12, 4)):
                        got = await asyncio.gather(*(cc.claim(k) for k in ("fakt", "kontent", "fakt", "kontent")))
                        self.assertEqual(sum(got), 2)
            finally:
                cc._table_ready = False
                await pool.close()
                await admin.execute(f"DROP SCHEMA {schema} CASCADE")
                await admin.close()
        asyncio.run(go())


if __name__ == "__main__":
    unittest.main()
