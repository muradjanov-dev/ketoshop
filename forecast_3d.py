"""
⏱ 3 kunlik prognoz va tekshiruv (owner, 2026-12-06: "har haftadan tashqari har 3 kunlikni ham analiz qilsak tezroq
natijaga erishamizmi?" → ha: haftasiga ~2.3 tekshiruv o'rniga har kuni yangi 3 kunlik oyna).

Kunlik qator (Toshkent kuni, forecast_split.daily) ustida 8 ta oddiy model + 2 ansambl keyingi 3 kun jami sotuvini
aytadi (bugundan boshlab). Backtest: oxirgi 90 kunda har 3 kunda bitta nuqta (~30 nuqta) — WAPE. Jonli: har kuni har model "bugundan
boshlab 3 kun" prognozi forecast_3d_snapshots ga yoziladi; oyna tugagach haqiqiy sotuv bilan solishtiriladi.
Reyting = backtest + jonli (jonli nuqta ko'paygan sari ustunroq). 80% oraliq — eng yaxshi modelning backtest'dagi
nisbiy xatolari kvantillaridan. Faqat o'qiydi va o'z jadvaliga yozadi; asosiy haftalik prognozga tegmaydi.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

WIN = 3
NAMES = {"naive3": "Oxirgi 3 kun", "mean7": "Oxirgi 7 kun o'rtachasi", "mean14": "Oxirgi 14 kun o'rtachasi",
         "dow4": "Hafta kuni bo'yicha (4 hafta o'rtachasi)", "dow8med": "Hafta kuni bo'yicha (8 hafta medianasi)",
         "ses": "Eksponensial tekislash (SES)", "trend28": "28 kunlik trend", "dowlevel": "Hafta kuni koeffitsienti × daraja",
         "ens_median": "Ansambl: mediana", "ens_weighted": "Ansambl: og'irligi 1/xato²"}
BASE = ["naive3", "mean7", "mean14", "dow4", "dow8med", "ses", "trend28", "dowlevel"]
ENS = ["ens_median", "ens_weighted"]


def _mean(v):
    return sum(v) / len(v) if v else 0.0


def _median(v):
    s = sorted(v)
    m = len(s) // 2
    return (s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2) if s else 0.0


def _same_dow(y, i, k):
    """i-kun bilan bir xil hafta kunidagi oxirgi k qiymat (i dan oldingilar)."""
    return [y[j] for j in range(i - 7, -1, -7)][:k]


def predict(y: list[float], weekday0: int) -> dict[str, float]:
    """y — oxirgi kungacha kunlik sotuv; weekday0 — keyingi (birinchi prognoz) kunning hafta kuni (0=dushanba).
    Qaytaradi: model → keyingi 3 kun JAMI."""
    n = len(y)
    out = {"naive3": sum(y[-3:]), "mean7": _mean(y[-7:]) * WIN, "mean14": _mean(y[-14:]) * WIN}
    out["dow4"] = sum(_mean(_same_dow(y, n + h, 4)) for h in range(WIN))
    out["dow8med"] = sum(_median(_same_dow(y, n + h, 8)) for h in range(WIN))
    best = None
    a = .05
    while a < .96:
        L, sse = y[0], 0.0
        for v in y[1:]:
            e = v - L
            sse += e * e
            L += a * e
        if best is None or sse < best[0]:
            best = (sse, L)
        a += .05
    out["ses"] = max(0.0, best[1]) * WIN
    z = y[-28:]
    m = len(z)
    xs = list(range(m))
    mx, my = _mean(xs), _mean(z)
    sxx = sum((x - mx) ** 2 for x in xs) or 1
    b = sum((x - mx) * (v - my) for x, v in zip(xs, z)) / sxx
    out["trend28"] = sum(max(0.0, my + b * (m - 1 + h - mx)) for h in range(1, WIN + 1))
    # hafta kuni koeffitsienti (oxirgi 8 hafta) × oxirgi 7 kun darajasi
    base = _mean(y[-56:]) or 1.0
    level = _mean(y[-7:])
    fac = []
    for h in range(WIN):
        same = _same_dow(y, n + h, 8)
        fac.append((_mean(same) / base) if same and base else 1.0)
    out["dowlevel"] = sum(level * f for f in fac)
    return out


def _ens(fc: dict, w: dict | None) -> dict:
    vals = [fc[k] for k in BASE]
    med = _median(vals)
    if w:
        tw = sum(w.values())
        wtd = sum(fc[k] * v for k, v in w.items()) / tw
    else:
        wtd = med
    return {"ens_median": med, "ens_weighted": wtd}


def _weights(err: dict) -> dict:
    return {m: 1 / (e * e) for m, e in err.items() if m in BASE and e and e > 0}


def backtest(days: list[dict], lookback: int = 90, step: int = 3, min_train: int = 28) -> dict:
    y = [d["value"] for d in days]
    n = len(y)
    first = max(min_train, n - WIN - lookback)
    acc = {m: [0.0, 0.0, 0] for m in BASE + ENS}
    rel = {m: [] for m in BASE + ENS}
    seen = {m: [0.0, 0.0] for m in BASE}
    o = first
    while o <= n - WIN:
        fc = predict(y[:o], days[o]["day"].weekday())
        w = _weights({m: s[0] / s[1] for m, s in seen.items() if s[1]}) if any(s[1] for s in seen.values()) else None
        fc.update(_ens(fc, w))
        actual = sum(y[o:o + WIN])
        for m in BASE + ENS:
            acc[m][0] += abs(actual - fc[m])
            acc[m][1] += actual
            acc[m][2] += 1
            if fc[m] > 0:
                rel[m].append(actual / fc[m] - 1)
            if m in BASE:
                seen[m][0] += abs(actual - fc[m])
                seen[m][1] += actual
        o += step
    return {m: {"wape": (a[0] / a[1]) if a[1] else None, "n": a[2], "rel": rel[m]} for m, a in acc.items()}


def live_errors(rows: list[dict]) -> dict:
    out: dict[str, list] = {}
    for r in rows:
        if r.get("actual") is None:
            continue
        a = out.setdefault(r["model"], [0.0, 0.0, 0])
        a[0] += abs(r["actual"] - r["p50"])
        a[1] += r["actual"]
        a[2] += 1
    return {m: {"wape": (v[0] / v[1]) if v[1] else None, "n": v[2]} for m, v in out.items()}


def evaluate(days: list[dict], live_rows: list[dict], today: date) -> dict:
    """Reyting, eng yaxshi model va bugundan boshlab 3 kun prognozi (tarix — kechagacha tugagan kunlar)."""
    hist = [d for d in days if d["day"] < today]
    if len(hist) < 35:
        return {"ready": False, "days": len(hist)}
    bt = backtest(hist)
    live = live_errors(live_rows)
    board = []
    for m in BASE + ENS:
        b = bt[m]["wape"]
        lv = live.get(m) or {}
        wl = min(1.0, lv.get("n", 0) / 30) if lv.get("wape") is not None else 0.0
        score = b if wl == 0 else (1 - wl) * (b if b is not None else lv["wape"]) + wl * lv["wape"]
        board.append({"model": m, "name": NAMES[m], "bt_wape": b, "bt_n": bt[m]["n"], "live_wape": lv.get("wape"),
                      "live_n": lv.get("n", 0), "score": score})
    board.sort(key=lambda r: (r["score"] is None, r["score"] if r["score"] is not None else 9))
    for i, r in enumerate(board, 1):
        r["rank"] = i
    y = [d["value"] for d in hist]
    start = today  # tarix kechagacha; oyna bugundan (backtest ham aynan shunday: y[:o] → o, o+1, o+2)
    fc = predict(y, start.weekday())
    fc.update(_ens(fc, _weights({r["model"]: r["score"] for r in board})))
    best = board[0]["model"]
    rels = sorted(bt[best]["rel"])
    q = lambda p: rels[min(len(rels) - 1, max(0, int(p * (len(rels) - 1))))] if rels else 0  # noqa: E731
    p50 = fc[best]
    actual_last3 = sum(y[-3:])
    return {"ready": True, "window_start": start.isoformat(), "window_end": (start + timedelta(days=WIN - 1)).isoformat(),
            "best": best, "best_name": NAMES[best], "p50": round(p50), "p10": round(max(0.0, p50 * (1 + q(.1)))),
            "p90": round(p50 * (1 + q(.9))), "last3": round(actual_last3), "forecasts": {m: round(v) for m, v in fc.items()},
            "leaderboard": board, "backtest_points": bt[best]["n"], "days": len(hist)}


# ───────────────────────── baza ─────────────────────────

async def ensure_tables(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS forecast_3d_snapshots (
            made_on DATE NOT NULL,
            model TEXT NOT NULL,
            window_start DATE NOT NULL,
            p50 DOUBLE PRECISION NOT NULL,
            PRIMARY KEY (made_on, model)
        )""")


