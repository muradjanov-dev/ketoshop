"""🚚 Yo'lda — har km da mijozga xabar (egasi, 2026-12-18). Mocks only."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import yolda_km as y
import yolda_km_texts as T

CARD = {"id": 1500, "status": "shipped", "courier_id": 7, "delivery_method": "self", "user_id": 42,
        "latitude": 41.30, "longitude": 69.25}


class TextTest(unittest.TestCase):
    def test_at_least_200_per_status(self):
        for lang in ("uz", "ru"):
            for st in ("km", "one", "near"):
                v = T.all_variants(lang, st)
                self.assertGreaterEqual(len(set(v)), 200, (lang, st))

    def test_status_themes(self):
        g = T.groups("uz")
        self.assertTrue(all(len(v) == 20 for v in g.values()))
        self.assertTrue(set(T.tails_for("uz", "near")) >= set(g["oshxona"]))
        self.assertFalse(set(T.tails_for("uz", "km")) & set(g["oshxona"]))   # uzoqda — sog'lik va tana
        self.assertIn("pishir", " ".join(g["oshxona"]))
        self.assertIn("rahmat aytadi", " ".join(g["tana"]))
        near = y.pick(1500, "near", "uz").split("\n\n")[1]
        self.assertIn(near, T.tails_for("uz", "near"))

    def test_buckets(self):
        self.assertEqual([y.bucket(d) for d in (250, 301, 999, 1000, 1001, 5600)], ["near", 1, 1, 1, 2, 6])
        self.assertEqual([y.status_of(b) for b in ("near", 1, 4)], ["near", "one", "km"])

    def test_pick_fills_and_tails_do_not_repeat(self):
        tails = []
        for b in list(range(10, 0, -1)) + ["near"]:
            for lang in ("uz", "ru", "uz_cyr"):
                text = y.pick(1500, b, lang)
                self.assertNotIn("{", text)
            text = y.pick(1500, b, "uz")
            if b not in ("near", 1):
                self.assertIn(f"{b} km", text)
            tails.append(text.split("\n\n")[1])
        self.assertEqual(len(tails), len(set(tails)))


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.claimed = set()

        async def claim(key):
            if key in self.claimed:
                return False
            self.claimed.add(key)
            return True

        async def release(key):
            self.claimed.discard(key)

        self.patches = [patch.object(database, "claim_release_notes", side_effect=claim),
                        patch.object(database, "release_release_notes", side_effect=release),
                        patch.object(database, "get_user_language", AsyncMock(return_value="uz")),
                        patch.object(y, "_quiet_now", return_value=False),
                        patch("phone_push.fire"), patch.object(y, "keyboard_for", AsyncMock(return_value=None))]
        for p in self.patches:
            p.start()
        self.bot = MagicMock()
        self.bot.send_message = AsyncMock()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def go(self, d, card=CARD):
        return asyncio.run(y.notify(self.bot, card, d))

    def test_each_km_once_and_never_back_up(self):
        self.assertFalse(self.go(12_000))                   # farther than START_KM
        self.assertTrue(self.go(5_400))                     # 6 km
        self.assertFalse(self.go(5_300))                    # still 6
        self.assertTrue(self.go(4_900))                     # 5
        self.assertFalse(self.go(5_100))                    # GPS jitter back to 6 — no
        self.assertTrue(self.go(800))                       # 1 km (skipped 4..2)
        self.assertFalse(self.go(2_500))
        self.assertTrue(self.go(200))                       # near
        self.assertFalse(self.go(100))
        self.assertEqual(self.bot.send_message.await_count, 4)

    def test_opt_out(self):
        self.claimed.add("yolda-km-off:42")
        self.assertFalse(self.go(3_000))
        self.bot.send_message.assert_not_awaited()

    def test_only_own_shipped_courier_orders(self):
        self.assertFalse(y.eligible(dict(CARD, status="ready"), 7))
        self.assertFalse(y.eligible(dict(CARD, courier_id=None), 7))
        self.assertFalse(y.eligible(dict(CARD, delivery_method="uzpost"), 7))
        self.assertFalse(y.eligible(dict(CARD, user_id=None), 7))
        self.assertTrue(y.eligible(CARD, 7))


if __name__ == "__main__":
    unittest.main()
