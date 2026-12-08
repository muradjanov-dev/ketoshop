"""🧺 Terish varag'i (picking.py, /terish) — egasi, 2026-12-08. Hech narsa yuborilmaydi."""
import asyncio
import json
import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")
os.environ.setdefault("ADMIN_WEB_PASSWORD", "test")

from aiohttp import web
from aiohttp.test_utils import make_mocked_request

import admin_web
import keyboards
import picking
from handlers import courier

CATS = [{"key": "un", "name_uz": "Un", "sort_order": 1},
        {"key": "shirin", "name_uz": "Shirinlik", "sort_order": 2}]
PRODUCTS = {1: {"name": "Bodom uni 1kg", "category": "un"},
            2: {"name": "Bodom uni 500gr", "category": "un"},
            3: {"name": "Bodom uni 2kg", "category": "un"},
            4: {"name": "Eritritol 1kg", "category": "shirin"},
            9: {"name": "Steviya 1000g", "category": "shirin"}}


def line(pid, qty=1, price=100000, **kw):
    return dict({"product_id": pid, "name": PRODUCTS[pid]["name"], "quantity": qty, "price": price, "unit": "kg"}, **kw)


def order(oid, items, status="confirmed", **kw):
    return dict({"id": oid, "status": status, "items": json.dumps(items), "delivery_method": "uzpost",
                 "created_at": datetime(2026, 12, 8, 9)}, **kw)


ORDERS = [
    order(1201, [line(1), line(4, 2)]),
    order(1202, [line(2), line(1, 2)]),
    order(1203, [line(3), {"is_set": True, "set_id": 50, "name": "Shirin set", "quantity": 1, "price": 300000}]),
    order(1204, [line(2, 3), {"product_id": 9, "name": "Steviya 100 gr", "quantity": 1, "price": 0,
                              "is_gift": True, "is_bonus": True, "unit": "dona"}]),
    order(1205, [line(1, 0.5, price=900000)]),
]
SETS = {50: [{"product_id": 4, "quantity": 1, "name": "Eritritol 1kg", "unit": "kg", "category": "shirin"},
             {"product_id": 2, "quantity": 2, "name": "Bodom uni 500gr", "unit": "kg", "category": "un"}]}


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.r = picking.build(ORDERS, PRODUCTS, SETS, CATS)
        self.fam = {g["family"]: g for g in self.r["groups"]}

    def variant(self, family, name):
        return next(v for v in self.fam[family]["variants"] if v["name"] == name)

    def test_one_family_row_per_product_with_its_sizes(self):
        """Bodom uni: 1 kg, 500 gr, 2 kg — in one block, each with its order numbers."""
        names = [v["name"] for v in self.fam["Bodom uni"]["variants"]]
        self.assertEqual(sorted(names), ["Bodom uni 1kg", "Bodom uni 2kg", "Bodom uni 500gr"])
        one = self.variant("Bodom uni", "Bodom uni 1kg")
        self.assertEqual([(o["id"], o["qty_text"]) for o in one["orders"]],
                         [(1201, "1"), (1202, "2"), (1205, "0.5")])
        self.assertEqual(one["qty_text"], "3.5")
        self.assertEqual(self.fam["Bodom uni"]["order_count"], 5)

    def test_sets_are_unpacked_into_their_products(self):
        half = self.variant("Bodom uni", "Bodom uni 500gr")
        self.assertEqual([(o["id"], o["qty"]) for o in half["orders"]], [(1202, 1), (1203, 2), (1204, 3)])
        self.assertEqual(next(o for o in half["orders"] if o["id"] == 1203)["sets"], ["Shirin set"])
        eri = self.variant("Eritritol", "Eritritol 1kg")
        self.assertEqual([(o["id"], o["qty"]) for o in eri["orders"]], [(1201, 2), (1203, 1)])

    def test_walk_order_follows_the_shelves_and_gifts_come_last(self):
        self.assertEqual([g["family"] for g in self.r["groups"]], ["Bodom uni", "Eritritol", "🎁 Steviya"])
        self.assertEqual(self.r["groups"][0]["category_name"], "Un")
        gift = self.r["groups"][-1]
        self.assertEqual(gift["category_name"], "🎁 Sovg'alar")
        self.assertEqual([o["id"] for o in gift["variants"][0]["orders"]], [1204])

    def test_biggest_size_first_inside_a_family(self):
        self.assertEqual(self.fam["Bodom uni"]["variants"][0]["name"], "Bodom uni 500gr")   # 6 packs

    def test_per_order_view_for_the_second_pass(self):
        o = next(x for x in self.r["orders"] if x["id"] == 1203)
        self.assertEqual([(l["name"], l["qty"], l["set"]) for l in o["lines"]],
                         [("Bodom uni 2kg", 1, None), ("Eritritol 1kg", 1, "Shirin set"),
                          ("Bodom uni 500gr", 2, "Shirin set")])
        self.assertTrue(o["delivery_label"])

    def test_mystery_gift_orders_are_flagged(self):
        self.assertEqual(self.r["mystery_gift_orders"], [1203, 1205])     # 400k, 450k
        self.assertEqual(self.r["totals"], {"orders": 5, "products": 5, "families": 3, "lines": 10})

    def test_broken_rows_do_not_break_the_sheet(self):
        r = picking.build([order(1, "not json"), order(2, [{"name": "Noma'lum", "quantity": 2}]),
                           order(3, [{"is_set": True, "set_id": 999, "name": "Eski set", "quantity": 1}])],
                          {}, {}, [])
        self.assertEqual([g["family"] for g in r["groups"]], ["Eski set", "Noma'lum"])
        self.assertEqual(r["groups"][0]["category_name"], "Boshqa")


