"""Buyruq ohangi va o'yin haqidagi rad javobi (soft_tone.py, egasi 2026-11-30)."""
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_regression
import ai_tone
import comment_ai
import ig_direct
import soft_tone as t


class SoftenTest(unittest.TestCase):
    def test_commands_seen_live(self):
        for before, after in (
                ("Саватга солиб, пастдаги «🛒 Саватни очиш» тугмасидан расмийлаштиринг.",
                 "Саватга солиб, пастдаги «🛒 Саватни очиш» тугмасидан расмийлаштирсангиз бўлади."),
                ("«🛒 Саватни очиш» тугмасини босинг, якуний сумма кўринади.",
                 "«🛒 Саватни очиш» тугмасини боссангиз, якуний сумма кўринади."),
                ("Қайси бири керак бўлса, ёзиб беринг 😊", "Қайси бири керак бўлса, ёзиб берсангиз бўлади 😊"),
                ("Манзил ва рақамни ёзиб юборинг, илтимос.", "Манзил ва рақамни ёзиб юборсангиз бўлади."),
                ("Rasmini yuboring, narxini aytamiz", "Rasmini yuborsangiz, narxini aytamiz"),
                ("Shu raqamga yozing yoki qo'ng'iroq qiling: +998", "Shu raqamga yozsangiz yoki qo'ng'iroq qilsangiz bo'ladi: +998"),
                ("Savol bo'lsa, bemalol so‘rang!", "Savol bo'lsa, bemalol so'rasangiz bo'ladi!"),
                ("Iltimos, Direct'ga yozing — tekshirib beramiz", "Iltimos, Direct'ga yozsangiz — tekshirib beramiz"),
                ("Mahsulotni savatga soling.", "Mahsulotni savatga solsangiz bo'ladi.")):
            self.assertEqual(t.soften(before), after)
            self.assertEqual(t.commands(after), [])

    def test_recipes_buttons_and_soft_text_stay(self):
        for text in ("Grechkani 6-8 soat iviting, yuvib oling. 180°C da pishiring, psillium qo'shing.",
                     "Тухум солинг, аралаштиринг.", "«Tasdiqlang» tugmasi pastda", "Yozsangiz bo'ladi 😊",
                     "Bodom uni — 87 000 so'm https://t.me/x?yozing", "Напишите, пожалуйста", ""):
            self.assertEqual(t.soften(text), text)


class GameTest(unittest.TestCase):
    def test_refusal_becomes_help(self):
        out = t.apply("Assalomu alaykum! Bu mavzuda yordam bera olmaymiz 😊 Mahsulot bo'yicha yozsangiz, yordam beramiz.",
                      "Menga oyin oynashga bermayapsis")
        self.assertTrue(out.startswith("Assalomu alaykum! O'yinlarimiz"))
        self.assertNotIn("olmaymiz", out)
        self.assertIn("Ўйинларимиз", t.apply("Ўйин масаласида ёрдам бера олмаймиз.", "Ўйин очилмаяпти"))
        self.assertIn("Наши игры", t.apply("С этим не поможем 😊", "Игра не открывается"))

    def test_other_refusals_stay(self):
        refuse = "Bunisida yordam bera olmaymiz 😊"
        for text in ("she'r yozib ber", "o'yinchoq bormi", "Bodom uni bormi"):
            self.assertEqual(t.apply(refuse, text), refuse)
        self.assertEqual(t.apply("O'yinlar saytda 😊", "o'yin qayerda"), "O'yinlar saytda 😊")


class WiringTest(unittest.TestCase):
    def test_every_channel(self):
        text = "Telegram botimizga yozing."
        for out in (ai_tone.tidy(text, "savol", None), comment_ai.finalize("Qanday olaman", text),
                    ig_direct.finalize_dm("Qanday olaman", text, "uz")):
            self.assertIn("yozsangiz bo'ladi", out)

    def test_regression_set_catches_them(self):
        cases = {c.key: c for c in ai_regression.CASES}
        self.assertTrue(ai_regression.problems(cases["oyin"], "Bunda yordam bera olmaymiz 😊 Mahsulot bo'yicha yozsangiz"))
        self.assertTrue(ai_regression.problems(cases["oyin"], "O‘yin masalasida yordam bera olmaymiz"))
        self.assertEqual(ai_regression.problems(cases["oyin"], t._GAME_HELP["uz"]), [])
        self.assertTrue(ai_regression.problems(cases["faqat_salom_ru"], "Здравствуйте! Кето шопга хуш келибсиз 😊 Что ищете?"))
        self.assertTrue(ai_regression.problems(cases["faqat_salom_ru"], "Здравствуйте! Keto shopga xush kelibsiz"))
        self.assertEqual(ai_regression.problems(cases["faqat_salom_ru"], "Здравствуйте! Чем можем помочь? 😊"), [])
        self.assertTrue(any("buyruq" in p for p in ai_regression.problems(cases["manzil"], "Оқсой. Ёзинг.")))


if __name__ == "__main__":
    unittest.main()
