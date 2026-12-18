"""📦 Oylik savat (owner, 2026-11-27). Pricing, the admin-only gate, the
reminder date and the GIF. No database, nothing is sent."""
import io
import os
import unittest
from datetime import date
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import keyboards
import oylik_savat as o

P = {
    # a plain product with a healthy margin: takes the subscription discount
    1: {"id": 1, "name": "Psillium 150gr", "price": 100000, "cost_price": 40000, "discount_percent": 0,
        "discount_until": None, "is_active": 1, "unit": "dona", "quantity": 50},
    # already discounted: keeps its shelf price
    2: {"id": 2, "name": "Steviya 2 kg", "price": 300000, "cost_price": 60000, "discount_percent": 50,
        "discount_until": None, "is_active": 1, "unit": "dona", "quantity": 50},
    3: {"id": 3, "name": "Yashirin", "price": 500000, "cost_price": 100000, "discount_percent": 0, "is_active": 0},
    # 17% margin: keeps its shelf price
    4: {"id": 4, "name": "Bodom uni 500gr", "price": 100000, "cost_price": 83000, "discount_percent": 0,
        "discount_until": None, "is_active": 1, "unit": "dona", "quantity": 50},
    # no cost written: keeps its shelf price
    5: {"id": 5, "name": "Dos bros", "price": 100000, "cost_price": 0, "discount_percent": 0, "is_active": 1, "quantity": 50},
}
CITY = {"method": "self", "lat": 41.311, "lng": 69.279}


def basket(*pairs, delivery=CITY):
    return o.price(o.clean_items([{"product_id": p, "quantity": n} for p, n in pairs]), P, delivery)


class TierTest(unittest.TestCase):
    def test_owner_variant_a(self):
        sums = (0, 299_999, 300_000, 499_999, 500_000, 799_999, 800_000, 999_999, 1_000_000, 5_000_000)
        # Egasi, 2026-12-08: faqat 1 000 000 dan −5%, undan kamiga chegirma yo'q.
        self.assertEqual([o.tier_percent(s) for s in sums], [0, 0, 0, 0, 0, 0, 0, 0, 5, 5])
        self.assertEqual(o.MIN_SUM, 300_000)

    def test_owner_terms_2026_12_18(self):
        # Egasi: "400.000 dan yuqoriga sovg'a, 1.000.000 dan yuqori toshkent ichida bo'lsa bepul".
        self.assertEqual((o.GIFT_FROM, o.FREE_COURIER_SUM), (400_000, 1_000_000))

    def test_next_tier_hint(self):
        self.assertEqual(o.next_tier(120_000), {"need": 880_000, "percent": 5, "free_courier": True})
        self.assertEqual(o.next_tier(700_000), {"need": 300_000, "percent": 5, "free_courier": True})
        self.assertIsNone(o.next_tier(1_000_000))


