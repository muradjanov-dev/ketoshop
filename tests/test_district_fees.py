"""🏙 Kuryer narxi tumanga qarab (egasi, 2026-12-12: "Shayxontoxur, olmazor va
chilonzor uchun 30.000 so'm, qolgan tumanlar uchun 35.000 so'm, sabab sifatida
obhavo va yoqilg'ini ko'rsatish kerak ... istalgan tumanga istalgan narx")."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import district_fees as d
from config import FREE_DELIVERY_FROM
from handlers.cart import delivery_fee_for, delivery_fee_text

CHORSU = (41.3265, 69.2365)          # Shayxontohur
KOKCHA = (41.3285, 69.2179)          # Shayxontohur (do'kon atrofi)
CHILONZOR = (41.2753, 69.2045)       # Chilonzor metro
OZMU = (41.3497, 69.2046)            # Olmazor
MEGA_PLANET = (41.3672, 69.2919)     # Yunusobod
SERGELI = (41.2264, 69.2186)
BUYUK_IPAK = (41.3263, 69.3366)      # Mirzo Ulug'bek
ZANGIOTA = (41.1905, 69.1381)        # shahardan ~4 km tashqarida


def run(coro):
    return asyncio.run(coro)


class DistrictLookupTest(unittest.TestCase):
    def tearDown(self):
        d._overrides.clear()

    def test_landmarks_fall_in_their_district(self):
        for point, key in ((CHORSU, "shayxontohur"), (KOKCHA, "shayxontohur"), (CHILONZOR, "chilonzor"),
                           (OZMU, "olmazor"), (MEGA_PLANET, "yunusobod"), (SERGELI, "sergeli"),
                           (BUYUK_IPAK, "mirzo_ulugbek")):
            self.assertEqual(d.district_of(*point), key, point)

    def test_owner_prices(self):
        for point in (CHORSU, CHILONZOR, OZMU):
            self.assertEqual(d.base_fee(*point), 30_000, point)
        for point in (MEGA_PLANET, SERGELI, BUYUK_IPAK, ZANGIOTA):
            self.assertEqual(d.base_fee(*point), 35_000, point)
        self.assertEqual(d.base_fee(), 35_000)                              # manzil noma'lum

    def test_text_address_only_without_a_pin(self):
        self.assertEqual(d.district_of(address="Toshkent, Chilonzor tumani, 9-kvartal"), "chilonzor")
        self.assertEqual(d.district_of(address="ул. Алмазарская, Алмазарский район"), "olmazor")
        self.assertEqual(d.district_of(address="Mirzo Ulugʻbek tumani"), "mirzo_ulugbek")
        # Pin bor — matndagi tuman nomi hisobga olinmaydi (ko'cha nomi boshqa tumanda bo'lishi mumkin).
        self.assertEqual(d.district_of(*MEGA_PLANET, "Chilonzor ko'chasi 5"), "yunusobod")
        self.assertIsNone(d.district_of(address="Toshkent"))

    def test_admin_override_wins_and_reaches_checkout(self):
        d._overrides["yunusobod"] = 28_000
        self.assertEqual(d.base_fee(*MEGA_PLANET), 28_000)
        self.assertEqual(delivery_fee_for("self", 100_000, lat=MEGA_PLANET[0], lng=MEGA_PLANET[1]), 28_000)
        self.assertEqual(d.min_fee(), 28_000)

    def test_delivery_fee_for_keeps_free_threshold_and_km(self):
        self.assertEqual(delivery_fee_for("self", 100_000, lat=CHILONZOR[0], lng=CHILONZOR[1]), 30_000)
        self.assertEqual(delivery_fee_for("self", FREE_DELIVERY_FROM, lat=CHILONZOR[0], lng=CHILONZOR[1]), 0)
        self.assertEqual(delivery_fee_for("self", 100_000, lat=ZANGIOTA[0], lng=ZANGIOTA[1]), 35_000 + 5 * 3_000)
        self.assertEqual(delivery_fee_for("self", 100_000, address="Olmazor tumani"), 30_000)
        self.assertEqual(delivery_fee_for("pickup", 100_000, lat=CHILONZOR[0], lng=CHILONZOR[1]), 0)

    def test_fee_line_shows_district_and_reason(self):
        uz = delivery_fee_text("self", 30_000, "uz", *CHILONZOR)
        self.assertIn("30 000 so'm", uz)
        self.assertIn("📍 Chilonzor tumani", uz)
        self.assertIn("ob-havo va yoqilg'i", uz)
        self.assertIn("топлива", delivery_fee_text("self", 35_000, "ru", *MEGA_PLANET))
        self.assertIn("ёқилғи", delivery_fee_text("self", 35_000, "uz_cyr"))
        # Bepul — sababsiz; boshqa usul — sababsiz.
        self.assertNotIn("ob-havo", delivery_fee_text("self", 0, "uz", *CHILONZOR))
        self.assertNotIn("ob-havo", delivery_fee_text("uzpost", 25_000, "uz"))

    def test_terms_and_ai_texts_follow_the_table(self):
        terms = d.terms_text("uz")
        self.assertIn("Shayxontohur, Olmazor, Chilonzor — <b>30 000 so'm</b>", terms)
        self.assertIn("boshqa tumanlar — <b>35 000 so'm</b>", terms)
        self.assertIn("ob-havo", terms)
        self.assertIn("30 000 so'm — Shayxontohur, Olmazor, Chilonzor", d.grouped_text())
        d._overrides["sergeli"] = 40_000
        self.assertIn("Sergeli — <b>40 000 so'm</b>", d.terms_text("uz"))

    def test_parse_fee(self):
        for text, fee in (("30000", 30_000), ("30 000", 30_000), ("30.000 so'm", 30_000), ("35k", 35_000),
                          ("40 ming", 40_000), ("0", 0)):
            self.assertEqual(d.parse_fee(text), fee, text)
        for text in ("", "abc", "-5", "99999999"):
            self.assertIsNone(d.parse_fee(text), text)


class _Conn:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.executed = []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))

    async def fetch(self, sql, *args):
        return self.rows


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False
        return _Ctx()


class StorageTest(unittest.TestCase):
    def tearDown(self):
        d._overrides.clear()

    def test_load_set_and_reset(self):
        import database
        conn = _Conn([{"district": "chilonzor", "fee": 32_000}, {"district": "nowhere", "fee": 1}])
        with patch.object(database, "pool", _Pool(conn), create=True):
            run(d.load())
            self.assertEqual(d.fee_of("chilonzor"), 32_000)
            self.assertNotIn("nowhere", d._overrides)
            run(d.set_fee("sergeli", 45_000, by=1))
            self.assertEqual(d.fee_of("sergeli"), 45_000)
            self.assertTrue(any("INSERT INTO district_fees" in sql for sql, _ in conn.executed))
            with self.assertRaises(ValueError):
                run(d.set_fee("atlantis", 1))
            run(d.reset_all())
        self.assertEqual(d.fees(), d.DEFAULT_FEES)

    def test_load_failure_keeps_defaults(self):
        import database
        broken = MagicMock()
        broken.acquire.side_effect = RuntimeError("db down")
        with patch.object(database, "pool", broken, create=True):
            self.assertEqual(run(d.load()), d.DEFAULT_FEES)


class AdminHandlerTest(unittest.TestCase):
    def tearDown(self):
        d._overrides.clear()

    def _message(self, uid, text):
        msg = MagicMock()
        msg.from_user.id = uid
        msg.text = text
        msg.answer = AsyncMock()
        return msg

    def test_admin_sets_a_district_fee(self):
        from config import ADMIN_IDS
        from handlers import district_fees_admin as h
        admin = next(iter(ADMIN_IDS))
        state = MagicMock()
        state.get_data = AsyncMock(return_value={"district": "yakkasaroy"})
        state.clear = AsyncMock()
        with patch.object(d, "set_fee", AsyncMock()) as set_fee:
            run(h.on_fee(self._message(admin, "33 000"), state))
        set_fee.assert_awaited_once_with("yakkasaroy", 33_000, admin)
        state.clear.assert_awaited()

    def test_bad_text_and_strangers(self):
        from config import ADMIN_IDS
        from handlers import district_fees_admin as h
        admin = next(iter(ADMIN_IDS))
        state = MagicMock()
        state.get_data = AsyncMock(return_value={"district": "yakkasaroy"})
        state.clear = AsyncMock()
        with patch.object(d, "set_fee", AsyncMock()) as set_fee:
            msg = self._message(admin, "arzonroq")
            run(h.on_fee(msg, state))
            stranger = self._message(999_000_111, "1")
            run(h.on_fee(stranger, state))
        set_fee.assert_not_awaited()
        msg.answer.assert_awaited()
        stranger.answer.assert_not_awaited()

    def test_menu_lists_every_district(self):
        from handlers import district_fees_admin as h
        data = [b.callback_data for row in h.menu_keyboard().inline_keyboard for b in row]
        for key in d.NAMES:
            self.assertIn(f"tnarx:set:{key}", data)
        self.assertIn("Chilonzor — 30 000", h.menu_text())


if __name__ == "__main__":
    unittest.main()
