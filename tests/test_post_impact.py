"""📣 Postlar ta'siri (egasi, 2026-12-06). Bazasiz: sof tahlil funksiyalari."""
import os
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import forecast_engine as fe
import post_impact as pi

T0 = datetime(2026, 10, 1)


def hourly(days=60, spike_at=None, spike=0.0, seed=4):
    """~3 ta yangi foydalanuvchi / soat, kunduzi ko'proq; spike_at dan 24 soat davomida +spike / soat."""
    r = fe.rng(seed)
    out = {}
    for h in range(days * 24):
        t = T0 + timedelta(hours=h)
        base = 1.5 + (2.5 if 4 <= t.hour <= 16 else 0)   # Toshkent kunduzi
        v = max(0.0, base + fe.gauss(r))
        if spike_at and spike_at <= t < spike_at + timedelta(hours=24):
            v += spike
        out[t] = round(v)
    return out


class KindTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(pi.kind_of("Shakarsiz chizkeyk retsepti — bodom uni bilan"), "retsept")
        self.assertEqual(pi.kind_of("Steviya 20% chegirma faqat bugun!"), "aksiya")
        self.assertEqual(pi.kind_of("🔎 Keto fakt: ..."), "fakt")
        self.assertEqual(pi.kind_of("Qaysi biri qiyin bo'ldi?"), "savol")
        self.assertEqual(pi.kind_of("TOP-10 eng ko'p sotilgan"), "top")
        self.assertEqual(pi.kind_of("Peshqadam mijozlarimiz fikri"), "mijoz")
        self.assertEqual(pi.kind_of("Salom"), "boshqa")


class EffectTest(unittest.TestCase):
    def test_spike_after_post_is_found(self):
        post = T0 + timedelta(days=45, hours=6)
        e = pi.window_effect(hourly(spike_at=post, spike=3), post, 24)
        self.assertEqual((e["weeks"], e["days"]), (4, 7))
        self.assertGreater(e["lift"], .5)
        self.assertGreater(e["p_up"], .85)

    def test_no_post_effect_is_a_coin_flip(self):
        ps = [pi.window_effect(hourly(seed=s), T0 + timedelta(days=45, hours=6), 24)["p_up"] for s in range(10, 30)]
        self.assertTrue(.3 < sum(ps) / len(ps) < .7, ps)
        self.assertLessEqual(max(ps), .9)

    def test_business_growth_alone_is_not_a_post_effect(self):
        # prod 06.12: sales grew ~60% in 4 weeks → every post looked "+60%, 90%". Growth without a spike must stay ~neutral.
        r = fe.rng(7)
        grow = {T0 + timedelta(hours=h): max(0.0, 3 * (1 + h / (24 * 30)) + fe.gauss(r)) for h in range(24 * 60)}
        ps = [pi.window_effect(grow, T0 + timedelta(days=d, hours=6), 24)["p_up"] for d in range(36, 56)]
        self.assertTrue(.3 < sum(ps) / len(ps) < .7, ps)

    def test_baseline_only_from_logged_weeks(self):
        s = {T0 + timedelta(days=40, hours=h): 1.0 for h in range(24 * 12)}   # logging started 12 days before the post
        e = pi.window_effect(s, T0 + timedelta(days=50), 24)
        self.assertEqual(e["weeks"], 1)
        self.assertIsNone(pi.window_effect({}, T0, 24))

    def test_analyse_skips_open_windows_flags_overlap_and_groups_kinds(self):
        series = {"bot": hourly(spike_at=T0 + timedelta(days=45), spike=3), "users": hourly(seed=8)}
        posts = [{"id": 1, "posted_at": T0 + timedelta(days=45), "kind": "retsept"},
                 {"id": 2, "posted_at": T0 + timedelta(days=45, hours=5), "kind": "fakt"},     # 5 h later → overlap
                 {"id": 3, "posted_at": T0 + timedelta(days=59, hours=20), "kind": "aksiya"}]  # window not finished
        now = T0 + timedelta(days=60)
        rows = pi.analyse(series, posts, now, "tg")
        self.assertEqual([r["id"] for r in rows], [2, 1])
        self.assertTrue(all(r["overlap"] == 1 for r in rows))
        kinds = {k["kind"]: k for k in pi.by_kind(rows)}
        self.assertEqual(set(kinds), {"retsept", "fakt"})
        self.assertGreater(kinds["retsept"]["users_lift"], .3)   # median lift of the channel's own metric (bot)
        self.assertEqual(kinds["retsept"]["lift_metric"], "bot")
        self.assertIsNone(kinds["retsept"]["p_up"])          # one day only — no verdict

    def test_loop_started_and_api_wired(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(root, "bot.py"), encoding="utf-8") as fh:
            self.assertIn("from post_impact import scheduler_loop", fh.read())
        with open(os.path.join(root, "admin_web.py"), encoding="utf-8") as fh:
            self.assertIn("post_impact.for_panel()", fh.read())


if __name__ == "__main__":
    unittest.main()
