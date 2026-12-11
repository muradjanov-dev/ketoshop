"""🔗 Mahsulot havolasi (product_links.py): havolalar, qidiruv, ulanishlar — bazasiz, hech narsa yuborilmaydi."""
import asyncio
import re
import unittest
from pathlib import Path
from unittest import mock

import product_links as pl

ROOT = Path(__file__).resolve().parent.parent


class LinksTest(unittest.TestCase):
    def test_site_and_bot_links(self):
        site, bot = pl.site_link(42), pl.bot_link(42)
        self.assertRegex(site, r"^https://t\.me/[A-Za-z0-9_]+/shop\?startapp=product-42$")
        self.assertRegex(bot, r"^https://t\.me/[A-Za-z0-9_]+\?start=prod_42$")
        # Telegram startapp: faqat A-Z a-z 0-9 _ - va 64 belgigacha
        code = site.split("startapp=")[1]
        self.assertRegex(code, r"^[A-Za-z0-9_-]{1,64}$")

    def test_bot_link_is_read_back_by_the_start_handler(self):
        import product_card
        self.assertEqual(product_card.parse_product_payload(pl.bot_link(7).split("start=")[1]), 7)

    def test_text_escapes_name_and_shows_both(self):
        t = pl.links_text({"id": 5, "name": "Kokos <yog'i>", "price": 64000})
        self.assertIn("Kokos &lt;yog'i&gt;", t)
        self.assertIn("64 000 so'm", t)
        self.assertIn("startapp=product-5", t)
        self.assertIn("start=prod_5", t)

    def test_not_a_shop_link_code(self):
        import shop_links
        self.assertFalse(shop_links.CODE_RE.match("product-5"))


class FindTest(unittest.TestCase):
    def test_number_finds_active_product_only(self):
        async def get_product(pid):
            return {1: {"id": 1, "name": "A", "is_active": 1}, 2: {"id": 2, "name": "B", "is_active": 0}}.get(pid)
        with mock.patch.object(pl.database, "get_product", get_product):
            self.assertEqual([p["id"] for p in asyncio.run(pl.find("#1"))], [1])
            self.assertEqual(asyncio.run(pl.find("2")), [])

    def test_name_uses_shop_search(self):
        async def search(q, page, per):
            self.assertEqual((q, page), ("chia", 0))
            return [{"id": 9, "name": "Chia"}], 1
        with mock.patch.object(pl.database, "search_products", search):
            self.assertEqual(asyncio.run(pl.find(" chia ")), [{"id": 9, "name": "Chia"}])


class WiringTest(unittest.TestCase):
    def test_bot_menus_roles_and_site(self):
        bot = (ROOT / "bot.py").read_text(encoding="utf-8")
        self.assertIn("dp.include_router(product_links.router)", bot)
        self.assertLess(bot.index("product_links.router"), bot.index("dp.include_router(admin_router)"))
        kb = (ROOT / "keyboards.py").read_text(encoding="utf-8")
        self.assertIn('command="mahsulot_havola"', kb)
        self.assertEqual(kb.count('callback_data="plink:ask"'), 2)
        self.assertIn('callback_data=f"plink:{product_id}"', (ROOT / "handlers" / "seller.py").read_text(encoding="utf-8"))
        import roles
        for sec in ("products", "ads"):
            self.assertTrue(roles.call_allowed(frozenset({sec}), "plink:12"))
            self.assertTrue(roles.command_allowed(frozenset({sec}), "mahsulot_havola"))
        self.assertFalse(roles.call_allowed(frozenset({"orders"}), "plink:12"))
        html = (ROOT / "webapp" / "index.html").read_text(encoding="utf-8")
        self.assertIn("match(/^product-(\\d+)$/)", html)
        self.assertTrue(re.search(r"openDetail\(dpId\)", html))


if __name__ == "__main__":
    unittest.main()
