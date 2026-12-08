"""Direct: AI o'chiq paytdagi xabar oraliq javobsiz qolgan bo'lsa ham kechikkan javob oladi (2026-12-08)."""
import asyncio
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ig_direct as d

NOW = datetime(2026, 12, 8, 13, 0)


def conv(*msgs):
    return {"conversation_id": "c1", "customer_id": "u1", "username": "mijoz", "updated_at": NOW,
            "messages": [dict(message_id=i, text=t, ours=o, from_id="u1", created_at=NOW - timedelta(hours=7))
                         for i, (t, o) in enumerate(msgs)]}


class TrailingLateTest(unittest.TestCase):
    def run_case(self, rows):
        c = conv(("Salom", False), ("Va alaykum", True), ("Stevia yetkazib berasizmi?", False), ("Narxi?", False))
        late = AsyncMock(return_value="replied")
        with patch.object(d, "store_messages", AsyncMock()), patch.object(d, "mark", AsyncMock(return_value=[])), \
             patch.object(d, "statuses", AsyncMock(return_value=rows)), patch.object(d, "late_reply", late):
            out = asyncio.run(d.handle_conversation(None, None, {}, c, NOW))
        return out, late, c

    def test_held_for_ai_trailing_messages_get_a_late_reply(self):
        rows = {2: {"status": "held", "note": "ai_down", "text": "Stevia yetkazib berasizmi?"},
                3: {"status": "held", "note": "ai_down", "text": "Narxi?"}}
        out, late, c = self.run_case(rows)
        self.assertEqual(out, "replied")
        self.assertEqual([m["message_id"] for m in late.await_args.kwargs["batch"]], [2, 3])

    def test_held_for_a_human_stays_with_the_human(self):
        rows = {2: {"status": "held", "note": "unsure", "intent": "optom", "text": "x"},
                3: {"status": "human", "note": "", "text": "y"}}
        rows[2]["note"] = "kechikkan javob: held"           # odamga qoldirilgan — AI qayta yozmaydi
        out, late, _ = self.run_case(rows)
        self.assertEqual(out, "none")
        late.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
