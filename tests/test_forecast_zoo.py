"""🏆 Modellar to'plami va reytingi (egasi, 2026-12-06: kamida 10 xil model, har biri alohida saqlansin,
qaysi biri yaxshi ishlayotgani kuzatilsin)."""
import math
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_engine as fe
import forecast_zoo as fz
from tests.test_forecast_engine import synth


class ZooTest(unittest.TestCase):
    def test_at_least_ten_models_each_gives_finite_forecasts(self):
        self.assertGreaterEqual(len(fz.BASE), 10)
        y = [math.log(5e6 * (1.02 ** i)) + 0.05 * math.sin(i) for i in range(30)]
        for name, f in fz.SIMPLE.items():
            out = f(y, 13)
            self.assertEqual(len(out), 13, name)
            self.assertTrue(all(math.isfinite(v) for v in out), name)
        # trend models follow a clean trend, level models don't
        lin = [math.log(1e6) + 0.03 * i for i in range(30)]
        self.assertAlmostEqual(fz.m_drift()(lin, 1)[0], math.log(1e6) + 0.03 * 30, places=6)
        self.assertLess(abs(fz.m_holt(lin, 1)[0] - (math.log(1e6) + 0.03 * 30)), 0.02)
        self.assertAlmostEqual(fz.m_naive(lin, 3)[2], lin[-1])

    def test_weights_and_switch_rule(self):
        w = fz.top_weights({"naive": .4, "ses": .2, "theta": .1, "holt": None, "ens_median": .01})
        self.assertNotIn("ens_median", w)   # ensembles never weigh themselves
        self.assertGreater(w["theta"], w["ses"])
        board = [{"model": "theta", "score": .195}, {"model": "production", "score": .2}]
        self.assertEqual(fz.choose(board)[0], "production")  # 2.5% better is not enough (needs 3%: < .194)
        board = [{"model": "theta", "score": .15}, {"model": "production", "score": .2}]
        self.assertEqual(fz.choose(board)[0], "theta")

    def test_live_errors_only_short_horizons(self):
        rows = [{"model": "ses", "h": 1, "p50": 90, "actual": 100}, {"model": "ses", "h": 9, "p50": 1, "actual": 100},
                {"model": "theta", "h": 2, "p50": 120, "actual": 100}]
        self.assertEqual(fz.live_errors(rows), {"ses": {"mape": .1, "n": 1}, "theta": {"mape": .2, "n": 1}})

    def test_leaderboard_blends_live_as_it_grows(self):
        bt = {m: {"mape": .3, "by_h": []} for m in fz.BASE + fz.ENS}
        bt["ses"]["mape"] = .2
        live = {"ses": {"mape": .4, "n": 40}, "theta": {"mape": .1, "n": 20}}
        board = {r["model"]: r for r in fz.leaderboard(bt, live)}
        self.assertAlmostEqual(board["ses"]["score"], .4)          # 40 live points → live only
        self.assertAlmostEqual(board["theta"]["score"], .2)        # half and half
        self.assertEqual(board["theta"]["rank"], 1)

    def test_evaluate_end_to_end(self):
        data = synth(weeks=34)
        res = fe.run(data, {**fe.DEFAULT_P, "rad": "uz"}, 1, paths=200)
        zoo = fz.evaluate(data, res, [])
        self.assertGreaterEqual(len(zoo["leaderboard"]), len(fz.BASE) + len(fz.ENS))
        models = {r["model"] for r in zoo["leaderboard"]}
        # no driver is thrown out: each candidate is its own model, plus all of them together
        self.assertIn("regA_all", models)
        self.assertTrue({"drv_" + k for k in res["sel"]["cands"]} <= models)
        self.assertTrue(all(r["weight"] > 0 for r in zoo["leaderboard"] if r["model"] not in fz.ENS and r["score"]))
        self.assertTrue(all(r["bt_mape"] is not None for r in zoo["leaderboard"]))
        self.assertEqual(set(zoo["future"]), models)
        self.assertTrue(all(len(v) == 26 and all(x > 0 for x in v) for v in zoo["future"].values()))
        if zoo["chosen"] == "production":
            self.assertEqual(zoo["zoo_shift"], {})
        else:
            self.assertTrue(all(abs(v) <= fz.MAX_SHIFT for v in zoo["zoo_shift"].values()))
            # validated horizon only: no shift from week 2*hB on
            hB = data["config"]["model"]["backtest_horizon"]
            self.assertTrue(all(zoo["zoo_shift"][w] == 0 for w in zoo["weeks"][2 * hB:]))
        # the shift is applied by the main run (open week with nothing sold yet → pure forecast, ratio exact)
        data["weeks"][-1]["value"] = 0
        res = fe.run(data, {**fe.DEFAULT_P, "rad": "uz"}, 1, paths=200)
        data["tuning"] = {"zoo_shift": {w: 0.1 for w in zoo["weeks"]}}
        shifted = fe.run(data, {**fe.DEFAULT_P, "rad": "uz"}, 1, paths=200)
        self.assertAlmostEqual(shifted["q"][0]["p50"] / res["q"][0]["p50"], math.exp(0.1), places=6)


if __name__ == "__main__":
    unittest.main()
