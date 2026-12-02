"""Reklama izohlariga qayta to'g'ri javob (ad_reanswer.py, egasi 2026-12-02)."""
import asyncio
import os
import unittest
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ad_reanswer as r
import ai_eval
import comment_ai
import meta_comments as mc

ROW = {"comment_id": "c1", "text": "Нархиниям айтиб утин", "reply_text": "Кето маҳсулотлари орасида сизга мос танловни топинг 👇",
       "platform": "ig", "media_id": "m1", "username": "ali"}


class RulesTest(unittest.TestCase):
    def test_templates_and_trivial_comments(self):
        for old in ("Rahmat! Sizga Direct orqali javob yubordik 📩", "Ассалому алайкум, Keto Shop — соғлом ҳаёт тарзини тарғиб қилувчи",
                    "Keto маҳсулотлари ... каналимизда билиб олинг 💚"):
            self.assertTrue(r.is_template(old), old)
        self.assertFalse(r.is_template("Kepak bizda bor, 10 000 so'm"))
        for text in ("🔥🔥🔥", "+", "@ali rahmat", "Zo'r!", ""):
            self.assertFalse(r.worth_asking(text), text)
        for text in ("Narxi qancha", "Манзил", "Samarkandga ham filial oching"):
            self.assertTrue(r.worth_asking(text), text)

    def test_final_text_apologises_in_the_comment_script(self):
        self.assertTrue(r.final_text(dict(ROW, kind="template", new_reply="Кепак 10 000 сўм")).startswith("Кечикиб"))
        self.assertTrue(r.final_text({"kind": "judged", "text": "narxi", "new_reply": "Kepak 10 000 so'm"}).startswith("Avvalgi"))
        self.assertTrue(r.final_text({"kind": "template", "text": "сколько стоит", "new_reply": "10 000"}).startswith("Извините"))


class PlanTest(unittest.TestCase):
    def plan(self, row, draft, verdict=None):
        saved = AsyncMock()
        with patch.object(r, "_save", saved), patch.object(mc, "post_context", AsyncMock(return_value=("Kepak", ""))), \
                patch.object(comment_ai, "draft", AsyncMock(return_value=draft)), \
                patch.object(ai_eval, "judge", AsyncMock(return_value=verdict)):
            result = asyncio.run(r.plan_one(None, row, {}))
        return result, saved

    def test_template_with_a_question_gets_a_new_answer_without_judging(self):
        draft = comment_ai.Draft("narx", "Кепак 10 000 сўм 🌿", True, "m")
        result, saved = self.plan(ROW, draft)
        self.assertEqual(result, "planned")
        self.assertEqual(saved.await_args.args[1], "template")

    def test_judge_decides_for_real_answers(self):
        draft = comment_ai.Draft("narx", "Кепак 10 000 сўм", True, "m")
        row = dict(ROW, reply_text="Ассалому алайкум 🙂 Кепак бизда бор.")
        with patch.object(r.random, "random", lambda: 0.1):                     # yangi = A
            bad, _ = self.plan(row, draft, {"a": 9, "b": 4, "better": "A", "reason": "narx yo'q"})
            fine, _ = self.plan(row, draft, {"a": 9, "b": 8, "better": "A", "reason": "ikkalasi yaxshi"})
        self.assertEqual((bad, fine), ("planned", "keep"))

    def test_spam_trivial_and_ai_failure(self):
        self.assertEqual(self.plan(dict(ROW, text="🔥🔥"), None)[0], "keep")
        self.assertEqual(self.plan(ROW, comment_ai.Draft("spam", "", False, "m"))[0], "skip")
        row = dict(ROW, reply_text="Kepak bor")
        self.assertEqual(self.plan(row, comment_ai.Draft("narx", "Kepak 10 000", True, "m"), None)[0], "retry")


class SendTest(unittest.TestCase):
    def setUp(self):
        self.graph = AsyncMock(return_value={"id": "c1"})
        self.marks, self.updates = AsyncMock(), AsyncMock()
        self.reply = AsyncMock(return_value="r1")
        self.p = [patch.object(r, "enabled", AsyncMock(return_value=True)), patch.object(r, "counts", AsyncMock(return_value={"today": 0})),
                  patch.object(r, "_next", AsyncMock(return_value=[dict(ROW, kind="template", new_reply="Кепак 10 000", mc_id=5)])),
                  patch.object(r, "_mark", self.marks), patch.object(mc, "_graph", self.graph), patch.object(mc, "reply_public", self.reply),
                  patch.object(mc, "load_token", AsyncMock()), patch.object(mc, "token", lambda: "T"),
                  patch.object(mc, "identity", AsyncMock(return_value={"page_token": "P"})),
                  patch("ig_guard.writable", AsyncMock(return_value=True)), patch.object(r.database, "update_meta_comment", self.updates)]
        for p in self.p:
            p.start()
            self.addCleanup(p.stop)

    def test_sends_only_when_switched_on_in_the_day(self):
        self.assertEqual(asyncio.run(r.send_some(datetime(2026, 12, 2, 12))), {"sent": 1, "gone": 0, "failed": 0})
        self.assertTrue(self.reply.await_args.args[3].startswith("Кечикиб"))
        self.assertEqual(self.marks.await_args.args[:2], ("c1", "sent"))
        self.assertEqual(asyncio.run(r.send_some(datetime(2026, 12, 2, 22))), {"wait": 1})
        with patch.object(r, "enabled", AsyncMock(return_value=False)):
            self.assertEqual(asyncio.run(r.send_some(datetime(2026, 12, 2, 12))), {"wait": 1})
        with patch.object(r, "counts", AsyncMock(return_value={"today": r.DAILY})):
            self.assertEqual(asyncio.run(r.send_some(datetime(2026, 12, 2, 12))), {"daily": 1})

    def test_deleted_post_or_comment_is_skipped(self):
        self.graph.side_effect = mc.GraphError(100, "Object with ID 'c1' does not exist")
        self.assertEqual(asyncio.run(r.send_some(datetime(2026, 12, 2, 12)))["gone"], 1)
        self.reply.assert_not_awaited()

    def test_guard_stops_without_marking(self):
        self.reply.side_effect = mc.GraphError(4, "ig_guard: soatiga 40 ta chegarasi")
        self.assertEqual(asyncio.run(r.send_some(datetime(2026, 12, 2, 12)))["sent"], 0)
        self.marks.assert_not_awaited()


class PanelTest(unittest.TestCase):
    def test_only_the_owner_switches_sending_on(self):
        import ai_sales
        cb = NS(from_user=NS(id=2), data="adre:on", answer=AsyncMock(), message=NS(edit_text=AsyncMock(), answer=AsyncMock()))
        with patch("config.ADMIN_IDS", [1, 2]), patch.object(r, "panel", AsyncMock(return_value=("x", None))), \
                patch.object(ai_sales, "set_setting", AsyncMock()) as setting, patch.object(ai_sales, "OWNER_IDS", {1}):
            asyncio.run(r.cb_panel(cb))
            setting.assert_not_awaited()
            cb.from_user.id = 1
            asyncio.run(r.cb_panel(cb))
            self.assertEqual(setting.await_args.args[:2], (r.SETTING, "1"))


if __name__ == "__main__":
    unittest.main()
