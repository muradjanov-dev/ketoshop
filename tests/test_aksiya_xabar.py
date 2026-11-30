"""🔥 Aksiya xabari (owner, 2026-11-30). Nothing reaches Telegram. With
GAMES_PG_URL set, the storage runs on a real Postgres in a throwaway schema."""
import asyncio
import os
import unittest
import uuid
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import aksiya_xabar as ax
import bot_discount
import database
import gift_campaign
import keyboards

PG_URL = os.getenv("GAMES_PG_URL")
DAY, NIGHT = datetime(2026, 11, 30, 12), datetime(2026, 11, 30, 23)


def product(pid, qty=10.0, percent=50, price=300000.0, **kw):
    return dict({"id": pid, "name": f"Steviya {pid}", "name_ru": f"Стевия {pid}", "price": price, "quantity": qty,
                 "discount_percent": percent, "discount_until": None, "is_active": 1, "b2b_only": False}, **kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.rows = {173: product(173, percent=52, price=750000.0), 174: product(174)}
        self.update = AsyncMock(side_effect=lambda pid, **kw: self.rows[pid].update(kw))
        for target, attr, value in [
            (database, "get_product", AsyncMock(side_effect=lambda pid: self.rows.get(pid))),
            (database, "update_product", self.update),
            (database, "note_user_push", AsyncMock()),
            (bot_discount, "display_price", AsyncMock(return_value=None)),
            (gift_campaign, "card_line", AsyncMock(return_value="🎁 Sovg'a")),
            (ax, "PRODUCT_IDS", (173, 174)),
            (ax, "ADMIN_IDS", [1]),
            (ax, "SEND_DELAY", 0),
        ]:
            p = patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)


class TextTest(Base):
    def test_live_prices_and_no_date(self):
        text = asyncio.run(ax.message_text("uz"))
        self.assertIn("• Steviya 173: <s>750 000</s> → <b>360 000 so'm</b> (−52%)", text)
        self.assertIn("<s>300 000</s> → <b>150 000 so'm</b> (−50%)", text)
        self.assertIn("mahsulot tugashi bilan aksiya ham tugaydi", text)
        self.assertTrue(text.endswith("🎁 Sovg'a"))

    def test_languages(self):
        self.assertIn("успейте", asyncio.run(ax.message_text("ru")))
        cyr = asyncio.run(ax.message_text("uz_cyr"))
        self.assertIn("улгуриб қолинг", cyr)
        self.assertIn("<s>750 000</s> → <b>360 000 сўм</b>", cyr)

    def test_only_discounted_and_in_stock(self):
        self.rows[173]["quantity"] = 0
        self.assertNotIn("173", asyncio.run(ax.message_text("uz")))
        self.rows[174]["discount_percent"] = 0
        self.assertIsNone(asyncio.run(ax.message_text("uz")))


class EndTest(Base):
    def test_sold_out_turns_the_discount_off_once(self):
        bot = MagicMock(send_message=AsyncMock())
        with patch.object(ax, "_set_status", AsyncMock(return_value=True)) as st:
            self.assertEqual(asyncio.run(ax.end_sold_out(bot)), [])
            self.rows[174]["quantity"] = 0
            self.assertEqual(asyncio.run(ax.end_sold_out(bot)), ["Steviya 174"])
            self.assertEqual(self.rows[174]["discount_percent"], 0)
            self.assertEqual(asyncio.run(ax.end_sold_out(bot)), [])
            st.assert_not_awaited()                       # 173 is still on
            self.rows[173]["quantity"] = 0
            asyncio.run(ax.end_sold_out(bot))
            st.assert_awaited_once_with("ended", "sending", "done")


