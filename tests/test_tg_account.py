"""📡 Telegram API bilan kanal qidirish (egasi, 2026-12-06). Tarmoqsiz, bazasiz, soxta Telethon mijozi bilan."""
import asyncio
import json
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import admin_web
import tg_account as tg


def chan(username, title="T", subs=None, broadcast=True):
    return NS(username=username, title=title, participants_count=subs, broadcast=broadcast)


class FakeClient:
    def __init__(self, search=None, recs=None, flood_after=None):
        self.search, self.recs, self.calls, self.flood_after = search or {}, recs or {}, [], flood_after
        self.disconnected = False

    async def __call__(self, req):
        from telethon import functions
        from telethon.errors import FloodWaitError
        self.calls.append(type(req).__name__)
        if self.flood_after is not None and len(self.calls) > self.flood_after:
            raise FloodWaitError(request=None, capture=120)
        if isinstance(req, functions.contacts.SearchRequest):
            return NS(chats=self.search.get(req.q, []))
        return NS(chats=self.recs.get(req.channel, []))

    async def get_input_entity(self, name):
        if name == "gone":
            raise ValueError("no such channel")
        return name

    async def disconnect(self):
        self.disconnected = True


class HelpersTest(unittest.TestCase):
    def test_only_public_channels(self):
        out = tg._channels([chan("KetoUz", "Keto", 1200), chan(None), chan("group1", broadcast=False), NS(title="user")])
        self.assertEqual(out, [{"username": "ketouz", "title": "Keto", "subscribers": 1200}])

    def test_phone_and_mask(self):
        self.assertEqual(tg._normalize_phone("90 123 45 67"), "+998901234567")
        self.assertEqual(tg._normalize_phone("+998 (90) 123-45-67"), "+998901234567")
        with self.assertRaises(ValueError):
            tg._normalize_phone("123")
        self.assertNotIn("1234", tg.mask_phone("+998901234567"))

    def test_secrets_are_encrypted_and_bound_to_the_bot_token(self):
        token = tg._enc("session-string")
        self.assertNotIn("session-string", token)
        self.assertEqual(tg._dec(token), "session-string")
        with patch("config.BOT_TOKEN", "2:other"):
            self.assertEqual(tg._dec(token), "")
        self.assertEqual(tg._dec(None), "")

    def test_login_input_is_checked_before_any_network(self):
        with self.assertRaises(ValueError):
            asyncio.run(tg.start_login("abc", "0" * 32, "+998901234567"))
        with self.assertRaises(ValueError):
            asyncio.run(tg.start_login("12345", "not-a-hash", "+998901234567"))
        with self.assertRaises(ValueError):
            asyncio.run(tg.finish_login("12345"))  # no code was requested


class DiscoverTest(unittest.TestCase):
    def run_discover(self, client, queries, similar):
        with patch.object(tg, "_client", AsyncMock(return_value=client)), patch.object(tg, "_note", AsyncMock()), \
             patch.object(tg.asyncio, "sleep", AsyncMock()):
            return asyncio.run(tg.discover(queries, similar))

    def test_search_and_similar_channels(self):
        client = FakeClient(search={"keto": [chan("ketouz", "Keto UZ", 5000), chan("bot1", broadcast=False)]},
                            recs={"soglomhayot": [chan("pp_retsept", "PP", 9000), chan("ketouz")]})
        rep = self.run_discover(client, ["keto"], ["soglomhayot", "gone"])
        found = {f["username"]: f for f in rep["found"]}
        self.assertEqual(set(found), {"ketouz", "pp_retsept"})
        self.assertEqual(found["ketouz"]["from"], "Telegram qidiruvi: keto")   # first source wins
        self.assertEqual(found["pp_retsept"]["from"], "o'xshash: @soglomhayot")
        self.assertEqual((rep["searched"], rep["similar_checked"]), (1, 1))  # "gone" skipped, not fatal
        self.assertTrue(client.disconnected)

    def test_flood_wait_stops_for_the_day(self):
        client = FakeClient(search={"a": [chan("aaaa1")]}, flood_after=1)
        rep = self.run_discover(client, ["a", "b", "c"], [])
        self.assertEqual(rep["flood_wait"], 120)
        self.assertEqual([f["username"] for f in rep["found"]], ["aaaa1"])
        self.assertTrue(client.disconnected)

    def test_not_connected_is_quiet(self):
        with patch.object(tg, "_client", AsyncMock(return_value=None)):
            rep = asyncio.run(tg.discover(["keto"], []))
        self.assertEqual((rep["connected"], rep["found"]), (False, []))


class EndpointTest(unittest.TestCase):
    def call(self, handler, body=None, authed=True):
        class Req:
            match_info = {}

            async def json(self):
                if body is None:
                    raise ValueError
                return body
        with patch.object(admin_web, "ADMIN_WEB_PASSWORD", "secret"), patch.object(admin_web, "_authed", lambda r: authed):
            return asyncio.run(handler(Req()))

    def test_auth(self):
        for h in (admin_web.api_tg_account, admin_web.api_tg_account_start, admin_web.api_tg_account_code, admin_web.api_tg_account_logout):
            self.assertEqual(self.call(h, authed=False).status, 401, h.__name__)

    def test_bad_input_is_400_with_uzbek_message(self):
        resp = self.call(admin_web.api_tg_account_start, {"api_id": "x", "api_hash": "y", "phone": "z"})
        self.assertEqual(resp.status, 400)
        self.assertIn("api_id", json.loads(resp.body)["error"])

    def test_status_never_returns_secrets(self):
        row = {"session_enc": tg._enc("S" * 50), "api_hash_enc": tg._enc("h" * 32), "phone": "+998901234567", "me": "Res @r",
               "connected_at": None, "last_run_at": None, "last_error": None, "api_id": 1}
        with patch.object(tg, "_row", AsyncMock(return_value=row)):
            body = json.loads(self.call(admin_web.api_tg_account).body)
        self.assertTrue(body["connected"])
        flat = json.dumps(body)
        self.assertNotIn("SSSS", flat)
        self.assertNotIn("hhhh", flat)
        self.assertNotIn("901234567", flat)


if __name__ == "__main__":
    unittest.main()