class LoadTest(unittest.TestCase):
    def test_only_orders_to_pack(self):
        conn = MagicMock()
        conn.fetch = AsyncMock(side_effect=[ORDERS, [dict(s, set_id=50) for s in SETS[50]],
                                            [dict(v, id=k) for k, v in PRODUCTS.items()], CATS])

        class Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False
        with patch("database.pool", MagicMock(acquire=MagicMock(return_value=Ctx()))):
            r = asyncio.run(picking.load())
        self.assertEqual(conn.fetch.await_args_list[0].args[1], ["confirmed", "preparing"])
        self.assertEqual(r["statuses"], ["confirmed", "preparing"])
        self.assertEqual(r["totals"]["orders"], 5)
        with patch("database.pool", MagicMock(acquire=MagicMock(return_value=Ctx()))):
            conn.fetch = AsyncMock(side_effect=[[], []])
            r = asyncio.run(picking.load(include_new=True))
        self.assertEqual(r["statuses"], ["confirmed", "preparing", "pending"])


class WebTest(unittest.TestCase):
    def test_api_needs_courier_or_admin(self):
        req = make_mocked_request("GET", "/admin/api/picking")
        with patch.object(admin_web, "_authed", return_value=False):
            self.assertEqual(asyncio.run(admin_web.api_picking(req)).status, 401)

    def test_api_returns_the_sheet_with_shared_marks(self):
        req = make_mocked_request("GET", "/admin/api/picking?new=1")
        with patch.object(admin_web, "_authed", return_value=True), \
                patch.object(picking, "marks", AsyncMock(return_value={"pick": ["p:1|5"], "pack": []})), \
                patch.object(picking, "load", AsyncMock(return_value={"groups": []})) as load:
            resp = asyncio.run(admin_web.api_picking(req))
        self.assertEqual(json.loads(resp.body), {"groups": [], "marks": {"pick": ["p:1|5"], "pack": []}})
        self.assertEqual(load.await_args.kwargs, {"include_new": True})

    def test_routes_and_page(self):
        app = web.Application()
        admin_web.setup_admin_routes(app)
        gets = {r.resource.canonical for r in app.router.routes() if r.method == "GET"}
        self.assertTrue({"/terish", "/admin/api/picking", "/admin/api/picking/marks"} <= gets)
        resp = asyncio.run(admin_web.terish_page(make_mocked_request("GET", "/terish")))
        self.assertIn("Terish paneli", resp.text)
        self.assertIn("/admin/api/picking", resp.text)
        board = (Path(__file__).parent.parent / "webapp" / "admin.html").read_text(encoding="utf-8")
        self.assertIn("switchView('terish')", board)        # the board's button opens the 🧺 Terish section

    def test_bot_buttons(self):
        with patch.object(keyboards, "WEBAPP_URL", "https://keto.example"):
            urls = [b.web_app.url for kb in (keyboards.admin_order_filter_keyboard("uz", {}),
                                             courier.get_courier_keyboard("uz"))
                    for row in kb.inline_keyboard for b in row if b.web_app]
        self.assertEqual(urls.count("https://keto.example/terish"), 2)


