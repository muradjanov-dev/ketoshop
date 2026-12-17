"""Savat broni (egasi, 2026-10-13): savatga solingan mahsulot 24 soat
egasiniki, boshqa xaridor faqat qolganini oladi, buyurtma boshqaning
bronini ololmaydi, muddati tugasa sotuvga qaytadi. Baza — xotiradagi
soxta ulanish (SQL qatorlari bo'yicha), Telegram — mock."""
import asyncio
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
from database import InsufficientStockError

ALI, VALI, GULI = 101, 202, 303


def run(coro):
    return asyncio.run(coro)


class FakeConn:
    """Just enough of asyncpg for the Savat broni queries, keyed on SQL text."""

    def __init__(self, shelf, sets=None):
        self.shelf = dict(shelf)                 # product_id -> quantity
        self.sets = sets or {}                   # set_id -> [(product_id, qty)]
        self.cart = []                           # dict rows
        self.next_id = 1
        self.notices = []

    # -- helpers --
    def now(self):
        return datetime.utcnow()

    def hold(self):
        return self.now() + timedelta(hours=24)

    def live(self, row):
        return row.get("reserved_until") is not None and row["reserved_until"] > self.now()

    def transaction(self):
        conn = self

        class _Tx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return False
        return _Tx()

    # -- asyncpg API --
    async def fetch(self, sql, *args):
        if "SUM(qty) AS held" in sql:
            ids, ex_user, ex_cart = args
            held = {}
            for r in self.cart:
                if not self.live(r) or r["user_id"] == ex_user or r["id"] == ex_cart:
                    continue
                parts = [(r["product_id"], 1.0)] if r["product_id"] else self.sets.get(r["set_id"], [])
                for pid, q in parts:
                    if pid in ids:
                        held[pid] = held.get(pid, 0.0) + r["quantity"] * q
            return [{"pid": p, "held": h} for p, h in held.items()]
        if "FROM product_set_items WHERE set_id" in sql:
            return [{"product_id": p, "quantity": q} for p, q in self.sets.get(args[0], [])]
        if "SELECT id, quantity FROM products WHERE id = ANY" in sql:
            return [{"id": p, "quantity": self.shelf[p]} for p in args[0] if p in self.shelf]
        if "WITH gone AS" in sql:
            gone = [r for r in self.cart if r.get("reserved_until") and r["reserved_until"] <= self.now()]
            self.cart = [r for r in self.cart if r not in gone]
            return [{"user_id": r["user_id"], "quantity": r["quantity"], "is_set": bool(r["set_id"]),
                     "name": f"P{r['product_id'] or r['set_id']}", "name_ru": None, "unit": "piece",
                     "product_id": r["product_id"], "set_id": r["set_id"]}
                    for r in gone]
        raise AssertionError(f"unexpected fetch: {sql[:80]}")

    async def fetchrow(self, sql, *args):
        if "FROM cart WHERE user_id = $1 AND product_id = $2 FOR UPDATE" in sql:
            return next(({"id": r["id"], "quantity": r["quantity"]} for r in self.cart
                         if r["user_id"] == args[0] and r["product_id"] == args[1]), None)
        if "FROM cart WHERE user_id = $1 AND set_id = $2 FOR UPDATE" in sql:
            return next(({"id": r["id"], "quantity": r["quantity"]} for r in self.cart
                         if r["user_id"] == args[0] and r["set_id"] == args[1]), None)
        if "SELECT user_id, product_id, set_id FROM cart WHERE id" in sql:
            return next(({k: r[k] for k in ("user_id", "product_id", "set_id")}
                         for r in self.cart if r["id"] == args[0]), None)
        if sql.strip().startswith("UPDATE products SET quantity = quantity - $1"):
            qty, pid = args
            self.shelf[pid] -= qty
            return {"quantity": self.shelf[pid], "name": f"P{pid}", "low_stock_threshold": None}
        raise AssertionError(f"unexpected fetchrow: {sql[:80]}")

    async def fetchval(self, sql, *args):
        if "SELECT quantity FROM products WHERE id = $1 FOR UPDATE" in sql:
            return self.shelf.get(args[0])
        if "MIN(reserved_until)" in sql:
            live = [r["reserved_until"] for r in self.cart if r["user_id"] == args[0] and self.live(r)]
            return min(live) if live else None
        if "INSERT INTO cart_release_notices" in sql:
            self.notices.append({"user_id": args[0], "items": json.loads(args[1])})
            return len(self.notices)
        raise AssertionError(f"unexpected fetchval: {sql[:80]}")

    async def execute(self, sql, *args):
        if sql.startswith("DELETE FROM cart WHERE id"):
            self.cart = [r for r in self.cart if r["id"] != args[0]]
        elif "INSERT INTO cart (user_id, product_id" in sql or "INSERT INTO cart (user_id, set_id" in sql:
            is_set = "set_id" in sql.split("(")[1]
            self.cart.append({"id": self.next_id, "user_id": args[0],
                              "product_id": None if is_set else args[1], "set_id": args[1] if is_set else None,
                              "quantity": float(args[2]), "reserved_until": self.hold()})
            self.next_id += 1
        elif "UPDATE cart SET quantity = $1" in sql:
            for r in self.cart:
                if r["id"] == args[1]:
                    r.update(quantity=float(args[0]), reserved_until=self.hold())
        elif "UPDATE cart SET reserved_until" in sql and "WHERE user_id = $1" in sql:
            for r in self.cart:
                if r["user_id"] == args[0] and self.live(r):
                    r["reserved_until"] = self.hold()
        else:
            raise AssertionError(f"unexpected execute: {sql[:80]}")


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return False
        return _Ctx()