class ButtonTest(Base):
    def test_published_for_admins_only(self):
        self.assertIn("aksiya_xabar", [c.command for c in keyboards.ADMIN_COMMANDS])
        self.assertNotIn("aksiya_xabar", [c.command for c in keyboards.BUYER_COMMANDS])

    def press(self, data, admin=1):
        cb = MagicMock(data=data)
        cb.from_user.id = admin
        cb.answer = AsyncMock()
        cb.message.answer = AsyncMock()
        cb.message.edit_reply_markup = AsyncMock()
        with patch.object(ax, "ensure_tables", AsyncMock()), patch.object(ax, "_waiting", AsyncMock(return_value=[{}] * 7)), \
                patch.object(ax, "_start", AsyncMock(return_value=True)) as start, \
                patch.object(ax, "status", AsyncMock(return_value="sending")):
            asyncio.run(ax.on_button(cb))
        return cb, start

    def test_asks_before_sending_and_ignores_others(self):
        cb, start = self.press("aksx:ask")
        start.assert_not_awaited()
        self.assertIn("7 kishiga", cb.message.edit_reply_markup.await_args.kwargs["reply_markup"].inline_keyboard[0][0].text)
        _, start = self.press("aksx:go")
        start.assert_awaited_once_with(1)
        _, start = self.press("aksx:go", admin=99)
        start.assert_not_awaited()


@unittest.skipUnless(PG_URL, "GAMES_PG_URL is not set")
class StorageTest(Base):
    def test_everyone_once_new_joiners_stop_and_night(self):
        import asyncpg
        schema = "aksx_" + uuid.uuid4().hex[:8]

        async def go():
            admin = await asyncpg.connect(PG_URL)
            await admin.execute(f"CREATE SCHEMA {schema}")
            pool = await asyncpg.create_pool(PG_URL, min_size=1, max_size=2, server_settings={"search_path": schema})
            bot = MagicMock(send_message=AsyncMock())
            people = lambda: [c.args[0] for c in bot.send_message.await_args_list if c.args[0] > 100]
            try:
                with patch.object(database, "pool", pool):
                    async with pool.acquire() as c:
                        await c.execute("""
                            CREATE TABLE users (user_id BIGINT PRIMARY KEY, language TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
                            CREATE TABLE banned_users (user_id BIGINT);
                            INSERT INTO users VALUES (101, 'uz', CURRENT_TIMESTAMP - INTERVAL '2 days'),
                                (102, 'ru', CURRENT_TIMESTAMP - INTERVAL '2 days'), (103, NULL, CURRENT_TIMESTAMP - INTERVAL '2 days'),
                                (104, 'uz', CURRENT_TIMESTAMP), (105, 'uz', CURRENT_TIMESTAMP - INTERVAL '2 days');
                            INSERT INTO banned_users VALUES (105)""")
                    await ax.ensure_tables()
                    with patch.object(ax, "_now_tk", return_value=DAY):
                        self.assertEqual(await ax.sweep(bot), 0)               # nobody pressed the button
                        self.assertTrue(await ax._start(1))
                        self.assertFalse(await ax._start(2))
                    with patch.object(ax, "_now_tk", return_value=NIGHT):
                        self.assertEqual(await ax.sweep(bot), 0)               # night
                        self.assertEqual(await ax.status(), "sending")
                    with patch.object(ax, "_now_tk", return_value=DAY):
                        self.assertEqual(await ax.sweep(bot), 3)
                        self.assertEqual(people(), [101, 102, 103])            # not the banned, not the newcomer yet
                        self.assertEqual(await ax.status(), "done")
                        self.assertEqual(await ax.sweep(bot), 0)               # nobody twice
                        async with pool.acquire() as c:
                            await c.execute("UPDATE users SET created_at = CURRENT_TIMESTAMP - INTERVAL '61 minutes' WHERE user_id = 104")
                        self.assertEqual(await ax.sweep(bot), 1)               # the newcomer, an hour later
                        async with pool.acquire() as c:
                            await c.execute("INSERT INTO users VALUES (106, 'uz', CURRENT_TIMESTAMP - INTERVAL '1 day')")
                        self.assertTrue(await ax._set_status("stopped", "sending", "done"))
                        self.assertEqual(await ax.sweep(bot), 0)
                        self.assertTrue(await ax._start(1))                    # resumed
                        self.assertEqual(await ax.sweep(bot), 1)
                    self.assertEqual(await ax._counts(), (5, 0))
                    self.assertEqual(len(people()), len(set(people())))
            finally:
                await pool.close()
                await admin.execute(f"DROP SCHEMA {schema} CASCADE")
                await admin.close()
        asyncio.run(go())


if __name__ == "__main__":
    unittest.main()
