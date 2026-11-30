""""Xursandmiz" o'rniga tashakkur (thanks_only.py, egasi 2026-11-30)."""
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales
import ai_tone
import comment_ai
import gratitude
import ig_direct
import thanks_only as t


class ApplyTest(unittest.TestCase):
    def test_replies_seen_live(self):
        for before, after in (
                ("Assalomu alaykum, xursandmiz 🌿 Foydali va sifatli ovqatlanishga o'tish hammaga nasib qilsin!",
                 "Assalomu alaykum! Sizga katta rahmat 🌿 Foydali va sifatli ovqatlanishga o'tish hammaga nasib qilsin!"),
                ("Rahmat, xursandmiz! 🌿 Iliq tilaklaringiz bizga kuch beradi.",
                 "Rahmat! 🌿 Iliq tilaklaringiz bizga kuch beradi."),
                ("Катта раҳмат, кузатиб бораётганингиздан жуда хурсандмиз 😊", "Катта раҳмат 😊"),
                ("😍 Rahmat sizga! Ko'nglingizga yoqqanidan xursandmiz 😊", "😍 Rahmat sizga!"),
                ("Яхши чиққанидан хурсандмиз, мазаси ёққан экан 😊", "Сизга катта раҳмат! Мазаси ёққан экан 😊"),
                ("Noningiz yaxshi chiqqanidan juda xursandmiz, fikringiz uchun sizga katta rahmat 😊",
                 "Fikringiz uchun sizga katta rahmat 😊"),
                ("Arzimaydi, xursand bo'ldik 💚 Sog' bo'ling!", "Arzimaydi 💚 Sog' bo'ling!"),
                ("Xursandmiz", "Sizga katta rahmat"),
                ("Assalomu alaykum! Yana murojaat qilganingizdan xursandmiz 😊 Bodom uni uch xil qadoqda bor:\n\n"
                 "• Bodom uni 200gr - 43 000 so'm",
                 "Assalomu alaykum! Bodom uni uch xil qadoqda bor:\n\n• Bodom uni 200gr - 43 000 so'm")):
            self.assertEqual(t.apply(before), after)

    def test_other_meanings_stay(self):
        for text in ("Obuna bo'lsangiz, xursand bo'lamiz 🌿", "Yaqinlaringizni xursand qilasiz 😊",
                     "Bodom uni 1.5 kg - 250 000 so'm. https://t.me/ketoshop_uz", "", "Рады помочь 😊"):
            self.assertEqual(t.apply(text), text)

    def test_never_leaves_the_word(self):
        for text in ("Fikringiz bizni juda xursand qildi!", "Yoqqani uchun rahmat va xursandmiz 😊",
                     "Xursand bo'ldik 🌿", "Жуда хурсандмиз"):
            out = t.apply(text)
            self.assertNotRegex(out.lower(), "xursand|хурсанд")
            self.assertRegex(out, "ahmat|аҳмат")


class WiringTest(unittest.TestCase):
    def test_every_channel(self):
        praise = "Assalomu alaykum, xursandmiz 🌿"
        for out in (comment_ai.finalize("Juda foydali", praise), ig_direct.finalize_dm("Juda foydali", praise, "uz"),
                    ai_tone.tidy(praise, "Assalomu alaykum, juda foydali", None)):
            self.assertNotIn("xursand", out.lower())
            self.assertIn("rahmat", out)

    def test_prompts_and_ready_replies(self):
        for text in (comment_ai.RULES, ai_sales._sales_rules(), str(gratitude.FULL + gratitude.SHORT)):
            self.assertNotIn("chiqqanidan xursandmiz", text)
            self.assertNotIn('"Xursandmiz" de.', text)
        self.assertNotIn("xursand", str(gratitude.FULL + gratitude.SHORT).lower())


if __name__ == "__main__":
    unittest.main()
