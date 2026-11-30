"""AI qoldig'i, oylik budjet va ovozli buyurtma modellarini solishtirish (egasi,
2026-11-30). Bazasiz, ElevenLabs o'rniga mahalliy server; hech narsa yuborilmaydi."""
import asyncio
import json
import os
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_balance
import ai_sales
import database
import eleven_balance as eb
import keyboards
import voice_log as vl
import voice_order as vo


def _run(coro):
    return asyncio.run(coro)


def sub(used=1000, limit=100_000, pay_in=None, **kw):
    s = {"tier": "creator", "status": "active", "character_count": used, "character_limit": limit, "currency": "usd",
         "next_character_count_reset_unix": 1_800_000_000, "current_overage": {"amount": "0", "currency": "usd"}}
    if pay_in is not None:
        s["next_invoice"] = {"amount_due_cents": 2200, "next_payment_attempt_unix": int(time.time() + pay_in * 86400)}
    return {**s, **kw}


class ElevenCheckTest(unittest.TestCase):
    def setUp(self):
        self.values, self.told = {}, []

    def check(self, s, spend=0.0):
        async def notify(text):
            self.told.append(text)
            return 1

        async def save(key, value):
            self.values[key] = value
        got = AsyncMock(side_effect=s) if isinstance(s, Exception) else AsyncMock(return_value=s)
        with patch.object(eb, "subscription", got), patch.object(eb, "spend_total", AsyncMock(return_value=spend)):
            return _run(eb.check(self.values, notify, save))

    def test_credit_levels_once_each_and_again_next_period(self):
        self.assertEqual(self.check(sub(79_000)), [])
        self.assertEqual(self.check(sub(81_000)), ["credit"])
        self.assertEqual(self.check(sub(90_000)), [])
        self.assertEqual(self.check(sub(96_000)), ["credit"])
        self.assertEqual(self.check(sub(99_000)), [])
        self.assertEqual(self.check(sub(85_000, next_character_count_reset_unix=1_900_000_000)), ["credit"])

    def test_payment_warned_once_three_days_before(self):
        self.assertEqual(self.check(sub(pay_in=10)), [])
        s = sub(pay_in=2.5)
        self.assertEqual(self.check(s), ["payment"])
        self.assertIn("$22.00", self.told[-1])
        self.assertEqual(self.check(s), [])
        self.assertEqual(self.check(sub(pay_in=2, pending_change={"kind": "cancellation"})), [])

    def test_told_balance_and_unreadable_subscription(self):
        self.assertEqual(self.check(eb.Unavailable("x")), [])
        self.values.update({eb.BALANCE_KEY: "5", eb.BASE_KEY: "2"})
        self.assertEqual(self.check(eb.Unavailable("x"), spend=5.0), [])          # $2 left
        self.assertEqual(self.check(eb.Unavailable("x"), spend=6.5), ["balance"])
        self.assertEqual(self.check(None, spend=6.9), [])

    def test_lines(self):
        text = "\n".join(eb.sub_lines(sub(25_000, pay_in=5)))
        for part in ("creator", "75 000", "25% ishlatildi", "$22.00"):
            self.assertIn(part, text)
        self.assertIn("pul yechilmaydi", "\n".join(eb.sub_lines(sub(pending_change={"kind": "cancellation"}))))
        self.assertEqual(len(eb.sub_lines({"tier": "free"})), 1)                  # nothing known, nothing invented

    def fetch(self, status, body):
        from aiohttp import web
        from aiohttp.test_utils import TestServer

        async def go():
            app = web.Application()
            seen = []

            async def handler(request):
                seen.append(request.headers.get("xi-api-key"))
                return web.json_response(body, status=status)
            app.router.add_get("/s", handler)
            server = TestServer(app)
            await server.start_server()
            try:
                with patch.object(eb, "SUB_URL", str(server.make_url("/s"))), \
                        patch.object(vo, "get_key", AsyncMock(return_value="KEY")):
                    eb._cache.update(at=0.0, sub=None, error="")
                    try:
                        return await eb.subscription(), await eb.subscription(), seen
                    except eb.Unavailable as exc:
                        return str(exc)
            finally:
                eb._cache.update(at=0.0, sub=None, error="")
                await server.close()
        return _run(go())

    def test_read_once_an_hour_and_the_missing_permission_is_named(self):
        first, second, seen = self.fetch(200, sub())
        self.assertEqual((first["tier"], second["tier"], seen), ("creator", "creator", ["KEY"]))
        self.assertIn("User: Read", self.fetch(401, {"detail": {"status": "missing_permissions"}}))
        self.assertIn("500", self.fetch(500, {}))

    def test_heard_voice_is_booked(self):
        with patch.object(database, "record_ai_usage", AsyncMock()) as rec:
            _run(eb.book("ElevenLabs", 3600, True))
            self.assertEqual(rec.await_args.args[1], "elevenlabs")
            self.assertAlmostEqual(rec.await_args.args[-1], 0.25)
            _run(eb.book("OpenAI", 60, False))
            self.assertEqual(rec.await_args.args[1], "openai")
            rec.side_effect = RuntimeError("db")
            _run(eb.book("OpenAI", 60, False))                                    # never in the way


