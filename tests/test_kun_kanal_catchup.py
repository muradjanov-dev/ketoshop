"""Kun mahsuloti kanal chegarasidan tashqarida; bugun kanalga chiqmagani bir marta
qo'yiladi (egasi, 2026-12-06). Hech narsa yuborilmaydi."""
import asyncio
import os
import unittest
from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import product_of_day as pod

TODAY = date(2026, 12, 6)
STATE = {"enabled": True, "last_sent_date": TODAY, "last_product_id": 29, "cycle": 0}
LASOS = {"id": 29, "name": "Lasos baliq tushonkasi 750ml"}


class CatchUpTest(unittest.TestCase):
    def tick(self, now, row, claimed=True, posted=True, state=STATE):
        post = AsyncMock(return_value=posted)
        record = AsyncMock()
        send_today = AsyncMock()
        with patch.object(pod, "_now_tk", return_value=now), patch.object(pod, "REQUIRED_CHANNEL_ID", -1001), \
                patch.object(pod, "ADMIN_IDS", []), patch.object(pod, "post_to_channel", post), \
                patch.object(pod, "send_today", send_today), \
                patch.object(database, "get_product_of_day_state", AsyncMock(return_value=dict(state))), \
                patch.object(database, "get_product_of_day_log", AsyncMock(return_value=row)), \
                patch.object(database, "claim_release_notes", AsyncMock(return_value=claimed)), \
                patch.object(database, "get_product", AsyncMock(return_value=dict(LASOS))), \
                patch.object(database, "record_product_of_day", record):
            asyncio.run(pod._tick(MagicMock()))
        send_today.assert_not_awaited()                      # buyers are never sent twice
        return post, record

    def test_missed_channel_post_goes_once(self):
        row = {"product_id": 29, "cycle": 0, "sent": 4, "failed": 0, "channel_ok": False}
        post, record = self.tick(datetime(2026, 12, 6, 9, 30), row)
        post.assert_awaited_once()
        self.assertEqual(post.await_args.args[1]["id"], 29)
        record.assert_awaited_once_with(29, 0, 4, 0, True)

    def test_nothing_when_already_in_the_channel_claimed_or_late(self):
        ok_row = {"product_id": 29, "cycle": 0, "sent": 4, "failed": 0, "channel_ok": True}
        miss = dict(ok_row, channel_ok=False)
        for kw in ({"now": datetime(2026, 12, 6, 9, 30), "row": ok_row},
                   {"now": datetime(2026, 12, 6, 9, 30), "row": miss, "claimed": False},
                   {"now": datetime(2026, 12, 6, 22, 5), "row": miss}):
            post, record = self.tick(**kw)
            post.assert_not_awaited()
            record.assert_not_awaited()

    def test_a_failed_post_is_not_marked(self):
        row = {"product_id": 29, "cycle": 0, "sent": 4, "failed": 0, "channel_ok": False}
        post, record = self.tick(datetime(2026, 12, 6, 9, 30), row, posted=False)
        post.assert_awaited_once()
        record.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
