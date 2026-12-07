"""🧭 Boshqaruv markazi (owner, 2026-12-07). Bazasiz: sof tahlil funksiyalari + simlar."""
import json
import os
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import decision_intel as di
import forecast_engine as fe

ROOT = Path(__file__).resolve().parent.parent


def series(days=100, level=10.0, drop_last=0, drop=0.0, seed=3):
    r = fe.rng(seed)
    vals, dows = [], []
    for i in range(days):
        dow = i % 7
        v = level * (1.3 if dow in (5, 6) else 1.0) * (1 + .15 * fe.gauss(r))
        if drop_last and i >= days - drop_last:
            v *= 1 - drop
        vals.append(max(0.0, v))
        dows.append(dow)
    return vals, dows


class ShiftTest(unittest.TestCase):
    def test_real_drop_is_found_by_several_methods(self):
        v, d = series(drop_last=14, drop=.45)
        sh = di.detect_shift(v, d)
        self.assertEqual(sh["dir"], "down")
        self.assertGreater(sh["p"], .9)
        self.assertGreaterEqual(len(sh["methods"]), 2)
        self.assertLess(sh["change"], -.3)

    def test_noise_is_not_a_high_priority_risk(self):
        flagged = 0
        for s in range(20):
            v, d = series(seed=s)
            sh = di.detect_shift(v, d)
            if sh and abs(sh["change"]) >= .1 and sh["p"] >= .7 and len(sh["methods"]) >= 2:
                flagged += 1
        self.assertLessEqual(flagged, 2)

    def test_short_history_gives_nothing(self):
        v, d = series(days=40)
        self.assertIsNone(di.detect_shift(v, d))


class DemandTest(unittest.TestCase):
    def test_intermittent_demand_prefers_croston_family(self):
        x = [0, 0, 3, 0, 0, 0, 2, 0, 0, 4, 0, 0, 0, 3] * 4
        pm = di.pick_method(x)
        self.assertIn(pm["kind"], ("uzuq-uzuq", "bo'lak-bo'lak"))
        self.assertAlmostEqual(pm["rate"], sum(x) / len(x), delta=.5)

    def test_methods_on_flat_demand(self):
        x = [2.0] * 56
        for fn in di.METHODS.values():
            self.assertAlmostEqual(fn(x), 2.0, delta=.25)

    def test_inventory_stockout_probability_and_order(self):
        products = {1: {"name": "A", "quantity": 3, "cost_price": 1000, "price": 2000, "unit": "dona", "is_active": 1},
                    2: {"name": "B", "quantity": 500, "cost_price": 1000, "price": 2000, "unit": "dona", "is_active": 1},
                    3: {"name": "C", "quantity": 10, "cost_price": 500, "price": 900, "unit": "dona", "is_active": 1}}
        daily = {1: [1.0] * 56, 2: [1.0] * 56, 3: [0.0] * 56}
        inv = di.inventory(products, daily, {}, {}, {"lead_time_days": 7, "review_days": 14, "dead_stock_days": 56}, 30000)
        rows = {r["id"]: r for r in inv["rows"]}
        self.assertGreater(rows[1]["p_out"], .9)          # 3 days of stock, 7 days lead time
        self.assertEqual(rows[2]["p_out"], 0)
        self.assertGreater(rows[1]["order_qty"], 15)      # 21 days of demand − 3
        self.assertEqual(rows[2]["order_qty"], 0)
        self.assertEqual([d["id"] for d in inv["dead"]], [3])
        self.assertEqual(inv["dead_value"], 5000)

    def test_out_of_stock_days_do_not_lower_demand(self):
        x = [2.0] * 28 + [0.0] * 28
        outs = set(range(28, 56))
        p = {1: {"name": "A", "quantity": 0, "cost_price": 1, "price": 1, "unit": "", "is_active": 1}}
        inv = di.inventory(p, {1: x}, {1: outs}, {}, {}, 0)
        self.assertAlmostEqual(inv["rows"][0]["rate"], 2.0, delta=.3)
        self.assertEqual(inv["rows"][0]["p_out"], 1.0)


