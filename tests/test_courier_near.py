import asyncio
import unittest
from unittest import mock

import courier_near

CARD = {"id": 1471, "status": "shipped", "latitude": 41.3111, "longitude": 69.2797, "courier_id": None,
        "customer_name": "Sanjarbek", "phone": "+998901112233", "secondary_phone": None,
        "address": "Chilonzor 5", "address_note": "3-qavat", "payment_method": "cash", "card_state": None,
        "total": 569000.0}


class NearTests(unittest.TestCase):
    def test_near_filters(self):
        cards = [CARD, {**CARD, "id": 2, "courier_id": 999}, {**CARD, "id": 3, "status": "delivered"},
                 {**CARD, "id": 4, "latitude": 41.4}]
        hits = courier_near.near_cards(cards, 5, (41.3120, 69.2800))
        self.assertEqual([c["id"] for c, _ in hits], [1471])

    def test_text(self):
        t = courier_near.text_for(CARD, 103)
        self.assertIn("#1471", t)
        self.assertIn("Sanjarbek", t)
        self.assertIn("+998901112233", t)
        self.assertIn("569 000 so'm", t)
        self.assertIn("✅ To'langan", courier_near.text_for({**CARD, "payment_method": "online"}, 50))

    def test_check_sends_once(self):
        claimed = set()

        async def claim(key):
            if key in claimed:
                return False
            claimed.add(key)
            return True
        bot = mock.AsyncMock()
        snap = {"columns": [{"cards": [CARD]}]}
        with mock.patch.object(courier_near.courier_board, "board_snapshot", mock.AsyncMock(return_value=snap)), \
             mock.patch.object(courier_near.database, "claim_release_notes", claim, create=True):
            self.assertEqual(asyncio.run(courier_near.check(bot, 5, 41.3120, 69.2800)), [1471])
            self.assertEqual(asyncio.run(courier_near.check(bot, 5, 41.3120, 69.2800)), [])
        self.assertEqual(bot.send_message.await_count, 1)
        bot.send_location.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
