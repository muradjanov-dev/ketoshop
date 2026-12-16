"""📍 Admin chatga lokatsiya bilan ketadigan karta (owner, 2026-12-16): kimning
buyurtmasi, holati, manzili, nima olgani va summasi — tushunarli bo'lsin;
xarita nuqtasi kartaga javob (reply) bo'lib boradi. Bazaga ulanmaydi."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import courier_board


ORDER = {
    "id": 1422, "user_id": 55, "status": "shipped", "source": "bot",
    "customer_name": "Fuad <b>", "phone": "+998903776967", "secondary_phone": "+998901112233",
    "address": "📍 41.311081, 69.240562 — Yunusobod tumani, Amir Temur ko'chasi",
    "address_note": "3-podyezd", "latitude": 41.311081, "longitude": 69.240562,
    "items": '[{"name": "Bodom uni", "quantity": 2, "price": 149000}]',
    "total": 323000, "payment_method": "cash",
}


class PinCaption(unittest.TestCase):
    def test_card_says_whose_order_and_what(self):
        text = courier_board.pin_caption({**ORDER, "buyer_username": "fuad"})
        self.assertIn("Buyurtma #1422", text)
        self.assertIn("Yo'lda", text)
        self.assertIn("Fuad &lt;b&gt; (@fuad)", text)          # escaped
        self.assertIn("+998903776967, +998901112233", text)
        self.assertIn("🏠 Yunusobod tumani, Amir Temur ko'chasi", text)
        self.assertNotIn("41.311081", text)                    # coordinates live on the pin
        self.assertIn("3-podyezd", text)
        self.assertIn("Bodom uni × 2", text)
        self.assertIn("323 000 so'm (naqd)", text)

    def test_bare_order_still_reads(self):
        text = courier_board.pin_caption({"id": 7, "address": "41.3, 69.2"})
        self.assertIn("Buyurtma #7", text)
        self.assertIn("👤 —", text)
        self.assertNotIn("🏠", text)


class SendPin(unittest.TestCase):
    def test_location_is_a_reply_to_the_card(self):
        bot = MagicMock()
        bot.send_message = AsyncMock(return_value=MagicMock(message_id=99))
        bot.send_location = AsyncMock()
        with patch.object(courier_board.database, "get_order", AsyncMock(return_value=dict(ORDER))), \
                patch.object(courier_board.database, "get_user",
                             AsyncMock(return_value={"username": "fuad", "full_name": "Fuad"})):
            result = asyncio.run(courier_board.send_pin_to_telegram(1422, bot, chat_ids=[1]))
        self.assertTrue(result["ok"])
        self.assertIn("@fuad", bot.send_message.call_args.args[1])
        self.assertEqual(bot.send_location.call_args.kwargs["reply_to_message_id"], 99)


if __name__ == "__main__":
    unittest.main()
