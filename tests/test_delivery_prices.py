"""🚚 Yetkazish narxlari (delivery_prices.py): standart = eski narxlar, admin sozlamasi, viloyat, faol aksiya.
Bazasiz — xotiradagi holat to'g'ridan-to'g'ri beriladi; hech narsa yuborilmaydi."""
import os
import sys
import unittest
from contextlib import contextmanager
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ.setdefault("BOT_TOKEN", "123456:CI-TOKEN")

import delivery_prices as dp  # noqa: E402
import uzpost  # noqa: E402

TODAY = dp._today()


@contextmanager
def state(base=None, regions=None, plan=None):
    old = dict(dp._state)
    dp._state.update(base=base or {}, regions=regions or {}, plan=plan or [])
    try:
        yield
    finally:
        dp._state.clear()
        dp._state.update(old)


def aksiya(delivery, start=TODAY, end=TODAY + timedelta(days=2), name="Test aksiya", pid=1):
    return {"id": pid, "name": name, "start": start.isoformat(), "end": end.isoformat(), "pct": 10, "delivery": delivery}


ONE_KG = [{"name": "Bodom uni 500gr", "quantity": 1}]          # 0.5 + quti → 1 kg
THREE_KG = [{"name": "Eritritol 1000gr", "quantity": 2}]        # 2 + quti → 3 kg


CHILONZOR = (41.285, 69.204)      # pin Chilonzor tumanida (district_fees, 30 000)


class DefaultsTest(unittest.TestCase):
    def test_defaults_are_the_old_prices(self):
        import district_fees
        from handlers.cart import delivery_fee_for
        with state():
            # kuryer: tuman narxi (district_fees, #433) — bu yerda takrorlanmaydi
            self.assertEqual(delivery_fee_for("self", 100_000, lat=CHILONZOR[0], lng=CHILONZOR[1]),
                             district_fees.base_fee(*CHILONZOR))
            self.assertEqual(delivery_fee_for("self", 100_000), district_fees.fee_of(district_fees.OTHER))
            self.assertEqual(delivery_fee_for("self", 800_000), 0)
            self.assertEqual(uzpost.buyer_fee(ONE_KG), 25_000)
            self.assertEqual(uzpost.buyer_fee(ONE_KG, far=True), 30_000)
            self.assertEqual(uzpost.buyer_fee(THREE_KG), 25_000 + 2 * 3_000)
            self.assertEqual(uzpost.buyer_fee(THREE_KG, far=True), 30_000 + 2 * 7_000)
            self.assertEqual(dp.per_km(), 3_000)
        self.assertEqual((uzpost.BUYER_FIRST_KG, uzpost.BUYER_FIRST_KG_FAR, uzpost.NEXT_KG, uzpost.NEXT_KG_FAR),
                         (dp.DEFAULTS["uzpost_first_kg"], dp.DEFAULTS["uzpost_first_kg_far"],
                          dp.DEFAULTS["uzpost_next_kg"], dp.DEFAULTS["uzpost_next_kg_far"]))


class SettingsTest(unittest.TestCase):
    def test_admin_settings_apply(self):
        from handlers.cart import delivery_fee_for
        with state(base={"free_from": 500_000, "uzpost_next_kg": 4_000, "courier_per_km": 5_000}):
            self.assertEqual(delivery_fee_for("self", 500_000), 0)
            self.assertGreater(delivery_fee_for("self", 499_000), 0)
            self.assertEqual(dp.per_km(), 5_000)
            self.assertEqual(uzpost.buyer_fee(THREE_KG), 25_000 + 2 * 4_000)

    def test_region_price(self):
        with state(regions={"samarkand": 20_000, "khorezm": 35_000}):
            self.assertEqual(uzpost.buyer_fee(ONE_KG, region="samarkand"), 20_000)
            self.assertEqual(uzpost.buyer_fee(ONE_KG, far=True, region="khorezm"), 35_000)
            self.assertEqual(uzpost.buyer_fee(ONE_KG, region="bukhara"), 25_000)   # sozlanmagan — umumiy

    def test_region_key_from_office_pin_or_address(self):
        self.assertEqual(uzpost.region_key("Samarqand viloyati"), "samarkand")
        self.assertEqual(uzpost.region_key(None, address="Xorazm, Urganch"), "khorezm")
        self.assertIsNone(uzpost.region_key(None))


