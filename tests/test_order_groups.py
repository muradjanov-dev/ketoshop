import unittest

import order_groups as og


class OrderGroupsTest(unittest.TestCase):
    def setUp(self):
        og._prod_cat = {1: "unlar", 2: "unlar", 3: "shirin", 4: "yoq"}
        og._cats = {"shirin": ("🍫 Shirinliklar", "🍫 Сладости", 2), "unlar": ("🌾 Unlar", "🌾 Мука", 1)}

    def tearDown(self):
        og._prod_cat, og._cats = {}, {}

    def items(self):
        return [{"product_id": 3, "name": "Shokolad"}, {"product_id": 1, "name": "Bodom uni"},
                {"product_id": 9, "name": "Noma'lum"}, {"product_id": 2, "name": "Kokos uni"},
                {"product_id": 5, "name": "Steviya", "is_bonus": True}]

    def test_grouped_numbered(self):
        lines = og.render(self.items(), "uz", lambda i: i["name"])
        self.assertEqual(lines, [
            "<b>🌾 Unlar</b> (2)", "1. Bodom uni", "2. Kokos uni", "",
            "<b>🍫 Shirinliklar</b> (1)", "3. Shokolad", "",
            "<b>📦 Boshqa</b> (1)", "4. Noma'lum", "",
            "<b>🎁 Sovg'a / bonus</b> (1)", "5. Steviya"])

    def test_ru_and_limit(self):
        lines = og.render(self.items(), "ru", lambda i: i["name"], limit=2)
        self.assertEqual(lines, ["<b>🌾 Мука</b> (2)", "1. Bodom uni", "2. Kokos uni"])

    def test_single_category_no_header(self):
        lines = og.render([{"product_id": 1, "name": "A"}, {"product_id": 2, "name": "B"}], "uz", lambda i: i["name"])
        self.assertEqual(lines, ["1. A", "2. B"])

    def test_empty_cache_numbers_only(self):
        og._prod_cat = {}
        lines = og.render(self.items()[:2], "uz", lambda i: i["name"])
        self.assertEqual(lines, ["1. Shokolad", "2. Bodom uni"])