class _Base(unittest.TestCase):
    shelf = {1: 4.0}
    sets = {}

    def setUp(self):
        self.conn = FakeConn(self.shelf, self.sets)
        p = patch.object(database, "pool", FakePool(self.conn))
        p.start()
        self.addCleanup(p.stop)

    def take(self, user, qty, pid=1):
        async def go():
            async with self.conn.transaction():
                return await database._take_stock(self.conn, pid, qty, user)
        return run(go())


class FirstComeTest(_Base):
    """The owner's case: 4 coconut chips on the shelf."""

    def test_first_cart_holds_the_pieces(self):
        self.assertEqual(run(database.add_to_cart(ALI, 1, 4)), 4)
        self.assertEqual(run(database.add_to_cart(VALI, 1, 2)), 0)      # nothing free for Vali

    def test_second_buyer_gets_only_the_rest(self):
        run(database.add_to_cart(ALI, 1, 3))
        self.assertEqual(run(database.add_to_cart(VALI, 1, 2)), 1)      # capped at the 1 left

    def test_own_cart_grows_up_to_the_shelf(self):
        run(database.add_to_cart(ALI, 1, 2))
        self.assertEqual(run(database.add_to_cart(ALI, 1, 5)), 4)

    def test_set_quantity_is_capped_too(self):
        run(database.add_to_cart(VALI, 1, 1))
        run(database.add_to_cart(ALI, 1, 1))
        ali_line = next(r["id"] for r in self.conn.cart if r["user_id"] == ALI)
        self.assertEqual(run(database.set_cart_quantity(ali_line, 9)), 3)   # 4 on the shelf − Vali's 1

    def test_nothing_free_removes_a_shrunk_line(self):
        run(database.add_to_cart(ALI, 1, 2))
        self.conn.shelf[1] = 0                     # an admin wrote the stock off
        self.assertEqual(run(database.add_to_cart(ALI, 1, 1)), 0)
        self.assertFalse(self.conn.cart)


class WholePackTest(_Base):
    """Owner, 2026-11-06: "yarim kgni yarmini hisoblayapti" — a 500 g pack was
    carted as 0.5 at half the price. Every path rounds a fraction up to a pack."""

    def test_a_half_becomes_one_pack_and_a_fraction_the_next_pack(self):
        self.assertEqual(run(database.add_to_cart(ALI, 1, 0.5)), 1)
        line = next(r["id"] for r in self.conn.cart if r["user_id"] == ALI)
        self.assertEqual(run(database.set_cart_quantity(line, 1.5)), 2)
        self.assertEqual(database.whole_packs(3), 3)
        self.assertEqual(database.whole_packs(0), 0)

    def test_a_legacy_half_line_is_made_whole_when_touched(self):
        run(database.add_to_cart(ALI, 1, 1))
        self.conn.cart[0]["quantity"] = 0.5            # written before the fix
        self.assertEqual(run(database.add_to_cart(ALI, 1, 1)), 2)


