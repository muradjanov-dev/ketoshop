"""📈 Kunlik prognoz xabari (forecast_report.py): toza funksiyalar — bazasiz, hech narsa yuborilmaydi."""
import math
import random
import unittest
from datetime import date, timedelta

import forecast_report as fr


def _series(n_days: int, start: date, level: float = 3_000_000, seed: int = 1) -> list[dict]:
    rnd = random.Random(seed)
    week = [1.0, 0.9, 1.0, 1.1, 1.2, 1.4, 0.6]          # dushanba..yakshanba
    out = []
    for i in range(n_days):
        d = start + timedelta(days=i)
        out.append({"day": d, "value": level * week[d.weekday()] * rnd.uniform(0.85, 1.15)})
    return out


class PathsTest(unittest.TestCase):
    def test_every_model_gives_h_nonnegative_days(self):
        y = [float(v["value"]) for v in _series(120, date(2026, 8, 1))]
        for H in (1, 7, 30, 90):
            paths = fr.predict_days(y, H)
            self.assertEqual(set(paths), set(fr.BASE))
            for m, vals in paths.items():
                self.assertEqual(len(vals), H, m)
                self.assertTrue(all(v >= 0 and math.isfinite(v) for v in vals), m)

    def test_weekday_pattern_is_kept(self):
        start = date(2026, 8, 3)                           # dushanba
        days = _series(140, start)
        y = [d["value"] for d in days]
        nxt = days[-1]["day"] + timedelta(days=1)
        paths = fr.predict_days(y, 7)
        sat = (5 - nxt.weekday()) % 7
        sun = (6 - nxt.weekday()) % 7
        self.assertGreater(paths["dowlevel"][sat], paths["dowlevel"][sun] * 1.5)

    def test_damped_trend_never_negative_on_falling_series(self):
        y = [max(0.0, 5_000_000 - i * 60_000) for i in range(100)]
        self.assertTrue(all(v >= 0 for v in fr.predict_days(y, 90)["trend_damped"]))


class BuildTest(unittest.TestCase):
    def test_short_history_is_not_ready(self):
        rep = fr.build(_series(30, date(2026, 11, 1)), date(2026, 12, 1), {})
        self.assertFalse(rep["ready"])
        self.assertIn("yetarli emas", fr.text(rep))

    def test_four_horizons_with_band_and_windows(self):
        today = date(2026, 12, 10)
        days = _series(200, today - timedelta(days=200))
        rep = fr.build(days, today, {})
        self.assertTrue(rep["ready"])
        for key, H in fr.HORIZONS:
            r = rep["horizons"][key]
            self.assertEqual(r["H"], H)
            self.assertEqual(r["start"], "2026-12-10")
            self.assertEqual(date.fromisoformat(r["end"]) - today, timedelta(days=H - 1))
            self.assertLessEqual(r["p10"], r["p50"])
            self.assertLessEqual(r["p50"], r["p90"])
            self.assertIsNotNone(r["bt_wape"])
            self.assertIn(r["best"], fr.MODELS)
        # 30 kun taxminan 30 × daraja atrofida (shovqin ±15%)
        self.assertAlmostEqual(rep["horizons"]["d30"]["p50"] / (30 * 3_000_000 * 1.0286), 1, delta=0.2)

    def test_today_and_partial_day_excluded_missing_days_zero(self):
        today = date(2026, 12, 10)
        days = _series(150, today - timedelta(days=152))         # oxirgi 2 kun sotuvsiz (qatorda yo'q)
        days.append({"day": today, "value": 99e9})               # bugungi yarim kun — hisobga olinmaydi
        rep = fr.build(days, today, {})
        self.assertEqual(rep["yesterday"], 0.0)
        self.assertLess(rep["horizons"]["today"]["p50"], 1e8)


