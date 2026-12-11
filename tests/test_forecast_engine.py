"""🔁 Prognozning kunlik o'zini tekshirishi va yaxshilashi (egasi, 2026-12-06).

forecast_engine.py — webapp/prognoz.js ning Python nusxasi: server har kuni shu bilan surat oladi.
Paritet testi ikkalasini bir xil ma'lumotda solishtiradi (Node bo'lsa — CI'da bor)."""
import asyncio
import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_engine as fe

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "forecast_config.json").read_text(encoding="utf-8"))


def synth(weeks=34, seed=5, users=True, signals=True):
    r = fe.rng(seed)
    out, t0 = [], date(2026, 4, 27)
    for i in range(weeks + 1):
        wk = (t0 + timedelta(days=7 * i)).isoformat()
        u = 150 + int(100 * r()) if r() < 0.2 else 35 + int(10 * r())
        promo = 4 / 7 if wk == "2026-10-05" else 3 / 7 if wk == "2026-10-12" else 0
        v = 2e6 * math.exp(0.03 * min(i, 20) + 0.12 * fe.gauss(r) + math.log(3) * promo) * (u / 40) ** 0.5
        out.append({"week": wk, "orders": 10, "value": round(v), "b2b_value": 500000 if i % 5 == 0 else 0, "b2b_orders": 0,
                    "internal_value": 0, "partial": i == weeks, "new_users": u if users else 0, "blogger_users": 0,
                    "ad_users": 0, "ad_spend": 0,
                    # tizimdan: chegirma ulushi (aksiya), sovg'a, tovar tugashi, Meta
                    "disc_share": (0.09 if promo else 0.01 + 0.02 * r()) if users else 0, "gift_share": round(r() * .3, 3),
                    "oos_share": (0.25 if i in (14, 15, 27) else 0.02 * r()) if users else 0,
                    "meta_impr": int(20000 * r()) if i > 10 else 0, "meta_spend_usd": round(30 * r(), 2) if i > 10 else 0,
                    "comp_index": round(20 * r(), 3) if i % 3 else 0,
                    "fx_usd": 11950 * (1 + 0.004 * i + 0.01 * r()), "fx_rub": 159 * (1 + 0.03 * fe.gauss(r)),
                    "fx_cny": 1750 + 5 * i, "fx_kzt": 25.8 if i % 4 else None})
    sig = []
    if signals:
        for j, (d, conf, st) in enumerate([("2026-11-20T10:00:00", .9, "new"), ("2026-11-28T08:30:00", .8, "accepted"),
                                            ("2026-09-01T00:00:00", .95, "new"), ("2026-12-01T00:00:00", .3, "new"),
                                            ("2026-11-30T00:00:00", .9, "rejected")]):
            sig.append({"id": j + 1, "published_at": d, "direction": 1 if j % 2 == 0 else -0.6, "strength": .7,
                        "confidence": conf, "horizon_weeks": 10, "status": st})
    return {"weeks": out, "config": json.loads(json.dumps(CFG)), "signals": {"signals": sig}}


class ParityTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node yo'q")
    def test_python_engine_matches_prognoz_js(self):
        for variant in ({}, {"users": False, "signals": False}, {"seed": 9, "weeks": 26}, {"plan": True}):
            data = synth(**{k: v for k, v in variant.items() if k != "plan"})
            wk = [w["week"] for w in data["weeks"]][-1]
            nxt = (date.fromisoformat(wk) + timedelta(days=7)).isoformat()
            if variant.get("plan"):        # 📅 rejadagi aksiya: 3-haftaning o'rtasidan 10 kun, 15%
                s0 = date.fromisoformat(nxt) + timedelta(days=17)
                data["promo_plan"] = [{"id": 1, "name": "t", "start": s0.isoformat(),
                                       "end": (s0 + timedelta(days=9)).isoformat(), "pct": 15, "note": ""}]
            data["tuning"] = {"model": {"half_life_weeks": 9}, "k_live": 1.4, "k_weight": .5, "bias": -0.05,
                              "zoo_shift": {wk: 0.07, nxt: -0.04}}
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
                json.dump(data, fh)
                path = fh.name
            try:
                js = json.loads(subprocess.run(["node", str(ROOT / "tests" / "forecast_parity.js"), path, "300"],
                                               capture_output=True, text=True, check=True, cwd=ROOT).stdout)
            finally:
                os.unlink(path)
            data["config"]["model"]["paths"] = 300
            py = fe.run(data, {**fe.DEFAULT_P, "rad": data["config"]["default_radius"]}, 1)
            r = fe.rng(42)
            self.assertEqual([r(), r(), r()], js["rng"], "mulberry32 must be bit-identical")
            self.assertEqual(py["sel"]["ex"], js["ex"], variant)
            self.assertAlmostEqual(py["k"], js["k"], places=9)
            self.assertAlmostEqual(py["wA"], js["wA"], places=9)
            self.assertAlmostEqual(py["shift"], js["shift"], places=12)
            for (a, b) in zip([w["sig"] for w in py["fut"]], js["sig"]):
                self.assertAlmostEqual(a, b, places=12)
            for (a, b) in zip([w["promo"] for w in py["fut"]], js["promo"]):
                self.assertAlmostEqual(a, b, places=12)
            if variant.get("plan"):
                self.assertGreater(max(w["planned"] for w in py["fut"]), 0.5)
            for h, (q, jq) in enumerate(zip(py["q"], js["q"])):
                for a, b in zip((q["p10"], q["p50"], q["p90"]), jq):
                    self.assertLess(abs(a - b) / b, 1e-7, (variant, h))


class LiveStatsTest(unittest.TestCase):
    def rows(self, n, ratio=1.0, k_used=1.0, bias_used=0.0, spread=0.2):
        r = fe.rng(3)
        out = []
        for i in range(n):
            p50 = 1e7
            actual = p50 * ratio * math.exp(spread * fe.gauss(r))
            out.append({"target_week": f"w{i}", "h": 1 + i % 8, "p10": p50 * math.exp(-0.128 * k_used), "p50": p50,
                        "p90": p50 * math.exp(0.128 * k_used), "k_used": k_used, "bias_used": bias_used, "actual": actual})
        return out

    def test_too_few_points_change_nothing(self):
        s = fe.live_stats(self.rows(5))
        self.assertNotIn("k_live", s)
        self.assertNotIn("bias", s)

    def test_intervals_too_narrow_widen(self):
        s = fe.live_stats(self.rows(80, spread=0.3))  # half-width 0.128 vs real spread 0.3 → needs ≈ 3× wider
        self.assertGreater(s["k_live"], 1.5)
        self.assertEqual(s["k_weight"], 1.0)
        self.assertLess(s["by_horizon"]["1"]["coverage"], 0.6)

    def test_k_live_is_absolute_not_compounding(self):
        a = fe.live_stats(self.rows(60, spread=0.2, k_used=1.0))
        b = fe.live_stats(self.rows(60, spread=0.2, k_used=2.0))  # wider intervals already, same errors
        self.assertAlmostEqual(a["k_live"], b["k_live"], places=9)

    def test_systematic_over_forecast_gives_negative_bias(self):
        s = fe.live_stats(self.rows(60, ratio=0.8, spread=0.05))
        self.assertLess(s["bias"], -0.1)
        self.assertGreaterEqual(s["bias"], -0.15)
        # and bias already applied in the snapshot is accounted for, not doubled
        s2 = fe.live_stats(self.rows(60, ratio=0.8, spread=0.05, bias_used=-0.1))
        self.assertLess(s2["bias_raw"], s["bias_raw"])

    def test_noise_alone_is_not_bias(self):
        s = fe.live_stats(self.rows(60, ratio=1.0, spread=0.3))
        self.assertEqual(s["bias"], 0.0)

    def test_trend_lists_h1_and_h4(self):
        rows = [{"target_week": "2026-12-07", "h": 1, "p50": 90, "actual": 100}, {"target_week": "2026-12-07", "h": 4, "p50": 120, "actual": 100},
                {"target_week": "2026-12-07", "h": 9, "p50": 1, "actual": 100}]
        self.assertEqual(fe.accuracy_trend(rows), [{"week": "2026-12-07", "actual": 100, "h1": 0.1, "h4": 0.2}])


