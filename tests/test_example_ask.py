"""AI kun davomida adminlardan so'raydi (example_ask.py, egasi 2026-12-02)."""
import asyncio
import os
import unittest
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_examples
import example_ask as x

LONG = ("Pishiriq uchun eng qulayi alluloza.\n• Alluloza - keksga\n• Eritritol - arzon\nAgar istasangiz, yana aytamiz. " * 3
        + "Qaysi biri?")
ITEM = {"dialog_id": 9, "question": "Qaysi biri yaxshi", "answer": LONG, "variants": ["Alluloza zo'r", "Alluloza bo'ladi 😊"]}
PICK = {"id": 3, "kind": "pick", "answered_at": None, "messages": [[1, 10], [2, 20]],
        "payload": {"items": [ITEM, dict(ITEM, question="Choyga qaysi")]}}


class ChooseTest(unittest.TestCase):
    def test_only_ai_like_answers_are_asked_about(self):
        self.assertGreaterEqual(x.weakness("Qaysi biri yaxshi", LONG), 5)
        for q, a in (("Narxi", "Kepak 10 000 so'm."), ("Tel 97 718 11 22", LONG), ("[Lokatsiya]", LONG), ("ok", LONG)):
            self.assertLess(x.weakness(q, a), 3, q)
        rows = [{"id": 1, "question": "Qaysi biri yaxshi", "answer": LONG},
                {"id": 2, "question": "Narxi", "answer": "10 000"}]
        self.assertEqual([r["id"] for r in x.choose(rows, [])], [1])
        self.assertEqual(x.choose(rows, ["qaysi biri yaxshi"]), [])

    def test_invented_numbers_and_long_text_are_refused(self):
        self.assertTrue(x.acceptable("Kepak {narx} 😊", "Kepak narxi", "Kepak 10 000 so'm"))
        self.assertTrue(x.acceptable("Kepak 10 000", "Kepak narxi", "Kepak 10 000 so'm"))
        self.assertFalse(x.acceptable("Kepak 12 000", "Kepak narxi", "Kepak 10 000 so'm"))
        self.assertFalse(x.acceptable("a" * 300, "q", "a"))

    def test_slots(self):
        self.assertIsNone(x.due_slot(datetime(2026, 12, 2, 8, 50)))
        self.assertEqual(x.due_slot(datetime(2026, 12, 2, 9, 5)), ("ai-ask-2026-12-02-0", "pick"))
        self.assertEqual(x.due_slot(datetime(2026, 12, 2, 10, 31))[1], "pack")
        self.assertEqual(x.due_slot(datetime(2026, 12, 2, 21, 30))[0], "ai-ask-2026-12-02-12")
        self.assertIsNone(x.due_slot(datetime(2026, 12, 2, 21, 50)))
        # Egasi, 2026-12-02: kuniga ~100 ta variant.
        picks, packs = (len(range(0, len(x.SLOTS), 2)), len(range(1, len(x.SLOTS), 2)))
        self.assertGreaterEqual(picks * x.PICKS + packs * x.PACK, 95)

    def test_a_card_of_dialogs_fits_one_telegram_message(self):
        item = dict(ITEM, question="q" * 300, answer="a" * 1500, variants=["v" * 220, "w" * 220])
        text, kb = x.pick_card(3, {"items": [item] * x.PER_CARD})
        self.assertLess(len(text), 4096)
        self.assertEqual(len(kb.inline_keyboard), x.PER_CARD)


class TickTest(unittest.TestCase):
    def tick(self, open_count=0, on=True, claimed=True):
        ask = AsyncMock(return_value="pick")
        with patch.object(x, "_now", lambda: datetime(2026, 12, 2, 10, 31)), \
                patch.object(x, "enabled", AsyncMock(return_value=on)), \
                patch.object(x, "_open_count", AsyncMock(return_value=open_count)), patch.object(x, "ask", ask), \
                patch.object(x.database, "claim_release_notes", AsyncMock(return_value=claimed)):
            asyncio.run(x._tick(object()))
        return ask

    def test_unanswered_questions_do_not_pile_up(self):
        self.tick().assert_awaited_once()
        for kw in ({"open_count": x.MAX_OPEN}, {"on": False}, {"claimed": False}):
            self.tick(**kw).assert_not_awaited()


class ButtonTest(unittest.TestCase):
    def press(self, action, row=PICK, taken=True, admin=1):
        cb = NS(from_user=NS(id=admin, first_name="A"), data=f"aiask:3:{action}", answer=AsyncMock())
        bot = NS(edit_message_text=AsyncMock())
        with patch.object(x, "ADMIN_IDS", [1]), patch.object(x, "_load", AsyncMock(return_value=row)), \
                patch.object(x, "_take", AsyncMock(return_value=ITEM if taken else None)), \
                patch.object(x, "_finish", AsyncMock(return_value=PICK["payload"])) as finish, \
                patch.object(x, "_close", AsyncMock(return_value=True)), \
                patch.object(ai_examples, "add", AsyncMock(return_value=5)) as add, \
                patch.object(ai_examples, "approve", AsyncMock(return_value=2)) as approve:
            asyncio.run(x.cb_ask(cb, bot))
        self.finish = finish
        return add, approve, bot

    def test_one_tap_saves_the_variant_and_updates_every_card(self):
        add, _, bot = self.press("v0-1")
        self.assertEqual(add.await_args.args[:2], ("Qaysi biri yaxshi", "Alluloza zo'r"))
        self.assertEqual(self.finish.await_args.args[1], 1)
        self.assertEqual(bot.edit_message_text.await_count, 2)

    def test_skip_second_admin_and_strangers_save_nothing(self):
        for kw in ({"action": "skip-0"}, {"action": "v0-0", "taken": False}, {"action": "v0-0", "admin": 9},
                   {"action": "v0-0", "row": dict(PICK, answered_at=datetime(2026, 12, 2))}):
            add, _, _ = self.press(**kw)
            add.assert_not_awaited()

    def test_pack_is_approved_with_one_tap(self):
        _, approve, _ = self.press("ok", row=dict(PICK, kind="pack", payload={"ids": [1, 2]}))
        self.assertEqual(approve.await_args.args[0], [1, 2])

    def test_one_card_holds_two_dialogs(self):
        text, kb = x.pick_card(3, PICK["payload"])
        self.assertIn("Choyga qaysi", text)
        self.assertEqual([len(r) for r in kb.inline_keyboard], [4, 4])
        self.assertLess(len(text), 4096)
        half = {"items": [dict(ITEM, done="✅ …"), ITEM]}
        self.assertEqual([b.callback_data for b in x.pick_card(3, half)[1].inline_keyboard[0]],
                         ["aiask:3:v0-1", "aiask:3:v1-1", "aiask:3:keep-1", "aiask:3:skip-1"])

    def test_pack_of_ten_fits_one_message(self):
        rows = [{"id": i, "question": "q" * 60, "answer": "a" * 190} for i in range(10)]
        text, kb = x.pack_card(3, rows)
        self.assertLess(len(text), 4096)
        self.assertEqual([len(r) for r in kb.inline_keyboard], [5, 5, 1])


if __name__ == "__main__":
    unittest.main()
