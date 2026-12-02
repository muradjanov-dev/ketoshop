"""Ovozli xarajat (egasi, 2026-12-01). Bazasiz; «Saqlash» bosilmaguncha hech narsa yozilmaydi."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import voice_expense as ve
import voice_order as vo

CATS = [{"id": 4, "name": "Transport", "uses": 3}, {"id": 5, "name": "Reklama", "uses": 1}]
TEXT = "Rasxodga 425 ming yozib qo'y benzin uchun."


def expense(name="Benzin", amount=425000, currency="uzs", category="transport"):
    return {"name": name, "amount": amount, "currency": currency, "category": category}


def raw(**kw):
    return dict({"kind": "expense", "name": "", "phone": "", "address": "", "items": [], "payment": "", "delivery": "", "status": "",
                 "note": "", "expenses": [expense()], "_cost": 0.005}, **kw)


class State:
    def __init__(self, **data):
        self.data, self.state = dict(data), None

    async def get_data(self):
        return dict(self.data)

    async def set_data(self, d):
        self.data = dict(d)

    async def update_data(self, **kw):
        self.data.update(kw)

    async def set_state(self, s):
        self.state = s

    async def clear(self):
        self.data, self.state = {}, None


class BuildTest(unittest.TestCase):
    def test_kind(self):
        self.assertTrue(ve.is_expense(raw()))
        self.assertFalse(ve.is_expense(raw(expenses=[])))
        self.assertFalse(ve.is_expense(raw(items=[{"said": "x"}])))
        self.assertFalse(ve.is_expense({"name": "A", "items": []}))

    def test_an_automatic_kind(self):
        cats = CATS + [{"id": "auto:kuryer", "name": "🚚 Kuryer"}]
        items, _ = ve.build(raw(expenses=[expense("Kuryer", 30000, category="Kuryer")]), cats, "kuryerga 30 ming", None)
        self.assertEqual((items[0]["category"], items[0]["category_id"]), ("🚚 Kuryer", "auto:kuryer"))

    def test_known_and_new_categories(self):
        items, warnings = ve.build(raw(expenses=[expense(), expense("Ijara", 3_000_000, category="Ijara")]), CATS, TEXT + " 3 million ijara", None)
        self.assertEqual(items[0], {"name": "Benzin", "amount": 425000, "usd": 0.0, "category": "Transport", "category_id": 4})
        self.assertEqual((items[1]["category"], items[1]["category_id"]), ("Ijara", None))
        self.assertEqual(warnings, [])

    def test_a_sum_that_was_not_heard_is_flagged(self):
        self.assertIn("solishtirib", ve.build(raw(expenses=[expense(amount=452000)]), CATS, TEXT, None)[1][0])
        self.assertEqual(ve.build(raw(expenses=[expense(amount=-5)]), CATS, TEXT, None)[0][0]["amount"], 0)

    def test_dollars(self):
        items, _ = ve.build(raw(expenses=[expense(amount=20, currency="usd")]), CATS, "20 dollar reklamaga", 12000)
        self.assertEqual((items[0]["amount"], items[0]["usd"]), (240000, 20))
        items, warnings = ve.build(raw(expenses=[expense(amount=20, currency="usd")]), CATS, "20 dollar", None)
        self.assertEqual(items[0]["amount"], 0)
        self.assertIn("kursi", warnings[0])

    def test_typed_sums(self):
        for text, want in (("425 ming", 425000), ("425 000", 425000), ("425.000 so'm", 425000), ("1,2 mln", 1200000), ("1 million", 1000000),
                           ("425000", 425000), ("12,5 ming", 12500), ("bilmadim", 0), ("0", 0), ("99999999999999", 0)):
            self.assertEqual(ve.amount_of(text), want, text)

    def test_card(self):
        text, kb = ve.card(ve.build(raw(expenses=[expense(), expense("Ijara", 3_000_000, category="Ijara")]), CATS, TEXT, None)[0])
        self.assertIn("425 000 so'm", text)
        self.assertIn("Ijara 🆕", text)
        self.assertIn("3 425 000", text)
        data = [b.callback_data for r in kb.inline_keyboard for b in r]
        self.assertIn("vex:save", data)
        _, kb = ve.card([{"name": "X", "amount": 0, "category": "", "category_id": None}])
        self.assertNotIn("vex:save", [b.callback_data for r in kb.inline_keyboard for b in r])

    def test_schema_is_strict(self):
        self.assertEqual(set(vo.SCHEMA["required"]), set(vo.SCHEMA["properties"]))
        item = vo.SCHEMA["properties"]["expenses"]["items"]
        self.assertEqual(set(item["required"]), set(item["properties"]))
        self.assertIn("expense", vo.RULES)


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.add, self.new = AsyncMock(return_value=1), AsyncMock(return_value=(9, True))
        for target, attr, value in [(ve, "ADMIN_IDS", [1]), (vo, "ADMIN_IDS", [1]), (ve, "categories", AsyncMock(return_value=CATS)),
                                    (vo, "products", AsyncMock(return_value=[])), (vo, "learned", AsyncMock(return_value={})),
                                    (vo, "_hear", AsyncMock(return_value=(TEXT, "ElevenLabs", ""))),
                                    (vo.eleven_balance, "cost_line", AsyncMock(return_value="💸 Sarf: $0.0056")),
                                    (database, "add_expense", self.add), (database, "add_expense_category", self.new),
                                    (database, "expense_category_exists", AsyncMock(return_value=True))]:
            p = patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)

    def message(self, uid=1, **kw):
        m = MagicMock(**kw)
        m.from_user.id = uid
        self.wait = MagicMock(edit_text=AsyncMock())
        m.answer = AsyncMock(return_value=self.wait)
        m.voice.duration, m.voice.file_size = 10, 1000
        return m

    def voice(self, answer, uid=1):
        state, m = State(lang="uz"), self.message(uid)
        with patch.object(vo, "parse", AsyncMock(return_value=answer)), patch.object(vo.voice_log, "heard", AsyncMock(return_value=None)) as log, \
                patch.object(vo, "_next", AsyncMock()) as order:
            asyncio.run(vo.on_voice(m, state))
        return m, state, order, log

    def press(self, state, data, uid=1):
        cb = MagicMock(data=data, answer=AsyncMock())
        cb.from_user.id = uid
        cb.message.edit_text, cb.message.answer = AsyncMock(), AsyncMock()
        asyncio.run(ve.on_button(cb, state))
        return cb

    def test_expense_is_shown_and_not_saved(self):
        m, state, order, log = self.voice(raw())
        order.assert_not_awaited()
        log.assert_not_awaited()
        self.assertEqual(state.state, ve.ExpenseStates.review)
        self.assertEqual(state.data["exp"][0]["amount"], 425000)
        self.assertIn("425 000", m.answer.await_args.args[0])
        self.assertIn("Sarf", self.wait.edit_text.await_args.args[0])
        self.add.assert_not_awaited()

    def test_an_order_still_goes_the_old_way(self):
        _, state, order, log = self.voice(raw(kind="order", expenses=[], name="Dilnoza"))
        order.assert_awaited_once()
        log.assert_awaited_once()
        self.assertNotIn("exp", state.data)

    def test_order_and_expense_in_one_voice(self):
        self.voice(raw(items=[{"said": "x", "product_id": 0, "candidates": [], "quantity": 1, "pack_g": 0, "total_g": 0, "price": 0}]))
        self.assertIn("alohida", self.wait.edit_text.await_args.args[0])

    def test_save_once(self):
        _, state, _, _ = self.voice(raw(expenses=[expense(), expense("Ijara", 3_000_000, category="Ijara")]))
        cb = self.press(state, "vex:save")
        self.assertEqual([c.args for c in self.add.await_args_list], [("Benzin", 425000, 4, None), ("Ijara", 3000000, 9, None)])
        self.new.assert_awaited_once_with("Ijara")
        self.assertIn("yozildi", cb.message.edit_text.await_args.args[0])
        again = self.press(state, "vex:save")
        self.assertEqual(self.add.await_count, 2)
        self.assertTrue(again.answer.await_args.kwargs["show_alert"])

    def test_an_automatic_kind_is_saved_as_a_kind(self):
        cats = CATS + [{"id": "auto:kuryer", "name": "🚚 Kuryer"}]
        with patch.object(ve, "categories", AsyncMock(return_value=cats)):
            _, state, _, _ = self.voice(raw())
            self.press(state, "vex:set:0:auto:kuryer")
            self.assertEqual(state.data["exp"][0]["category_id"], "auto:kuryer")
            self.press(state, "vex:save")
        self.assertEqual(self.add.await_args.args, ("Benzin", 425000, None, "kuryer"))
        self.new.assert_not_awaited()

    def test_what_failed_is_named(self):
        _, state, _, _ = self.voice(raw())
        self.add.side_effect = RuntimeError("db")
        with self.assertLogs("voice_expense", "ERROR"):
            cb = self.press(state, "vex:save")
        self.assertIn("Saqlanmadi", cb.message.edit_text.await_args.args[0])

    def test_edit_everything(self):
        _, state, _, _ = self.voice(raw())
        self.press(state, "vex:set:0:5")
        self.assertEqual(state.data["exp"][0]["category"], "Reklama")
        self.press(state, "vex:set:0:0")
        self.assertEqual(state.data["exp"][0]["category"], "")
        for button, text, field, want in (("amount", "500 ming", "amount", 500000), ("name", "Gaz", "name", "Gaz"), ("newcat", "transport", "category_id", 4),
                                          ("newcat", "Yoqilg'i", "category", "Yoqilg'i")):
            self.press(state, f"vex:{button}:0")
            self.assertEqual(state.state, ve.ExpenseStates.edit)
            asyncio.run(ve.on_text(self.message(text=text), state))
            self.assertEqual(state.data["exp"][0][field], want)
        self.press(state, "vex:amount:0")
        asyncio.run(ve.on_text(self.message(text="qancha edi"), state))
        self.assertEqual(state.data["exp"][0]["amount"], 500000)
        self.press(state, "vex:del:0")
        self.assertEqual(state.data, {})
        self.add.assert_not_awaited()

    def test_cancel_and_strangers(self):
        _, state, _, _ = self.voice(raw())
        self.press(state, "vex:save", uid=9)
        self.press(state, "vex:bad:zz")
        self.press(state, "vex:cancel")
        self.press(state, "vex:save")
        self.add.assert_not_awaited()

    def test_limited_staff_cannot(self):
        class Granted(list):
            def __contains__(self, x):
                return True
        with patch.object(ve, "ADMIN_IDS", Granted([1])), patch.object(vo, "ADMIN_IDS", Granted([1])):
            _, state, _, _ = self.voice(raw(), uid=700)
        self.assertEqual(state.data, {})
        self.assertIn("to'liq admin", self.wait.edit_text.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
