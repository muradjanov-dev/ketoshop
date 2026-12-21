"""Egasi, 2026-12-17: savat ≠ buyurtma eslatmasi, AI tugma, Oylik savat kartasi,
steviya popup 3 kirishda bir, kuryer xaritasidan panelga qaytish, faqat-kuryer menyusi."""
import asyncio
import re
import unittest
from pathlib import Path
from unittest import mock

import admin_web
import keyboards
import roles
from handlers.cart import hold_note

ROOT = Path(__file__).resolve().parent.parent
INDEX = (ROOT / "webapp" / "index.html").read_text(encoding="utf-8")
ADMIN = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
NAV = (ROOT / "webapp" / "nav.html").read_text(encoding="utf-8")


class CartNotOrderTests(unittest.TestCase):
    def test_bot_says_cart_is_not_an_order(self):
        self.assertTrue(hold_note("uz").startswith("😊"))
        self.assertIn("Bu hali buyurtma emas", hold_note("uz"))
        self.assertIn("Buyurtma berish", hold_note("uz"))
        self.assertIn("Это ещё не заказ", hold_note("ru"))
        self.assertIn("буюртма эмас", hold_note("uz_cyr"))

    def test_site_shows_banner_pill_and_toast(self):
        self.assertIn('id="cart-not-order"', INDEX)
        self.assertIn('id="cart-pill"', INDEX)
        self.assertIn("function syncCartReminder", INDEX)
        self.assertEqual(INDEX.count("cartNotOrder:"), 2)
        self.assertEqual(INDEX.count("t.addedNotOrder || t.addedToCart"), 2)


class AssistantTests(unittest.TestCase):
    def test_hidden_while_cart_has_items_and_no_nudge(self):
        self.assertIn("cartHasItems()", INDEX)
        self.assertNotIn("else setTimeout(nudge, NUDGE_AFTER);", INDEX)


class OylikSavatTests(unittest.TestCase):
    def test_big_card_on_home_catalog_and_cart(self):
        self.assertIn(".osav-big {", INDEX)
        self.assertIn("['page-home', 'page-catalog', 'page-cart']", INDEX)
        self.assertEqual(INDEX.count("osavTitle:"), 2)


class TopOfferTests(unittest.TestCase):
    def test_every_third_visit(self):
        self.assertIn("TOP_EVERY = 5", INDEX)
        self.assertIn("cs.getItem(TOP_VISITS_KEY", INDEX)
        self.assertIn("await topOfferTurnReady;", INDEX)
        self.assertIn("if (!topOfferTurn) return false;", INDEX)
        self.assertIn("if (topOfferTurn && seen !== topOfferDay()) topOfferPopup(0);", INDEX)


class CourierBackTests(unittest.TestCase):
    def test_token_roundtrip_and_expiry(self):
        tok = admin_web.courier_link_token(42, now=1000)
        self.assertEqual(admin_web.courier_link_uid(tok, now=1001), 42)
        self.assertIsNone(admin_web.courier_link_uid(tok, now=1000 + admin_web.COURIER_LINK_TTL + 1))
        uid, exp, sig = tok.split(".")
        self.assertIsNone(admin_web.courier_link_uid(f"43.{exp}.{sig}", now=1001))
        self.assertIsNone(admin_web.courier_link_uid("garbage", now=1001))

    def test_kuryer_header_opens_board_only_for_couriers(self):
        seen = {}

        async def handler(request):
            seen["actor"] = request["courier_actor"]
            return "ok"

        wrapped = admin_web.require_courier_auth(handler)

        class Req(dict):
            def __init__(self, header):
                super().__init__()
                self.headers = {"Authorization": header}
                self.cookies = {}

        tok = admin_web.courier_link_token(77)
        with mock.patch.object(admin_web.database, "get_courier_ids", mock.AsyncMock(return_value=[77])):
            self.assertEqual(asyncio.run(wrapped(Req("kuryer " + tok))), "ok")
            self.assertEqual(seen["actor"], 77)
        with mock.patch.object(admin_web.database, "get_courier_ids", mock.AsyncMock(return_value=[])):
            res = asyncio.run(wrapped(Req("kuryer " + tok)))
            self.assertEqual(res.status, 401)

    def test_panel_passes_back_and_nav_uses_it(self):
        self.assertIn("'&back='+encodeURIComponent(KB_BACK)", ADMIN)
        self.assertIn("/admin/api/courier/backlink", ADMIN)
        self.assertIn("var back=q.get('back')", NAV)
        self.assertTrue(re.search(r"\$\('back'\)\.href=location\.origin\+back", NAV))


class CourierOnlyMenuTests(unittest.TestCase):
    def test_courier_only_staff_sees_courier_menu(self):
        token = roles.current.set(frozenset({"courier"}))
        try:
            kb = keyboards.main_menu_keyboard("uz")
        finally:
            roles.current.reset(token)
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        self.assertIn("courier:new_orders", data)
        self.assertNotIn("catalog", data)
        self.assertIn("help", data)

    def test_buyer_menu_unchanged(self):
        data = [b.callback_data for row in keyboards.main_menu_keyboard("uz").inline_keyboard for b in row]
        self.assertIn("catalog", data)
        self.assertNotIn("courier:new_orders", data)


if __name__ == "__main__":
    unittest.main()


class TableCourierMenuTests(unittest.TestCase):
    """/addcourier bilan qo'shilgan kuryer ham botda faqat kuryer menyusini ko'radi."""

    def _menu_through_middleware(self, uid):
        import config
        from aiogram.types import Chat, Message, User
        from datetime import datetime
        msg = Message(message_id=1, date=datetime.now(), chat=Chat(id=uid, type="private"),
                      from_user=User(id=uid, is_bot=False, first_name="K"), text="/start")
        out = {}

        async def handler(event, data):
            out["kb"] = keyboards.main_menu_keyboard("uz")
        asyncio.run(roles.GrantMiddleware()(handler, msg, {}))
        return [b.callback_data for row in out["kb"].inline_keyboard for b in row]

    def test_table_courier_gets_courier_menu(self):
        import config
        config.COURIER_TABLE_IDS.add(990001)
        try:
            data = self._menu_through_middleware(990001)
        finally:
            config.COURIER_TABLE_IDS.discard(990001)
        self.assertIn("courier:new_orders", data)
        self.assertNotIn("catalog", data)
        self.assertFalse(roles.has(990001, "courier"))   # /rmcourier hali ishlaydi

    def test_buyer_keeps_shop_menu(self):
        data = self._menu_through_middleware(990002)
        self.assertIn("catalog", data)


class NewCourierSeedTests(unittest.TestCase):
    def test_490549871_is_courier_only(self):
        self.assertIn((490549871, frozenset({"courier"})), roles.SEED)
