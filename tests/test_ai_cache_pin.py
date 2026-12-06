"""Kesh buzilmasin (egasi, 2026-12-06): katalog/bilim o'zgarsa ham ochiq suhbat prefiksi o'zgarmaydi,
o'zgarish yangilanish qatori bo'lib boradi; 24 soatlik kesh rad etilsa — usiz davom etadi. Tarmoqsiz."""
import asyncio
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_provider
import ai_sales

OLD = "KATALOG\n124 | Steviya 1000g | 150 000 so'm\n96 | Eritritol 1000gr | 130 000 so'm\nFAOL AKSIYA: hozir yo'q."
NEW = OLD.replace("130 000", "120 000") + "\nDO'KON BILIMLARI:\n- Yakshanba ham ishlaymiz"


class DeltaTest(unittest.TestCase):
    def test_delta_lines(self):
        self.assertEqual(ai_sales.dynamic_delta(OLD, OLD), "")
        note = ai_sales.dynamic_delta(OLD, NEW)
        self.assertIn("- 96 | Eritritol 1000gr | 130 000 so'm", note)
        self.assertIn("+ 96 | Eritritol 1000gr | 120 000 so'm", note)
        self.assertIn("+ - Yakshanba ham ishlaymiz", note)
        self.assertNotIn("Steviya", note)                    # o'zgarmagan qator takrorlanmaydi
        big = OLD + "\n" + "\n".join(f"{i} | yangi mahsulot {i} | 1 so'm" for i in range(300))
        self.assertIsNone(ai_sales.dynamic_delta(OLD, big))   # juda katta — bir marta to'liq yangilanadi


class PinTest(unittest.TestCase):
    def test_open_chat_keeps_its_prefix_and_hears_the_change_once(self):
        state = {}
        sent, user = ai_sales._pin_dynamic(state, OLD, "salom")
        self.assertEqual((sent, user), (OLD, "salom"))
        state["prev_id"] = "resp_1"                          # suhbat davom etyapti
        sent, user = ai_sales._pin_dynamic(state, NEW, "eritritol qancha?")
        self.assertEqual(sent, OLD)                          # prefiks o'zgarmadi — kesh buzilmaydi
        self.assertTrue(user.startswith("[DO'KON MA'LUMOTI YANGILANDI"))
        self.assertTrue(user.endswith("eritritol qancha?"))
        sent, user = ai_sales._pin_dynamic(state, NEW, "rahmat")
        self.assertEqual((sent, user), (OLD, "rahmat"))      # bir marta aytiladi
        self.assertEqual(ai_sales._pin_dynamic(state, OLD + "\nx", None), (OLD, None))   # vosita qadami

    def test_new_chat_and_long_chain_take_the_new_block(self):
        self.assertEqual(ai_sales._pin_dynamic({}, NEW, "salom")[0], NEW)
        state = {"prev_id": "r", "dyn": OLD, "dyn_told": OLD, "turns": ai_provider.OPENAI_CHAIN_LIMIT}
        self.assertEqual(ai_sales._pin_dynamic(state, NEW, "salom"), (NEW, "salom"))

    def test_step_sends_the_pinned_block(self):
        calls = []

        async def step(state, rules, catalog, tools, **kw):
            calls.append((catalog, kw.get("user")))
            return NS(usage=None)
        state = {"prev_id": "r", "dyn": OLD, "dyn_told": OLD}
        with patch.object(ai_sales, "PROVIDER", NS(step=step, model="gpt-5.4-mini", name="openai")):
            asyncio.run(ai_sales._step(state, "QOIDA", NEW, None, user="narxi?"))
        self.assertEqual(calls[0][0], OLD)
        self.assertIn("120 000", calls[0][1])


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, ai_provider, "_retention_ok", ai_provider._retention_ok)
        ai_provider._retention_ok = True

    def test_cache_args(self):
        args = ai_provider.cache_args("k")
        self.assertEqual(args["prompt_cache_key"], "k")
        self.assertEqual(args["extra_body"], {"prompt_cache_retention": ai_provider.CACHE_RETENTION})

    def test_rejected_retention_falls_back_once(self):
        create = AsyncMock(side_effect=[RuntimeError("Unsupported parameter: 'prompt_cache_retention'"), "ok"])
        client = NS(responses=NS(create=create))
        self.assertEqual(asyncio.run(ai_provider.create_cached(client, "k", model="m")), "ok")
        self.assertNotIn("extra_body", create.await_args_list[1].kwargs)
        self.assertFalse(ai_provider._retention_ok)
        other = AsyncMock(side_effect=RuntimeError("boshqa xato"))
        with self.assertRaises(RuntimeError):
            asyncio.run(ai_provider.create_cached(NS(responses=NS(create=other)), "k", model="m"))

    def test_sales_chat_uses_its_bucket_key(self):
        create = AsyncMock(return_value=NS(id="r1", usage=None, output=[], output_text="ok", status="completed"))
        prov = ai_provider.OpenAIProvider("key", "gpt-5.4-mini", "low")
        prov.client = NS(responses=NS(create=create))
        asyncio.run(prov.step({"cache_key": "ketoshop-sotuv-3"}, "Q", "K", None, user="salom"))
        self.assertEqual(create.await_args.kwargs["prompt_cache_key"], "ketoshop-sotuv-3")
        self.assertEqual(create.await_args.kwargs["instructions"], "Q\n\nK")


if __name__ == "__main__":
    unittest.main()