async def _days(conn) -> list[dict]:
    import forecast_split
    cfg = json.loads((Path(__file__).parent / "forecast_config.json").read_text(encoding="utf-8"))
    return forecast_split.series_days(await forecast_split.daily(conn, forecast_split.threshold(cfg)))


async def _live(conn, days: list[dict], today: date) -> list[dict]:
    by_day = {d["day"]: d["value"] for d in days}
    out = []
    for r in await conn.fetch("SELECT model, window_start, p50 FROM forecast_3d_snapshots"):
        ws = r["window_start"]
        end = ws + timedelta(days=WIN - 1)
        if end >= today:
            continue  # oyna hali tugamagan
        out.append({"model": r["model"], "p50": r["p50"], "actual": sum(by_day.get(ws + timedelta(days=i), 0.0) for i in range(WIN))})
    return out


def _today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=5)).date()


async def run(store: bool = False) -> dict:
    """Panel (store=False) va kunlik ish (store=True — bugungi prognozni har model uchun saqlaydi)."""
    import database
    today = _today()
    async with database.pool.acquire() as conn:
        await ensure_tables(conn)
        days = await _days(conn)
        live = await _live(conn, days, today)
    res = evaluate(days, live, today)
    if store and res.get("ready"):
        async with database.pool.acquire() as conn:
            for m, v in res["forecasts"].items():
                await conn.execute(
                    """INSERT INTO forecast_3d_snapshots (made_on, model, window_start, p50) VALUES ($1, $2, $3, $4)
                       ON CONFLICT (made_on, model) DO NOTHING""", today, m, date.fromisoformat(res["window_start"]), float(v))
    res["live_points"] = sum(1 for r in live if r["model"] == (res.get("best") or ""))
    return res
