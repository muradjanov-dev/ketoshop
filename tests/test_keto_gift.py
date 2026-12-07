"""Keto sovg'a (keto_gift.py): kim oladi, ikki marta berilmaydi, xabar tilda, hech narsa yuborilmaydi."""
import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ.setdefault("BOT_TOKEN", "123456:CI-TOKEN")

import database  # noqa: E402
import keto_gift  # noqa: E402


class FakeConn:
    def __init__(self, orders, users):
        self.orders, self.users, self.ledger = orders, users, []

    async def fetch(self, sql, *a):
        return self.orders if "FROM orders" in sql else self.users

    async def fetchval(self, sql, *a):
        if sql.startswith("SELECT 1 FROM keto_ledger"):
            return 1 if any(r[0] == a[0] and r[2] == a[1] and r[3] == a[2] for r in self.ledger) else None
        if sql.startswith("UPDATE users"):
            for u in self.users:
                if u["user_id"] == a[1]:
                    u["keto_balance"] += a[0]
                    return u["keto_balance"]
        return None

    async def execute(self, sql, *a):
        if sql.startswith("INSERT INTO keto_ledger"):
            self.ledger.append((a[0], None, a[2], a[3], a[1]))

    def transaction(self):
        return _Ctx(None)


class _Ctx:
    def __init__(self, v):
        self.v = v

    async def __aenter__(self):
        return self.v

    async def __aexit__(self, *e):
        return False


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return _Ctx(self.conn)


def _orders():
    now = datetime.utcnow()
    out, oid = [], 0

    def add(uid, phone, days_ago, source="bot", name="Mijoz"):
        nonlocal oid
        oid += 1
        out.append({"id": oid, "user_id": uid, "customer_name": name, "phone": phone, "total": 300000, "items": "[]",
                    "status": "delivered", "created_at": now - timedelta(days=days_ago), "delivered_at": None,
                    "delivery_method": "courier", "source": source})
    # 40 doimiy mijoz: oraliqlar 6–60 kun, oxirgisi 1–5 kun oldin
    for i in range(40):
        d, gap = 1 + i % 5, 6 + (i * 7) % 55
        for _ in range(4):
            add(1000 + i, f"+99890{1000000 + i}", d)
            d += gap
    # 30 bir martalik, uzoq vaqt jim
    for i in range(30):
        add(3000 + i, f"+99891{1000000 + i}", 120)
    # xavf ostidagi ikki mijoz: 2 xarid, oxirgisi ~50 kun oldin
    add(5001, "+998935550001", 70, name="Aziza")
    add(5001, "+998935550001", 50, name="Aziza")
    # ikkinchisining buyurtmalarini admin qo'lda kiritgan — ID users.phone dan topiladi
    add(None, "+998935550002", 71, source="manual", name="Bobur")
    add(None, "+998935550002", 51, source="manual", name="Bobur")
    return out


def _users():
    us = [{"user_id": 1000 + i, "phone": None, "language": "uz", "keto_balance": 0} for i in range(40)]
    us += [{"user_id": 3000 + i, "phone": None, "language": "uz", "keto_balance": 0} for i in range(30)]
    us += [{"user_id": 5001, "phone": "+998935550001", "language": "ru", "keto_balance": 120},
           {"user_id": 5002, "phone": "998935550002", "language": "uz_cyr", "keto_balance": 0}]
    return us


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


class KetoGiftTest(unittest.TestCase):
    def setUp(self):
        self.conn = FakeConn(_orders(), _users())
        self.p = patch.object(database, "pool", FakePool(self.conn))
        self.p.start()
        self.cfg = patch("config.ADMIN_IDS", [425609051])
        self.cfg.start()

    def tearDown(self):
        self.p.stop()
        self.cfg.stop()

    def test_segment_mapping(self):
        import decision_intel as di
        seg = {}
        di.customers(self.conn.orders, datetime.utcnow().date(), None, seg_out=seg)
        r = asyncio.run(keto_gift.recipients("risk"))
        risk_keys = {k for k, s in seg.items() if s == "risk"}
        self.assertEqual(r["customers"], len(risk_keys))
        ids = {x["user_id"] for x in r["reachable"]}
        self.assertTrue({5001, 5002} <= ids, ids)
        self.assertFalse(ids & {1000, 3000}, "faol va bir martaliklar kirmasin")
        self.assertTrue(all(x["phone"].startswith("•••• ") for x in r["reachable"]))

    def test_gives_once_and_in_language(self):
        bot = FakeBot()
        with patch.dict(sys.modules, {"ai_dialog": None}):
            res = asyncio.run(keto_gift.give(bot, "risk", 5000, "t1"))
            again = asyncio.run(keto_gift.give(bot, "risk", 5000, "t1"))
        self.assertGreaterEqual(res["credited"], 2)
        self.assertEqual(again["credited"], 0)
        self.assertEqual(again["already"], res["credited"])
        bal = {u["user_id"]: u["keto_balance"] for u in self.conn.users}
        self.assertEqual(bal[5001], 5120)
        self.assertEqual(bal[5002], 5000)
        texts = dict((c, t) for c, t in bot.sent if c in (5001, 5002))
        self.assertIn("5 000 Keto", texts[5001])
        self.assertIn("здравствуйте", texts[5001])
        self.assertIn("Ҳурматли", texts[5002])
        self.assertIn("5 000 Кето", texts[5002])
        self.assertIn(425609051, [c for c, _ in bot.sent])   # adminlarga hisobot

    def test_message_without_name(self):
        self.assertIn("Hurmatli mijozimiz", keto_gift.message("uz", "—", 5000, 5000))
        self.assertIn("1 Keto = 1 so'm", keto_gift.message("uz", "Ali", 5000, 5000))


class WiringTest(unittest.TestCase):
    def test_one_off_and_endpoint_wired(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        bot = open(os.path.join(root, "bot.py"), encoding="utf-8").read()
        aw = open(os.path.join(root, "admin_web.py"), encoding="utf-8").read()
        self.assertIn("from keto_gift import scheduler_loop", bot)
        self.assertIn('"/admin/api/keto/gift"', aw)
        self.assertEqual((keto_gift.ONE_OFF["segment"], keto_gift.ONE_OFF["amount"]), ("risk", 5000))

    def test_one_off_waits_outside_daytime_and_runs_once(self):
        from unittest.mock import AsyncMock
        claims = []

        async def claim(key):
            claims.append(key)
            return len(claims) == 1
        give = AsyncMock()
        with patch.object(keto_gift.asyncio, "sleep", AsyncMock()),                 patch.object(database, "claim_release_notes", claim), patch.object(keto_gift, "give", give),                 patch.object(keto_gift, "SEND_FROM", 0), patch.object(keto_gift, "SEND_UNTIL", 24),                 patch.dict(keto_gift.ONE_OFF, {"last_day": "2999-01-01"}):
            asyncio.run(keto_gift.scheduler_loop(None))
            asyncio.run(keto_gift.scheduler_loop(None))
        self.assertEqual(give.await_count, 1)
        with patch.object(keto_gift.asyncio, "sleep", AsyncMock()), patch.object(keto_gift, "give", give),                 patch.dict(keto_gift.ONE_OFF, {"last_day": "2000-01-01"}):
            asyncio.run(keto_gift.scheduler_loop(None))
        self.assertEqual(give.await_count, 1)


if __name__ == "__main__":
    unittest.main()