class CostLineTest(unittest.TestCase):
    def test_shown_under_a_voice(self):
        with patch("targets.current_usd_rate", AsyncMock(return_value=(12000.0, None))):
            text = _run(eb.cost_line("ElevenLabs", 60, 0.016))
            for part in ("$0.0042", "$0.0160", "<b>$0.0202</b>", "242 so'm"):
                self.assertIn(part, text)
            self.assertNotIn("GPT", _run(eb.cost_line("OpenAI", 5)))
        with patch("targets.current_usd_rate", AsyncMock(side_effect=RuntimeError)):
            self.assertIn("$0.0202", _run(eb.cost_line("ElevenLabs", 60, 0.016)))

    def test_parse_carries_the_cost(self):
        with patch.object(vo, "ask", AsyncMock(return_value=({"name": "A"}, 0.01, 2.0))), patch.object(vo, "_model", lambda: "gpt"):
            self.assertEqual(_run(vo.parse("x", []))["_cost"], 0.01)


class CreditsGoneTest(unittest.TestCase):
    def test_not_called_a_bad_key(self):
        with patch.object(vo, "get_key", AsyncMock(return_value="k")), patch.object(vo, "_openai", AsyncMock(return_value="m")), \
                patch.object(vo, "_eleven", AsyncMock(side_effect=vo.CreditsGone("x"))), \
                patch.object(eb, "book", AsyncMock()) as book, patch.object(ai_balance, "note_eleven_gone") as note:
            text, who, warn = _run(vo.transcribe(b"x", "a.ogg", "audio/ogg", [], 30))
        self.assertEqual((text, who), ("m", "OpenAI"))
        self.assertIn("krediti tugagan", warn)
        note.assert_called_once()
        book.assert_awaited_once_with("OpenAI", 30, False)


