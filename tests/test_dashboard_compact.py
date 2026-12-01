"""Ixcham dashboard (egasi, 2026-12-01: "hech birini yo'qotmasdan ixchamroq va
yanada sodda"): hamma ko'rsatkich va bo'lim joyida, har biri bosiladi."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "webapp" / "admin.html").read_text(encoding="utf-8")
VIEW = HTML[HTML.index('id="view-dashboard"'):HTML.index('id="view-order-costs"')].split("ORDER COST REVIEW VIEW")[0]

KPIS = ("booked_value", "orders_sold", "delivered_revenue", "b2b_revenue", "product_cost", "expenses", "keto_discount", "gross_profit",
        "profit", "missing_cost", "aov", "users_new", "orders_total")
# every element the dashboard had before (2026-11-30); statusChart is drawn inside #kpiGrid now
IDS = ("moOpenBtn", "dashPeriod", "dashStartDate", "dashEndDate", "dashCustomDateBtn", "kpiGrid", "kpiDetail", "kpiDetailTitle", "kpiDetailBody",
       "kpiDetailClose", "demandCard", "dmSummary", "dmAdviceBtn", "dmAdvice", "dmChannels", "dmProducts", "dmTopics", "dmUnmet", "dailySummary",
       "dailyChart", "dailyAxis", "psSummary", "psSearch", "psExcel", "psTable", "psMore", "faStripBtn", "faStripKpis", "adStripBtn", "adStripKpis",
       "adStripNote", "izStripBtn", "izStripKpis", "izStripFeed", "trendChart", "topProductsChart", "abcTbody", "abcMore", "regionList",
       "ketoStatsGrid", "b2bSummary", "b2bSales")


class LayoutTest(unittest.TestCase):
    def test_nothing_is_lost(self):
        for i in IDS:
            self.assertEqual(VIEW.count(f'id="{i}"'), 1, i)
        self.assertIn('id="statusChart"', HTML)

    def test_sections_fold_and_say_their_result(self):
        secs = re.findall(r'<details class="ds-sec" data-sec="(\w+)"( open)?>\s*<summary><span class="ds-t">[^<]+</span><span class="ds-s" id="(\w+)">', VIEW)
        self.assertEqual([s[0] for s in secs], ["daily", "ps", "top", "trend", "regions", "b2b", "demand", "fa", "iz", "keto", "ads"])
        self.assertEqual([s[0] for s in secs if s[1]], ["daily"])
        for _, _, sid in secs:
            self.assertTrue(f"dsSum('{sid}'" in HTML or f"$('#{sid}')" in HTML, sid)

    def test_keto_card_is_drawn_again(self):
        self.assertEqual(HTML.count("function renderKetoStats("), 1)         # an empty copy used to win


@unittest.skipUnless(shutil.which("node"), "node yo'q")
class NumbersTest(unittest.TestCase):
    ST = dict(booked_value=48650000, orders_sold=131, delivered_revenue=41230000, orders_delivered=112, b2b_revenue=6400000, b2b_orders=3,
              product_cost=26800000, expenses=5310000, keto_discount=412000, gross_profit=14430000, gross_margin_pct=35.0, profit=9120000,
              net_margin_pct=22.1, missing_cost_products=["Asal"], aov=371000, users_new=214, users_total=5120, orders_total=144,
              orders_pending=3, orders_confirmed=9)

    def draw(self, st, prev=None, rows=(), low=None):
        a, z = HTML.index("function dsBig("), HTML.index("async function openKpiDetail")
        b, y = HTML.index("function kpiDelta("), HTML.index("/* Ochiq bo'limlar")
        js = ("const els={};const el=s=>els[s]||(els[s]={innerHTML:'',textContent:'',value:''});const $=s=>el(s);const document={addEventListener(){}};"
              "const esc=s=>String(s??'').replace(/</g,'&lt;');const fmt=n=>Math.round(+n)+\" so'm\";const prevLabel=()=>'oldingi';"
              f"const PS={{rows:{json.dumps(list(rows))}}};" + HTML[a:z] + HTML[b:y]
              + f"DS.low={json.dumps(low)};renderKpis({json.dumps(st)},{json.dumps(prev)});console.log(JSON.stringify([els['#kpiGrid'].innerHTML,els['#dsAlerts'].innerHTML]));")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr[-600:])
        return json.loads(out.stdout)

    def test_every_number_is_there_and_opens_its_detail(self):
        grid, _ = self.draw(self.ST, dict(self.ST, booked_value=40000000))
        self.assertEqual(set(re.findall(r'data-kpi="(\w+)"', grid)), set(KPIS))
        for v in ("48650000", "41230000", "6400000", "26800000", "5310000", "412000", "14430000", "9120000", "371000", "131 ta", "214 ta", "144 ta",
                  "5120", "35%", "22,1%", "112 ta", "3 ta buyurtma", "Yangi: 3 / Tasdiqlangan: 9", "Asal"):
            self.assertIn(v, grid, v)
        self.assertIn("▲ 22%", grid)

    def test_alerts(self):
        rows = [{"kind": "product", "stock": 0, "days_left": 0}, {"kind": "product", "stock": 3, "days_left": 4},
                {"kind": "product", "stock": 30, "days_left": 40}, {"kind": "set", "stock": None, "days_left": None}]
        _, alerts = self.draw(dict(self.ST, profit=-5), rows=rows, low=2)
        for text in ("Sof foyda manfiy", "3 ta buyurtma", "1 tasi tugagan", "1 tasi 7 kundan", "1 ta mahsulot tannarxi", "2 ta past baho"):
            self.assertIn(text, alerts)
        _, calm = self.draw(dict(self.ST, orders_pending=0, missing_cost_products=[]))
        self.assertIn("Shoshilinch narsa yo", calm)


if __name__ == "__main__":
    unittest.main()
