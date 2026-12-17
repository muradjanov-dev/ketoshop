import asyncio
import unittest
from datetime import date
from unittest import mock

import order_1471_notice
import order_milestone


class MilestoneTests(unittest.TestCase):
    def test_milestone_steps(self):
        self.assertIsNone(order_milestone.milestone_for(1499))
        self.assertEqual(order_milestone.milestone_for(1500), 1500)
        self.assertEqual(order_milestone.milestone_for(1999), 1500)
        self.assertEqual(order_milestone.milestone_for(2003), 2000)

    def test_post_has_real_numbers_no_money(self):
        st = {"total": 1503, "customers": 612, "recent": 1490, "days": 400}
        text = order_milestone.post_text(1500, st, date(2026, 12, 20))
        self.assertIn("1 500 ta buyurtma", text)
        self.assertIn("Jami buyurtmalar: 1 503 ta", text)
        self.assertIn("612 ta", text)
        self.assertIn("Oxirgi 6 oyda: 1 490 ta", text)
        self.assertIn("kuniga o'rtacha 8,3 ta", text)
        self.assertIn("Kelasi 2027-yilda ham", text)
        self.assertIn("Keto bo'yicha maslahatlar", text)
        self.assertNotIn("$", text)
        self.assertNotIn("so'm", text)

    def test_young_shop_uses_its_own_age(self):
        st = {"total": 1500, "customers": 10, "recent": 1500, "days": 90}
        text = order_milestone.post_text(1500, st, date(2027, 3, 1))
        self.assertIn("Oxirgi 3 oyda", text)
        self.assertIn("Bundan keyin ham", text)

    def test_tick_posts_once_and_gives_claim_back_on_failure(self):
        bot = mock.AsyncMock()
        st = {"total": 1501, "customers": 5, "recent": 1501, "days": 300}
        claimed = set()

        async def claim(key):
            if key in claimed:
                return False
            claimed.add(key)
            return True

        async def release(key):
            claimed.discard(key)

        noon = order_milestone.datetime(2026, 12, 20, 12)
        with mock.patch.object(order_milestone, "stats", mock.AsyncMock(return_value=st)), \
             mock.patch.object(order_milestone, "_now_tk", return_value=noon), \
             mock.patch.object(order_milestone, "REQUIRED_CHANNEL_ID", -100), \
             mock.patch.object(order_milestone, "ADMIN_IDS", [1]), \
             mock.patch.object(order_milestone.database, "claim_release_notes", claim, create=True), \
             mock.patch.object(order_milestone.database, "release_release_notes", release, create=True):
            bot.send_message.side_effect = [RuntimeError("down")]
            self.assertFalse(asyncio.run(order_milestone.tick(bot)))
            self.assertNotIn("order-milestone-1500", claimed)
            bot.send_message.side_effect = None
            self.assertTrue(asyncio.run(order_milestone.tick(bot)))
            self.assertFalse(asyncio.run(order_milestone.tick(bot)))
        channel_posts = [c for c in bot.send_message.call_args_list if c.args[0] == -100]
        self.assertEqual(len(channel_posts), 2)          # one failed + one real


class Order1471Tests(unittest.TestCase):
    ORDER = {"id": 1471, "delivery_method": "bts", "payment_method": "cash",
             "status": "new", "address_note": "", "total": 569000, "user_id": 7}

    def test_eligible(self):
        self.assertTrue(order_1471_notice.eligible(self.ORDER))
        self.assertFalse(order_1471_notice.eligible({**self.ORDER, "status": "cancelled"}))
        self.assertFalse(order_1471_notice.eligible(
            {**self.ORDER, "address_note": order_1471_notice.NOTE}))
        self.assertFalse(order_1471_notice.eligible(None))

    def test_text_apologises_and_asks_for_card(self):
        text = order_1471_notice.customer_text(self.ORDER, "uz", "8600 0000", "Ketoshop")
        self.assertIn("uzr", text.lower())
        self.assertIn("8600 0000", text)
        self.assertIn("569", text)


if __name__ == "__main__":
    unittest.main()