class BudgetTest(unittest.TestCase):
    def setUp(self):
        self.values, self.told = {}, []

        async def set_setting(key, value, by=None):
            self.values[key] = value

        async def notify(text):
            self.told.append(text)
            return 1
        for p in (patch.object(ai_balance, "_values", AsyncMock(side_effect=lambda: self.values)),
                  patch.object(ai_sales, "set_setting", set_setting), patch.object(ai_balance, "notify_admins", notify),
                  patch("config.ADMIN_IDS", [1, 2]), patch.object(ai_sales, "OWNER_IDS", {1}),
                  patch.object(ai_balance, "_month_now", lambda: self.month)):
            p.start()
            self.addCleanup(p.stop)
        self.month = ("2026-12", 10, 31)

    def check(self, spent):
        with patch.object(ai_balance, "month_spend", AsyncMock(return_value={"openai": spent - 1, "elevenlabs": 1.0})):
            return _run(ai_balance.check_budget())

    def test_no_budget_no_message(self):
        self.assertEqual(self.check(500), 0)

    def test_80_and_100_once_a_month(self):
        self.values[ai_balance.BUDGET_KEY] = "30"
        self.assertEqual([self.check(x) for x in (20, 24.5, 25, 30, 40)], [0, 80, 0, 100, 0])
        self.assertIn("tugadi", self.told[-1])
        self.month = ("2027-01", 2, 31)
        self.assertEqual([self.check(x) for x in (3, 26)], [0, 80])

    def test_owner_sets_it(self):
        def say(uid, text):
            m = NS(from_user=NS(id=uid), text=text, bot=None, answer=AsyncMock())
            _run(ai_balance.cmd_balance(m))
        say(2, "/ai_balans budjet 30")
        self.assertNotIn(ai_balance.BUDGET_KEY, self.values)
        say(1, "/ai_balans budjet 30")
        self.assertEqual(self.values[ai_balance.BUDGET_KEY], "30")
        say(1, "/ai_balans budjet")
        say(1, "/ai_balans budjet ko'p")
        self.assertEqual(self.values[ai_balance.BUDGET_KEY], "30")
        with patch.object(eb, "spend_total", AsyncMock(return_value=0.7)):
            say(2, "/ai_balans eleven 5")
        self.assertEqual((self.values[eb.BALANCE_KEY], self.values[eb.BASE_KEY]), ("5.0000", "0.700000"))

    def test_lines(self):
        self.assertIn("≈ $31.00", ai_balance.budget_lines(30, 10, 10, 31)[0])
        self.assertIn("⚠️", ai_balance.budget_lines(30, 10, 10, 31)[0])           # on pace to pass it
        self.assertNotIn("⚠️", ai_balance.budget_lines(30, 5, 10, 31)[0])
        self.assertNotIn("tezlikda", ai_balance.budget_lines(30, 5, 1, 31)[0])
        self.assertIn("qo'yilmagan", ai_balance.budget_lines(0, 5, 10, 31)[0])

    def test_panel_survives_what_cannot_be_read(self):
        with patch.object(ai_balance, "remaining", AsyncMock(side_effect=RuntimeError)), \
                patch.object(eb, "lines", AsyncMock(side_effect=RuntimeError)):
            text, kb = _run(ai_balance.panel())
        self.assertEqual(text.count("o'qib bo'lmadi"), 2)
        with patch.object(ai_balance, "remaining", AsyncMock(return_value=10.0)), \
                patch.object(ai_balance, "openai_pace", AsyncMock(return_value=0.5)), \
                patch.object(ai_balance, "month_spend", AsyncMock(return_value={"openai": 4.0, "elevenlabs": 0.1})), \
                patch.object(eb, "lines", AsyncMock(return_value=["Tarif: creator"])):
            text, kb = _run(ai_balance.panel())
        for part in ("$10.00", "20 kunga", "creator", "$4.10"):
            self.assertIn(part, text)
        self.assertEqual({b.callback_data.split(":")[0] for r in kb.inline_keyboard for b in r}, {"aibal"})

    def test_buttons(self):
        def press(uid, data):
            cb = NS(from_user=NS(id=uid), data=data, answer=AsyncMock(), message=NS(edit_text=AsyncMock()))
            with patch.object(ai_balance, "panel", AsyncMock(return_value=("t", None))):
                _run(ai_balance.on_button(cb))
            return cb
        press(9, "aibal:b:50")
        press(2, "aibal:b:50")
        self.assertNotIn(ai_balance.BUDGET_KEY, self.values)
        press(1, "aibal:b:50")
        self.assertEqual(self.values[ai_balance.BUDGET_KEY], "50")
        press(2, "aibal:r").message.edit_text.assert_awaited_once()


def draft(items, phone="+998901234567", asked=0):
    return {"items": [{"product_id": p, "quantity": q} for p, q in items], "phone": phone, "todo": [{"kind": "item"}] * asked + [{"kind": "name"}]}


