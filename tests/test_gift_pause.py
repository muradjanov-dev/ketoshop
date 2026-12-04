"""Eritritol bonusi (egasi, 2026-12-01): 04.12 09:00 gacha o'chiq, keyin faqat
200 000 so'm va undan yuqori buyurtmaga. Bazasiz, hech narsa yuborilmaydi."""
import asyncio
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import gift_campaign as g
import retention

ROW = {"announced_at": datetime(2026, 9, 17, 4), "ends_at": datetime(2026, 12, 30, 4), "ended_notified_at": None}
PROD = {"id": 7, "name": "Eritritol 100gr", "name_ru": None, "quantity": 50, "price": 15000}


def run(coro):
    return asyncio.run(coro)


class PauseTest(unittest.TestCase):
    def at(self, moment, offer=None):
        for p in (patch.object(g, "_utcnow", lambda: moment), patch.object(g, "_state", AsyncMock(return_value=dict(ROW))),
                  patch.object(g, "gift_product", AsyncMock(return_value=PROD)),
                  patch.object(retention, "active_offer", AsyncMock(return_value=offer))):
            p.start()
            self.addCleanup(p.stop)

    def gift(self, total):
        return len(run(g.gift_lines(5, [{"price": total, "quantity": 1}])))

    def test_dates(self):
        self.assertEqual(g.RESUME_AT + g.TZ_OFFSET, datetime(2026, 12, 4, 9))

    def test_nothing_is_given_or_promised_while_off(self):
        self.at(g.RESUME_AT - timedelta(minutes=1))
        self.assertEqual([self.gift(x) for x in (50_000, 200_000, 900_000)], [0, 0, 0])
        for text in (g.card_line("uz"), g.ai_line(), g.cart_hint(5, 900_000, "uz")):
            self.assertEqual(run(text), "")
        self.assertIsNone(run(retention.gift_available()))
        with patch.object(g.database, "get_gift_campaign_stats", AsyncMock(return_value={
                "orders": 0, "delivered": 0, "buyers": 0, "buyers_delivered": 0, "revenue": 0, "cost": 0})):
            self.assertIn("04.12 09:00", run(g.stats_text()))

    def test_from_200_000_after(self):
        self.at(g.RESUME_AT)
        self.assertEqual([self.gift(x) for x in (199_999, 200_000, 900_000)], [0, 1, 1])
        self.assertIn("200 000", run(g.card_line("uz")))
        self.assertIn("200 000", run(g.card_line("ru")))
        self.assertNotIn("har bir", run(g.card_line("uz")))
        self.assertIn("50 000", run(g.cart_hint(5, 150_000, "uz")))
        self.assertIn("bepul qo'shiladi", run(g.cart_hint(5, 200_000, "uz")))
        self.assertIn("sovg'a YO'Q", run(g.ai_line()))
        self.assertNotIn("summadan qat'i nazar", run(g.ai_line()))
        self.assertIsNone(run(retention.gift_available()))          # no way around the minimum

    def test_a_personal_gift_already_promised_is_kept(self):
        self.at(g.RESUME_AT - timedelta(days=1), offer={"id": 3})
        self.assertEqual(self.gift(50_000), 1)

    def tick(self, moment, claimed=True):
        self.at(moment)
        notify = AsyncMock()
        users = AsyncMock(return_value=[1, 2])
        with patch.object(g, "_notify_admins", notify), patch.object(g, "book_delivered_gifts", AsyncMock(return_value=(0, 0))), \
                patch.object(g, "_now_tk", lambda: moment + g.TZ_OFFSET), patch.object(g.database, "get_all_user_ids", users), \
                patch.object(g.database, "claim_release_notes", AsyncMock(side_effect=lambda k: claimed and k != g.STEVIA_POST_KEY)), \
                patch.object(g.database, "mark_gift_ended_notified", AsyncMock()) as ended, \
                patch.object(g, "announce_extension", AsyncMock()) as ext, patch.object(g, "send_reminder", AsyncMock(return_value={"new": 0, "again": 0, "failed": 0})), \
                patch.object(g.database, "get_gift_campaign_stats", AsyncMock(return_value={"orders": 0, "delivered": 0, "revenue": 0, "cost": 0})):
            run(g._tick(MagicMock()))
        ext.assert_not_awaited()
        users.assert_not_awaited()                                  # no buyer hears anything
        return notify, ended

    def test_ticks(self):
        notify, ended = self.tick(g.RESUME_AT - timedelta(hours=20))
        notify.assert_not_awaited()
        ended.assert_not_awaited()                                  # a pause is not the end
        notify, ended = self.tick(g.RESUME_AT + timedelta(hours=10), claimed=True)
        self.assertTrue(any("qayta yoqildi" in c.args[1] for c in notify.await_args_list))
        notify, ended = self.tick(g.RESUME_AT + timedelta(hours=10), claimed=False)
        notify.assert_not_awaited()
        notify, ended = self.tick(ROW["ends_at"] + timedelta(hours=12), claimed=False)
        ended.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
