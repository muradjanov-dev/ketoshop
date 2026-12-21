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

    def test_two_stages_1km_then_500m(self):
        self.assertEqual(courier_near.stage_of(900), 1000)
        self.assertEqual(courier_near.stage_of(480), 500)
        self.assertIsNone(courier_near.stage_of(1500))
        claimed = set()

        async def claim(key):
            if key in claimed:
                return False
            claimed.add(key)
            return True
        bot = mock.AsyncMock()
        snap = {"columns": [{"cards": [CARD]}]}
        far = (41.3111 + 0.0072, 69.2797)     # ~800 m
        near = (41.3111 + 0.0027, 69.2797)    # ~300 m
        with mock.patch.object(courier_near.courier_board, "board_snapshot", mock.AsyncMock(return_value=snap)), \
             mock.patch.object(courier_near.database, "claim_release_notes", claim, create=True):
            self.assertEqual(asyncio.run(courier_near.check(bot, 6, *far)), [1471])
            self.assertEqual(asyncio.run(courier_near.check(bot, 6, *far)), [])
            self.assertEqual(asyncio.run(courier_near.check(bot, 6, *near)), [1471])
            self.assertEqual(asyncio.run(courier_near.check(bot, 6, *near)), [])
        self.assertEqual(bot.send_message.await_count, 2)
        texts = [c.args[1] if len(c.args) > 1 else c.kwargs.get("text") for c in bot.send_message.await_args_list]
        self.assertIn("1 km", texts[0])
        self.assertIn("500 m", texts[1])
        bot.send_location.assert_awaited_once()
        self.assertIsNotNone(courier_near.last_pos(6))


class RouteTests(unittest.TestCase):
    def test_nearest_first_from_courier(self):
        rows = [{"id": 1, "latitude": 41.40, "longitude": 69.30},
                {"id": 2, "latitude": 41.31, "longitude": 69.28},
                {"id": 3, "latitude": 41.35, "longitude": 69.29},
                {"id": 4, "latitude": None, "longitude": None}]
        out = courier_near.route_order(rows, (41.30, 69.28))
        self.assertEqual([r["id"] for r in out], [2, 3, 1, 4])
        url = courier_near.nav_url(out, (41.30, 69.28))
        self.assertTrue(url.startswith("https://yandex.uz/maps/?rtext=41.3"))
        self.assertIn("rtt=auto", url)
        self.assertEqual(url.count("~"), 3)

    def test_without_position_still_a_short_line(self):
        rows = [{"id": i, "latitude": 41.30 + d, "longitude": 69.28} for i, d in ((1, .02), (2, .00), (3, .04), (4, .01))]
        ids = [r["id"] for r in courier_near.route_order(rows)]
        self.assertIn(ids, ([2, 4, 1, 3], [3, 1, 4, 2]))


if __name__ == "__main__":
    unittest.main()
