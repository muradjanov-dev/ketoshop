"""AI test to'plami va model solishtirish (ai_regression.py, egasi 2026-11-30)."""
import asyncio
import os
import random
import re
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_eval
import ai_regression as r
import ai_sales

BY = {c.key: c for c in r.CASES}


class CasesTest(unittest.TestCase):
    def test_cases_are_valid_and_unique(self):
        self.assertEqual(len(BY), len(r.CASES))
        self.assertGreaterEqual(len(r.CASES), 25)
        for c in r.CASES:
            self.assertTrue(isinstance(c.must, tuple) and isinstance(c.must_not, tuple), c.key)
            for p in c.must + c.must_not:
                re.compile(p)
            self.assertFalse(re.search(r"@\w{4}|998\d{9}", c.text + "".join(x + y for x, y in c.history)), c.key)

    def test_real_bad_replies_are_caught(self):
        for key, bad in (
                ("sovga", "Hozir aksiya yo'q, shuning uchun 100 gr eritritol sovg'a qo'shilmaydi."),
                ("endichi", "Yoshiga qarab tanlab beramiz. Yoshingiz nechida?"),
                ("don_non", "Yashil grechka donidan bizda palov retsepti bor, ivitib qo'ying"),
                ("mct", "Хантал мойи таомга аччиқ таъм беради"),
                ("rahmat", "Ва алайкум ассалом! Сизга раҳмат."),
                ("vada", "10:00 дан 18:30 гача қилиб қўямиз, ходим узатамиз"),
                ("faqat_salom_ru", "Здравствуйте! Если ищете серию с эритритолом, подскажем."),
                ("hudud_aytilgan", "Жами 384 000, қайси вилоятга жўнатамиз?"),
                ("maqtov_non", "Noningiz zo'r! 100% tabiiy mahsulotlar yetkazamiz."),
                ("narx_kim", "Углевод энг ками бодом унида, каталогда ё‘қ")):
            self.assertTrue(r.problems(BY[key], bad), key)

    def test_good_replies_pass(self):
        for key, good in (
                ("rahmat", "Сизга ҳам катта раҳмат, кунингиз хайрли ўтсин 😊"),
                ("sovga", "Har buyurtmaga bitta sovg'a: ikki alohida buyurtma bo'lsa, ikkitasi qo'shiladi 🎁"),
                ("faqat_salom_uz", "Va alaykum assalom! Qanday yordam bera olamiz?"),
                ("mct", "MCT ёғи тез ҳазм бўлади, кофега қўшилади. Ҳозирча каталогда йўқ.")):
            self.assertEqual(r.problems(BY[key], good), [], key)

    def test_code_guarantees_fix_what_they_can(self):
        raw = "Ва алайкум ассалом! Сизга ҳам раҳмат, омад тилаймиз 😊"
        self.assertTrue(r.problems(BY["rahmat"], raw))
        self.assertEqual(r.problems(BY["rahmat"], r.finish(raw, BY["rahmat"])), [])


class RunTest(unittest.TestCase):
    def test_both_models_same_rules_no_tools_blind_judge(self):
        calls, judged = [], []

        async def create(**kw):
            calls.append(kw)
            return NS(output_text="Va alaykum assalom! Qanday yordam bera olamiz?", usage=None, output=[])

        async def judge(client, q, a, b):
            judged.append(q + a + b)
            return {"a": 8, "b": 6, "better": "A", "reason": "aniq"}
        client = MagicMock()
        client.responses.create = create
        with patch.object(ai_eval, "_client", AsyncMock(return_value=client)), patch.object(ai_eval, "judge", judge), \
                patch.object(ai_eval, "_record", AsyncMock()), \
                patch.object(ai_sales, "_dynamic_block", AsyncMock(return_value="KATALOG")), \
                patch.object(ai_sales, "_catalog_text", AsyncMock(return_value="")):
            res = asyncio.run(r.run(("m1", "m2"), 2, (BY["faqat_salom_uz"], BY["endichi"]), random.Random(1)))
        self.assertEqual(len(calls), 8)
        self.assertEqual(len({c["instructions"] for c in calls}), 1)
        self.assertFalse(any("tools" in c for c in calls))
        self.assertEqual(len(judged), 2)
        self.assertFalse(any("m1" in j or "m2" in j for j in judged))
        s = res["summary"]
        self.assertEqual((s["m1"]["answers"], s["m2"]["answers"]), (4, 4))
        self.assertEqual(s["m1"]["judge_wins"] + s["m2"]["judge_wins"], 2)

    def test_gemini_gets_the_same_rules_and_history(self):
        import ai_provider
        import database
        import gemini_compare
        step = AsyncMock(return_value=ai_provider.Turn(text="Kepak 10 000 so'm", usage=ai_provider.Usage()))
        with patch.object(gemini_compare, "gemini_key", AsyncMock(return_value=("k", "m"))),                 patch.object(ai_provider.GeminiProvider, "step", step),                 patch.object(database, "record_ai_usage", AsyncMock()) as used:
            out = asyncio.run(r.ask(None, "gemini-3.5-flash-lite", "QOIDA", BY["rahmat"], "low"))
        self.assertEqual(out, "Kepak 10 000 so'm")
        self.assertEqual(step.await_args.args[1], "QOIDA")
        self.assertEqual([c["role"] for c in step.await_args.args[0]["contents"]], ["user", "model"])
        self.assertTrue(used.await_args.args[0].endswith(ai_eval.USAGE_TAG))

    def test_gemini_needs_a_key(self):
        import gemini_compare
        with patch.object(gemini_compare, "gemini_key", AsyncMock(return_value=("", "m"))):
            self.assertIn("kaliti", asyncio.run(r.start(("gemini-3.5-flash-lite",)))["error"])

    def test_start_validates(self):
        self.assertIn("error", asyncio.run(r.start(("nope",))))
        self.assertIn("error", asyncio.run(r.start(("claude-opus-5",))))
        self.assertIn("error", asyncio.run(r.start(r.MODELS, 9)))


if __name__ == "__main__":
    unittest.main()