class CustomerTest(unittest.TestCase):
    def test_kaplan_meier_and_return_probability(self):
        km = di.kaplan_meier([10, 20, 30, 100, 100], [1, 1, 1, 0, 0])
        self.assertAlmostEqual(di.s_at(km, 25), 0.6)
        self.assertAlmostEqual(km[-1][1], 0.4)
        self.assertAlmostEqual(di.p_return(km, 0), 0.6)    # 60% ever came back
        self.assertEqual(di.p_return(km, 200), 0.0)        # past the tail — nobody came back that late

    def test_lone_late_return_does_not_empty_the_tail(self):
        # 40 qaytgan (10–40 kun), 59 hali qaytmagan (50–108 kun), bittasi 200-kunda qaytgan — eng uzun vaqt hodisa.
        d = [10 + i % 31 for i in range(40)] + [50 + i for i in range(59)] + [200]
        e = [1] * 40 + [0] * 59 + [1]
        self.assertEqual(di.kaplan_meier(d, e)[-1][1], 0.0)            # oddiy KM: dum nolga tushadi
        km = di.kaplan_meier(d, e, di.KM_MIN_AT_RISK)
        self.assertGreater(km[-1][1], .5)                                # kesilgan KM: ~60% qaytmaydi
        self.assertLess(di.p_return(km, 120), .05)                       # 120 kun jim — qaytish ehtimoli past

    def test_recent_repeat_buyer_is_loyal_even_when_half_never_return(self):
        # 20 ta faol xaridor (3 ta buyurtma, oxirgisi 8 kun oldin) va 60 ta ikkinchi xariddan keyin jim bo'lganlar.
        today = date(2026, 12, 7)
        orders, oid = [], 0
        for c in range(80):
            gap = 5 + (c * 7) % 20
            if c < 20:
                last = datetime(2026, 11, 29)
                days = [last - timedelta(days=gap * k) for k in range(3)]
            else:
                first = datetime(2026, 6, 1) + timedelta(days=c % 30)
                days = [first, first + timedelta(days=gap)]
            for dt in days:
                oid += 1
                orders.append({"id": oid, "user_id": 2000 + c, "phone": f"+99891{c:07d}", "total": 100000, "status": "delivered",
                               "customer_name": "", "created_at": dt, "source": None})
        cu = di.customers(orders, today, .3)
        seg = {s["key"]: s["count"] for s in cu["segments"]}
        self.assertLess(cu["p_next_repeat"], .5)           # most repeaters never come back again
        self.assertEqual(seg["loyal"], 20)                  # ...yet the ones who just ordered stay «faol», not «xavf»
        self.assertEqual(seg["lost"], 60)

    def test_segments_and_cohorts(self):
        today = date(2026, 12, 7)
        orders, oid = [], 0
        for c in range(30):
            gaps = [0, 20, 40] if c < 12 else [0]
            for g in gaps:
                oid += 1
                orders.append({"id": oid, "user_id": 1000 + c, "phone": f"+99890{c:07d}", "total": 200000, "status": "delivered",
                               "customer_name": f"M{c}", "created_at": datetime(2026, 8, 1) + timedelta(days=g + c), "source": None})
        cu = di.customers(orders, today, .4)
        self.assertTrue(cu["ready"])
        self.assertEqual(cu["customers"], 30)
        self.assertAlmostEqual(cu["p_second"], 12 / 30, delta=.01)
        self.assertEqual(sum(s["count"] for s in cu["segments"]), 30)
        self.assertTrue(cu["cohorts"])
        self.assertTrue(all(len(x["phone"]) <= 9 for x in cu["at_risk"]))   # only the last 4 digits

    def test_wholesale_and_shop_accounts_are_not_customers(self):
        o = [{"id": i, "user_id": 425609051, "phone": "+998901234567", "total": 1, "status": "delivered", "created_at": datetime(2026, 9, 1), "source": None} for i in range(20)]
        self.assertFalse(di.customers(o, date(2026, 12, 7), .3)["ready"])


