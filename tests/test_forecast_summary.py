"""🤖 AI xulosa (egasi, 2026-12-06): faqat tizim raqamlari, har raqam kod bilan tekshiriladi."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_summary as fs

RES = {"totals": {4: {"p10": 30.2e6, "p25": 0, "p50": 41.6e6, "p75": 0, "p90": 55.0e6, "hist": 38.4e6, "p_up": .64, "p_down10": .18},
                  13: {"p10": 100e6, "p25": 0, "p50": 140e6, "p75": 0, "p90": 190e6, "hist": 125e6, "p_up": .71, "p_down10": .12}},
       "bt": {"mape": .247, "cov": .78}, "sel": {"ex": ["users"], "base": .25, "best": .21, "tried": [{"k": "users", "mape": .21}, {"k": "fxusd", "mape": .26}]},
       "f": {"A": {"useP": True, "bp": 1.2}}, "S": [{"promo": .3}]}
DATA = {"config": {"model": {"discount_unit": .1}}, "signals": {"signals": [
    {"status": "new", "confidence": .9, "direction": .6, "strength": .5, "title": "Shakar diabet xavfini 30% oshiradi", "topic": "unhealthy_trend",
     "topic_uz": "Nosog'lom ovqat", "note": "Shakarsiz mahsulotga talab oshadi", "published_at": "2026-12-05T10:00:00", "source": "Kun.uz"},
    {"status": "rejected", "confidence": .9, "direction": -1, "strength": 1, "title": "x"}]}}


class SummaryTest(unittest.TestCase):
    def test_input_has_ready_numbers_and_only_used_signals(self):
        inp = fs.build_input(RES, DATA, {"updated_on": "2026-12-07"}, {"stock_now": [{"name": "Steviya 1 kg", "share": .12}], "margin": {"net_pct": 14.2}})
        self.assertEqual(inp["prognoz"][0]["jami_bazaviy_P50_mln"], 41.6)
        self.assertEqual(inp["prognoz"][0]["haftasiga_bazaviy_mln"], 10.4)
        self.assertEqual(inp["prognoz"][0]["otgan_4_haftadagi_jami_mln"], 38.4)
        self.assertEqual(inp["prognoz"][1]["osish_ehtimoli_foiz"], 71)
        self.assertEqual(inp["isbotlangan_omillar"][0]["omil"], "Yangi foydalanuvchilar")
        self.assertEqual(inp["sinalgan_lekin_isbotlanmagan"], ["Dollar kursi"])
        self.assertEqual([s["sarlavha"] for s in inp["tashqi_signallar"]], ["Shakar diabet xavfini 30% oshiradi"])
        self.assertEqual(inp["zararlar_haqida_yangiliklar"], ["Shakar diabet xavfini 30% oshiradi"])
        self.assertEqual(inp["hozir_tugagan_mahsulotlar"][0]["sotuvdagi_ulushi_foiz"], 12.0)
        self.assertEqual(inp["otgan_hafta_chegirma_ulushi_foiz"], 3.0)

    def test_number_check(self):
        inp = fs.build_input(RES, DATA, {"updated_on": "2026-12-07"}, {})
        ok = "64% ehtimol bilan keyingi 4 haftada 41,6 mln so'm (30.2 – 55 mln). Xato 24.7%. 3 ta qadam. 2027 yil."
        self.assertEqual(fs.unverified_numbers(ok, inp), [])
        bad = "Sotuv 37% oshadi va 512 mln so'm bo'ladi."
        self.assertEqual(fs.unverified_numbers(bad, inp), ["37", "512"])

    def test_retry_when_numbers_are_invented(self):
        answers = iter(["Sotuv 512 mln bo'ladi", "Sotuv 41.6 mln bo'ladi"])
        with patch("comment_ai._openai_key", AsyncMock(return_value="k")), patch.object(fs, "_ask", AsyncMock(side_effect=lambda *a, **k: next(answers))) as ask:
            out = asyncio.run(fs.make(RES, DATA, {"updated_on": "2026-12-07"}, {}))
        self.assertEqual(out["text"], "Sotuv 41.6 mln bo'ladi")
        self.assertEqual(out["unverified"], [])
        self.assertIn("512", ask.await_args_list[1].args[3])

    def test_no_key(self):
        with patch("comment_ai._openai_key", AsyncMock(return_value="")):
            self.assertEqual(asyncio.run(fs.make(RES, DATA, {}, {})), {"error": "AI kaliti yo'q"})

    def test_rules(self):
        for w in ("O'YLAB TOPMA", "ehtimol", "isbotlanmagan", "nosog'lom ovqat zararlari"):
            self.assertIn(w, fs.RULES)


if __name__ == "__main__":
    unittest.main()
