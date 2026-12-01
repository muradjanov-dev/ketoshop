"""«Tayyor», «Yo'lga chiqdi», «Yetkazildi» tugmalari — kuryerda, admin
kartochkasida va doskada (egasi, 2026-12-01). Hech narsa yuborilmaydi."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import courier_board
import database
import keyboards
from handlers import courier, seller

ROOT = Path(__file__).resolve().parent.parent
ORDER = {"id": 7, "user_id": 10, "status": "confirmed", "delivery_method": "self", "address": "x", "source": "bot"}


def run(coro):
    return asyncio.run(coro)


def data(kb):
    return [b.callback_data for r in kb.inline_keyboard for b in r if b.callback_data]


class ButtonsTest(unittest.TestCase):
    def test_courier_card(self):
        card = lambda status: [d for d in data(courier.card_keyboard(dict(ORDER, status=status)))]
        self.assertEqual(card("confirmed")[:2], ["cwq:ready:7", "cwq:ship:7"])
        self.assertEqual(card("ready"), ["cwq:ship:7"])
        self.assertEqual(card("shipped"), ["cwq:done:7", "cwq:back:7"])

    def test_admin_card(self):
        acts = lambda status: [d for d in data(keyboards.seller_order_keyboard("uz", 7, status)) if d.startswith("order_act:")]
        self.assertEqual(acts("confirmed"), ["order_act:ready:7", "order_act:ship:7"])
        self.assertEqual(acts("preparing"), ["order_act:ready:7", "order_act:ship:7"])
        self.assertEqual(acts("ready"), ["order_act:ship:7"])
        self.assertEqual(acts("shipped"), ["order_act:delivered:7"])
        self.assertEqual(acts("pending"), ["order_act:confirm:7", "order_act:cancel:7"])


class ReadyTest(unittest.TestCase):
    def mark(self, order, won=True):
        with patch.object(database, "transition_order_status", AsyncMock(return_value=won)) as tr, \
                patch.object(database, "get_order", AsyncMock(return_value=dict(order, status="ready"))), \
                patch.object(courier, "_feed") as feed, patch.object(courier_board, "_notify_buyer", AsyncMock()) as buyer:
            ok = run(courier._mark_ready(order, MagicMock(), None))
        tr.assert_awaited_once_with(7, ["confirmed", "preparing"], "ready")
        return ok, feed.called, buyer.await_count

    def test_marks_tells_admins_and_the_buyer(self):
        self.assertEqual(self.mark(ORDER), (True, True, 1))

    def test_not_twice_and_never_to_an_admin_who_typed_the_order(self):
        self.assertEqual(self.mark(ORDER, won=False), (False, False, 0))
        self.assertEqual(self.mark(dict(ORDER, source="manual")), (True, True, 0))
        self.assertEqual(self.mark(dict(ORDER, source="b2b")), (True, True, 0))

    def test_admin_press(self):
        cb = MagicMock(data="order_act:ready:7", answer=AsyncMock())
        cb.from_user.id = 1
        bot = MagicMock(send_message=AsyncMock())
        with patch.object(seller, "ADMIN_IDS", [1]), patch.object(seller, "get_user_language", AsyncMock(return_value="uz")), \
                patch.object(seller, "get_order", AsyncMock(return_value=dict(ORDER, seller_id=1))), \
                patch.object(seller, "transition_order_status", AsyncMock(return_value=True)) as tr, \
                patch("order_admin_feed.status_changed") as feed, patch.object(seller, "_build_buyer_status_block", return_value=("10:00", "")), \
                patch.object(seller, "drop_card_extras", AsyncMock()), patch.object(seller, "_is_order_card", AsyncMock(return_value=True)):
            run(seller.handle_order_action(cb, bot))
        tr.assert_awaited_once_with(7, ["confirmed", "preparing"], "ready")
        self.assertEqual(feed.call_args.args[2:4], ("confirmed", "ready"))
        self.assertIn("tayyor", bot.send_message.await_args.kwargs["text"])

    def test_courier_press_on_a_card(self):
        class Ctx:
            async def __aenter__(self):
                return MagicMock(fetchrow=AsyncMock(return_value=ORDER), execute=AsyncMock())

            async def __aexit__(self, *a):
                return False
        cb = MagicMock(data="cwq:ready:7", answer=AsyncMock())
        cb.from_user.id = 3
        for won, said in ((True, "Tayyor"), (False, "allaqachon")):
            with patch.object(courier, "is_courier", AsyncMock(return_value=True)), \
                    patch.object(database, "pool", MagicMock(acquire=lambda: Ctx())), \
                    patch.object(courier, "_mark_ready", AsyncMock(return_value=won)):
                run(courier.cb_card_step(cb, MagicMock()))
            self.assertIn(said, cb.answer.await_args.args[0])


@unittest.skipUnless(shutil.which("node"), "node yo'q")
class BoardTest(unittest.TestCase):
    def test_named_steps_on_the_board(self):
        html = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
        func = re.search(r"function kbSteps\(c\)\{.*?\n\}\n", html, re.S).group(0)
        cases = [(s, d) for s in ("pending", "confirmed", "preparing", "ready", "shipped", "delivered", "cancelled") for d in ("self", "pickup")]
        js = func + f"console.log(JSON.stringify({json.dumps(cases)}.map(([s,d])=>[...kbSteps({{status:s,delivery_method:d}}).matchAll(/data-act=\"(\\w+)\"/g)].map(m=>m[1]))));"
        out = dict(zip(cases, json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)))
        self.assertEqual(out[("confirmed", "self")], ["ready", "ship"])
        self.assertEqual(out[("preparing", "self")], ["ready", "ship"])
        self.assertEqual(out[("ready", "self")], ["ship", "collect"])
        self.assertEqual(out[("shipped", "self")], ["collect"])
        self.assertEqual(out[("confirmed", "pickup")], ["ready"])
        self.assertEqual(out[("ready", "pickup")], ["collect"])
        for s in ("pending", "delivered", "cancelled"):
            self.assertEqual(out[(s, "self")], [])
        for act in ("ready", "ship", "collect"):
            self.assertIn(f"btn.dataset.act==='{act}'", html)


if __name__ == "__main__":
    unittest.main()