class PriceTest(unittest.TestCase):
    def test_discount_by_sum_not_by_pieces(self):
        r = basket((1, 5))                                             # 500 000 → no discount (2026-12-08)
        self.assertEqual((r["percent"], r["lines"][0]["price"]), (0, 100000))
        self.assertNotIn("original_price", r["lines"][0])
        self.assertEqual((r["shelf_total"], r["subtotal"], r["savings"]), (500000, 500000, 0))
        self.assertEqual((r["delivery_fee"], r["total"], r["ready"]), (35000, 535000, True))                # Yunusobod courier (district_fees)
        r = basket((1, 10))                                            # 1 000 000 → −5%
        self.assertEqual((r["percent"], r["lines"][0]["price"], r["lines"][0]["original_price"]), (5, 95000, 100000))
        self.assertEqual((r["shelf_total"], r["subtotal"], r["savings"]), (1000000, 950000, 50000))
        self.assertEqual(r["savings_year"], 600000)
        self.assertEqual(basket((1, 9), (4, 1))["percent"], 5)           # 1 000 000 exactly, any pieces
        self.assertEqual(basket((1, 9))["percent"], 0)                   # 900 000 — none

    def test_protected_products_keep_their_price(self):
        r = basket((1, 8), (2, 1), (4, 1), (5, 1))                     # 800 + 150 + 100 + 100 = 1 150 000 → −5%
        self.assertEqual(r["percent"], 5)
        prices = {l["product_id"]: l["price"] for l in r["lines"]}
        self.assertEqual(prices, {1: 95000, 2: 150000, 4: 100000, 5: 100000})
        self.assertNotIn("discount_percent", next(l for l in r["lines"] if l["product_id"] == 4))
        self.assertEqual((r["savings"], r["fixed"]), (40000, 3))       # they count to the sum, not to the discount

    def test_every_discounted_line_still_earns(self):
        for pid, p in P.items():
            if o.takes_discount(p):
                self.assertGreater(o._shelf(p) * .94, p["cost_price"])

    def test_free_courier_stays_free_after_the_discount(self):
        r = basket((1, 10))                                            # 1 000 000 → −5% = 950 000
        self.assertEqual((r["percent"], r["subtotal"], r["delivery_fee"], r["free_courier"]), (5, 950000, 0, True))
        self.assertEqual(r["savings"], 50000)                          # the shop gives the courier to everyone here
        r = basket((1, 8))                                             # 800 000: no longer free (1 000 000 dan)
        self.assertEqual((r["percent"], r["subtotal"], r["delivery_fee"], r["free_courier"]), (0, 800000, 35000, False))
        self.assertEqual(r["savings"], 0)
        r = basket((1, 9), (4, 1))                                     # 1 000 000 exactly — free in the city
        self.assertEqual((r["delivery_fee"], r["free_courier"], r["in_city"]), (0, True, True))

    def test_free_only_inside_tashkent(self):
        import courier_zone
        far = {"method": "self", "lat": 41.469, "lng": 69.582}
        r = basket((1, 12), delivery=far)                              # 1 200 000 outside the city — not free
        self.assertFalse(r["free_courier"])
        self.assertFalse(r["in_city"])
        self.assertEqual(r["delivery_fee"], courier_zone.extra_fee(41.469, 69.582))   # the shop's own rule: km
        self.assertGreater(r["delivery_fee"], 0)

    def test_gift_from_400k(self):
        self.assertEqual((basket((1, 3))["gift"], basket((1, 3))["gift_need"]), (False, 100000))
        self.assertEqual((basket((1, 4))["gift"], basket((1, 4))["gift_need"]), (True, 0))

    def test_outside_city_km_still_paid_with_free_courier(self):
        import courier_zone
        r = basket((1, 9), delivery={"method": "self", "lat": 41.469, "lng": 69.582})
        self.assertEqual(r["delivery_fee"], courier_zone.extra_fee(41.469, 69.582))
        self.assertGreater(r["delivery_fee"], 0)

    def test_pickup_free_uzpost_paid(self):
        self.assertEqual(basket((1, 5), delivery={"method": "pickup"})["delivery_fee"], 0)
        self.assertGreater(basket((1, 5), delivery={"method": "uzpost", "address": "Samarqand"})["delivery_fee"], 0)

    def test_too_small_and_hidden_products(self):
        r = basket((1, 2), (3, 5))
        self.assertEqual((r["pieces"], r["shelf_total"], r["ready"]), (2, 200000, False))
        self.assertTrue(basket((1, 3))["ready"])

    def test_eleven_cheap_pieces_get_nothing(self):
        cheap = {9: dict(P[1], id=9, price=17000, cost_price=14000)}
        r = o.price(o.clean_items([{"product_id": 9, "quantity": 11}]), cheap, CITY)
        self.assertEqual((r["percent"], r["free_courier"], r["ready"]), (0, False, False))

    def test_clean_items(self):
        self.assertEqual(o.clean_items([{"product_id": 1, "quantity": 3}, {"product_id": "1", "quantity": "30"},
                                        {"product_id": 0, "quantity": 1}, "x", {"product_id": 2}]),
                         [{"product_id": 1, "quantity": o.MAX_QTY}])