class CheckoutTest(_Base):
    def test_order_never_takes_another_buyers_hold(self):
        run(database.add_to_cart(ALI, 1, 4))
        with self.assertRaises(InsufficientStockError) as ctx:
            self.take(VALI, 2)
        self.assertEqual(ctx.exception.available, 0)
        self.assertEqual(self.conn.shelf[1], 4)

    def test_holder_buys_what_they_hold(self):
        run(database.add_to_cart(ALI, 1, 4))
        row = self.take(ALI, 4)
        self.assertEqual(row["quantity"], 0)

    def test_others_take_only_the_unheld_part(self):
        run(database.add_to_cart(ALI, 1, 3))
        self.take(VALI, 1)
        with self.assertRaises(InsufficientStockError):
            self.take(GULI, 1)


class ExpiryTest(_Base):
    def expire(self, user):
        for r in self.conn.cart:
            if r["user_id"] == user:
                r["reserved_until"] = datetime.utcnow() - timedelta(minutes=1)

    def test_expired_hold_frees_the_stock(self):
        run(database.add_to_cart(ALI, 1, 4))
        self.expire(ALI)
        self.assertEqual(run(database.add_to_cart(VALI, 1, 2)), 2)

    def test_release_takes_lines_out_and_queues_one_notice(self):
        run(database.add_to_cart(ALI, 1, 4))
        run(database.add_to_cart(VALI, 1, 0))      # nothing free — no line
        self.expire(ALI)
        notices = run(database.release_expired_holds())
        self.assertEqual([n["user_id"] for n in notices], [ALI])
        self.assertEqual(notices[0]["items"][0]["quantity"], 4)
        self.assertEqual(notices[0]["items"][0]["product_id"], 1)    # «🔄 Savatga qayta solish» uchun
        self.assertFalse([r for r in self.conn.cart if r["user_id"] == ALI])

    def test_touching_the_cart_restarts_the_24_hours(self):
        run(database.add_to_cart(ALI, 1, 1))
        self.conn.cart[0]["reserved_until"] = datetime.utcnow() + timedelta(hours=2)
        run(database.add_to_cart(ALI, 1, 1))
        left = self.conn.cart[0]["reserved_until"] - datetime.utcnow()
        self.assertGreater(left, timedelta(hours=23))

    def test_checkout_extends_the_hold(self):
        run(database.add_to_cart(ALI, 1, 1))
        self.conn.cart[0]["reserved_until"] = datetime.utcnow() + timedelta(hours=1)
        run(database.extend_cart_hold(ALI))
        self.assertGreater(self.conn.cart[0]["reserved_until"] - datetime.utcnow(), timedelta(hours=23))

    def test_legacy_lines_hold_nothing(self):
        # Lines from before this shipped: reserved_until NULL.
        self.conn.cart.append({"id": 99, "user_id": ALI, "product_id": 1, "set_id": None,
                               "quantity": 4.0, "reserved_until": None})
        self.assertEqual(run(database.add_to_cart(VALI, 1, 4)), 4)
        self.assertEqual(run(database.release_expired_holds()), [])


class SetsTest(_Base):
    shelf = {1: 4.0, 2: 10.0}
    sets = {7: [(1, 2.0), (2, 1.0)]}               # a set = 2 × P1 + 1 × P2

    def test_a_set_holds_its_parts(self):
        self.assertEqual(run(database.add_to_cart(ALI, set_id=7, quantity=1)), 1)
        self.assertEqual(run(database.add_to_cart(VALI, 1, 4)), 2)     # 2 of P1 are in Ali's set

    def test_sets_are_capped_by_the_scarcest_part(self):
        self.assertEqual(run(database.add_to_cart(ALI, set_id=7, quantity=5)), 2)