class QualityTest(unittest.TestCase):
    def test_components_and_duplicates(self):
        now = datetime(2026, 12, 7, 6)
        it = json.dumps([{"product_id": 1, "price": 1000, "quantity": 1}])
        orders = [{"id": 1, "phone": "+998901112233", "total": 1000, "items": it, "status": "delivered", "created_at": now - timedelta(hours=5)},
                  {"id": 2, "phone": "+998901112233", "total": 1000, "items": it, "status": "delivered", "created_at": now - timedelta(hours=5, minutes=-3)},
                  {"id": 3, "phone": "+998905556677", "total": 0, "items": "[]", "status": "delivered", "created_at": now - timedelta(days=2)}]
        q = di.quality(orders, {1: {"cost_price": 500, "is_active": 1, "quantity": 3}}, {}, {"stock_h": 1}, now.date(), now)
        comp = {c["key"]: c for c in q["components"]}
        self.assertEqual(comp["unique"]["examples"], [2])
        self.assertEqual(comp["valid"]["examples"], [3])
        self.assertLess(comp["valid"]["score"], 100)
        self.assertTrue(0 < q["score"] < 100)


class RiskTest(unittest.TestCase):
    def test_score_components_and_probability_cap(self):
        r = di.risk_item("Sotuv", "x", "e", 1.0, 5e6, 0, ["EWMA", "CUSUM"], 2e7, "a")
        self.assertEqual(r["p"], .99)
        self.assertEqual(r["urgency"], 1.0)
        self.assertEqual(r["priority"], "yuqori")
        one = di.risk_item("Sotuv", "x", "e", .9, 5e6, 0, ["EWMA"], 2e7, "a")
        self.assertNotEqual(one["priority"], "yuqori")      # one method alone never makes it high priority

    def test_decision_metric(self):
        self.assertEqual(di.metric_of("product:12:o'sish ehtimoli yuqori"), "product:12")
        self.assertEqual(di.metric_of("stock:7"), "product:7")
        self.assertEqual(di.metric_of("shift:revenue"), "retail")


class RegistryTest(unittest.TestCase):
    def test_registry_is_consistent(self):
        reg = di.registry()
        ids = [k["id"] for k in reg["kpis"]]
        self.assertEqual(len(ids), len(set(ids)))
        mods = {m["id"] for m in reg["modules"]}
        self.assertTrue(all(k["module"] in mods for k in reg["kpis"]))
        nodes = {n["id"] for n in reg["graph"]["nodes"]}
        for e in reg["graph"]["edges"]:
            self.assertIn(e["from"], nodes)
            self.assertIn(e["to"], nodes)
            self.assertIn(e["type"], ("rule", "observed", "association", "predictive", "causal"))
        js = (ROOT / "webapp" / "prognoz.js").read_text(encoding="utf-8")
        drv = js[js.index("const DRV = {"):js.index("// [key, label"):]
        for e in reg["graph"]["edges"]:
            for d in e.get("drivers", []):
                self.assertIn(f"{d}:", drv, d)

    def test_missing_data_is_never_invented(self):
        reg = di.registry()
        out = di.kpis(reg, {}, {}, {}, {}, {}, {"on": False})
        k = {x["id"]: x for x in out}
        self.assertEqual(k["cash_flow"]["status"], "yo'q")
        self.assertIsNone(k["cash_flow"]["now"])
        self.assertEqual(k["roas"]["status"], "yo'q")
        mods = {m["id"]: m for m in di.modules(reg, {"orders": True})}
        self.assertEqual(mods["production"]["status"], "kerak emas")
        self.assertEqual(mods["procurement"]["status"], "o'chiq")

    def test_wired(self):
        src = (ROOT / "admin_web.py").read_text(encoding="utf-8")
        self.assertIn('data["bi"] = await decision_intel.run(', src)
        for h in ("api_bi_decision", "api_bi_confirm"):
            body = src[src.index(f"async def {h}("):][:900]
            self.assertIn('__import__("forecast_cache").clear()', body, h)
        js = (ROOT / "webapp" / "prognoz.js").read_text(encoding="utf-8")
        for sec in ("home", "prognoz", "risk", "stock", "cust", "dec", "ext", "inner", "models", "profile"):
            self.assertIn(f'data-sec="{sec}"', js)
        for card in ("pzAiCard", "pzGpCard", "pzSigCard", "pzZooCard", "pzIaCard", "pzPostCard"):
            self.assertEqual(js.count(f'id="{card}"'), 1, card)   # moved into a section, not duplicated


if __name__ == "__main__":
    unittest.main()
