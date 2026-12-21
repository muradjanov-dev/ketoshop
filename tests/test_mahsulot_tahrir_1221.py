"""Egasi, 2026-12-21: dashboard'da mahsulotga tavsif qo'shib saqlab bo'lmayapti — panelda qo'shilgan
bo'limdagi mahsulot «bad category» bilan qaytardi."""
import asyncio
import json
import unittest
from pathlib import Path
from unittest import mock

import admin_web

ROOT = Path(__file__).resolve().parent.parent
ADMIN = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
PRODUCT = {"id": 5, "name": "Mol go'shti", "category": "gosht_mahsulotlari", "unit": "kg"}


class _Req:
    def __init__(self, body, pid=5):
        self._body = body
        self.match_info = {"id": str(pid)}
        self.cookies = {}
        self.headers = {}

    async def json(self):
        return self._body


def _call(body, cats):
    upd = mock.AsyncMock()
    with mock.patch.object(admin_web.database, "get_product", mock.AsyncMock(return_value=PRODUCT)), \
         mock.patch.object(admin_web.database, "get_categories", mock.AsyncMock(return_value=cats)), \
         mock.patch.object(admin_web.database, "update_product", upd), \
         mock.patch.object(admin_web, "_authed", lambda r: True, create=True):
        fn = getattr(admin_web.api_products_update, "__wrapped__", admin_web.api_products_update)
        resp = asyncio.run(fn(_Req(body)))
    return resp, upd


class MahsulotTahrirTests(unittest.TestCase):
    def test_db_category_product_saves_description(self):
        resp, upd = _call({"description": "Yangi tavsif", "category": "gosht_mahsulotlari"},
                          [{"key": "gosht_mahsulotlari"}])
        self.assertEqual(resp.status, 200, resp.text)
        self.assertEqual(upd.await_args.kwargs["description"], "Yangi tavsif")
        self.assertNotIn("category", upd.await_args.kwargs)    # o'zgarmagan

    def test_empty_category_keeps_old(self):
        resp, upd = _call({"description": "T", "category": ""}, [])
        self.assertEqual(resp.status, 200, resp.text)

    def test_move_to_new_db_category(self):
        resp, upd = _call({"category": "yangi_bolim"}, [{"key": "yangi_bolim"}])
        self.assertEqual(resp.status, 200, resp.text)
        self.assertEqual(upd.await_args.kwargs["category"], "yangi_bolim")

    def test_unknown_category_refused_in_uzbek(self):
        resp, upd = _call({"category": "yoq_bolim"}, [])
        self.assertEqual(resp.status, 400)
        self.assertIn("Bo'lim", json.loads(resp.text)["error"])
        upd.assert_not_awaited()

    def test_panel_keeps_missing_category_and_unit(self):
        self.assertIn("if(p.category&&f.category.value!==p.category)", ADMIN)
        self.assertIn("if(p.unit&&f.unit.value!==p.unit)", ADMIN)


if __name__ == "__main__":
    unittest.main()