class DisplayTest(_Base):
    def test_viewer_sees_what_is_free_and_band(self):
        run(database.add_to_cart(ALI, 1, 4))
        seen = run(database.apply_holds([{"id": 1, "name": "Kokos chips", "quantity": 4}], VALI))[0]
        self.assertEqual(seen["quantity"], 0)
        self.assertTrue(seen["held_out"])
        own = run(database.apply_holds([{"id": 1, "quantity": 4}], ALI))[0]
        self.assertEqual(own["quantity"], 4)                           # their own hold isn't hidden

    def test_stock_view_and_hold_end(self):
        run(database.add_to_cart(ALI, 1, 3))
        self.assertEqual(run(database.stock_view([1], VALI))[1], {"shelf": 4.0, "held": 3.0, "free": 1.0})
        self.assertIsNotNone(run(database.cart_hold_until(ALI)))
        self.assertIsNone(run(database.cart_hold_until(VALI)))


class MessagesTest(unittest.TestCase):
    def test_release_text_in_every_language(self):
        import cart_reservations as cr
        items = [{"name": "Kokos chipsi", "name_ru": "Кокосовые чипсы", "quantity": 4.0, "unit": "piece",
                  "is_set": False}]
        self.assertIn("sotuvga qaytarildi", cr.release_text(items, "uz"))
        self.assertIn("Kokos chipsi × 4", cr.release_text(items, "uz"))
        self.assertIn("вернулись в продажу", cr.release_text(items, "ru"))
        self.assertIn("Кокосовые чипсы", cr.release_text(items, "ru"))
        self.assertIn("қайтарилди", cr.release_text(items, "uz_cyr"))
        # Egasi, 2026-12-04: bron tugagani muloyim aytiladi, buyruq ohangisiz.
        self.assertIn("bron muddati tugadi", cr.release_text(items, "uz"))
        self.assertIn("Бронь вашей корзины закончилась", cr.release_text(items, "ru"))
        for word in ("qo'shing", "yozing"):
            self.assertNotIn(word, cr.release_text(items, "uz"))

    def test_hold_length_is_told_when_adding(self):
        # Egasi, 2026-12-04: "savat broni necha soatga ushlab turilishini ham avval ogohlantir".
        from handlers.cart import hold_note
        hours = database.RESERVE_HOURS
        self.assertIn(f"{hours} soat siz uchun saqlanadi", hold_note("uz"))
        self.assertIn(f"на {hours} ч", hold_note("ru"))
        self.assertIn("соат", hold_note("uz_cyr"))
        page = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "webapp", "index.html"),
                    encoding="utf-8").read()
        self.assertIn(f"{hours} soat siz uchun saqlanadi", page)    # the Mini App says the same number
        self.assertIn('id="cart-hold-note"', page)
        self.assertIn('id="checkout-hold-note"', page)
        self.assertTrue(hold_note("uz").startswith("😊"))

    def test_checkout_shows_the_hold_with_a_smile(self):
        # Egasi, 2026-12-05: "buyurtma qilish jarayonida ham savat bron qilish vaqti bor ekanini ko'rsat
        # tabassum smaylik bilan".
        from handlers import cart
        step = cart._step("uz", 2)
        self.assertIn("Qadam 2/6", step)
        self.assertIn(f"😊 <i>savatingiz {database.RESERVE_HOURS} soat siz uchun band</i>", step)
        until = datetime.utcnow() + timedelta(hours=2)
        with patch.object(database, "cart_hold_until", AsyncMock(return_value=until)):
            line = run(cart.checkout_hold_line(ALI, "uz"))
        self.assertTrue(line.startswith("😊 Savatingiz <b>"))
        self.assertIn("gacha siz uchun band", line)
        self.assertNotIn("rasmiylashtiring", line)                 # soft, not a command
        with patch.object(database, "cart_hold_until", AsyncMock(return_value=None)):
            self.assertEqual(run(cart.checkout_hold_line(ALI, "uz")), "")
        with patch.object(database, "cart_hold_until", AsyncMock(side_effect=RuntimeError)):
            self.assertEqual(run(cart.checkout_hold_line(ALI, "ru")), "")

    def test_hold_end_text(self):
        import cart_reservations as cr
        now = datetime(2026, 10, 14, 8, 0)                             # 13:00 Tashkent
        self.assertEqual(cr.hold_end_text(datetime(2026, 10, 14, 13, 40), "uz", now), "bugun 18:40")
        self.assertEqual(cr.hold_end_text(datetime(2026, 10, 14, 21, 0), "uz", now), "ertaga 02:00")
        self.assertEqual(cr.hold_end_text(datetime(2026, 10, 14, 21, 0), "ru", now), "завтра 02:00")

    def test_release_is_told_at_once_silently_at_night(self):
        # Egasi, 2026-12-05: "bron vaqti tugashi bilan xabar yubor" — kechasi ham, faqat ovozsiz.
        import cart_reservations as cr
        notice = {"id": 5, "user_id": ALI, "items": [{"name": "Kokos", "quantity": 1, "unit": "piece"}]}
        for night in (True, False):
            bot = AsyncMock()
            with patch.object(database, "release_expired_holds", AsyncMock(return_value=[notice])), \
                 patch.object(database, "pending_release_notices", AsyncMock(return_value=[notice])), \
                 patch.object(database, "mark_release_notice_sent", AsyncMock(return_value=True)), \
                 patch.object(database, "get_user_languages", AsyncMock(return_value={ALI: "uz"})), \
                 patch.object(cr, "recently_paying", AsyncMock(return_value=False)), \
                 patch.object(cr, "_quiet", return_value=night), patch.object(cr, "SEND_DELAY", 0):
                stats = run(cr.run_once(bot))
            self.assertEqual((stats["released"], stats["sent"]), (1, 1), night)
            call = bot.send_message.call_args
            self.assertEqual(call.kwargs["disable_notification"], night)
            self.assertIn("bron muddati tugadi", call.args[1])
            self.assertIn("xavotir olmang", call.args[1])

    def test_buyer_who_just_paid_gets_a_calm_explanation(self):
        # 2026-11-27: "men to'lov qilgan edim-ku, nega … sotuvga qaytarildi" — adminlar tekshiradi;
        # 2026-12-17: mijozga ham — avval xotirjamlik, keyin sabab va ixtiyoriy qadamlar.
        import cart_reservations as cr
        bot = AsyncMock()
        notice = {"id": 6, "user_id": ALI, "items": [{"name": "Lasos tushonkasi", "quantity": 2, "unit": "piece",
                                                       "product_id": 9, "set_id": None}]}
        with patch.object(database, "release_expired_holds", AsyncMock(return_value=[notice])), \
             patch.object(database, "pending_release_notices", AsyncMock(return_value=[notice])), \
             patch.object(database, "mark_release_notice_sent", AsyncMock(return_value=True)), \
             patch.object(database, "get_user_languages", AsyncMock(return_value={ALI: "uz"})), \
             patch.object(database, "get_user", AsyncMock(return_value={"full_name": "Салима"})), \
             patch.object(cr, "recently_paying", AsyncMock(return_value=True)), \
             patch.object(cr, "ADMIN_IDS", [1]), \
             patch.object(cr, "_quiet", return_value=False), patch.object(cr, "SEND_DELAY", 0):
            stats = run(cr.run_once(bot))
        self.assertEqual((stats["sent"], stats["held_back"]), (1, 1))
        calls = bot.send_message.call_args_list
        self.assertEqual([c.args[0] for c in calls], [1, ALI])           # admin, keyin mijoz
        self.assertIn("Lasos tushonkasi", calls[0].args[1])
        text = calls[1].args[1]
        self.assertTrue(text.index("xotirjam") < text.index("sotuvga qaytdi"))
        self.assertIn("Lasos tushonkasi × 2", text)
        self.assertIn("shu yerga yozsangiz", text)
        datas = [b.callback_data for row in calls[1].kwargs["reply_markup"].inline_keyboard for b in row]
        self.assertIn("bron_back:6", datas)
        for lang in ("ru", "uz_cyr"):
            self.assertIn("🔄", cr.paying_release_text(notice["items"], lang) + "🔄")

    def test_put_back_fills_what_is_missing(self):
        import cart_reservations as cr
        items = [{"name": "A", "quantity": 2, "product_id": 1, "set_id": None},
                 {"name": "B", "quantity": 3, "product_id": 2, "set_id": None},
                 {"name": "Set", "quantity": 1, "product_id": None, "set_id": 7},
                 {"name": "Eski", "quantity": 1}]                    # eski xabar — id yo'q
        cart = [{"product_id": 1, "set_id": None, "cart_quantity": 1}]
        added = AsyncMock(side_effect=lambda uid, product_id=None, quantity=1, set_id=None:
                          {1: 2.0, 2: 1.0}.get(product_id, 1.0))
        with patch.object(database, "get_cart", AsyncMock(return_value=cart)), \
             patch.object(database, "add_to_cart", added):
            full, short = run(cr.put_back(ALI, items))
        self.assertEqual(full, ["A", "Set"])
        self.assertEqual(short, ["B"])
        self.assertEqual(added.await_args_list[0].kwargs["quantity"], 1.0)   # 2 kerak, 1 tasi bor edi
        self.assertFalse(cr._can_put_back([{"name": "Eski", "quantity": 1}]))

    def test_old_notice_without_ids_has_no_put_back_button(self):
        import cart_reservations as cr
        datas = [b.callback_data for row in cr.release_keyboard("uz").inline_keyboard for b in row]
        self.assertEqual(datas, ["catalog"])
        datas = [b.callback_data for row in cr.release_keyboard("uz", 5).inline_keyboard for b in row]
        self.assertEqual(datas, ["bron_back:5", "catalog"])

    def test_recent_order_or_pending_checkout_counts_as_paying(self):
        import cart_reservations as cr
        from datetime import datetime
        with patch.object(database, "get_user_orders", AsyncMock(return_value=[
                {"status": "confirmed", "created_at": datetime.utcnow()}])):
            self.assertTrue(run(cr.recently_paying(ALI)))
        with patch.object(database, "get_user_orders", AsyncMock(return_value=[])), \
                patch.object(database, "get_pending_checkout", AsyncMock(return_value={"data": {}})):
            self.assertTrue(run(cr.recently_paying(ALI)))


