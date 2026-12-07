"""🔎 Buyurtmani raqami bo'yicha qidirish — admin «Buyurtmalar», kuryer paneli
(/courier) va web «Kuryer paneli» (egasi, 2026-12-07). Hech narsa yuborilmaydi."""
import asyncio
import json
import os
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")
os.environ.setdefault("ADMIN_WEB_PASSWORD", "test")

from aiohttp import web
from aiohttp.test_utils import make_mocked_request

import admin_web
import database
import keyboards
from handlers import courier, order_search as osr


def order(**changes):
    return dict({"id": 1234, "status": "confirmed", "total": 250000, "customer_name": "Ali",
                 "phone": "+998 90 123 45 67", "address": "Chilonzor", "delivery_method": "courier",
                 "courier_id": None, "created_at": datetime(2026, 12, 7, 10, 30),
                 "latitude": None, "longitude": None}, **changes)


def callbacks(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row]


class ParseTest(unittest.TestCase):
    def test_order_numbers(self):
        for text in ("1234", "#1234", " № 1234 ", "001234"):
            self.assertEqual(osr.parse_query(text), ("id", "1234"), text)

    def test_phones_by_their_last_nine_digits(self):
        for text in ("+998 90 123-45-67", "998901234567", "90 123 45 67", "(90) 1234567"):
            self.assertEqual(osr.parse_query(text), ("phone", "901234567"), text)

    def test_words_are_not_a_query(self):
        for text in ("", "salom", "#12a", "+12"):
            self.assertIsNone(osr.parse_query(text), text)


class ButtonsTest(unittest.TestCase):
    def test_orders_menu_has_the_search(self):
        for lang in ("uz", "ru"):
            self.assertIn("osearch:admin", callbacks(keyboards.admin_order_filter_keyboard(lang, {})))

    def test_courier_panel_has_the_search(self):
        self.assertIn("osearch:courier", callbacks(courier.get_courier_keyboard("uz")))


class FakeState:
    def __init__(self):
        self.state = None

    async def set_state(self, s):
        self.state = s

    async def clear(self):
        self.state = None


def message(text, user_id=917456291):
    sent = []

    async def answer(text, **kw):
        m = SimpleNamespace(text=text, kw=kw, edit_text=AsyncMock())
        sent.append(m)
        return m
    return SimpleNamespace(text=text, from_user=SimpleNamespace(id=user_id), answer=answer,
                           answer_location=AsyncMock()), sent


class AdminFlowTest(unittest.TestCase):
    def run_query(self, text, *, found=None, phone_rows=(), admin=True):
        msg, sent = message(text)
        state = FakeState()
        state.state = osr.OrderSearch.admin
        render = AsyncMock(return_value=True)
        with patch.object(osr, "ADMIN_IDS", [917456291] if admin else []), \
                patch.object(database, "get_user_language", AsyncMock(return_value="uz")), \
                patch.object(database, "get_order", AsyncMock(return_value=found)), \
                patch.object(database, "find_orders_by_phone", AsyncMock(return_value=list(phone_rows))) as by_phone, \
                patch("handlers.seller.render_order_card", render):
            asyncio.run(osr.admin_query(msg, state))
        return sent, state, render, by_phone

    def test_number_opens_the_order_card(self):
        sent, state, render, _ = self.run_query("#1234", found=order())
        self.assertIsNone(state.state)
        shim, order_id = render.await_args.args
        self.assertEqual(order_id, 1234)
        self.assertIs(shim.message, sent[0])            # the card is drawn in the new message
        self.assertEqual(shim.from_user.id, 917456291)

    def test_unknown_number_keeps_asking(self):
        sent, state, render, _ = self.run_query("99999", found=None)
        render.assert_not_awaited()
        self.assertIn("topilmadi", sent[0].text)
        self.assertEqual(state.state, osr.OrderSearch.admin)

    def test_phone_lists_that_buyers_orders(self):
        rows = [order(id=1300, status="delivered"), order(id=1200)]
        sent, state, _, by_phone = self.run_query("+998 90 123 45 67", phone_rows=rows)
        self.assertEqual(by_phone.await_args.args, ("901234567",))
        cbs = callbacks(sent[0].kw["reply_markup"])
        self.assertEqual(cbs[:2], ["seller_order:1300", "seller_order:1200"])
        self.assertIn("osearch:admin", cbs)
        self.assertIsNone(state.state)

    def test_not_an_admin_gets_nothing(self):
        sent, state, render, _ = self.run_query("1234", found=order(), admin=False)
        self.assertEqual(sent, [])
        render.assert_not_awaited()
        self.assertIsNone(state.state)


