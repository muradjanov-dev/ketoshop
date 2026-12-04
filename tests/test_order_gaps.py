"""Chala buyurtmalar (egasi, 2026-12-04): har buyurtmada aniq nima yetishmaydi. Bazasiz, faqat o'qiydi."""
import asyncio
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import order_gaps as og

NOW = datetime(2026, 12, 4, 12, 0)


def order(**kw):
    o = {"id": 1, "user_id": 555, "items": json.dumps([{"name": "Steviya 1000g", "price": 150000, "quantity": 1}]),
         "total": 150000, "phone": "+998901234567", "delivery_method": "self", "address": "Chilonzor 9 kvartal 12 uy",
         "latitude": 41.3, "longitude": 69.2, "payment_method": "cash", "status": "pending",
         "created_at": NOW - timedelta(minutes=20), "source": "bot"}
    o.update(kw)
    return o


class OrderGapsTest(unittest.TestCase):
    def test_complete_order_has_no_gaps(self):
        self.assertEqual(og.order_gaps(order(), NOW), [])
        self.assertEqual(og.order_gaps(order(delivery_method="pickup", address="", latitude=None, longitude=None), NOW), [])

    def test_each_missing_piece_is_named(self):
        gaps = og.order_gaps(order(items="[]", total=0, phone="", address="", latitude=None, longitude=None,
                                   payment_method=""), NOW)
        for want in ("mahsulot yo'q", "jami summa 0", "telefon", "manzil yo'q", "to'lov turi yo'q"):
            self.assertTrue(any(want in g for g in gaps), (want, gaps))

    def test_price_and_quantity_per_line_but_gifts_are_free(self):
        items = json.dumps([{"name": "Bodom uni", "price": 0, "quantity": 1},
                            {"name": "Steviya 100 gr", "price": 0, "quantity": 1, "is_gift": True},
                            {"name": "Kakao", "price": 50000, "quantity": 0}])
        gaps = og.order_gaps(order(items=items), NOW)
        self.assertIn("narx yo'q: Bodom uni", gaps)
        self.assertIn("miqdor 0: Kakao", gaps)
        self.assertFalse(any("Steviya" in g for g in gaps))

    def test_courier_without_pin_needs_a_full_address(self):
        self.assertIn("lokatsiya yo'q, manzil ham to'liq emas",
                      og.order_gaps(order(latitude=None, longitude=None, address="Yunusobod"), NOW))
        self.assertEqual(og.order_gaps(order(latitude=None, longitude=None), NOW), [])

    def test_post_needs_an_office_and_card_payment(self):
        gaps = og.order_gaps(order(delivery_method="uzpost", latitude=None, longitude=None, post_office=""), NOW)
        self.assertIn("UzPost bo'limi tanlanmagan", gaps)
        self.assertTrue(any("karta kerak" in g for g in gaps))
        # Manual orders: the office comes from the pin or a 6-digit index in the address.
        for kw in ({"address": "Samarqand, 140100, Registon 5"}, {}):
            gaps = og.order_gaps(order(delivery_method="uzpost", payment_method="online", cheque_file_id="x",
                                       post_office="", **kw), NOW)
            self.assertNotIn("UzPost bo'limi tanlanmagan", gaps, kw)

    def test_online_without_cheque_and_stale_states(self):
        gaps = og.order_gaps(order(payment_method="online", cheque_file_id=None,
                                   created_at=NOW - timedelta(hours=5)), NOW)
        self.assertIn("to'lov cheki kelmagan", gaps)
        self.assertIn("5 soatdan beri tasdiqlanmagan", gaps)
        late = og.order_gaps(order(status="confirmed", confirmed_at=NOW - timedelta(days=3)), NOW)
        self.assertIn("3 kundan beri yo'lga chiqmagan", late)

    def test_phone_inside_text_and_bad_phone(self):
        self.assertEqual(og.order_gaps(order(phone="tel: 90 123 45 67"), NOW), [])
        self.assertIn("telefon yo'q yoki noto'g'ri", og.order_gaps(order(phone="12345"), NOW))
        self.assertEqual(og.order_gaps(order(phone="", secondary_phone="+998 90 123 45 67"), NOW), [])


class ReportTest(unittest.TestCase):
    def test_report_joins_sources_per_customer(self):
        orders = [dict(order(id=7, phone="", status="pending"), u_name="Ali", u_username="ali")]
        pend = [{"user_id": 600, "data": {"pending_phone": "+998901112233", "pending_delivery_method": "pickup",
                                           "pending_total": 219000},
                 "created_at": NOW, "full_name": "Vali", "username": None}]
        carts = [{"user_id": 700, "at": NOW - timedelta(hours=3), "value": 300000, "goods": "Steviya 2 kg ×1",
                  "full_name": "Gani", "username": None, "user_phone": None, "order_phone": None, "last_address": None},
                 {"user_id": 600, "at": NOW - timedelta(hours=3), "value": 219000, "goods": "Alluloza ×1",
                  "full_name": "Vali", "username": None, "user_phone": None, "order_phone": None, "last_address": None},
                 {"user_id": 701, "at": NOW - timedelta(minutes=5), "value": 1, "goods": "x", "full_name": "Yangi",
                  "username": None, "user_phone": None, "order_phone": None, "last_address": None}]
        with patch.object(og, "_orders", AsyncMock(return_value=orders)), \
             patch.object(og, "_pending_checkouts", AsyncMock(return_value=pend)), \
             patch.object(og, "_carts", AsyncMock(return_value=carts)), \
             patch.object(og, "_ai_stages", AsyncMock(return_value={700: {"card": True, "phone": True,
                                                                         "location": False, "last": 60}})), \
             patch.object(og, "_staff", lambda: set()):
            r = asyncio.run(og.report(NOW))
        by = {p["user_id"]: p for p in r["people"]}
        self.assertEqual(set(by), {555, 600, 700})      # 5 daqiqalik savat hali chala emas
        self.assertIn("#7: telefon yo'q yoki noto'g'ri", by[555]["missing"])
        self.assertEqual(by[600]["missing"], ["to'lov cheki kelmagan (karta checkout)"])   # pending_phone read
        self.assertIn("219 000 so'm", by[600]["stage"])
        self.assertNotIn("cart", by[600])    # the cart behind a checkout is not a second gap
        self.assertIn("«✅ Tasdiqlash»", by[700]["stage"])
        self.assertIn("telefon ma'lum emas", by[700]["missing"])
        text = og.report_text(r)
        self.assertIn("Chala buyurtmalar", text)
        self.assertIn("Steviya 2 kg", text)
        self.assertEqual(r["counts"]["carts"], 1)

    def test_empty(self):
        with patch.object(og, "_orders", AsyncMock(return_value=[])), \
             patch.object(og, "_pending_checkouts", AsyncMock(return_value=[])), \
             patch.object(og, "_carts", AsyncMock(return_value=[])), \
             patch.object(og, "_ai_stages", AsyncMock(return_value={})), patch.object(og, "_staff", lambda: set()):
            self.assertIn("Hammasi joyida", og.report_text(asyncio.run(og.report(NOW))))


if __name__ == "__main__":
    unittest.main()