class BotCardTest(unittest.TestCase):
    def test_sold_out_note_becomes_band(self):
        import product_card
        from locales import get_text
        # PR #71: the sold-out note is one of product_out_of_stock_0..4.
        card = "📦 Kokos chips\n\n" + get_text("product_out_of_stock_0", "uz")
        out = product_card.mark_held(card, {"held_out": True}, "uz")
        self.assertIn(get_text("product_held_out", "uz", hours=database.RESERVE_HOURS), out)
        self.assertIn(f"{database.RESERVE_HOURS} soat", out)
        self.assertNotIn(get_text("product_out_of_stock_0", "uz"), out)
        self.assertEqual(product_card.mark_held(card, {"held_out": False}, "uz"), card)

    def test_any_sold_out_wording_is_swapped(self):
        # PR #71 picks one of several product_out_of_stock_N notes.
        import locales
        import product_card
        with patch.dict(locales.TEXTS, {"product_out_of_stock_3": {"uz": "Tugab qoldi — tez orada qaytadi"}}):
            out = product_card.mark_held("X\n\nTugab qoldi — tez orada qaytadi", {"held_out": True}, "uz")
        self.assertNotIn("Tugab qoldi", out)
        self.assertIn("Hozircha band", out)


class MiniAppTest(_Base):
    def test_cards_show_band_not_sold_out(self):
        import webapp_server
        run(database.add_to_cart(ALI, 1, 4))
        product = {"id": 1, "name": "Kokos chips", "price": 50000, "quantity": 4, "unit": "piece",
                   "category": "snacks", "discount_percent": 0, "discount_until": None}
        with patch("bot_discount.display_prices", AsyncMock(return_value=[None])):
            seen = run(webapp_server._serialize_products([product], "uz", VALI))[0]
            own = run(webapp_server._serialize_products([product], "uz", ALI))[0]
        self.assertTrue(seen["out_of_stock"] and seen["held_out"])
        self.assertFalse(own["out_of_stock"] or own["held_out"])

    def test_band_layer_is_wired_into_the_page(self):
        page = open(os.path.join(os.path.dirname(database.__file__), "webapp", "index.html"),
                    encoding="utf-8").read()
        self.assertIn("function markHeld(", page)
        self.assertIn("p.held_out", page)
        self.assertIn("reason === 'held'", page)
        for key in ("heldOut", "heldLimit", "addedPartly"):
            self.assertEqual(page.count(key + ":"), 2, key)


