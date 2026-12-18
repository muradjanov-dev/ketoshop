"""📦 Oylik savat progrevi (egasi, 2026-12-16): har 2 kunda bitta rakurs, push_cap
orqali, obunachi/to'xtatganlarga emas. Baza yo'q, hech narsa yuborilmaydi."""
import os
import unittest
from datetime import date, datetime, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql://unused/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import oylik_progrev as p
import oylik_savat
import push_cap

NOW = datetime(2026, 12, 16, 8, 0)
TODAY = date(2026, 12, 16)


class AnglesTest(unittest.TestCase):
    def test_eight_distinct_angles_in_both_languages(self):
        self.assertEqual(len(p.ANGLES), 8)
        self.assertEqual(len({k for k, _ in p.ANGLES}), 8)
        for step in range(len(p.ANGLES)):
            for lang in ("uz", "ru", "uz_cyr"):
                text, kb = p.message_for(step, lang)
                self.assertNotIn("{", text)
                datas = [b.callback_data for row in kb.inline_keyboard for b in row]
                self.assertIn("oprog:stop", datas)
        self.assertIsNone(p.message_for(len(p.ANGLES), "uz"))

    def test_numbers_match_the_real_terms(self):
        money = p.message_for([k for k, _ in p.ANGLES].index("pul"), "uz")[0]
        self.assertIn("400 000", money)
        self.assertIn("1 000 000", money)
        self.assertIn("Toshkent", money)
        self.assertNotIn("800 000", money)
        self.assertIn(f"−{oylik_savat.TIERS[0][1]}%", money)
        pick = p.message_for([k for k, _ in p.ANGLES].index("tanlash"), "uz")[0]
        self.assertIn("300 000", pick)

    def test_no_pressure_words(self):
        bad = ("shoshiling", "oxirgi imkoniyat", "faqat bugun", "успейте", "последний шанс")
        for step in range(len(p.ANGLES)):
            for lang in ("uz", "ru"):
                low = p.message_for(step, lang)[0].lower()
                self.assertFalse([w for w in bad if w in low], (step, lang))

    def test_gifts_and_prepay_are_told(self):
        keys = [k for k, _ in p.ANGLES]
        self.assertIn("sovga", keys)
        self.assertIn("oldindan", keys)


class DueTest(unittest.TestCase):
    def test_new_user_is_due(self):
        self.assertTrue(p.is_due(None, NOW, TODAY))

    def test_every_two_days(self):
        row = {"step": 1, "last_sent": NOW - timedelta(days=1), "last_try": TODAY - timedelta(days=1)}
        self.assertFalse(p.is_due(row, NOW, TODAY))
        row["last_sent"] = NOW - timedelta(days=2)
        row["last_try"] = TODAY - timedelta(days=2)
        self.assertTrue(p.is_due(row, NOW, TODAY))

    def test_one_try_a_day_when_capped(self):
        row = {"step": 1, "last_sent": NOW - timedelta(days=3), "last_try": TODAY}
        self.assertFalse(p.is_due(row, NOW, TODAY))

    def test_stopped_and_finished_never(self):
        self.assertFalse(p.is_due({"step": 0, "stopped": True}, NOW, TODAY))
        self.assertFalse(p.is_due({"step": len(p.ANGLES), "last_sent": NOW - timedelta(days=9)}, NOW, TODAY))


class CapTest(unittest.TestCase):
    def test_kind_is_counted_and_named(self):
        self.assertIn(p.KIND, push_cap.HIGH)
        self.assertIn(p.KIND, push_cap.KIND_NAMES)


if __name__ == "__main__":
    unittest.main()
