"""AI namunalar banki (ai_examples.py, egasi 2026-12-01)."""
import asyncio
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_examples as x
import ai_sales
import comment_ai
import soft_tone
from ai_examples_seed import SEED

ROWS = [dict(id=i, lang=lang, question=q, answer=a) for i, (_, _, lang, q, a) in enumerate(SEED)]


class SeedTest(unittest.TestCase):
    def test_seed_is_unique_soft_and_short(self):
        self.assertEqual(len({s[0] for s in SEED}), len(SEED))
        for key, situation, lang, question, answer in SEED:
            self.assertIn(situation, x.SITUATIONS, key)
            self.assertIn(lang, ("uz", "ru"), key)
            self.assertEqual(soft_tone.commands(answer), [], key)
            self.assertLessEqual(len(answer), 190, key)
            self.assertNotRegex(answer.lower(), r"xursand|^ha,|beraman|aytaman", key)
            self.assertNotRegex(answer, r"\d{2,3} ?000(?! ?so)(?<!25 000)", key)      # narx yozilmagan, faqat yetkazish

    def test_changing_offers_are_not_in_the_seed(self):
        for key, _, _, _, answer in SEED:
            self.assertNotRegex(answer.lower(), r"eritritol qo'shib|har buyurtmaga|sovg'a beramiz", key)


class PickTest(unittest.TestCase):
    def best(self, text):
        lang = x._language(text)
        chosen = x.pick(text, ROWS, lang)
        return chosen[0]["question"] if chosen else None

    def test_closest_across_scripts_and_spelling(self):
        for text, question in (("Нега мани Стевиямни олиб келиб бермаяпсизлар", "Nega steviyamni olib kelib bermayapsizlar"),
                               ("Кокос мойи", "Kokos yog'i bormi"), ("Борими псилиум", "Psillium borakanmi"),
                               ("кофега солгандим тамини тахир киворди стевия", "Stevia taxir qilib qo'ydi"),
                               ("где мой заказ", "Где посмотреть мой заказ")):
            self.assertEqual(self.best(text), question)
        self.assertIsNone(self.best("zzz qqq"))

    def test_block_follows_the_customers_script(self):
        x._cache.update(at=x.time.monotonic(), rows=ROWS)
        self.addCleanup(x._cache.update, at=float("-inf"), rows=[])
        out = asyncio.run(x.block("Кокос мойи"))
        self.assertIn("BIZ: Бор, 200 мл", out)
        self.assertIn("BIZ: Bor, 200 ml", asyncio.run(x.block("kokos yogi bormi")))

    def test_nothing_approved_or_db_down_means_no_block(self):
        x._cache.update(at=x.time.monotonic(), rows=[])
        self.addCleanup(x._cache.update, at=float("-inf"), rows=[])
        self.assertEqual(asyncio.run(x.block("Kokos bormi")), "")
        x._cache["at"] = float("-inf")
        self.assertEqual(asyncio.run(x.block("Kokos bormi")), "")                    # pool yo'q — suhbat davom etadi

    def test_placeholder_never_reaches_the_customer(self):
        self.assertEqual(soft_tone.apply("Bor, 1 kg {narx}. Savatga qo'shaylikmi?"), "Savatga qo'shaylikmi?")
        self.assertNotIn("{", soft_tone.apply("{mahsulot} {narx}"))

    def test_personal_data_is_masked(self):
        out = x.mask("[lokatsiya: Chilonzor 5] Telim 97 718 11 22, @ali.b yozsin, +998993641343")
        for secret in ("718", "ali", "Chilonzor"):
            self.assertNotIn(secret, out)
        self.assertIn("993641343", out)


class FixTest(unittest.TestCase):
    def message(self, replied, text="Yaxshiroq javob", sender=1, chat="private", bot=True):
        return NS(chat=NS(type=chat), from_user=NS(id=sender), text=text, answer=AsyncMock(),
                  reply_to_message=NS(from_user=NS(is_bot=bot), text=replied))

    def test_only_an_admins_reply_to_our_card_counts(self):
        card = "✏️ AI javobini to'g'rilash #d15\n\n👤 …"
        with patch.object(x, "ADMIN_IDS", [1]):
            self.assertEqual(x._reply_token(self.message(card)), ("d", 15))
            self.assertEqual(x._reply_token(self.message("✏️ Namuna #n7 · Narx")), ("n", 7))
            for bad in (self.message(card, sender=2), self.message(card, chat="group"), self.message(card, text="/start"),
                        self.message("Buyurtma #d15"), self.message(card, bot=False)):
                self.assertIsNone(x._reply_token(bad))

    def test_better_answer_goes_to_the_bank(self):
        message = self.message("✏️ AI javobini to'g'rilash #d15\n\n👤 …")
        row = {"id": 15, "user_id": 5, "question": "Kokos bormi", "answer": "uzun"}
        with patch.object(x, "ADMIN_IDS", [1]), patch.object(x, "_dialog", AsyncMock(return_value=row)), \
                patch.object(x, "add", AsyncMock(return_value=120)) as add:
            asyncio.run(x.on_better_answer(message))
        self.assertEqual(add.await_args.args[:2], ("Kokos bormi", "Yaxshiroq javob"))
        self.assertIn("#n120", message.answer.await_args.args[0])


class WiringTest(unittest.TestCase):
    def test_button_and_comment_prompt(self):
        kb = ai_sales._mirror_kb(5)
        self.assertIn("aifix:5", [b.callback_data for row in kb.inline_keyboard for b in row])
        self.assertIn("NAMUNALAR", comment_ai.comment_prompt({"text": "narxi", "samples": "[NAMUNALAR …]"}))


if __name__ == "__main__":
    unittest.main()