class WarningTimingTest(unittest.TestCase):
    """12 h hold (owner, 2026-12-05: "12 soat band qil, har 4 soatda eslatib tur"): a reminder at 4 h,
    the warning with the end time at 8 h, the release at 12 h."""

    def test_twelve_hour_hold_reminds_every_four_hours(self):
        import abandoned_cart as ac
        self.assertEqual(database.RESERVE_HOURS, 12)
        self.assertEqual(ac.STAGES, ((1, 4 * 60, 8 * 60), (2, 8 * 60, 12 * 60)))
        self.assertEqual(ac.WARN_STAGE, 2)

    def test_daytime_uses_the_normal_window(self):
        import abandoned_cart as ac
        self.assertEqual(ac.warn_min_idle(3 * 60, datetime(2026, 10, 14, 15, 0)), 3 * 60)

    def test_last_call_before_the_night(self):
        import abandoned_cart as ac
        # 20:40: every 6 h hold ends before 09:00 — warn now, but not a cart
        # touched minutes ago (at least an hour idle).
        self.assertEqual(ac.warn_min_idle(3 * 60, datetime(2026, 10, 14, 20, 40)), 60)
        # A long hold: only the ones ending before the morning (740 min away).
        with patch.object(ac, "HOLD_MINUTES", 24 * 60):
            self.assertEqual(ac.warn_min_idle(20 * 60, datetime(2026, 10, 14, 20, 40)), 24 * 60 - 740)

    def test_the_three_hour_message_is_the_warning(self):
        import abandoned_cart as ac
        until = datetime.utcnow() + timedelta(hours=3)
        items = [{"product_id": 1, "name": "Kokos chips", "name_ru": None, "price": 50000, "cart_quantity": 2,
                  "unit": "piece", "stock": 4, "discount_percent": 0, "discount_until": None}]
        with patch.object(database, "get_cart", AsyncMock(return_value=items)), \
             patch.object(database, "cart_hold_until", AsyncMock(return_value=until)), \
             patch("bot_discount.percent_for", AsyncMock(return_value=0)), \
             patch("bot_discount.cart_saving", AsyncMock(return_value=0)), \
             patch("gift_campaign.cart_hint", AsyncMock(return_value="")), \
             patch("handlers.cart._quick_order_ready", AsyncMock(return_value=False)):
            text, _, _ = run(ac.build_reminder(ALI, ac.WARN_STAGE, "uz"))
            first, _, _ = run(ac.build_reminder(ALI, 1, "uz"))
        self.assertIn("gacha siz uchun band", text)
        self.assertIn("sotuvga qaytadi", text)
        self.assertIn("gacha siz uchun band turadi", first)   # the 4 h reminder also says until when
        # Egasi, 2026-12-05: "muloyimroq bo'lsin" — iltimos ohangi, buyruq va undov yo'q.
        for msg in (text, first):
            self.assertIn("😊", msg)
            self.assertIn("rasmiylashtirsangiz bo'ladi", msg)
            self.assertNotIn("!", msg)
            self.assertNotIn("rasmiylashtirmasangiz", msg)