class TuneTest(unittest.TestCase):
    def test_tune_never_worse_and_switches_only_on_real_gain(self):
        data = synth(weeks=40)
        t = fe.tune(data)
        self.assertLessEqual(t["mape_after"], t["mape_before"])
        if t["model"] != {"half_life_weeks": CFG["model"]["half_life_weeks"], "trend_damping": CFG["model"]["trend_damping"]}:
            self.assertLess(t["mape_after"], t["mape_before"] * fe.SWITCH_GAIN + 1e-12)
        self.assertIn(t["signals"]["effect_per_signal"], fe.GRID_SIGNAL + [CFG["signals"]["effect_per_signal"]])
        self.assertEqual(t["grid"], len(fe.GRID_HALF_LIFE) * len(fe.GRID_DAMPING))

    def test_short_history_is_left_alone(self):
        self.assertIsNone(fe.tune(synth(weeks=10)))


class DailyRunTest(unittest.TestCase):
    def test_daily_run_writes_one_snapshot_and_tuning(self):
        data = synth(weeks=30)
        writes = []

        class Conn:
            async def fetch(self, sql, *a):
                if "FROM forecast_snapshots" in sql:  # one old snapshot for a finished week
                    return [{"made_on": date(2026, 11, 1), "target_week": date(2026, 11, 9), "h": 2, "p10": 1, "p50": 2, "p90": 3,
                             "k_used": 1.0, "bias_used": 0.0}]
                return []

            async def fetchval(self, sql, *a):
                return None

            async def fetchrow(self, sql, *a):
                writes.append(("zoo" if "forecast_model_snapshots" in sql else "snap" if "forecast_snapshots" in sql else "other", a))
                return {"id": len(writes)}

            async def execute(self, sql, *a):
                writes.append(("exec", sql.split()[0:3], a))

        class Pool:
            def acquire(self):
                class Ctx:
                    async def __aenter__(self_):
                        return Conn()

                    async def __aexit__(self_, *x):
                        return False
                return Ctx()

        weekly = {k: v for k, v in data.items() if k == "weeks"}
        fe._tables_ready = True
        with patch.object(fe, "CONFIG", ROOT / "forecast_config.json"), \
             patch("database.pool", Pool()), \
             patch("database.get_weekly_sales", AsyncMock(return_value=weekly)), \
             patch("market_signals.for_forecast", AsyncMock(return_value=data["signals"])):
            tuning = asyncio.run(fe.daily_run(date(2026, 12, 7)))
        fe._tables_ready = False
        import forecast_data
        forecast_data._tables_ready = False  # the fake pool must not leave "tables ready" for other tests
        snaps = [w for w in writes if w[0] == "snap"]
        self.assertEqual(len(snaps), fe.DEFAULT_P["H"])
        made_on, week1, h1, p10, p50, p90 = snaps[0][1][:6]
        self.assertEqual((made_on, h1), (date(2026, 12, 7), 1))
        self.assertTrue(p10 <= p50 <= p90)
        self.assertEqual(tuning["snapshot_rows"], fe.DEFAULT_P["H"])
        self.assertIn("model", tuning)
        self.assertTrue(any(w[0] == "exec" and "forecast_tuning" in " ".join(map(str, w[1:])) for w in writes))
        # 🏆 every model's own forecast is stored too (16 models × 13 weeks) and the board is in the tuning
        import forecast_zoo
        self.assertGreaterEqual(len(tuning["zoo"]["leaderboard"]), len(forecast_zoo.BASE) + len(forecast_zoo.ENS))
        self.assertEqual(len([w for w in writes if w[0] == "zoo"]), len(tuning["zoo"]["leaderboard"]) * 13)

    def test_loop_started_by_bot(self):
        with open(ROOT / "bot.py", encoding="utf-8") as fh:
            self.assertIn("from forecast_engine import scheduler_loop", fh.read())


if __name__ == "__main__":
    unittest.main()
