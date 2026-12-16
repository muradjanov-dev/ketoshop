"""♻️ Bekor qilingan buyurtmani qayta faollashtirish (owner, 2026-12-16):
buyurtma bekor qilinishidan oldingi holatiga qaytadi, zaxiradan mahsulot qayta
ayiriladi; admin kartasida tugma faqat bekor qilingan buyurtmada chiqadi.
Bazaga ulanmaydi, xabar yuborilmaydi."""
import asyncio
import os
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import database
from keyboards import seller_order_keyboard


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeConn:
    def __init__(self, order, stock):
        self.order = dict(order)
        self.stock = dict(stock)
        self.sql = []

    def transaction(self):
        return _Tx()

    async def fetchrow(self, sql, *args):
        assert sql.startswith("SELECT * FROM orders"), sql
        return dict(self.order)

    async def execute(self, sql, *args):
        self.sql.append((sql, args))
        if "quantity = quantity - $1" in sql:
            qty, pid = args
            self.stock[pid] -= qty
        elif "quantity = quantity + $1" in sql:
            qty, pid = args
            self.stock[pid] += qty
        elif sql.startswith("UPDATE orders SET status = 'cancelled'"):
            assert "cancelled_from = status" in sql
            self.order["cancelled_from"] = self.order["status"]
            self.order["status"] = "cancelled"
        elif sql.startswith("UPDATE orders SET status = $1, cancelled_from = NULL"):
            self.order["status"] = args[0]
            self.order["cancelled_from"] = None
        else:
            raise AssertionError(sql)


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class _Acq:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return False
        return _Acq()


def _order(**kw):
    base = {"id": 1444, "status": "shipped", "source": "bot", "cancelled_from": None,
            "items": '[{"product_id": 7, "quantity": 2}]',
            "confirmed_at": None, "preparing_at": None, "ready_at": None,
            "shipped_at": None, "delivered_at": None}
    base.update(kw)
    return base


async def _no_expenses(order_id):
    return 0


class StatusBeforeCancel(unittest.TestCase):
    def test_saved_status_wins(self):
        self.assertEqual(database.status_before_cancel(_order(status="cancelled", cancelled_from="shipped")),
                         "shipped")

    def test_old_cancels_fall_back_to_latest_stamp(self):
        now = datetime(2026, 12, 16)
        self.assertEqual(database.status_before_cancel(
            _order(status="cancelled", confirmed_at=now, shipped_at=now)), "shipped")
        self.assertEqual(database.status_before_cancel(
            _order(status="cancelled", confirmed_at=now)), "confirmed")
        self.assertEqual(database.status_before_cancel(_order(status="cancelled")), "pending")

    def test_bad_saved_value_ignored(self):
        self.assertEqual(database.status_before_cancel(_order(status="cancelled", cancelled_from="cancelled")),
                         "pending")


class CancelThenReactivate(unittest.TestCase):
    def test_round_trip_restores_status_and_stock(self):
        conn = FakeConn(_order(status="shipped"), {7: 10})
        with patch.object(database, "pool", _Pool(conn), create=True), \
                patch.object(database, "drop_order_expenses", _no_expenses):
            asyncio.run(database.cancel_order(1444))
            self.assertEqual(conn.order["status"], "cancelled")
            self.assertEqual(conn.order["cancelled_from"], "shipped")
            self.assertEqual(conn.stock[7], 12)

            back = asyncio.run(database.reactivate_order(1444))
            self.assertEqual(back["status"], "shipped")
            self.assertEqual(conn.order["status"], "shipped")
            self.assertEqual(conn.stock[7], 10)

            # Second tap on a stale button: nothing moves twice.
            asyncio.run(database.reactivate_order(1444))
            self.assertEqual(conn.stock[7], 10)

    def test_manual_order_never_touches_stock(self):
        conn = FakeConn(_order(status="cancelled", cancelled_from="confirmed", source="manual"), {7: 10})
        with patch.object(database, "pool", _Pool(conn), create=True):
            back = asyncio.run(database.reactivate_order(1444))
        self.assertEqual(back["status"], "confirmed")
        self.assertEqual(conn.stock[7], 10)


class ReactivateButton(unittest.TestCase):
    def _callbacks(self, status, is_admin):
        kb = seller_order_keyboard("uz", 1444, status, is_admin=is_admin)
        return [b.callback_data for row in kb.inline_keyboard for b in row]

    def test_admin_sees_it_on_cancelled_order(self):
        self.assertIn("order_react:1444", self._callbacks("cancelled", True))

    def test_hidden_for_others(self):
        self.assertNotIn("order_react:1444", self._callbacks("cancelled", False))
        self.assertNotIn("order_react:1444", self._callbacks("shipped", True))


if __name__ == "__main__":
    unittest.main()
