"""Mahsulotni o'zgartirgandan keyin o'sha joyga qaytish (egasi, 2026-12-08:
"mahsulot qidirib mahsulot o'zgartirish bo'limida nimanidur o'zgartirsam yana
boshiga qaytib qolmasin huddi usha joyga yoki undan bitta avvalgi holatga
qaytsin"). Bazaga va Telegram'ga murojaat yo'q."""
import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from handlers import seller  # noqa: E402

import roles  # noqa: E402

ADMIN = 42
PRODUCT = {"id": 9, "name": "Bodom uni 1kg & co", "seller_id": ADMIN, "price": 150000, "is_active": 1,
           "photo_id": None, "image_url": None}


def run(coro):
    return asyncio.run(coro)


class FakeState:
    """Just enough of FSMContext: data survives until clear()."""

    def __init__(self, data=None):
        self.data, self.state = dict(data or {}), None

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, data=None, **kw):
        self.data.update(data or {}, **kw)
        return dict(self.data)

    async def set_state(self, s=None):
        self.state = s

    async def clear(self):
        self.data, self.state = {}, None


def callbacks(kb):
    return [b.callback_data for row in kb.inline_keyboard for b in row]


def back(kb):
    return kb.inline_keyboard[-1][-1].callback_data


def callback(data):
    cb = MagicMock()
    cb.data = data
    cb.from_user = SimpleNamespace(id=ADMIN)
    cb.message = MagicMock()
    cb.answer = AsyncMock()
    return cb


def message(text):
    m = MagicMock()
    m.text = text
    m.from_user = SimpleNamespace(id=ADMIN)
    m.chat = SimpleNamespace(id=ADMIN)
    m.answer = AsyncMock()
    return m


class Base(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(seller, "ADMIN_IDS", [ADMIN]),
                  patch.object(seller, "get_user_language", AsyncMock(return_value="uz")),
                  patch.object(seller, "get_product", AsyncMock(return_value=dict(PRODUCT))),
                  patch.object(seller, "admin_search_products", AsyncMock(return_value=[dict(PRODUCT)]))):
            p.start()
            self.addCleanup(p.stop)


class SearchTest(Base):
    def test_results_remember_the_query_and_mark_the_buttons(self):
        state, m = FakeState({"lang": "uz"}), message("bodom")
        run(seller.find_product_results(m, state))
        self.assertEqual(state.data["edit_origin"], "search")
        self.assertEqual(state.data["edit_search"], "bodom")
        kb = m.answer.await_args.kwargs["reply_markup"]
        self.assertIn("edit_prod:9:s", callbacks(kb))

    def test_menu_opened_from_search_goes_back_to_the_results(self):
        state = FakeState({"edit_origin": "search", "edit_search": "bodom"})
        with patch.object(seller, "_send_with_optional_photo", AsyncMock()) as show:
            run(seller.start_edit_product(callback("edit_prod:9:s"), state))
        kb = show.await_args.args[2]
        self.assertEqual(back(kb), "seller:find_again")
        self.assertIn("editf:price:9", callbacks(kb))
        self.assertIn("&amp;", show.await_args.args[1])               # the name is escaped

    def test_find_again_shows_the_same_query(self):
        state = FakeState({"edit_origin": "search", "edit_search": "bodom"})
        with patch.object(seller, "_send_with_optional_photo", AsyncMock()) as show:
            run(seller.find_product_again(callback("seller:find_again"), state))
        seller.admin_search_products.assert_awaited_with("bodom")
        self.assertIn("edit_prod:9:s", callbacks(show.await_args.args[2]))

    def test_find_again_without_a_query_asks_for_one(self):
        state = FakeState()
        cb = callback("seller:find_again")
        cb.message.answer = AsyncMock()
        run(seller.find_product_again(cb, state))
        self.assertEqual(state.state, seller.EditProductStates.waiting_search)


class ListTest(Base):
    def test_menu_opened_from_a_list_page_goes_back_to_that_page(self):
        state = FakeState()
        with patch.object(seller, "_send_with_optional_photo", AsyncMock()) as show:
            run(seller.start_edit_product(callback("edit_prod:9:3"), state))
        self.assertEqual(back(show.await_args.args[2]), "view_prod:9:3")
        self.assertEqual((state.data["edit_origin"], state.data["edit_page"]), ("list", 3))

    def test_back_from_media_keeps_where_it_came_from(self):
        state = FakeState({"edit_origin": "search", "edit_search": "bodom"})
        with patch.object(seller, "_send_with_optional_photo", AsyncMock()) as show:
            run(seller.start_edit_product(callback("edit_prod:9"), state))
        self.assertEqual(back(show.await_args.args[2]), "seller:find_again")

    def test_roles_let_product_staff_go_back_to_search(self):
        self.assertIn("seller:find_again", roles.SECTIONS["products"]["calls"])


class AfterEditTest(Base):
    def _edit(self, field, value, nav):
        state = FakeState(dict(nav, lang="uz", edit_field=field, edit_product_id=9))
        m = message(value)
        with patch.object(seller, "update_product", AsyncMock()) as update, \
                patch.object(seller, "send_product_message", AsyncMock()) as sent, \
                patch.object(seller, "_build_my_products_view", AsyncMock()) as listing:
            run(seller.process_edit_value(m, state))
        return state, update, sent, listing

    def test_price_edit_returns_to_the_same_products_menu(self):
        state, update, sent, listing = self._edit("price", "160 000", {"edit_origin": "search", "edit_search": "bodom"})
        update.assert_awaited_once_with(9, price=160000.0)
        listing.assert_not_awaited()                                    # not the start of the list
        text, kb = sent.await_args.args[3], sent.await_args.args[4]
        self.assertTrue(text.startswith("✅ Mahsulot yangilandi"))
        self.assertIn("nimani o'zgartirmoqchisiz", text)
        self.assertIn("editf:quantity:9", callbacks(kb))                # the next field is one tap away
        self.assertEqual(back(kb), "seller:find_again")                 # one step back = the results
        # the way back survives the edit's state.clear()
        self.assertEqual(state.data, {"edit_origin": "search", "edit_search": "bodom"})
        self.assertIsNone(state.state)

    def test_from_a_list_page_back_is_that_page(self):
        _, _, sent, _ = self._edit("cost_price", "90000", {"edit_origin": "list", "edit_page": 4})
        self.assertEqual(back(sent.await_args.args[4]), "view_prod:9:4")

    def test_category_pick_also_returns_to_the_menu(self):
        state = FakeState({"edit_origin": "search", "edit_search": "bodom"})
        cb = callback(f"editcat:9:{next(iter(seller.CATEGORIES))}")
        with patch.object(seller, "update_product", AsyncMock()), \
                patch.object(seller, "send_product_message", AsyncMock()) as sent:
            run(seller.process_edit_category(cb, state))
        self.assertEqual(back(sent.await_args.args[4]), "seller:find_again")

    def test_deleted_meanwhile_falls_back_to_the_list_page(self):
        seller.get_product.return_value = None
        with patch.object(seller, "update_product", AsyncMock()), \
                patch.object(seller, "_build_my_products_view", AsyncMock(return_value=("Ro'yxat", None))) as listing:
            state = FakeState({"lang": "uz", "edit_field": "price", "edit_product_id": 9, "edit_page": 2})
            m = message("100")
            run(seller.process_edit_value(m, state))
        self.assertEqual(listing.await_args.kwargs["page"], 2)
        self.assertIn("Ro'yxat", m.answer.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