class GiftTest(unittest.TestCase):
    """The order carries the gift every bot order gets; the money does not change."""

    def test_order_has_the_gift_line(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        import database
        import gift_campaign
        gift = {"product_id": 93, "name": "Eritritol 100gr", "quantity": 1, "price": 0, "is_gift": True, "is_bonus": True}
        create = AsyncMock(return_value=(77, []))
        notify = AsyncMock()
        sub = {"items": [{"product_id": 1, "quantity": 5}], "status": "active",
               "delivery": {"method": "self", "name": "A", "phone": "+998901234567", "address": "X", "lat": 41.311, "lng": 69.279}}
        with patch.object(o, "get", AsyncMock(return_value=sub)), patch.object(o, "products_for", AsyncMock(return_value=P)), \
                patch.object(o, "mark", AsyncMock()), patch.object(database, "create_order", create), \
                patch.object(gift_campaign, "gift_lines", AsyncMock(return_value=[gift])) as gl, \
                patch("handlers.cart._notify_sellers", notify), patch("handlers.cart.send_order_thanks", AsyncMock()):
            out = asyncio.run(o.place_order(MagicMock(), 42))
        self.assertEqual(out, {"order_id": 77, "total": 535000})        # 500 000, no discount + 35 000 courier (Yunusobod)
        self.assertEqual(gl.await_args.args[0], 42)
        self.assertEqual(create.await_args.kwargs["items"][-1], gift)
        self.assertEqual(create.await_args.kwargs["total"], 535000)
        self.assertEqual(notify.await_args.args[2][-1], gift)


    def test_small_basket_has_no_gift(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        import database
        import gift_campaign
        create = AsyncMock(return_value=(79, []))
        sub = {"items": [{"product_id": 1, "quantity": 3}], "status": "active",
               "delivery": {"method": "self", "name": "A", "phone": "+998901234567", "address": "X", "lat": 41.311, "lng": 69.279}}
        with patch.object(o, "get", AsyncMock(return_value=sub)), patch.object(o, "products_for", AsyncMock(return_value=P)), \
                patch.object(o, "mark", AsyncMock()), patch.object(database, "create_order", create), \
                patch.object(gift_campaign, "gift_lines", AsyncMock(return_value=[{"is_gift": True}])) as gl, \
                patch("handlers.cart._notify_sellers", AsyncMock()), patch("handlers.cart.send_order_thanks", AsyncMock()):
            asyncio.run(o.place_order(MagicMock(), 42))                 # 300 000 < 400 000
        gl.assert_not_awaited()
        self.assertFalse(any(i.get("is_gift") for i in create.await_args.kwargs["items"]))

    def test_summary_tells_the_terms(self):
        sub = {"day": 5, "status": "active", "delivery": {"method": "self"}}
        text = o.summary_text(sub, basket((1, 3)), "uz", date(2026, 12, 18), gift="🎁 Eritritol")
        self.assertIn("400 000", text)
        self.assertIn("1 000 000", text)
        self.assertNotIn("Eritritol", text)
        text = o.summary_text(sub, basket((1, 10)), "uz", date(2026, 12, 18), gift="🎁 Eritritol")
        self.assertIn("Eritritol", text)
        self.assertIn("bepul", text)


class StockTest(unittest.TestCase):
    """Omborda yetmasa: batafsil tushuntirish, buyurtma faqat mijoz roziligi bilan (egasi, 2026-12-18)."""

    SUB = {"items": [{"product_id": 1, "quantity": 4}, {"product_id": 4, "quantity": 2}], "status": "active",
           "delivery": {"method": "self", "name": "A", "phone": "+998901234567", "address": "X", "lat": 41.311, "lng": 69.279}}

    def _run(self, products, avail):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        import database
        import gift_campaign
        create = AsyncMock(return_value=(80, []))
        with patch.object(o, "get", AsyncMock(return_value=dict(self.SUB))), \
                patch.object(o, "products_for", AsyncMock(return_value=products)), \
                patch.object(o, "mark", AsyncMock()), patch.object(database, "create_order", create), \
                patch.object(gift_campaign, "gift_lines", AsyncMock(return_value=[])), \
                patch("handlers.cart._notify_sellers", AsyncMock()), patch("handlers.cart.send_order_thanks", AsyncMock()):
            out = asyncio.run(o.place_order(MagicMock(), 42, available_only=avail))
        return out, create

    def test_no_order_without_consent(self):
        prods = {**P, 4: dict(P[4], quantity=0)}
        out, create = self._run(prods, False)
        create.assert_not_awaited()
        self.assertEqual(out["short"], [{"product_id": 4, "name": "Bodom uni 500gr", "want": 2, "have": 0}])

    def test_with_consent_orders_the_rest(self):
        prods = {**P, 4: dict(P[4], quantity=0)}
        out, create = self._run(prods, True)
        items = create.await_args.kwargs["items"]
        self.assertEqual([(i["product_id"], i["quantity"]) for i in items], [(1, 4)])
        self.assertIn("omborda yo'qlari chiqarildi", create.await_args.kwargs["address_note"])
        self.assertEqual(out["order_id"], 80)

    def test_partial_and_too_small(self):
        prods = {**P, 1: dict(P[1], quantity=1), 4: dict(P[4], quantity=1)}
        out, create = self._run(prods, True)              # 100 000 + 100 000 < 300 000
        create.assert_not_awaited()
        self.assertEqual(out["error"], "too_small")

    def test_text_explains_and_asks(self):
        short = [{"product_id": 9, "name": "Oq zig'ir uni 500gr", "want": 2, "have": 0},
                 {"product_id": 8, "name": "Kokos uni", "want": 3, "have": 1}]
        for lang in ("uz", "ru", "uz_cyr"):
            text = o.stock_text(short, lang)
            self.assertNotIn("{", text)
        uz = o.stock_text(short, "uz")
        self.assertIn("hozir tugagan", uz)
        self.assertIn("1 ta", uz)
        self.assertIn("hech narsa yechilmadi", uz)
        kb = o.stock_keyboard("order", "uz")
        self.assertEqual(kb.inline_keyboard[0][0].callback_data, "osav:order:avail")
        self.assertIn("Roziman", kb.inline_keyboard[0][0].text)


class PrepayTest(unittest.TestCase):
    """Egasi, 2026-12-16: keyingi oy savatini oldindan rasmiylashtirib to'lash."""

    SUB = {"items": [{"product_id": 1, "quantity": 5}], "status": "active", "day": 3, "done_month": None,
           "delivery": {"method": "self", "name": "A", "phone": "+998901234567", "address": "X",
                        "lat": 41.311, "lng": 69.279}}

    def test_prepay_date_skips_a_month_already_ordered(self):
        sub = dict(self.SUB)
        self.assertEqual(o.prepay_date(sub, date(2026, 12, 16)), date(2027, 1, 3))
        sub["done_month"] = "2027-01"
        self.assertEqual(o.prepay_date(sub, date(2026, 12, 16)), date(2027, 2, 3))
        sub = dict(self.SUB, day=20, done_month="2026-12")
        self.assertEqual(o.prepay_date(sub, date(2026, 12, 16)), date(2027, 1, 20))
        sub = dict(self.SUB, day=20, done_month="2026-12")
        self.assertEqual(o.prepay_date(sub, date(2026, 12, 25)), date(2027, 1, 20))
        sub = dict(self.SUB, day=5, done_month="2027-01")
        self.assertEqual(o.prepay_date(sub, date(2026, 12, 25)), date(2027, 2, 5))

    def test_prepaid_order_is_card_unpaid_with_date_and_gift(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        import database
        import gift_campaign
        from payment_state import card_payment_state
        gift = {"product_id": 93, "name": "Eritritol 100gr", "quantity": 1, "price": 0, "is_gift": True, "is_bonus": True}
        create = AsyncMock(return_value=(78, []))
        mark = AsyncMock()
        thanks = AsyncMock()
        with patch.object(o, "get", AsyncMock(return_value=dict(self.SUB))), \
                patch.object(o, "products_for", AsyncMock(return_value=P)), \
                patch.object(o, "mark", mark), patch.object(database, "create_order", create), \
                patch.object(gift_campaign, "gift_lines", AsyncMock(return_value=[gift])), \
                patch("handlers.cart._notify_sellers", AsyncMock()), patch("handlers.cart.send_order_thanks", thanks):
            out = asyncio.run(o.place_order(MagicMock(), 42, prepay=True))
        self.assertEqual(out["order_id"], 78)
        when = out["deliver_on"]
        note = create.await_args.kwargs["address_note"]
        self.assertIn(when.strftime("%d.%m.%Y"), note)
        self.assertIn("OLDINDAN", note)
        self.assertEqual(card_payment_state("cash", note), "unpaid")
        self.assertEqual(create.await_args.kwargs["items"][-1], gift)
        self.assertEqual(mark.await_args.kwargs["done"], o.month_key(when))
        thanks.assert_not_awaited()

    def test_card_offers_prepay(self):
        kb = o.keyboard(dict(self.SUB), "uz")
        datas = [b.callback_data for row in kb.inline_keyboard for b in row]
        self.assertIn("osav:prepay", datas)
        for lang in ("uz", "ru"):
            text = o.t("prepaid", lang, order_id=1, total="1", date="03.01.2027", card="9860", recipient="R", gift="")
            self.assertIn("9860", text)


class DatesTest(unittest.TestCase):
    def test_next_date(self):
        self.assertEqual(o.next_date(15, date(2026, 12, 13)), date(2026, 12, 15))
        self.assertEqual(o.next_date(5, date(2026, 12, 13)), date(2027, 1, 5))
        self.assertEqual(o.next_date(28, date(2026, 2, 28)), date(2026, 2, 28))


class GateTest(unittest.TestCase):
    def test_admins_only_until_public(self):
        with patch.object(o, "PUBLIC", False), patch("config.ADMIN_IDS", [42]):
            self.assertTrue(o.allowed(42))
            self.assertFalse(o.allowed(7))
            self.assertFalse(o.allowed(None))
        with patch.object(o, "PUBLIC", True):
            self.assertTrue(o.allowed(7))

    def test_command_is_public_now(self):
        # Egasi, 2026-12-16: "oylik savat yangiligini barcha foydalanuvchilarga och".
        self.assertTrue(o.PUBLIC)
        self.assertIn("oylik_savat", [c.command for c in keyboards.ADMIN_COMMANDS])
        self.assertIn("oylik_savat", [c.command for c in keyboards.BUYER_COMMANDS])


class GifTest(unittest.TestCase):
    def test_gif_has_frames(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        buf = io.BytesIO()
        Image.new("RGB", (200, 150), (200, 120, 80)).save(buf, "JPEG")
        gif = o.render_gif([buf.getvalue(), None, b"not an image"], 10, 412000, 460000)
        self.assertTrue(gif.startswith(b"GIF8"))
        self.assertGreater(Image.open(io.BytesIO(gif)).n_frames, 10)


class TextTest(unittest.TestCase):
    def test_summary_in_each_language(self):
        r = basket((1, 10), (4, 1))
        sub = {"day": 15, "status": "active"}
        uz = o.summary_text(sub, r, "uz", date(2026, 12, 1))
        self.assertIn("−5%", uz)
        self.assertIn("Yetkazish bepul", uz)
        self.assertIn("qo'shilmaydi", uz)
        self.assertIn("SOVGA", o.summary_text(sub, r, "uz", date(2026, 12, 1), "SOVGA"))
        plain = o.summary_text(sub, basket((4, 3)), "uz", date(2026, 12, 1))      # nothing is discounted
        self.assertNotIn("−5%", plain)
        self.assertNotIn("<s>", plain)
        self.assertIn("tejaysiz", uz)
        self.assertIn("15.12", uz)
        self.assertIn("экономите", o.summary_text(sub, r, "ru", date(2026, 12, 1)))
        self.assertNotIn("tejaysiz", o.summary_text(sub, r, "uz_cyr", date(2026, 12, 1)))

    def test_intro_lists_only_the_one_discount(self):
        # Egasi, 2026-12-08: faqat 1 000 000 dan −5%.
        uz, ru = o.TEXTS["uz"]["none"], o.TEXTS["ru"]["none"]
        self.assertIn("1 000 000 so'mdan — −5% chegirma", uz)
        self.assertIn("от 1 000 000 сум — скидка −5%", ru)
        for old in ("−2%", "−3%", "−6%"):
            self.assertNotIn(old, uz)
            self.assertNotIn(old, ru)


if __name__ == "__main__":
    unittest.main()


class CatalogTest(unittest.TestCase):
    """2026-11-28: /api/savat was a 500 for everyone — pick(MINI) ran after
    raw_name had been dropped. The catalog must build both preset lists."""

    def test_catalog_builds_both_presets(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        import database
        rows = [
            {"id": 1, "name": "Bodom uni 500gr", "name_ru": None, "price": 87000, "discount_percent": 0,
             "discount_until": None, "unit": "dona", "quantity": 5, "category": "keto_flour",
             "image_url": "/img/3", "photo_id": None},
            {"id": 2, "name": "Eritritol 500gr", "name_ru": None, "price": 68000, "discount_percent": 15,
             "discount_until": None, "unit": "dona", "quantity": 50, "category": "sweeteners",
             "image_url": None, "photo_id": None},
        ]
        conn = MagicMock()
        conn.fetch = AsyncMock(return_value=rows)

        class Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False
        pool = MagicMock()
        pool.acquire = lambda: Ctx()
        with patch.object(database, "pool", pool), \
                patch.object(database, "get_categories", AsyncMock(return_value=[
                    {"key": "keto_flour", "name_uz": "Unlar", "name_ru": None},
                    {"key": "sweeteners", "name_uz": "Shirinlatgichlar", "name_ru": None}])):
            cat = asyncio.run(o.catalog("uz"))
        self.assertEqual(cat["presets"]["mini"], [1, 2])
        self.assertEqual(cat["featured"], [1, 2])
        self.assertTrue(all("raw_name" not in p for p in cat["products"]))
        self.assertEqual([c["key"] for c in cat["categories"]], ["keto_flour", "sweeteners"])
