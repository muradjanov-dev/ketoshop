"""❄️ Qishki kun mahsuloti (egasi, 2026-12-06). Hech narsa yuborilmaydi."""
import os
import unittest
from datetime import date, datetime
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
import product_of_day as pod
import qish_mahsulot as qm


def product(pid, name, qty=10, discount=0, in_channel=True):
    return {"id": pid, "name": name, "quantity": qty, "views_30d": 0, "discount_percent": discount,
            "discount_until": None, "photo_id": "f", "in_channel": in_channel}


class ListTest(unittest.TestCase):
    def test_names_are_found(self):
        self.assertEqual(qm.place(product(1, "Lasos baliq tushonkasi 750ml")), 0)
        self.assertEqual(qm.place(product(2, "Tabiiy GHEE 1000ml")), 1)
        self.assertEqual(qm.place(product(3, "Dolchin (Koritsa) 70g")), 2)
        self.assertEqual(qm.place(product(4, "Zigʻir urugʻlari 600gr")), 3)       # any apostrophe
        self.assertIsNotNone(qm.place(product(5, "Qovoq urugʻi 150g")))
        self.assertIsNotNone(qm.place(product(6, "Xandonpista pastasi 200gr")))
        for name in ("Bodom uni 1000gr", "Steviya 2 kg", "Kepakli bug'doy uni", "Glyutensiz spagetti Barilla"):
            self.assertIsNone(qm.place(product(9, name)), name)
        # Russian names: «миндальная», «натуральная» hold "льна" but are not flax.
        self.assertIsNone(qm.place(dict(product(9, "Bodom uni 1000gr"), name_ru="Миндальная мука 1000г")))
        self.assertEqual(qm.place(dict(product(9, "Табиий ҳамиртуруш— закваска"), name_ru="Натуральная закваска")),
                         len(qm.ITEMS) - 2)
        self.assertEqual(qm.place(dict(product(9, "Urug'"), name_ru="Семена льна 600г")), 3)

    def test_line_in_the_buyers_language(self):
        p = product(1, "Lasos baliq tushonkasi 750ml")
        self.assertEqual(qm.line(p, "uz"), "❄️ Qishda quyosh kam — losos D vitamini va omega-3 manbai.")
        self.assertTrue(qm.line(p, "ru").startswith("❄️ Зимой мало солнца"))
        self.assertTrue(qm.line(p, "uz_cyr").startswith("❄️ Қишда қуёш кам"))
        self.assertEqual(qm.line(product(3, "Dolchin (Koritsa) 70g"), "uz"),
                         "❄️ Qishda: Issiq choy va bo'tqaga — isituvchi ziravor.")
        self.assertIsNone(qm.line(product(9, "Bodom uni"), "uz"))

    def test_season(self):
        self.assertTrue(all(qm.is_winter(date(2026, m, 1)) for m in (12, 1, 2)))
        self.assertFalse(qm.is_winter(date(2026, 3, 1)))


class PickTest(unittest.IsolatedAsyncioTestCase):
    async def pick(self, candidates, now, recent=frozenset()):
        with patch.object(pod, "_now_tk", return_value=now), \
                patch.object(database, "get_product_of_day_state", AsyncMock(return_value={"cycle": 2})), \
                patch.object(database, "get_product_of_day_candidates", AsyncMock(return_value=candidates)), \
                patch.object(database, "get_product_of_day_recent", AsyncMock(return_value=set(recent))), \
                patch.object(database, "get_top_products", AsyncMock(return_value=[])):
            return await pod.pick_product()

    async def test_winter_the_most_useful_first(self):
        items = [product(1, "Bodom uni 1000gr", discount=30, in_channel=False),
                 product(2, "Oq kunjut 600gr"), product(3, "Tabiiy GHEE 1000ml")]
        best, cycle = await self.pick(items, datetime(2026, 12, 7, 13))
        self.assertEqual((best["id"], cycle), (3, 2))

    async def test_a_recent_one_waits(self):
        items = [product(2, "Oq kunjut 600gr"), product(3, "Tabiiy GHEE 1000ml")]
        best, _ = await self.pick(items, datetime(2026, 12, 7, 13), recent={3})
        self.assertEqual(best["id"], 2)

    async def test_no_winter_goods_or_spring_is_the_usual_order(self):
        items = [product(1, "Bodom uni 1000gr", discount=30, in_channel=False), product(3, "Tabiiy GHEE 1000ml")]
        best, _ = await self.pick(items, datetime(2026, 4, 7, 13))
        self.assertEqual(best["id"], 1)
        best, _ = await self.pick(items, datetime(2026, 12, 7, 13), recent={3})
        self.assertEqual(best["id"], 1)


class CardTest(unittest.TestCase):
    def test_winter_line_above_the_recipe(self):
        p = product(3, "Tabiiy GHEE 1000ml")
        with patch("product_ideas.recipe_block", return_value="🍳 Retsept"):
            self.assertEqual(pod._extra(p, "uz", date(2026, 12, 7)), "🍳 Retsept")    # the recipe only
        card = "📦 <b>Tabiiy GHEE 1000ml</b>\n\n📝 Tavsif\n\n🍳 Retsept"
        self.assertEqual(pod.with_winter(card, p, "uz", date(2026, 12, 7)),
                         "📦 <b>Tabiiy GHEE 1000ml</b>\n" + qm.line(p, "uz") + "\n\n📝 Tavsif\n\n🍳 Retsept")
        self.assertEqual(pod.with_winter(card, p, "uz", date(2026, 4, 7)), card)          # not winter
        once = pod.with_winter(card, p, "uz", date(2026, 12, 7))
        self.assertEqual(pod.with_winter(once, p, "uz", date(2026, 12, 7)), once)        # never twice
        self.assertEqual(pod.with_winter(card, product(9, "Bodom uni"), "uz", date(2026, 12, 7)), card)

    def test_preview_endpoint_is_read_only_and_behind_the_password(self):
        import admin_web
        src = open(admin_web.__file__, encoding="utf-8").read()
        self.assertIn('add_get("/admin/api/product-of-day/next", api_product_of_day_next)', src)
        i = src.index("async def api_product_of_day_next")
        self.assertIn("@require_auth", src[i - 20:i])
        body = src[i:src.index("@require_auth", i)]
        self.assertNotIn("record_product_of_day", body)
        self.assertNotIn("send", body.replace("send_hour", "").replace("SEND_HOUR", ""))


if __name__ == "__main__":
    unittest.main()