class CourierViewTest(unittest.TestCase):
    def test_waiting_order_can_be_taken(self):
        _, kb = osr.courier_view(order(), 5)
        self.assertEqual(callbacks(kb)[:2], ["courier:ready:1234:0", "courier:pickup:1234:0"])

    def test_ready_order_only_goes_on_the_road(self):
        _, kb = osr.courier_view(order(status="ready"), 5)
        self.assertEqual(callbacks(kb)[0], "courier:pickup:1234:0")
        self.assertNotIn("courier:ready:1234:0", callbacks(kb))

    def test_my_order_on_the_road(self):
        _, kb = osr.courier_view(order(status="shipped", courier_id=5), 5)
        self.assertEqual(callbacks(kb)[:2], ["courier:delivered:1234:0", "courier:cancel:1234:0"])

    def test_someone_elses_or_finished_order_has_no_actions(self):
        for o in (order(status="shipped", courier_id=6), order(status="delivered", courier_id=5),
                  order(delivery_method="pickup")):
            text, kb = osr.courier_view(o, 5)
            self.assertEqual(callbacks(kb), ["osearch:courier", "courier:menu"])
            self.assertIn("#1234", text)

    def test_customer_text_is_escaped(self):
        text, _ = osr.courier_view(order(customer_name="<b>x</b>"), 5)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", text)


class CourierFlowTest(unittest.TestCase):
    def run_query(self, text, found):
        msg, sent = message(text, user_id=5)
        state = FakeState()
        state.state = osr.OrderSearch.courier
        with patch("handlers.courier.is_courier", AsyncMock(return_value=True)), \
                patch.object(database, "get_order", AsyncMock(return_value=found)):
            asyncio.run(osr.courier_query(msg, state))
        return sent, state, msg

    def test_found_with_its_pin(self):
        sent, state, msg = self.run_query("1234", order(latitude=41.3, longitude=69.2))
        self.assertIn("Buyurtma #1234", sent[0].text)
        msg.answer_location.assert_awaited_once()
        self.assertIsNone(state.state)

    def test_phone_is_not_for_couriers(self):
        sent, state, _ = self.run_query("+998901234567", order())
        self.assertIn("Buyurtma raqamini", sent[0].text)
        self.assertEqual(state.state, osr.OrderSearch.courier)


class WebBoardTest(unittest.TestCase):
    def call(self, rows):
        req = make_mocked_request("GET", "/admin/api/courier/orders/1234", match_info={"id": "1234"})
        get = AsyncMock(return_value=rows)
        with patch.object(admin_web, "_authed", return_value=True), \
                patch.object(database, "get_courier_board_orders", get):
            resp = asyncio.run(admin_web.api_courier_order(req))
        return resp.status, json.loads(resp.body), get

    def test_one_card_by_number(self):
        status, body, get = self.call([order(status="delivered")])
        self.assertEqual(status, 200)
        self.assertEqual(get.await_args.kwargs, {"order_id": 1234})
        self.assertEqual((body["order"]["id"], body["order"]["column"]), (1234, "done"))

    def test_missing_number(self):
        status, body, _ = self.call([])
        self.assertEqual(status, 404)
        self.assertIn("#1234", body["error"])

    def test_route_and_page_hooks(self):
        app = web.Application()
        admin_web.setup_admin_routes(app)
        gets = {r.resource.canonical for r in app.router.routes() if r.method == "GET"}
        self.assertIn("/admin/api/courier/orders/{id}", gets)
        html = (Path(__file__).parent.parent / "webapp" / "admin.html").read_text(encoding="utf-8")
        for hook in ('id="kbFindBtn"', "function kbFindOpen", "'/admin/api/courier/orders/'+id",
                     "KB_FOUND.get(id)"):
            self.assertIn(hook, html)


class BoardQueryTest(unittest.TestCase):
    def test_single_order_query(self):
        conn = MagicMock(fetch=AsyncMock(return_value=[]))

        class Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False
        with patch.object(database, "pool", MagicMock(acquire=MagicMock(return_value=Ctx()))):
            asyncio.run(database.get_courier_board_orders(order_id=1234))
        sql, *args = conn.fetch.await_args.args
        self.assertIn("SELECT id FROM orders WHERE id = $1", sql)
        self.assertEqual(args, [1234])


if __name__ == "__main__":
    unittest.main()
