"""Pochta (UzPost/BTS) va Yandex Taxi — faqat karta oldindan, kuryer zonasida ham.
Egasi, 2026-12-17 (#1471, Olmaliq → BTS, «Naqd — yetkazib berishda to'lanadi»):
"pochta orqali qanday qilib yetkazib berishda to'lanadi?". Baza yo'q, hech narsa yuborilmaydi."""
import asyncio
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from handlers import cart


class _State:
    def __init__(self, data):
        self.data, self.state = dict(data), None

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kw):
        self.data.update(kw)
        return dict(self.data)

    async def set_state(self, s):
        self.state = s


def _buttons(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row]


class PostCardOnlyTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(cart.cash_allowed("self"))
        self.assertTrue(cart.cash_allowed("pickup"))
        for m in ("bts", "uzpost", "yandex_taxi"):
            self.assertFalse(cart.cash_allowed(m), m)

    def test_bts_inside_the_courier_zone_offers_no_cash(self):
        # Olmaliq kabi: kuryer zonasida (online_only=False), lekin BTS tanlangan.
        state = _State({"delivery_method": "bts", "online_only": False, "lang": "uz"})
        message = NS(answer=AsyncMock())
        asyncio.run(cart._secondary_phone_accepted(message, state, "uz", None))
        texts = [c.args[0] for c in message.answer.await_args_list]
        self.assertTrue(any("Pochta" in t for t in texts))
        markup = message.answer.await_args_list[-1].kwargs["reply_markup"]
        self.assertNotIn("pay:cash", _buttons(markup))
        self.assertIn("pay:online", _buttons(markup))

    def test_courier_still_offers_cash(self):
        state = _State({"delivery_method": "self", "online_only": False, "lang": "uz"})
        message = NS(answer=AsyncMock())
        asyncio.run(cart._secondary_phone_accepted(message, state, "uz", None))
        self.assertIn("pay:cash", _buttons(message.answer.await_args_list[-1].kwargs["reply_markup"]))

    def test_a_stale_cash_button_turns_into_card(self):
        state = _State({"delivery_method": "uzpost", "lang": "uz"})
        cb = NS(data="pay:cash", from_user=NS(id=5), answer=AsyncMock())
        with patch.object(cart, "update_user_info", AsyncMock()), \
                patch.object(cart, "_show_order_confirmation", AsyncMock()):
            asyncio.run(cart.process_payment_method(cb, state))
        self.assertEqual(state.data["payment_method"], "online")


class CourierPriceOutsideCityTest(unittest.TestCase):
    """Egasi, 2026-12-17: "Toshkentdan tashqarida bo'lsa kuryer bilan bo'lsa avvalgi hisob kitob bilan
    kuryer narxini chiqar yoki btsga yo'naltirish kerak"."""

    def test_courier_button_shows_km_and_price(self):
        from keyboards import delivery_method_keyboard
        kb = delivery_method_keyboard("uz", in_tashkent=True, uzpost_fee=30000, courier_fee=85000, courier_km=20)
        labels = {b.callback_data: b.text for row in kb.inline_keyboard for b in row}
        self.assertIn("20 km", labels["delivery:self"])
        self.assertIn("85 000", labels["delivery:self"])
        self.assertIn("delivery:bts", labels)
        inside = delivery_method_keyboard("uz", in_tashkent=True)
        self.assertEqual({b.callback_data: b.text for row in inside.inline_keyboard for b in row}["delivery:self"],
                         "🚚 Ketoshop kuryer")
        far = delivery_method_keyboard("uz", in_tashkent=False)
        self.assertNotIn("delivery:self", [b.callback_data for row in far.inline_keyboard for b in row])

    def test_quote_uses_the_same_fee_as_the_order(self):
        import courier_zone
        cart_rows = [{"price": 100000, "cart_quantity": 2, "discount_percent": 0, "discount_until": None}]
        with patch.object(cart, "get_cart", AsyncMock(return_value=cart_rows)), \
                patch.object(courier_zone, "billable_km", return_value=20), \
                patch.object(cart, "delivery_fee_for", return_value=95000) as fee:
            out = asyncio.run(cart._courier_quote(5, {"latitude": 40.84, "longitude": 69.6, "address": "Olmaliq"}))
        self.assertEqual(out, (95000, 20))
        self.assertEqual(fee.call_args.args, ("self", 200000.0))
        with patch.object(courier_zone, "billable_km", return_value=0):
            self.assertEqual(asyncio.run(cart._courier_quote(5, {"latitude": 41.3, "longitude": 69.2})), (None, 0))


if __name__ == "__main__":
    unittest.main()
