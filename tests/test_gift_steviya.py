"""Sovg'a: 100 gr Eritritol o'rniga 100 gr Steviya, «Steviya 1000g» dan (egasi,
2026-12-04: "tozasiz emas, kgligisi ... tan narxini chiqarib ayira olasanmi?"),
va kanalda bir martalik e'lon. Bazasiz, hech narsa yuborilmaydi."""
import asyncio
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import channel_words
import database
import gift_campaign as g
import retention

STEVIA = {"id": 124, "name": "Steviya 1000g", "name_ru": None, "price": 150000.0, "cost_price": 60000.0, "quantity": 86.0,
          "unit": "kg", "photo_id": None}
CANDIDATES = [{"id": 128, "name": "TOZA STEVIA 1000G", "quantity": 10.0}, {"id": 14, "name": "Toza Steviya 20gr", "quantity": 7.0},
              {"id": 123, "name": "Steviya 500g", "quantity": 500.0}, {"id": 174, "name": "Steviya 2 kg", "quantity": 465.0}, STEVIA]
ROW = {"announced_at": datetime(2026, 9, 17, 4), "ends_at": datetime(2026, 12, 30, 4), "ended_notified_at": None}


def run(coro):
    return asyncio.run(coro)


class ProductTest(unittest.TestCase):
    def setUp(self):
        g._product_cache = (0.0, None)
        self.addCleanup(lambda: setattr(g, "_product_cache", (0.0, None)))

    def test_the_kilo_stevia_never_the_pure_one(self):
        with patch.object(database, "find_products_by_name_fragment", AsyncMock(return_value=CANDIDATES)) as find:
            self.assertEqual(run(g.gift_product(force=True))["id"], 124)
        find.assert_awaited_once_with("stevi")
        with patch.object(database, "find_products_by_name_fragment", AsyncMock(return_value=CANDIDATES[:4])):
            self.assertIsNone(run(g.gift_product(force=True)))

    def test_line_takes_100_g_off_the_kilo(self):
        line = g._gift_line(STEVIA)
        self.assertEqual((line["product_id"], line["name"], line["name_ru"]), (124, "Steviya 100 gr", "Стевия 100 г"))
        self.assertEqual((line["quantity"], line["unit"], line["stock_quantity"], line["price"]), (1, "dona", 0.1, 0))
        # Egasi, 2026-12-08: mijozga qiymati 25 000 so'm ko'rinadi; bizga tannarxi 6 000 (pastdagi test).
        self.assertEqual(line["bonus_value"], 25000)
        import promotions
        self.assertIn("25 000 so'm</s> → <b>bepul", promotions.bonus_price_html(line, "uz"))
        self.assertEqual(database.item_cost_qty(line), 0)            # never in cost of goods — it is an expense
        self.assertFalse(g._in_stock(dict(STEVIA, quantity=0.05)))
        self.assertTrue(g._in_stock(dict(STEVIA, quantity=0.1)))

    def test_texts_name_the_stevia(self):
        for p in (patch.object(g, "is_active", AsyncMock(return_value=True)), patch.object(g, "gift_product", AsyncMock(return_value=STEVIA)),
                  patch.object(g, "_state", AsyncMock(return_value=ROW)), patch.object(retention, "active_offer", AsyncMock(return_value=None))):
            p.start()
            self.addCleanup(p.stop)
        self.assertIn("Steviya 100 gr", run(g.card_line("uz")))
        self.assertIn("Стевия 100 гр", run(g.card_line("uz_cyr")))
        self.assertIn("Стевия 100 г", run(g.card_line("ru")))
        self.assertIn("Steviya 100 gr", run(g.cart_hint(5, 250_000, "uz")))
        self.assertIn("Steviya 100 gr", run(g.ai_line()))
        self.assertNotIn("Eritritol", run(g.ai_line()))


class CostTest(unittest.TestCase):
    def test_a_delivered_gift_is_booked_at_a_tenth_of_the_kilo_cost(self):
        order = {"id": 77, "items": '[{"product_id": 124, "is_gift": true, "stock_quantity": 0.1, "name": "Steviya 100 gr", "bonus_value": 15000}]'}
        old = {"id": 78, "items": '[{"product_id": 93, "is_gift": true, "stock_quantity": 1, "name": "Eritritol 100gr", "bonus_value": 15000}]'}
        book = AsyncMock(return_value=True)
        with patch.object(database, "get_unbooked_gift_orders", AsyncMock(return_value=[order, old])), \
                patch.object(database, "get_all_cost_prices", AsyncMock(return_value={124: 60000.0, 93: 5000.0})), \
                patch.object(database, "book_gift_expense", book):
            self.assertEqual(run(g.book_delivered_gifts()), (2, 11000.0))
        self.assertEqual([c.args[2] for c in book.await_args_list], [6000, 5000])     # 60 000 × 0.1; the old Eritritol as before
        self.assertIn("Steviya 100 gr", book.await_args_list[0].args[1])


class ChannelTest(unittest.TestCase):
    def test_post_text(self):
        text = g.stevia_post_text(datetime(2026, 12, 30, 9))
        self.assertIn("100 гр Стевия", text)
        self.assertIn("200 000 сўм", text)
        self.assertIn("30.12.2026", text)
        self.assertTrue(text.endswith("https://t.me/ketoshopbot/shop"))
        self.assertEqual(channel_words.find(text), [])                # no selling words in the channel
        self.assertLess(len(text), 700)                                # a caption, with room for the share line

    def tick(self, hour, cap_ok=True, claimed=True, sent=True):
        now = datetime(2026, 12, 4, hour) - g.TZ_OFFSET
        post = AsyncMock(return_value=sent)
        notify = AsyncMock()
        release = AsyncMock()
        import channel_cap
        with patch.object(g, "_utcnow", lambda: now), patch.object(g, "_now_tk", lambda: now + g.TZ_OFFSET), \
                patch.object(g, "_state", AsyncMock(return_value=dict(ROW))), patch.object(g, "gift_product", AsyncMock(return_value=STEVIA)), \
                patch.object(g, "_product_photo", AsyncMock(return_value="photo")), patch.object(g, "post_stevia_to_channel", post), \
                patch.object(g, "_notify_admins", notify), patch.object(g, "book_delivered_gifts", AsyncMock(return_value=(0, 0))), \
                patch.object(database, "claim_release_notes", AsyncMock(side_effect=lambda k: claimed and k == g.STEVIA_POST_KEY)), \
                patch.object(database, "release_release_notes", release), \
                patch.object(channel_cap, "privileged") as cap:
            run(g._tick(MagicMock()))
        return post, cap, release, notify

    def test_posted_at_once_out_of_turn(self):
        for hour in (9, 16, 21):        # the gift is back from 09:00 on 04.12
            post, cap, release, notify = self.tick(hour)
            post.assert_awaited_once()
            cap.assert_called_once()                                    # not counted against the 2 a day
            release.assert_not_awaited()
            self.assertIn("Kanalda e'lon chiqdi", notify.await_args.args[1])

    def test_not_at_night_not_twice_and_retried_when_it_failed(self):
        for hour in (7, 22, 23):
            post, cap, _, _ = self.tick(hour)
            post.assert_not_awaited()
            cap.assert_not_called()
        post, _, _, _ = self.tick(10, claimed=False)
        post.assert_not_awaited()
        post, _, release, notify = self.tick(10, sent=False)
        release.assert_awaited_once_with(g.STEVIA_POST_KEY)
        self.assertIn("CHIQMADI", notify.await_args.args[1])


if __name__ == "__main__":
    unittest.main()