class LearningTest(unittest.TestCase):
    def test_calibration_shrinks_and_clamps(self):
        self.assertEqual(fr.calibration({}), 1.0)
        few = fr.live_stats([{"model": "_raw", "p50": 100, "actual": 120}] * 2)
        many = fr.live_stats([{"model": "_raw", "p50": 100, "actual": 120}] * 40)
        self.assertLess(fr.calibration(few), fr.calibration(many))
        self.assertGreater(fr.calibration(few), 1.0)
        wild = fr.live_stats([{"model": "_raw", "p50": 100, "actual": 400}] * 200)
        self.assertEqual(fr.calibration(wild), fr.CALIB_MAX)

    def test_live_errors_take_over_the_ranking(self):
        today = date(2026, 12, 10)
        y = [d["value"] for d in _series(200, today - timedelta(days=200))]
        # jonli: "mean28" doim aniq, qolganlari 50% xato — LIVE_FULL dan ko'p nuqta
        rows = []
        for m in fr.MODELS:
            for _ in range(fr.LIVE_FULL + 5):
                rows.append({"model": m, "p50": 100.0, "actual": 100.0 if m == "mean28" else 150.0})
        r = fr.horizon_forecast(y, 7, rows)
        self.assertEqual(r["best"], "mean28")

    def test_sent_accuracy_shown_when_live(self):
        today = date(2026, 12, 10)
        days = _series(200, today - timedelta(days=200))
        live = {H: [{"model": "_sent", "p50": 100.0, "actual": 110.0}] * 5 for _, H in fr.HORIZONS}
        rep = fr.build(days, today, live)
        self.assertAlmostEqual(rep["horizons"]["d7"]["live_wape"], 10 / 110)
        self.assertIn("(5 ta)", fr.text(rep))


class TextTest(unittest.TestCase):
    def test_number_format(self):
        self.assertEqual(fr._mln(3_100_000), "3,1 mln")
        self.assertEqual(fr._mln(3_000_000), "3 mln")
        self.assertEqual(fr._mln(285_400_000), "285 mln")
        self.assertEqual(fr._mln(850_000), "850 ming")
        self.assertEqual(fr._pct(110, 100), "+10%")
        self.assertEqual(fr._pct(90, 100), "−10%")

    def test_message_has_all_lines(self):
        today = date(2026, 12, 10)
        rep = fr.build(_series(200, today - timedelta(days=200)), today, {})
        body = fr.text(rep, yesterday_sent=2_900_000)
        for part in ("Prognoz — 10.12, payshanba", "Kecha (09.12)", "prognoz 2,9 mln edi", "📅 Bugun",
                     "📆 7 kun (10.12–16.12)", "🗓 30 kun (10.12–08.01)", "📊 3 oy (10.12–09.03)", "🎯 Xato:",
                     "(tarixda)", "80%"):
            self.assertIn(part, body)
        self.assertLess(len(body), 1500)


class WiringTest(unittest.TestCase):
    def test_bot_wires_router_scheduler_and_command(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        bot = (root / "bot.py").read_text(encoding="utf-8")
        self.assertIn("dp.include_router(forecast_report_router)", bot)
        self.assertIn("asyncio.create_task(forecast_report_loop(bot))", bot)
        self.assertIn('command="kunlik_prognoz"', (root / "keyboards.py").read_text(encoding="utf-8"))


class FirstSendTest(unittest.TestCase):
    def test_first_report_does_not_wait_for_8_and_is_silent_at_night(self):
        import inspect
        src = inspect.getsource(fr.scheduler_loop)
        self.assertIn("or not await _ever_sent()", src)
        self.assertIn("silent=not 8 <= now.hour < 22", src)

    def test_send_passes_silent(self):
        import asyncio

        class Bot:
            calls = []

            async def send_message(self, chat_id, body, **kw):
                self.calls.append((chat_id, kw.get("disable_notification")))

        b = Bot()
        n = asyncio.run(fr.send(b, [1, 2], "x", silent=True))
        self.assertEqual(n, 2)
        self.assertEqual(b.calls, [(1, True), (2, True)])


if __name__ == "__main__":
    unittest.main()