class HeldWaitlistTest(unittest.TestCase):
    """Owner, 2026-10-16: "so'ragan odamga push borsin siz so'ragan mahsulot
    qaytdi deb" — a buyer refused a held product is put on its waitlist."""

    def test_refused_in_the_bot_goes_on_the_waitlist_and_is_told_so(self):
        import cart_reservations as cr
        import restock_notify
        view = {5: {"shelf": 3, "held": 3, "free": 0}}
        with patch.object(database, "stock_view", AsyncMock(return_value=view)), \
             patch.object(restock_notify, "subscribe", AsyncMock(return_value="added")) as sub:
            text = run(cr.limit_text(ALI, "uz", 5))
        sub.assert_awaited_once_with(ALI, 5, "uz", "held")
        self.assertIn(f"{database.RESERVE_HOURS} soat ichida", text)
        self.assertIn("xabar beramiz", text)

    def test_a_set_or_a_really_empty_shelf_makes_no_promise(self):
        import cart_reservations as cr
        import restock_notify
        with patch.object(database, "stock_view", AsyncMock(return_value={5: {"shelf": 0, "held": 0, "free": 0}})), \
             patch.object(restock_notify, "subscribe", AsyncMock()) as sub:
            text = run(cr.limit_text(ALI, "uz", 5))
        sub.assert_not_awaited()
        self.assertNotIn("xabar beramiz", text)

        class Conn:
            async def fetch(self, *a):
                return [{"product_id": 5, "quantity": 1}]
        with patch.object(database, "pool", FakePool(Conn())), \
             patch.object(database, "stock_view", AsyncMock(return_value={5: {"shelf": 3, "held": 3, "free": 0}})), \
             patch.object(restock_notify, "subscribe", AsyncMock()) as sub:
            text = run(cr.limit_text(ALI, "uz", set_id=9))
        sub.assert_not_awaited()
        self.assertIn(f"{database.RESERVE_HOURS} soat", text)

    def test_waiters_hear_right_after_a_release_in_daytime(self):
        import cart_reservations as cr
        import restock_notify
        bot = AsyncMock()
        notice = {"id": 5, "user_id": ALI, "items": [{"name": "Kokos", "quantity": 1, "unit": "piece"}]}
        with patch.object(database, "release_expired_holds", AsyncMock(return_value=[notice])), \
             patch.object(database, "pending_release_notices", AsyncMock(return_value=[])), \
             patch.object(restock_notify, "run_once", AsyncMock()) as sweep:
            with patch.object(cr, "_quiet", return_value=True):
                run(cr.run_once(bot))
            sweep.assert_not_awaited()                      # night: in the morning
            with patch.object(cr, "_quiet", return_value=False):
                run(cr.run_once(bot))
            sweep.assert_awaited_once_with(bot)

    def test_due_waits_count_what_other_carts_hold(self):
        seen = {}

        class Conn:
            async def fetch(self, sql, *args):
                seen["sql"] = sql
                return []
        with patch.object(database, "pool", FakePool(Conn())):
            run(database.get_restock_due())
        self.assertIn("reserved_until", seen["sql"])          # live holds are subtracted
        self.assertIn("h.user_id <> w.user_id", seen["sql"])  # but not the waiter's own
        self.assertIn("w.source", seen["sql"])

    def test_mini_app_refusal_puts_the_buyer_on_the_list(self):
        import cart_reservations as cr
        import webapp_server

        class Req(dict):
            async def json(self):
                return {"product_id": 5, "quantity": 1}
        req = Req(user_id=ALI, user_lang="ru", telegram_user={"id": ALI, "first_name": "Ali"})
        req.app = {"bot": None}
        with patch.object(database, "get_product", AsyncMock(return_value={"id": 5, "quantity": 3})), \
             patch.object(database, "get_cart_line_for_product", AsyncMock(return_value=(None, 0))), \
             patch.object(webapp_server, "get_user", AsyncMock(return_value={"user_id": ALI})), \
             patch.object(webapp_server, "create_user", AsyncMock()), \
             patch.object(webapp_server, "add_to_cart", AsyncMock(return_value=0)), \
             patch.object(webapp_server, "_limit_reason", AsyncMock(return_value="held")), \
             patch.object(cr, "wait_for_hold", AsyncMock(return_value=True)) as wait:
            resp = run(webapp_server.api_cart_add(req))
        self.assertEqual(resp.status, 409)
        self.assertEqual(json.loads(resp.text), {"error": "held", "waiting": True})
        wait.assert_awaited_once_with(ALI, 5, "ru", "held")

    def test_the_ai_seller_puts_the_buyer_on_the_list_too(self):
        import ai_sales
        import cart_reservations as cr
        with patch.object(database, "get_product", AsyncMock(return_value={
                 "id": 5, "name": "Kokos chips", "unit": "piece", "quantity": 3, "is_active": 1})), \
             patch.object(database, "get_cart_line_for_product", AsyncMock(return_value=(None, 0))), \
             patch.object(database, "add_to_cart", AsyncMock(return_value=0)), \
             patch.object(database, "get_user_language", AsyncMock(return_value="uz")), \
             patch.object(cr, "wait_for_hold", AsyncMock(return_value=True)) as wait:
            out = run(ai_sales._tool_add(ALI, {"mahsulot_id": 5, "miqdor": 1}))
        wait.assert_awaited_once_with(ALI, 5, "uz", "held")
        self.assertTrue(out.startswith("Xato:"))
        self.assertIn("kutish ro'yxatiga", out)
        self.assertIn(f"{database.RESERVE_HOURS} soat", out)


if __name__ == "__main__":
    unittest.main()