class AksiyaTest(unittest.TestCase):
    def test_active_aksiya_overrides_and_expires(self):
        from handlers.cart import delivery_fee_for
        import district_fees
        plan = [aksiya({"courier_fee": 0, "regions": {"khorezm": 15_000}})]
        with state(plan=plan):
            self.assertEqual(delivery_fee_for("self", 100_000, lat=CHILONZOR[0], lng=CHILONZOR[1]), 0)
            self.assertEqual(uzpost.buyer_fee(ONE_KG, far=True, region="khorezm"), 15_000)
            self.assertEqual(dp.effective()["aksiya"], ["Test aksiya"])
            self.assertIn("Aksiya", dp.courier_note(*CHILONZOR))                    # ob-havo sababi emas
            later = TODAY + timedelta(days=3)
            self.assertEqual(dp.courier_base(*CHILONZOR, today=later), district_fees.base_fee(*CHILONZOR))   # tugadi
            self.assertEqual(dp.uzpost_first("khorezm", True, later), 30_000)

    def test_future_aksiya_not_yet(self):
        plan = [aksiya({"courier_fee": 0}, start=TODAY + timedelta(days=1))]
        with state(plan=plan):
            self.assertIsNone(dp.courier_override())

    def test_aksiya_general_post_price_beats_permanent_region(self):
        plan = [aksiya({"uzpost_first_kg": 18_000})]
        with state(regions={"samarkand": 20_000}, plan=plan):
            self.assertEqual(dp.uzpost_first("samarkand"), 18_000)
            self.assertEqual(dp.uzpost_first("khorezm", far=True), 30_000)         # havo narxi aksiyada yo'q

    def test_later_aksiya_wins(self):
        plan = [aksiya({"courier_fee": 10_000}, start=TODAY - timedelta(days=5), pid=1),
                aksiya({"courier_fee": 5_000}, start=TODAY, pid=2, name="Ikkinchi")]
        with state(plan=plan):
            self.assertEqual(dp.courier_fee(), 5_000)


class CleanTest(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(dp.clean({"courier_fee": "20 000", "regions": {"samarkand": "15000", "bukhara": ""}}),
                         {"courier_fee": 20_000, "regions": {"samarkand": 15_000}})          # aksiya uchun
        self.assertNotIn("courier_fee", dp.clean({"courier_fee": "20 000"}, partial=False))   # doimiysi — tumanlarda
        full = dp.clean({}, partial=False)
        self.assertEqual({k: full[k] for k in dp.DEFAULTS}, dp.DEFAULTS)
        for bad in ({"courier_fee": "abc"}, {"courier_fee": -1}, {"courier_fee": 2_000_000}, {"regions": {"mars": 1}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                dp.clean(bad)

    def test_promo_plan_carries_delivery(self):
        import promo_plan
        e = promo_plan.validate({"name": "Bepul yetkazish", "start": TODAY.isoformat(), "end": TODAY.isoformat(),
                                 "pct": "", "delivery": {"courier_fee": "0"}}, TODAY)
        self.assertEqual((e["pct"], e["delivery"]), (0.0, {"courier_fee": 0}))
        with self.assertRaises(ValueError):                    # chegirma ham, yetkazish ham yo'q
            promo_plan.validate({"name": "x", "start": TODAY.isoformat(), "pct": ""}, TODAY)

    def test_diff_text(self):
        t = dp.diff_text({**dp.DEFAULTS, "regions": {}}, {**dp.DEFAULTS, "courier_per_km": 0, "regions": {"samarkand": 20_000}})
        self.assertIn("3 000 → <b>bepul</b>", t)
        self.assertIn("Samarqand", t)


class TextsTest(unittest.TestCase):
    def test_terms_show_current_prices_in_every_language(self):
        from locales import get_text
        with state(base={"free_from": 600_000, "uzpost_first_kg": 22_000}):
            for lang in ("uz", "uz_cyr", "ru"):
                t = get_text("delivery_terms", lang, support_username="ketoshop", **dp.terms_kwargs(lang))
                self.assertNotIn("{", t, lang)
                self.assertIn("22 000", t, lang)
                self.assertIn("600 000", t, lang)
        with state(plan=[aksiya({"courier_fee": 15_000})]):
            t = get_text("delivery_terms", "uz", support_username="ketoshop", **dp.terms_kwargs("uz"))
            self.assertIn("15 000", t)
            self.assertIn("hamma tumanlarga", t)


class WiringTest(unittest.TestCase):
    def test_wired(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        read = lambda f: open(os.path.join(root, f), encoding="utf-8").read()  # noqa: E731
        self.assertIn("await delivery_prices.refresh()", read("bot.py"))
        aw = read("admin_web.py")
        self.assertIn('"/admin/api/delivery-prices", api_delivery_prices_save', aw)
        self.assertIn('"/api/delivery/prices", api_delivery_prices', read("webapp_server.py"))
        html = read("webapp/index.html")
        self.assertIn("/api/delivery/prices", html)
        self.assertNotIn("const SELF_DELIVERY_FEE", html)
        cart = read("handlers/cart.py")
        self.assertIn("delivery_prices.courier_base(lat, lng, address)", cart)
        self.assertIn("region=data.get(\"uzpost_region\")", cart)


if __name__ == "__main__":
    unittest.main()
