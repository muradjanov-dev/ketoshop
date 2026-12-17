"""Kunlik tekshiruv 6/10 (2026-12-17): kod AI'ni noto'g'ri javobga majburlamasin, darslar sinalsin."""
import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest import mock

import ai_regression
import ai_review
import ai_sales
import product_offer

PRODUCTS = [{"name": "Psillium kukuni 200g", "price": 50000}, {"name": "Keto non bug'doysiz", "price": 30000}]


class ProductOfferTests(unittest.TestCase):
    def test_not_forced_on_other_questions(self):
        for text in ("?", "Гр канчадан нонларни", "Savat qashib 1000gr",
                     "У меня помоему в заказе должно быть пселиум"):
            self.assertEqual(product_offer.unpriced("Psillium kukuni bor.", text, PRODUCTS), [], text)

    def test_still_offers_on_product_ask(self):
        self.assertEqual(product_offer.unpriced("Psillium kukuni bor.", "psillium bormi", PRODUCTS), ["Psillium kukuni 200g"])


class FocusHintTests(unittest.TestCase):
    def test_hints(self):
        self.assertIn("YUBORMA", ai_sales.message_focus_hint("?"))
        self.assertIn("buyurtma_holati", ai_sales.message_focus_hint("в заказе должно быть пселиум"))
        self.assertIn("GRAMM", ai_sales.message_focus_hint("Гр канчадан нонларни"))
        self.assertEqual(ai_sales.message_focus_hint("eritritol bormi"), "")


class RegressionCasesTests(unittest.TestCase):
    def test_new_cases_present(self):
        keys = {c.key for c in ai_regression.CASES}
        self.assertTrue({"shirinlik_tayyor", "non_gramm", "savol_belgisi", "buyurtmada_psillium"} <= keys)


class _Conn:
    def __init__(self):
        self.executed = []

    async def fetchval(self, *a):
        return 77

    async def execute(self, *a):
        self.executed.append(a)


class LessonCheckTests(unittest.TestCase):
    def _run(self, with_pass, without_pass):
        conn = _Conn()

        @asynccontextmanager
        async def acquire():
            yield conn
        pool = mock.Mock(acquire=acquire)
        seen_skip = []

        async def fake_run(models):
            skip = ai_sales.KNOWLEDGE_SKIP.get()
            seen_skip.append(skip)
            n = without_pass if skip else with_pass
            return {"summary": {models[0]: {"passed": n, "answers": 10}}}
        bot = mock.AsyncMock()
        with mock.patch.object(ai_review.database, "pool", pool, create=True), \
             mock.patch.object(ai_review.database, "delete_ai_knowledge", mock.AsyncMock(), create=True) as dele, \
             mock.patch.object(ai_regression, "run", fake_run), \
             mock.patch.object(ai_sales, "MODEL", "m"):
            out = asyncio.run(ai_review.check_lesson(bot, 5, 1))
        self.assertEqual(seen_skip, [frozenset(), frozenset({77})])
        return out, dele, bot

    def test_worse_lesson_is_reverted(self):
        out, dele, bot = self._run(6, 8)
        self.assertEqual(out, "reverted")
        dele.assert_awaited_once_with(77)
        self.assertIn("YOMONLASHTIRDI", bot.send_message.call_args.args[1])

    def test_good_lesson_kept(self):
        out, dele, _ = self._run(9, 8)
        self.assertEqual(out, "kept")
        dele.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