class CompareTest(unittest.TestCase):
    FINAL = {"phone": "+998901234567", "items": [[1, 2.0], [3, 1.0]]}

    def test_score(self):
        s = vl.score(draft([(1, 2), (3, 5)], asked=1), self.FINAL)
        self.assertEqual((s["lines"], s["right"], s["wrong"], s["asked"], s["phone"]), (2, 1, 1, 1, 1))
        self.assertEqual(vl.score(draft([], phone=""), {"phone": "", "items": []})["phone"], 0)

    def test_verdict(self):
        a = dict(right=10, wrong=0, phone=10)
        self.assertIn("Kuchlisini qoldiring", vl.verdict(a, dict(right=9, wrong=1, phone=10)))
        self.assertIn("Arzoniga", vl.verdict(dict(right=9, wrong=1, phone=10), a))
        self.assertIn("ko'proq qatorni", vl.verdict(a, dict(right=8, wrong=0, phone=10)))
        self.assertIn("Farq yo'q", vl.verdict(a, a))

    def test_both_models_get_the_same_text_without_hints_and_a_failed_sample_counts_for_neither(self):
        calls = []

        async def ask(text, catalog, known, model, effort, tag):
            calls.append((text, known, model, effort))
            if text == "b" and effort == "low":
                raise RuntimeError("timeout")
            return {}, 0.02 if effort == "medium" else 0.01, 3.0
        with patch.object(vo, "products", AsyncMock(return_value=[])), patch.object(vo, "_model", lambda: "gpt-6.1-terra"), \
                patch.object(vo, "ask", ask), patch.object(vo, "build", lambda *a: draft([(1, 2), (3, 1)])):
            text = _run(vl.compare([{"id": 1, "text": "a", "final": self.FINAL}, {"id": 2, "text": "b", "final": self.FINAL}]))
        self.assertEqual({c[1:] and (c[2], c[3]) for c in calls}, {("gpt-6.1-terra", "medium"), vl.CHEAP})
        self.assertTrue(all(c[1] == {} for c in calls))
        self.assertIn("(1 ta buyurtma)", text)
        self.assertIn("$0.0200", text)
        self.assertNotIn("998", text)                                             # no customer data in the report

    def test_owner_only_and_waits_for_ten(self):
        def say(uid, n):
            m = NS(from_user=NS(id=uid), answer=AsyncMock(return_value=NS(edit_text=AsyncMock())))
            with patch.object(ai_sales, "OWNER_IDS", {1}), patch.object(vl, "_samples", AsyncMock(return_value=[{}] * n)), \
                    patch.object(vl, "compare", AsyncMock(return_value="natija")) as cmp:
                _run(vl.cmd_compare(m))
            return m, cmp
        m, cmp = say(2, 10)
        cmp.assert_not_awaited()
        m, cmp = say(1, 4)
        self.assertIn("4 / 10", m.answer.await_args.args[0])
        cmp.assert_not_awaited()
        m, cmp = say(1, 10)
        cmp.assert_awaited_once()

    def test_the_tenth_saved_order_starts_it_once(self):
        executed = []

        class Conn:
            async def execute(self, sql, *a):
                executed.append((sql, a))

            async def fetchval(self, sql, *a):
                return 10

        class Pool:
            def acquire(self):
                class Ctx:
                    async def __aenter__(self):
                        return Conn()

                    async def __aexit__(self, *a):
                        return False
                return Ctx()
        values = {}

        async def set_setting(key, value, by=None):
            values[key] = value
        order = {"voice": True, "sample": 5, "phone": "+998901234567",
                 "items": [{"product_id": 1, "quantity": 2.0}, {"product_id": None, "quantity": 1}]}
        first = AsyncMock()

        async def go():
            await vl.saved(None, order, 77)
            await vl.saved(None, order, 78)
            await vl.saved(None, {"items": []}, 79)                               # a typed order
            await asyncio.sleep(0)
        with patch.object(database, "pool", Pool()), patch.object(ai_sales, "set_setting", set_setting), \
                patch.object(ai_sales, "_load_settings", AsyncMock(side_effect=lambda: values)), patch.object(vl, "_first", first):
            _run(go())
        self.assertEqual(first.await_count, 1)
        updates = [a for sql, a in executed if sql.startswith("UPDATE")]
        self.assertEqual([u[0] for u in updates], [77, 78])
        self.assertEqual(json.loads(updates[0][1])["items"], [[1, 2.0]])

    def test_database_trouble_never_stops_the_order(self):
        with patch.object(database, "pool", None), self.assertLogs("voice_log", "WARNING"):
            self.assertIsNone(_run(vl.heard(1, "x", "OpenAI", 5, "m", {})))
            _run(vl.saved(None, {"voice": True, "sample": 1, "items": []}, 1))

    def test_command_published(self):
        self.assertIn("ovoz_solishtir", [c.command for c in keyboards.ADMIN_COMMANDS])


if __name__ == "__main__":
    unittest.main()
