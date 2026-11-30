"""🎤 Qo'lda buyurtma ovoz bilan (owner, 2026-11-30). No network, no database, nothing sent."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import keyboards
import voice_order as vo
from handlers import admin
from handlers.admin import AdminStates


def product(pid, name, price=100000.0):
    return {"id": pid, "name": name, "price": price, "discount_percent": 0, "discount_until": None, "unit": "dona", "is_active": 1}


CAT = [product(1, "Bodom uni 500gr", 87000.0), product(2, "Bodom uni 200gr", 43000.0), product(3, "Steviya 200gr", 33000.0)]


def item(said="bodom uni", pid=1, cands=(), qty=2, price=0):
    return {"said": said, "product_id": pid, "candidates": list(cands), "quantity": qty, "price": price}


def raw(**kw):
    return dict({"name": "Dilnoza", "phone": "901234567", "address": "Chilonzor 5", "items": [item()], "payment": "cash",
                 "delivery": "self", "status": "confirmed", "note": ""}, **kw)


class BuildTest(unittest.TestCase):
    def test_clear_order_asks_nothing(self):
        d = vo.build(raw(), CAT)
        self.assertEqual((d["phone"], d["todo"], d["warnings"]), ("+998901234567", [], []))
        self.assertEqual((d["items"][0]["product_id"], d["items"][0]["quantity"], d["items"][0]["price"]), (1, 2, 87000.0))

    def test_unsure_product_is_asked_never_guessed(self):
        d = vo.build(raw(items=[item(pid=0, cands=[2, 1, 999])]), CAT)
        self.assertEqual(d["items"], [])
        self.assertEqual(d["todo"], [{"kind": "item", "said": "bodom uni", "qty": 2.0, "price": None, "candidates": [2, 1]}])

    def test_an_id_outside_the_catalogue_is_not_taken(self):
        d = vo.build(raw(items=[item(pid=555)]), CAT)
        self.assertEqual((d["items"], d["todo"][0]["kind"]), ([], "item"))

    def test_missing_or_bad_customer_fields_are_asked(self):
        d = vo.build(raw(name="", phone="12345", address=""), CAT)
        self.assertEqual([t["kind"] for t in d["todo"]], ["name", "phone", "address"])
        self.assertEqual(vo.build(raw(address="", delivery="pickup"), CAT)["address"], "Olib ketdi")

    def test_quantity_not_said_and_price_rules(self):
        d = vo.build(raw(items=[item(qty=0), item(said="steviya", pid=3, qty=1, price=99000)]), CAT)
        self.assertEqual([i["quantity"] for i in d["items"]], [1, 1])
        self.assertEqual(d["items"][1]["price"], 33000.0)              # never above the shelf
        self.assertEqual(len(d["warnings"]), 2)
        cheaper = vo.build(raw(items=[item(price=80000)]), CAT)["items"][0]
        self.assertEqual((cheaper["price"], cheaper["original_price"]), (80000.0, 87000.0))

    def test_same_product_twice_is_one_line_and_odd_codes_are_dropped(self):
        d = vo.build(raw(items=[item(qty=1), item(qty=2)], payment="bitcoin", status="xx"), CAT)
        self.assertEqual([(i["product_id"], i["quantity"]) for i in d["items"]], [(1, 3)])
        self.assertEqual((d["payment"], d["status"]), ("", ""))

    def test_keyterms_fit_elevenlabs(self):
        terms = vo.keyterms(CAT + [product(9, "Zaytun yog'i(qovurish uchun) 1000ml"), product(8, "a b c d e f g h " * 9)])
        self.assertEqual(terms[:2], ["Bodom uni", "Steviya"])
        self.assertTrue(all(len(t) <= 50 and len(t.split()) <= 5 for t in terms))


class TranscribeTest(unittest.TestCase):
    def go(self, key, eleven):
        with patch.object(vo, "get_key", AsyncMock(return_value=key)), patch.object(vo, "_eleven", eleven), \
                patch.object(vo, "_openai", AsyncMock(return_value="openai matni")):
            return asyncio.run(vo.transcribe(b"x", "a.ogg", "audio/ogg", []))

    def test_elevenlabs_first_openai_when_it_cannot(self):
        self.assertEqual(self.go("k", AsyncMock(return_value="matn")), ("matn", "ElevenLabs", ""))
        self.assertEqual(self.go("", AsyncMock())[:2], ("openai matni", "OpenAI"))
        text, who, warn = self.go("k", AsyncMock(side_effect=vo.KeyRejected("no")))
        self.assertEqual((text, who), ("openai matni", "OpenAI"))
        self.assertIn("/ovoz_kalit", warn)
        self.assertIn("javob bermadi", self.go("k", AsyncMock(side_effect=RuntimeError("500")))[2])


class FakeElevenTest(unittest.TestCase):
    """The real request code against a local server."""

    def serve(self, replies):
        from aiohttp import web
        from aiohttp.test_utils import TestServer
        seen = []

        async def handler(request):
            form = await request.post()
            seen.append((request.headers.get("xi-api-key"), form["model_id"], form["language_code"], len(form.getall("keyterms", [])),
                         form["file"].filename))
            status, body = replies[min(len(seen) - 1, len(replies) - 1)]
            return web.json_response(body, status=status)

        async def go():
            app = web.Application()
            app.router.add_post("/v1/speech-to-text", handler)
            server = TestServer(app)
            await server.start_server()
            try:
                with patch.object(vo, "ELEVEN_URL", str(server.make_url("/v1/speech-to-text"))):
                    return await vo._eleven("KEY", vo.silence_wav(), "a.ogg", "audio/ogg", ["Bodom uni", "Steviya"])
            finally:
                await server.close()
        return go, seen

    def test_request_and_answer(self):
        go, seen = self.serve([(200, {"text": " salom ", "language_code": "uzb"})])
        self.assertEqual(asyncio.run(go()), "salom")
        self.assertEqual(seen, [("KEY", "scribe_v3", "uzb", 2, "a.ogg")])

    def test_unknown_model_falls_to_the_next(self):
        go, seen = self.serve([(400, {}), (400, {}), (200, {"text": "ok"})])
        self.assertEqual(asyncio.run(go()), "ok")
        self.assertEqual([(m, k) for _, m, _, k, _ in seen], [("scribe_v3", 2), ("scribe_v3", 0), ("scribe_v2", 0)])

    def test_bad_key_and_outage(self):
        go, _ = self.serve([(401, {})])
        with self.assertRaises(vo.KeyRejected):
            asyncio.run(go())
        go, seen = self.serve([(500, {})])
        with self.assertRaises(RuntimeError):
            asyncio.run(go())
        self.assertEqual(len(seen), 1)


class State:
    def __init__(self, **data):
        self.data, self.state = dict(data), None

    async def get_data(self):
        return dict(self.data)

    async def set_data(self, d):
        self.data = dict(d)

    async def update_data(self, d=None, **kw):
        self.data.update(d or {}, **kw)

    async def set_state(self, s):
        self.state = s

    async def clear(self):
        self.data, self.state = {}, None


def message(**kw):
    m = MagicMock(**kw)
    m.from_user.id = 1
    m.answer = AsyncMock(return_value=MagicMock(edit_text=AsyncMock()))
    m.bot.download = AsyncMock()
    m.delete = AsyncMock()
    return m


class FlowTest(unittest.TestCase):
    def setUp(self):
        for target, attr, value in [(vo, "ADMIN_IDS", [1]), (vo, "products", AsyncMock(return_value=CAT)),
                                    (vo, "transcribe", AsyncMock(return_value=("bodom uni ikkita", "ElevenLabs", ""))),
                                    (database, "get_product", AsyncMock(side_effect=lambda i: next((p for p in CAT if p["id"] == i), None)))]:
            p = patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)

    def voice(self, answer, state=None):
        state = state or State(lang="uz")
        m = message(voice=MagicMock(duration=20, file_size=1000, file_name=None, mime_type="audio/ogg"), audio=None, video_note=None)
        with patch.object(vo, "parse", AsyncMock(return_value=answer)), patch.object(admin, "_show_manual_confirm", AsyncMock()) as confirm, \
                patch.object(admin, "ask_manual_payment", AsyncMock()) as pay:
            asyncio.run(vo.on_voice(m, state))
        return m, state, confirm, pay

    def test_full_order_goes_to_the_usual_confirm_and_saves_nothing(self):
        with patch.object(admin, "add_manual_order", AsyncMock()) as save:
            m, state, confirm, _ = self.voice(raw())
            confirm.assert_awaited_once()
            save.assert_not_awaited()
        self.assertEqual((state.data["name"], state.data["phone"], state.data["payment"]), ("Dilnoza", "+998901234567", "cash"))
        shown = m.answer.return_value.edit_text.await_args.args[0]
        self.assertIn("bodom uni ikkita", shown)
        self.assertIn("ElevenLabs", shown)

    def test_unsaid_payment_continues_with_the_usual_steps(self):
        _, _, confirm, pay = self.voice(raw(payment=""))
        pay.assert_awaited_once()
        confirm.assert_not_awaited()

    def test_asks_product_then_phone(self):
        m, state, confirm, _ = self.voice(raw(phone="", items=[item(pid=0, cands=[1, 2])]))
        self.assertEqual(state.state, vo.VoiceStates.item)
        buttons = [b.callback_data for r in m.answer.await_args.kwargs["reply_markup"].inline_keyboard for b in r]
        self.assertEqual(buttons, ["vord:1", "vord:2", "vord:0"])
        cb = MagicMock(data="vord:2", message=message())
        cb.from_user.id, cb.answer, cb.message.edit_text = 1, AsyncMock(), AsyncMock()
        asyncio.run(vo.on_pick(cb, state))
        self.assertEqual([(i["product_id"], i["quantity"]) for i in state.data["items"]], [(2, 2)])
        self.assertEqual(state.state, vo.VoiceStates.phone)
        bad = message(text="12")
        asyncio.run(vo.on_phone(bad, state))
        self.assertIn("noto'g'ri", bad.answer.await_args.args[0])
        with patch.object(admin, "_show_manual_confirm", AsyncMock()) as confirm:
            asyncio.run(vo.on_phone(message(text="90 765 43 21"), state))
            confirm.assert_awaited_once()
        self.assertEqual(state.data["phone"], "+998907654321")

    def test_a_product_that_was_not_offered_is_refused(self):
        _, state, *_ = self.voice(raw(items=[item(pid=0, cands=[1])]))
        cb = MagicMock(data="vord:3", message=message())
        cb.from_user.id, cb.answer = 1, AsyncMock()
        asyncio.run(vo.on_pick(cb, state))
        self.assertEqual(state.data["items"], [])

    def test_failure_leaves_the_typed_way_open(self):
        state = State(lang="uz")
        m = message(voice=MagicMock(duration=20, file_size=1000, file_name=None, mime_type=None), audio=None, video_note=None)
        with patch.object(vo, "parse", AsyncMock(side_effect=RuntimeError("x"))):
            asyncio.run(vo.on_voice(m, state))
        self.assertIn("ismini yozib", m.answer.return_value.edit_text.await_args.args[0])
        self.assertEqual(state.data, {"lang": "uz"})

    def test_too_long_is_not_sent_anywhere(self):
        m = message(voice=MagicMock(duration=900, file_size=1000), audio=None, video_note=None)
        asyncio.run(vo.on_voice(m, State(lang="uz")))
        m.bot.download.assert_not_awaited()


class KeyTest(unittest.TestCase):
    def send(self, text, eleven=None, chat="private", uid=1):
        m = message(text=text)
        m.chat.type, m.from_user.id = chat, uid
        with patch.object(vo, "ADMIN_IDS", [1]), patch.object(vo, "_eleven", eleven or AsyncMock(return_value="")), \
                patch.object(vo, "set_key", AsyncMock()) as save, patch.object(vo, "get_key", AsyncMock(return_value="sk_abcd1234")):
            asyncio.run(vo.cmd_key(m))
        return m, save

    def test_checked_saved_and_the_message_deleted(self):
        m, save = self.send("/ovoz_kalit sk_x")
        m.delete.assert_awaited_once()
        save.assert_awaited_once_with("sk_x", 1)
        self.assertNotIn("sk_x", str(m.answer.await_args))

    def test_bad_key_group_and_strangers(self):
        m, save = self.send("/ovoz_kalit sk_x", AsyncMock(side_effect=vo.KeyRejected("no")))
        save.assert_not_awaited()
        m, save = self.send("/ovoz_kalit sk_x", chat="supergroup")
        m.delete.assert_awaited_once()
        save.assert_not_awaited()
        m, save = self.send("/ovoz_kalit sk_x", uid=9)
        m.answer.assert_not_awaited()
        m, _ = self.send("/ovoz_kalit")
        self.assertNotIn("sk_abcd1234", m.answer.await_args.args[0])

    def test_key_not_in_backups_and_commands_published(self):
        self.assertIn("service_keys", database._BACKUP_EXCLUDE_TABLES)
        for c in ("ovozli_buyurtma", "ovoz_kalit"):
            self.assertIn(c, [x.command for x in keyboards.ADMIN_COMMANDS])


if __name__ == "__main__":
    unittest.main()
