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

    def test_opens_by_itself_after_the_tenth_day(self):
        for day in (date(2026, 11, 29), date(2026, 12, 11)):
            with patch.object(cc, "_today", return_value=day):
                self.assertTrue(asyncio.run(cc.claim("mahsulot")))

    def test_the_daily_product_is_outside_the_limit(self):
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
