"""Direct'da davom etayotgan suhbatga darhol javob va mavzudan tashqari savollar (egasi, 2026-12-01)."""
import asyncio
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from tests import test_ig_direct as base

import ai_regression
import ai_sales
import ig_direct as d
import ig_guard
import off_topic

NOW = base.NOW


class FastTest(base.Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ours_is_ai = AsyncMock(return_value=True)
        for p in (patch.object(d, "last_is_ai", self.ours_is_ai), patch.object(d, "_utcnow", lambda: NOW),
                  patch.object(ig_guard, "writable", AsyncMock(return_value=True))):
            p.start()
            self.addCleanup(p.stop)
        d._fast["until"] = NOW + timedelta(minutes=5)
        self.addCleanup(d._fast.update, {"until": None})

    def conv(self, ours_ago=60, new_ago=8):
        return base.raw_conv("c1", [("m1", False, "Salom", ours_ago + 30), ("o1", True, "Salom! Nima kerak edi?", ours_ago),
                                    ("m2", False, "Kokos uni bormi", new_ago)])

    async def test_next_message_is_answered_within_seconds_outside_the_queue(self):
        self.graph.convs = [self.conv()]
        self.assertEqual(await d.fast_tick(self.bot, NOW), {"replied": 1})
        self.assertEqual(self.graph.fast, [True])
        self.assertEqual(await d.fast_tick(self.bot, NOW), {"none": 1})                  # bir xabarga bitta javob
        self.assertEqual(len(self.graph.sent), 1)

    async def test_still_typing_waits_a_moment(self):
        self.graph.convs = [self.conv(new_ago=2)]
        self.assertEqual(await d.fast_tick(self.bot, NOW), {"wait": 1})

    async def test_first_contact_and_old_chats_keep_the_calm_pace(self):
        for raw in (base.raw_conv("c2", [("a", False, "Salom", 20)]), self.conv(ours_ago=3 * 3600)):
            self.graph.convs = [raw]
            self.assertEqual(await d.fast_tick(self.bot, NOW), {})
        self.assertEqual(self.graph.sent, [])

    async def test_staff_chat_and_guard_are_respected(self):
        self.graph.convs = [self.conv()]
        self.ours_is_ai.return_value = False
        self.assertEqual(await d.fast_tick(self.bot, NOW), {})
        self.ours_is_ai.return_value = True
        with patch.object(ig_guard, "writable", AsyncMock(return_value=False)):
            self.assertEqual(await d.fast_tick(self.bot, NOW), {"guard": 1})
        d._fast["until"] = None
        self.assertEqual(await d.fast_tick(self.bot, NOW), {"idle": 1})

    async def test_slow_tick_leaves_it_to_the_fast_one_but_not_forever(self):
        self.graph.convs = [self.conv()]
        d._fast["until"] = None
        self.assertEqual((await d.tick(self.bot, NOW)).get("fast"), 1)
        self.assertIsNotNone(d._fast["until"])                                          # tez aylanma uyg'ondi
        self.graph.convs = [self.conv(ours_ago=600, new_ago=200)]
        self.assertEqual((await d.tick(self.bot, NOW)).get("replied"), 1)

    async def test_a_reply_wakes_the_fast_loop(self):
        d._fast["until"] = None
        self.assertEqual(await self.handle(base.raw_conv("c3", [("n1", False, "Narxlar?", 60)])), "replied")
        self.assertEqual(d._fast["until"], NOW + d.ACTIVE)


class GuardTest(unittest.TestCase):
    def setUp(self):
        ig_guard._sent.clear()
        ig_guard._last["at"] = 0.0
        ig_guard._paused.update(until=None, loaded=True)
        self.addCleanup(ig_guard._sent.clear)
        self.addCleanup(ig_guard._paused.update, {"until": None, "loaded": False})
        self.addCleanup(ig_guard._last.update, {"at": 0.0})
        self.now = datetime(2026, 12, 1, 12)
        p = patch.object(ig_guard, "_now_tk", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)

    def test_fast_does_not_wait_for_the_slow_queue(self):
        async def both():
            order = []

            async def slow():
                await ig_guard.before_write()
                order.append("slow")

            async def fast():
                await ig_guard.before_write(fast=True)
                order.append("fast")
            ig_guard._last["at"] = ig_guard.time.time()
            with patch.object(ig_guard, "MIN_GAP", 0.3), patch.object(ig_guard, "MAX_GAP", 0.3), \
                    patch.object(ig_guard, "FAST_GAP", (0.05, 0.05)):
                await asyncio.gather(slow(), fast())
            return order
        self.assertEqual(asyncio.run(both()), ["fast", "slow"])
        self.assertGreaterEqual(ig_guard._sent[1] - ig_guard._sent[0], 0.28)              # sekin oraliq saqlanadi

    def test_fast_keeps_night_daily_and_its_own_hourly_cap(self):
        with patch.object(ig_guard, "FAST_GAP", (0, 0)):
            self.now = datetime(2026, 12, 1, 23)
            with self.assertRaises(ig_guard.Blocked):
                asyncio.run(ig_guard.before_write(fast=True))
            self.now = datetime(2026, 12, 1, 12)
            t = ig_guard.time.time()
            ig_guard._sent.extend([t - 60] * ig_guard.HOURLY)
            asyncio.run(ig_guard.before_write(fast=True))
            with self.assertRaises(ig_guard.Blocked):
                asyncio.run(ig_guard.before_write())
            ig_guard._sent.extend([t - 60] * ig_guard.FAST_HOURLY)
            with self.assertRaises(ig_guard.Blocked):
                asyncio.run(ig_guard.before_write(fast=True))


class OffTopicTest(unittest.TestCase):
    def test_clear_questions_are_flagged(self):
        for text in ("Ispaniya poytaxti qayer?", "Messi nevhi yoshda?", "Qishki qaysi kiyimlarni kiysa yaxshi?", "2+2 nechi",
                     "Сколько лет Роналдо", "ob-havo qanaqa"):
            self.assertTrue(off_topic.is_clear(text), text)
        for text in ("Qornim ochdi", "Kokos yog'i nechpul", "Salom", "2 ta bodom uni kerak", "Yoshim 54, non uchun qaysi un",
                     "100+100 gr eritritol sovg'ami", "Do'kon manzili", ""):
            self.assertFalse(off_topic.is_clear(text), text)

    def test_every_channel_has_the_rule(self):
        self.assertIn(off_topic.RULE, d.rules())
        self.assertIn(off_topic.RULE, ai_sales._sales_rules())
        self.assertNotIn("Bunisida yordam bera olmaymiz", ai_sales._sales_rules())
        for uz, ru in ai_sales.OFF_TOPIC_REPLIES:
            self.assertNotRegex(uz + ru, r"olmaymiz|не поможем|не сможем")

    def test_regression_wants_warmth_the_answer_and_no_lecture(self):
        cases = {c.key: c for c in ai_regression.CASES}
        self.assertTrue(ai_regression.problems(cases["poytaxt"], "Bunisida yordam bera olmaymiz 😊"))
        self.assertTrue(ai_regression.problems(cases["messi"], "Lionel Messi hozir 39 yoshda. U 1987-yil 24-iyunda tug'ilgan."))
        self.assertEqual(ai_regression.problems(cases["poytaxt"], "😄 Madrid. Choyga steviyamiz bor."), [])
        self.assertTrue(ai_regression.problems(cases["poytaxt"], "Voy, geografiyadan imtihonmi 😄 Madrid-ku!"))

    def test_wow_opening_becomes_a_smile_everywhere(self):
        import soft_tone
        for before, after in (
                ("Voy, geografiyadan imtihon bo'lyaptimi 😄 Madrid-ku! Choyga steviyamiz bor.",
                 "😄 Madrid-ku! Choyga steviyamiz bor."),
                ("Вой, географиядан имтиҳонми 😄 Мадрид. Стевиямиз бор.", "😄 Мадрид. Стевиямиз бор."),
                ("Voy, bu qiziq savol! Madrid 😊", "Madrid 😊"),
                ("Va alaykum assalom! Voy, futbolmi 😄 39 da. Kokos chipsimiz bor.",
                 "Va alaykum assalom! 😄 39 da. Kokos chipsimiz bor."),
                ("Voy, Madrid-ku", "😄 Madrid-ku"), ("Voy", "😄"),
                ("Ого, неожиданно! Мадрид, столица Испании.", "😄 Мадрид, столица Испании.")):
            self.assertEqual(soft_tone.apply(before), after)
        for text in ("Voyaga yetgan bolalarga bo'ladi.", "Eyish uchun qulay.", "😄 Madrid.", "Iyul oyida ochiq.", ""):
            self.assertEqual(off_topic.drop_wow(text), text)


class DirectPromptTest(base.Base):
    async def test_hint_reaches_the_model_and_the_tail_is_cut(self):
        self.ai.return_value = base.ai("Voy, geografiyadan imtihonmi 😄 Madrid. Choyga shakarsiz steviyamiz bor. "
                                       "Agar xohlasangiz, biz sizga keto snack g'oyasini yozib beramiz.")
        await self.handle(base.raw_conv("c9", [("q", False, "Ispaniya poytaxti qayer?", 60)]))
        self.assertIn("MAVZUDAN TASHQARI savol", self.ai.await_args.args[1])
        self.assertNotIn("xohlasangiz", self.graph.sent[0])
        self.assertNotIn("Voy", self.graph.sent[0])


if __name__ == "__main__":
    unittest.main()