class FakeMarksConn:
    """picking_marks in memory."""

    def __init__(self):
        self.rows = {}

    async def execute(self, sql, *args):
        if sql.startswith("DELETE FROM picking_marks WHERE kind = $1") and len(args) == 1:
            self.rows = {k: v for k, v in self.rows.items() if k[0] != args[0]}

    async def executemany(self, sql, rows):
        for r in rows:
            if sql.strip().startswith("INSERT"):
                self.rows.setdefault(tuple(r[:3]), r[3])
            else:
                self.rows.pop(tuple(r), None)

    async def fetch(self, sql, *args):
        return [{"kind": k, "item_key": key, "order_id": o} for (k, key, o) in self.rows]


def marks_pool(conn):
    class Ctx:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *exc):
            return False
    return MagicMock(acquire=MagicMock(side_effect=lambda: Ctx()))


class SharedMarksTest(unittest.TestCase):
    """2026-12-08: "bir vaqtda bir nechta odam ishlashi mumkin bo'lsin real time"."""

    def setUp(self):
        self.conn = FakeMarksConn()
        for p in (patch("database.pool", marks_pool(self.conn)), patch.object(picking, "_table_ready", True)):
            p.start()
            self.addCleanup(p.stop)

    def test_one_phone_ticks_and_every_phone_sees_it(self):
        pairs = [{"key": "p:1", "order_id": 1201}, {"key": "p:1", "order_id": 1202}]
        asyncio.run(picking.set_marks("pick", pairs, True, by_user=7))
        asyncio.run(picking.set_marks("pick", pairs, True, by_user=8))         # second tap — no duplicate
        self.assertEqual(asyncio.run(picking.marks()), {"pick": ["p:1|1201", "p:1|1202"], "pack": []})
        self.assertEqual(self.conn.rows[("pick", "p:1", 1201)], 7)               # who ticked first
        asyncio.run(picking.set_marks("pick", pairs[:1], False))
        self.assertEqual(asyncio.run(picking.marks())["pick"], ["p:1|1202"])

    def test_bad_input_is_ignored(self):
        self.assertEqual(asyncio.run(picking.set_marks("pack", [{"key": "", "order_id": 1}, {"order_id": "x"}], True)), 0)
        with self.assertRaises(ValueError):
            asyncio.run(picking.set_marks("delete", [], True))

    def test_clear_only_one_kind(self):
        asyncio.run(picking.set_marks("pick", [{"key": "p:1", "order_id": 1}], True))
        asyncio.run(picking.set_marks("pack", [{"key": "p:1", "order_id": 1}], True))
        asyncio.run(picking.clear_marks("pick"))
        self.assertEqual(asyncio.run(picking.marks()), {"pick": [], "pack": ["p:1|1"]})

    def call(self, method, body=None):
        req = make_mocked_request(method, "/admin/api/picking/marks")
        req.json = AsyncMock(return_value=body or {})
        with patch.object(admin_web, "_authed", return_value=True):
            resp = asyncio.run(admin_web.api_picking_marks(req))
        return resp.status, json.loads(resp.body)

    def test_endpoint(self):
        status, d = self.call("POST", {"kind": "pack", "pairs": [{"key": "p:4", "order_id": 1203}], "on": True})
        self.assertEqual((status, d["marks"]["pack"]), (200, ["p:4|1203"]))
        self.assertEqual(self.call("GET")[1]["marks"]["pack"], ["p:4|1203"])
        self.assertEqual(self.call("POST", {"kind": "pack", "clear": True})[1]["marks"]["pack"], [])
        self.assertEqual(self.call("POST", {"kind": "boshqa"})[0], 400)

    def test_page_polls_the_shared_marks(self):
        html = (Path(__file__).parent.parent / "webapp" / "terish.html").read_text(encoding="utf-8")
        for hook in ("/admin/api/picking/marks", "POLL_MS=3000", "setInterval(poll,POLL_MS)", "Javonlar", "Qutilar"):
            self.assertIn(hook, html)
        self.assertNotIn("ketoshop_terish_v1", html)                            # marks never per-phone

    def test_others_changes_breathe_smoke_not_blink(self):
        """2026-12-08: "yonib o'chsa chalg'itadi, nozik bir mo'jizaga o'xshash tutunchalar chiqsin"."""
        html = (Path(__file__).parent.parent / "webapp" / "terish.html").read_text(encoding="utf-8")
        for hook in ("function puff(el)", "@keyframes wisp", "CHANGED.jars", "CHANGED.boxes",
                     "@media (prefers-reduced-motion:reduce){.wisp,.glint{display:none}}"):
            self.assertIn(hook, html)
        self.assertNotIn("@keyframes flash", html)


if __name__ == "__main__":
    unittest.main()
