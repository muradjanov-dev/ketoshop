"""✨ Admin animatsiyalari va ⚡ Prognoz keshi (egasi, 2026-12-06: "jozibali, lekin sayt sekinlashmasin")."""
import asyncio
import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_cache as fc

ROOT = Path(__file__).resolve().parent.parent


class CacheTest(unittest.TestCase):
    def setUp(self):
        fc.clear()

    def test_fresh_then_cached_then_cleared(self):
        calls = []

        async def build():
            calls.append(1)
            return {"n": len(calls)}

        async def go():
            a = await fc.get(build)
            b = await fc.get(build)
            fc.clear()
            c = await fc.get(build)
            return a, b, c
        a, b, c = asyncio.run(go())
        self.assertEqual((a["n"], b["n"], c["n"]), (1, 1, 2))   # second call served from cache, clear() forces rebuild

    def test_stale_is_served_while_refreshing(self):
        calls = []

        async def build():
            calls.append(1)
            await asyncio.sleep(0)
            return {"n": len(calls)}

        async def go():
            await fc.get(build)
            fc._state["at"] -= fc.TTL + 1                       # older than 5 min, younger than 6 h
            stale = await fc.get(build)                         # returns the old one at once …
            await asyncio.sleep(0.01)                           # … and refreshes in the background
            return stale, fc._state["data"]
        stale, fresh = asyncio.run(go())
        self.assertEqual((stale["n"], fresh["n"]), (1, 2))

    def test_clear_during_build_is_not_overwritten(self):
        async def build():
            fc.clear()                                          # a change happened while we were computing
            return {"old": True}

        async def go():
            await fc.get(build)
            return fc._state["data"]
        self.assertIsNone(asyncio.run(go()))

    def test_changes_clear_the_cache(self):
        src = (ROOT / "admin_web.py").read_text(encoding="utf-8")
        for h in ("api_market_signal_status", "api_channel_set", "api_forecast_daily_run", "api_tg_account_code"):
            body = src[src.index(f"async def {h}("):][:900]
            self.assertIn('__import__("forecast_cache").clear()', body, h)
        for mod in ("forecast_engine.py", "market_signals.py", "channel_discovery.py"):
            self.assertIn('__import__("forecast_cache").clear()', (ROOT / mod).read_text(encoding="utf-8"), mod)


class AnimationBlockTest(unittest.TestCase):
    def setUp(self):
        html = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
        self.blk = html[html.index("<!-- ✨ Animatsiyalar"):html.index("</body>")]

    def test_light_and_respectful(self):
        b = self.blk
        self.assertNotIn("<script src", b)                       # no library
        self.assertIn("prefers-reduced-motion", b)               # CSS and JS both honour it
        self.assertIn("matchMedia('(prefers-reduced-motion: reduce)')", b)
        self.assertIn("#view-courier", b)                        # courier board is never re-animated
        self.assertIn("setTimeout(settle, 1500)", b)             # nothing can stay invisible
        self.assertIn("IntersectionObserver", b)                 # only when on screen
        self.assertNotIn("width:", b.split("<script>")[0].split("@keyframes")[1])  # keyframes animate transform/opacity only
        self.assertLess(len(b.encode()), 9000)


if __name__ == "__main__":
    unittest.main()
