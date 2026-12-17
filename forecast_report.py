"""
📈 Har kuni adminlarga prognoz (egasi, 2026-12-10: "har kuni bot orqali barcha adminlarga bugungi kunlik, keyingi
7 kunlik, keyingi 30 kunlik, keyingi 3 oylik prognozni natijalarini yuborib tur, faqat natijalar va prognozlar
yaxshilanib borsin").

Har kuni 08:00 (Toshkent; 07:00 dagi forecast_engine.daily_run dan keyin) ADMIN_IDS ga bitta qisqa xabar:
kecha qancha sotildi va kechagi prognoz qancha edi, bugun / 7 kun / 30 kun / 3 oy prognozi (80% oraliq bilan) va
har oynaning aniqligi. Sotuv = forecast_split.daily (buyurtma tushgan kun, bekor/test'siz, B2B bilan).

Qanday yaxshilanib boradi (hammasi kod bilan, AI'siz):
  1. Kunlik qator ustida 7 model + 2 ansambl (MODELS) har oyna uchun (1, 7, 30, 90 kun) kun-ma-kun prognoz beradi.
  2. Har model tarixda sinaladi (rolling backtest, WAPE) — oynaga eng mosi tanlanadi.
  3. Yuborilgan har bir prognoz (har model, tanlangan model "_raw" va yuborilgan "_sent") forecast_horizon_snapshots
     ga yoziladi. Oyna tugagach haqiqiy sotuv bilan solishtiriladi (jonli xato).
  4. Reyting = backtest va jonli xato aralashmasi; jonli nuqta ko'paygan sari jonli ustunroq (LIVE_FULL ga yetganda
     faqat jonli). Ansambl og'irliklari ham shu xatodan (1/xato²).
  5. Markaz tuzatmasi: jonli haqiqiy/prognoz ("_raw") nisbatining medianasi, n/(n+10) bilan yumshatilgan,
     0.8–1.25 oralig'ida — doimiy ortiq yoki kam aytish o'zi to'g'rilanadi.
  6. 80% oraliq — tanlangan modelning tarixdagi va jonli nisbiy xatolari kvantillaridan.

2026-12-11 (egasi: «modellarimizni yanada aniqroq … oralig'i ham maksimalga toraysin … nafaqat kechagi prognoz bilan
balki umumiy avvalgi natija va raqamlar bilan ham solishtirsin»; 3 kunlik oyna qo'shildi):
  7. Ikkinchi motor (forecast_daily.py: chakana/katta alohida, buyurtmalar soni × chek, o'sish modellari). Har ufqda
     uchta markaz — shu fayldagi («mavjud»), forecast_daily («yangi») va ikkalasining o'rtachasi — oxirgi EVAL ta
     tugagan kun bo'yicha walk-forward (o'sha kungacha ma'lum ma'lumot bilan) solishtiriladi; xatosi (yaqin kunlar
     og'irroq) eng kichigi yuboriladi. Tanlov har kuni qaytadan.
  8. Oraliq shakli 6-banddagidek, KENGLIGI esa haqiqiy 80% ga sozlanadi (konformal, 7 kungacha — CAL_MAX_H; 30 kun
     va 3 oyda oynalar bir-birini qoplaydi, mustaqil tekshiruv kam — mavjud oraliq qoladi): oxirgi EVAL ta tugagan
     prognozning 80% i qamraladigan eng kichik masshtab c. Tadqiqot: avvalgi oraliq «80%» deb aytilib, amalda 95–100%
     qamragan (keraksiz keng); sozlangach kengligi ~45% torayadi, qamrov ~80%, Winkler bahosi yaxshilanadi.
     Ataylab kesilmaydi — tarix ko'rsatgan eng tor halol oraliq.
  9. 📅 Aksiya (promo_plan.py): tarixdagi kunlik chegirma ulushi (buyurtmalardan) — yangi motor aksiya ta'sirini
     o'lchaydi va o'tgan aksiyalarni tarixdan «tozalaydi»; rejadagi aksiya kunlariga ta'sir qo'shiladi.
     Prod tekshiruvi (28.09–10.12): xato bugun 51.3→50.9%, 3 kun 33.9→33.1%, 7 kun 27.0→26.2%.
Asosiy haftalik prognozga (forecast_engine) tegmaydi; o'z jadvaliga yozadi.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import math
from datetime import date, datetime, timedelta, timezone

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

logger = logging.getLogger(__name__)
router = Router(name="forecast_report")

HORIZONS = (("today", 1), ("d3", 3), ("d7", 7), ("d30", 30), ("d90", 90))
BASE = ["mean7", "mean28", "dow8med", "dowlevel", "ses", "ses_dow", "trend_damped"]
ENS = ["ens_median", "ens_weighted"]
MODELS = BASE + ENS
NAMES = {"mean7": "oxirgi 7 kun o'rtachasi", "mean28": "oxirgi 28 kun o'rtachasi",
         "dow8med": "hafta kuni (8 hafta medianasi)", "dowlevel": "hafta kuni koeffitsienti × daraja",
         "ses": "eksponensial tekislash", "ses_dow": "tekislash × hafta kuni", "trend_damped": "so'nib boruvchi trend",
         "ens_median": "ansambl (mediana)", "ens_weighted": "ansambl (1/xato²)"}
MIN_HISTORY = 56            # 8 hafta — hafta kuni naqshi uchun
LOOKBACK = {1: 120, 3: 120, 7: 120, 30: 120, 90: 120}
STEP = {1: 1, 3: 1, 7: 2, 30: 3, 90: 3}
EVAL = 60                   # markaz tanlovi va oraliq kengligi — oxirgi 60 ta tugagan kun (walk-forward)
SEL_HALF_LIFE = 30          # markaz tanlovida xato og'irligi: 30 kun oldingisi yarim og'irlikda
TARGET = 0.8
SCALE_MAX = 4.0             # oraliq ko'pi bilan shuncha marta cho'ziladi
CAL_MAX_H = 7               # kenglik shu ufqgacha sozlanadi: EVAL kun ichida ≥ 8 ta mustaqil oyna bo'lsin
CENTERS = {"old": "kunlik modellar", "new": "chakana + katta, buyurtmalar soni × chek",
           "combo": "ikki motor o'rtachasi"}
LIVE_FULL = 30              # shuncha jonli nuqtada reyting to'liq jonli xatoga o'tadi
CALIB_MIN, CALIB_MAX = 0.8, 1.25
DAMP = 0.98                 # trend kuniga shuncha so'nadi (90 kunda chiziq osmonga ketmasin)
SEND_AT = (8, 0)
WEEKDAYS = ("dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba")


# ───────────────────────── modellar ─────────────────────────

def _mean(v):
    return sum(v) / len(v) if v else 0.0


def _median(v):
    s = sorted(v)
    m = len(s) // 2
    return (s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2) if s else 0.0


def _ses_level(y: list[float]) -> float:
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
    return max(0.0, best[1])


def _dow_factors(y: list[float], n_weeks: int = 8) -> list[float]:
    """Hafta kuni koeffitsientlari (oxirgi n hafta): f[k] — qator oxiridan keyingi k-kun (k = 0..6) hafta kunining
    o'rtachaga nisbati."""
    n = len(y)
    z = y[-7 * n_weeks:]
    base = _mean(z) or 1.0
    out = []
    for k in range(7):
        same = [y[j] for j in range(n + k - 7, max(-1, n - 7 * n_weeks - 1), -7) if 0 <= j < n]
        out.append((_mean(same) / base) if same and base else 1.0)
    return out


def predict_days(y: list[float], H: int) -> dict[str, list[float]]:
    """y — kechagacha kunlik sotuv. Qaytaradi: model → keyingi H kunning har biri."""
    n = len(y)
    fac = _dow_factors(y)
    lvl7, lvl14, lvl28 = _mean(y[-7:]), _mean(y[-14:]), _mean(y[-28:])
    out = {"mean7": [lvl7] * H, "mean28": [lvl28] * H}
    med = []
    for k in range(7):
        same = [y[j] for j in range(n + k - 7, -1, -7)][:8]
        med.append(_median(same))
    out["dow8med"] = [med[h % 7] for h in range(H)]
    out["dowlevel"] = [lvl14 * fac[h % 7] for h in range(H)]
    ses = _ses_level(y)
    out["ses"] = [ses] * H
    # SES hafta kuni ta'siridan tozalangan qatorda, keyin naqsh qaytariladi
    deseason = [v / (fac[(i - n) % 7] or 1.0) for i, v in enumerate(y)]
    sl = _ses_level(deseason)
    out["ses_dow"] = [sl * fac[h % 7] for h in range(H)]
    z = y[-56:]
    m = len(z)
    mx, my = (m - 1) / 2, _mean(z)
    sxx = sum((x - mx) ** 2 for x in range(m)) or 1
    b = sum((x - mx) * (v - my) for x, v in enumerate(z)) / sxx
    lvl = my + b * (m - 1 - mx)
    out["trend_damped"] = [max(0.0, (lvl + b * DAMP * (1 - DAMP ** (h + 1)) / (1 - DAMP)) * fac[h % 7]) for h in range(H)]
    return {k: [max(0.0, v) for v in vals] for k, vals in out.items()}


def _with_ens(paths: dict[str, list[float]], weights: dict[str, float] | None) -> dict[str, float]:
    """Model → oyna jami; ansambllar jamilar ustida."""
    tot = {k: sum(v) for k, v in paths.items()}
    vals = [tot[k] for k in BASE]
    tot["ens_median"] = _median(vals)
    if weights:
        tw = sum(weights.values())
        tot["ens_weighted"] = sum(tot[k] * w for k, w in weights.items()) / tw
    else:
        tot["ens_weighted"] = tot["ens_median"]
    return tot


def _weights(err: dict[str, float | None]) -> dict[str, float]:
    return {m: 1 / (e * e) for m, e in err.items() if m in BASE and e and e > 0}


def backtest(y: list[float], H: int) -> dict:
    """Rolling-origin: oxirgi LOOKBACK kunda har STEP kunda bitta nuqta. WAPE va nisbiy xatolar (haqiqiy/prognoz − 1)."""
    n = len(y)
    first = max(MIN_HISTORY, n - H - LOOKBACK[H])
    acc = {m: [0.0, 0.0, 0] for m in MODELS}
    rel = {m: [] for m in MODELS}
    seen = {m: [0.0, 0.0] for m in BASE}
    o = first
    while o <= n - H:
        paths = predict_days(y[:o], H)
        w = _weights({m: s[0] / s[1] for m, s in seen.items() if s[1]}) if any(s[1] for s in seen.values()) else None
        fc = _with_ens(paths, w)
        actual = sum(y[o:o + H])
        for m in MODELS:
            acc[m][0] += abs(actual - fc[m])
            acc[m][1] += actual
            acc[m][2] += 1
            if fc[m] > 0:
                rel[m].append(actual / fc[m] - 1)
            if m in BASE:
                seen[m][0] += abs(actual - fc[m])
                seen[m][1] += actual
        o += STEP[H]
    return {m: {"wape": (a[0] / a[1]) if a[1] else None, "n": a[2], "rel": rel[m]} for m, a in acc.items()}


def live_stats(rows: list[dict]) -> dict:
    """rows: {model, p50, actual} (tugagan oynalar) → model → {wape, n, rel, ratio}."""
    out: dict[str, dict] = {}
    for r in rows:
        if r.get("actual") is None:
            continue
        a = out.setdefault(r["model"], {"err": 0.0, "sum": 0.0, "n": 0, "rel": [], "ratios": []})
        a["err"] += abs(r["actual"] - r["p50"])
        a["sum"] += r["actual"]
        a["n"] += 1
        if r["p50"] > 0:
            a["rel"].append(r["actual"] / r["p50"] - 1)
            a["ratios"].append(r["actual"] / r["p50"])
    return {m: {"wape": (v["err"] / v["sum"]) if v["sum"] else None, "n": v["n"], "rel": v["rel"],
                "ratio": _median(v["ratios"]) if v["ratios"] else None} for m, v in out.items()}


def calibration(live: dict) -> float:
    """Yuborilgan markazni tuzatish: tanlangan modelning ("_raw") jonli haqiqiy/prognoz medianasi, yumshatilgan."""
    raw = live.get("_raw") or {}
    if not raw.get("ratio") or not raw.get("n"):
        return 1.0
    w = raw["n"] / (raw["n"] + 10)
    return min(CALIB_MAX, max(CALIB_MIN, 1 + w * (raw["ratio"] - 1)))


def _q(sorted_v: list[float], p: float) -> float:
    if not sorted_v:
        return 0.0
    return sorted_v[min(len(sorted_v) - 1, max(0, int(round(p * (len(sorted_v) - 1)))))]


def horizon_forecast(y: list[float], H: int, live_rows: list[dict]) -> dict:
    """Bitta oyna: reyting, tanlangan model, markaz (tuzatilgan), 80% oraliq, aniqlik."""
    bt = backtest(y, H)
    live = live_stats(live_rows)
    board = []
    for m in MODELS:
        b, lv = bt[m]["wape"], live.get(m) or {}
        wl = min(1.0, lv.get("n", 0) / LIVE_FULL) if lv.get("wape") is not None else 0.0
        if b is None and wl == 0:
            continue
        score = lv["wape"] if b is None else (1 - wl) * b + wl * (lv["wape"] if wl else 0)
        board.append({"model": m, "score": score, "bt_wape": b, "live_wape": lv.get("wape"), "live_n": lv.get("n", 0)})
    board.sort(key=lambda r: r["score"])
    paths = predict_days(y, H)
    fc = _with_ens(paths, _weights({r["model"]: r["score"] for r in board}))
    best = board[0]["model"] if board else "ens_median"
    raw = fc[best]
    k = calibration(live)
    p50 = raw * k
    rels = sorted(bt[best]["rel"] + (live.get(best) or {}).get("rel", []))
    sent = live.get("_sent") or {}
    # kun-ma-kun shakl hafta kuni modelidan (tanlangan model tekis bo'lishi mumkin), jami — p50
    shape = paths["dowlevel"]
    tot = sum(shape)
    path = [v * p50 / tot for v in shape] if tot else [p50 / H] * H
    return {"H": H, "best": best, "best_name": NAMES[best], "raw": raw, "calib": k, "p50": p50,
            "p10": max(0.0, p50 * (1 + _q(rels, .1))), "p90": max(p50, p50 * (1 + _q(rels, .9))),
            "forecasts": fc, "bt_wape": bt[best]["wape"], "bt_n": bt[best]["n"],
            "live_wape": sent.get("wape"), "live_n": sent.get("n", 0), "board": board[:3], "path": path}


def _q_level(vals: list[float], level: float) -> float:
    return _q(sorted(vals), level)


def _scale_need(p: float, lo_rel: float, hi_rel: float, actual: float) -> float:
    """Shu kunni qamrash uchun oraliqni (log masshtabda) necha marta cho'zish kerak — 0 = markazning o'zi yetadi."""
    la = math.log(max(actual, 1.0) / max(p, 1.0))
    dl, du = math.log(min(max(lo_rel, .05), .9999)), math.log(max(hi_rel, 1.0001))
    need = la / du if la > 0 else la / dl if la < 0 else 0.0
    return min(SCALE_MAX, need)


def horizon_report(y: list[float], S: dict, H: int, live_rows: list[dict], plan: list[float] | None = None) -> dict:
    """Bitta oyna: mavjud motor (horizon_forecast) + yangi motor (forecast_daily.walk), oxirgi EVAL ta tugagan kunda
    walk-forward → eng aniq markaz va haqiqiy 80% ga sozlangan oraliq."""
    import forecast_daily as fdm
    n = len(y)
    first = max(MIN_HISTORY, n - H - EVAL + 1)
    new_pts = fdm.walk(S, H, first=first, plan=plan) if n >= fdm.START + 10 else {}
    rows = []
    for o in range(first, n + 1):
        r = horizon_forecast(y[:o], H, live_rows if o == n else [])
        lo_rel = r["p10"] / r["p50"] if r["p50"] else 1.0
        hi_rel = r["p90"] / r["p50"] if r["p50"] else 1.0
        new = (new_pts.get(o) or {}).get("p50")
        rows.append({"o": o, "old": r["p50"], "new": new, "lo_rel": lo_rel, "hi_rel": hi_rel,
                     "actual": sum(y[o:o + H]) if o + H <= n else None, "res": r if o == n else None})
    cur, hist = rows[-1], [r for r in rows if r["actual"] is not None]

    def center(r, c):
        if c == "old" or r["new"] is None:
            return r["old"]
        return r["new"] if c == "new" else (r["old"] + r["new"]) / 2

    # markaz: oxirgi EVAL ta tugagan kun xatosi (yaqinlari og'irroq) — eng kichigi
    score = {}
    for c in CENTERS:
        if c != "old" and any(r["new"] is None for r in hist):
            continue
        ws = [0.5 ** ((n - r["o"]) / SEL_HALF_LIFE) for r in hist]
        tot = sum(w * r["actual"] for w, r in zip(ws, hist))
        if tot > 0:
            score[c] = sum(w * abs(r["actual"] - center(r, c)) for w, r in zip(ws, hist)) / tot
    chosen = min(score, key=score.get) if score else "old"
    for r in hist:
        r["p"] = center(r, chosen)
        r["need"] = _scale_need(r["p"], r["lo_rel"], r["hi_rel"], r["actual"])

    def scale_at(o):
        if H > CAL_MAX_H:
            return 1.0          # uzun oyna: mustaqil tekshiruv nuqtasi kam — kenglik sozlanmaydi (mavjud oraliq)
        prev = [r["need"] for r in hist if r["o"] + H <= o][-EVAL:]
        if len(prev) < 15:
            return None
        # H kunlik oynalar bir-birini qoplaydi: mustaqil tekshiruvlar soni ~ n ÷ (H/2) — konformal daraja shunga ko'ra
        n_eff = max(1.0, len(prev) / max(1.0, H / 2))
        return _q_level(prev, min(1.0, math.ceil((n_eff + 1) * TARGET) / n_eff))

    # walk-forward tekshiruv: tanlangan markaz xatosi va sozlangan oraliq qamrovi
    cov, wid = [], []
    for r in hist:
        c = scale_at(r["o"])
        if c is None:
            continue
        lo = r["p"] * math.exp(c * math.log(min(max(r["lo_rel"], .05), .9999)))
        hi = r["p"] * math.exp(c * math.log(max(r["hi_rel"], 1.0001)))
        cov.append(1 if lo <= r["actual"] <= hi else 0)
        wid.append((hi - lo) / max(r["p"], 1.0))
    tot = sum(r["actual"] for r in hist) or 1.0
    res = cur["res"]
    p50 = center(cur, chosen)
    c = scale_at(n + H)            # bugungi oraliq — hozirgacha tugagan hamma kunlar bo'yicha
    if c is None:
        p10, p90 = p50 * cur["lo_rel"], p50 * cur["hi_rel"]
    else:
        p10 = p50 * math.exp(c * math.log(min(max(cur["lo_rel"], .05), .9999)))
        p90 = p50 * math.exp(c * math.log(max(cur["hi_rel"], 1.0001)))
    sent = (live_stats(live_rows).get("_sent") or {})
    if res.get("path") and res.get("p50"):
        res = {**res, "path": [v * p50 / res["p50"] for v in res["path"]]}
    return {**res, "p50": p50, "p10": max(0.0, min(p10, p50)), "p90": max(p90, p50), "old_p50": cur["old"],
            "new_p50": cur["new"], "center": chosen, "center_name": CENTERS[chosen], "center_scores": score, "scale": c,
            "wf_wape": sum(abs(r["actual"] - r["p"]) for r in hist) / tot if hist else None, "wf_n": len(hist),
            "wf_coverage": (sum(cov) / len(cov)) if cov else None, "wf_width": _q(sorted(wid), .5) if wid else None,
            "live_wape": sent.get("wape"), "live_n": sent.get("n", 0)}


def build(days: list[dict], today: date, live: dict[int, list[dict]], plan: list[float] | None = None) -> dict:
    """days — uzluksiz kunlik qator (series_days; «promo» — o'sha kungi aksiya darajasi); tarix — kechagacha.
    live — H → tugagan oynalar. plan — bugundan boshlab har kunning rejadagi aksiya darajasi (promo_plan)."""
    import forecast_daily as fdm
    import forecast_split
    hist = {d["day"]: d for d in days if d["day"] < today}
    if not hist:
        return {"ready": False, "days": 0}
    full = forecast_split.series_days(hist, min(hist), today - timedelta(days=1))   # sotuvsiz kunlar (kecha ham) — 0
    y = [float(d["value"]) for d in full]
    if len(y) < MIN_HISTORY + 7:
        return {"ready": False, "days": len(y)}
    S = fdm.series(full)
    out = {"ready": True, "today": today.isoformat(), "yesterday": y[-1], "horizons": {}}
    for key, H in HORIZONS:
        r = horizon_report(y, S, H, live.get(H) or [], plan)
        r["start"], r["end"] = today.isoformat(), (today + timedelta(days=H - 1)).isoformat()
        r["past"] = sum(y[-H:]) if len(y) >= H else None          # o'tgan xuddi shuncha kun
        try:
            # mukammal model ham undan pastga tushmaydi; 3 oyda u faqat tasodifiy shovqin — yo'nalish noaniqligi
            # hisobga kirmaydi, shuning uchun ko'rsatilmaydi (adashtirmasin)
            r["floor"] = fdm.noise_floor(S, H) if H <= 30 else None
        except Exception:
            r["floor"] = None
        out["horizons"][key] = r
    return out


# ───────────────────────── xabar ─────────────────────────

def _mln(v: float) -> str:
    """3 100 000 → "3,1 mln"; 3 000 000 → "3 mln"; 285 000 000 → "285 mln"; 850 000 → "850 ming"."""
    v = float(v or 0)
    if v >= 1e6:
        x = v / 1e6
        s = f"{x:.1f}" if x < 100 else f"{x:.0f}"
        if s.endswith(".0"):
            s = s[:-2]
        return s.replace(".", ",") + " mln"
    return f"{round(v / 1000):.0f} ming"


def _pct(a: float, b: float) -> str:
    if not b:
        return ""
    d = (a / b - 1) * 100
    return f"{'+' if d >= 0 else '−'}{abs(d):.0f}%"


def _dm(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x:%d.%m}"


LABEL = {"today": "📅 Bugun", "d3": "🗓 3 kun", "d7": "📆 7 kun", "d30": "🗓 30 kun", "d90": "📊 3 oy"}
MAX_ADVICE, MAX_FIXES = 6, 7


def _esc(v) -> str:
    return html.escape(str(v or ""), quote=False)


def advice(rep: dict, di: dict | None = None, yesterday_sent: float | None = None) -> list[str]:
    """🧭 Nimaga e'tibor berish kerak: prognozning o'zidan + Boshqaruv markazining xavf/imkoniyatlaridan."""
    out: list[str] = []
    if rep.get("ready"):
        h = rep["horizons"]
        d7 = h["d7"]
        if d7.get("past"):
            ch = d7["p50"] / d7["past"] - 1
            if ch <= -0.10:
                out.append(f"📉 Keyingi 7 kun o'tgan haftadan ~{abs(ch) * 100:.0f}% kam kutilmoqda — kanal posti, aksiya "
                           "yoki doimiy mijozlarga eslatma bilan qo'llab-quvvatlash kerak.")
            elif ch >= 0.10:
                out.append(f"📈 Keyingi 7 kun o'tgan haftadan ~{ch * 100:.0f}% ko'p kutilmoqda — ko'p sotiladigan "
                           "mahsulotlar qoldig'ini oldindan tekshiring.")
        path = d7.get("path") or []
        if len(path) == 7 and max(path) > 0:
            start = date.fromisoformat(d7["start"])
            hi = max(range(7), key=lambda i: path[i])
            lo = min(range(7), key=lambda i: path[i])
            if path[hi] > path[lo] * 1.25:
                out.append(f"🗓 Haftaning eng kuchli kuni — {WEEKDAYS[(start + timedelta(days=hi)).weekday()]} "
                           f"(~{_mln(path[hi])}), eng sust — {WEEKDAYS[(start + timedelta(days=lo)).weekday()]} "
                           f"(~{_mln(path[lo])}). Post va reklamani sust kunga yoki uning arafasiga qo'ying.")
        if yesterday_sent:
            dev = rep["yesterday"] / yesterday_sent - 1
            if dev <= -0.4:
                out.append(f"⚠️ Kecha prognozdan {_pct(rep['yesterday'], yesterday_sent)} kam sotildi — bot va sayt "
                           "ishladimi, buyurtma qolib ketmadimi, tekshiring.")
            elif dev >= 0.4:
                out.append(f"💡 Kecha prognozdan {_pct(rep['yesterday'], yesterday_sent)} ko'p sotildi — nima ishladi "
                           "(post, bloger, ulgurji)? Aniqlab, takrorlang.")
    rk = (di or {}).get("risks") or {}
    skip_stock = bool(rep.get("stock_lines"))       # zaxira o'z blokida — bu yerda takrorlanmaydi
    for r in [x for x in rk.get("risks") or [] if x.get("priority") != "past"
              and not (skip_stock and str(x.get("key") or "").startswith("stock:"))][:3]:
        out.append(f"⚠️ {_esc(r.get('title'))} — {_esc(r.get('action'))}")
    for r in (rk.get("opportunities") or [])[:1]:
        out.append(f"💡 {_esc(r.get('title'))} — {_esc(r.get('action'))}")
    return out[:MAX_ADVICE]


def _nonzero(detail: str) -> bool:
    return any(int(n) > 0 for n in re.findall(r"(\d+) ta", detail or ""))


def fixes(rep: dict, di: dict | None = None, gaps: dict | None = None) -> list[str]:
    """🛠 Tuzatish kerak: ma'lumot xatolari (decision_intel.quality), chala buyurtmalar (order_gaps), prognozning o'zi."""
    out: list[str] = []
    q = (di or {}).get("quality") or {}
    comps = {c.get("key"): c for c in q.get("components") or []}
    for key in ("valid", "unique", "ref"):
        c = comps.get(key) or {}
        ex = c.get("examples") or []
        if ex:
            out.append(f"🛠 {_esc(c.get('detail'))} ({', '.join('#' + str(i) for i in ex[:5])})")
    c = comps.get("consistent") or {}
    if _nonzero(c.get("detail")):
        out.append(f"🛠 {_esc(c['detail'])}")
    for issue in (comps.get("complete") or {}).get("issues") or []:
        out.append(f"🛠 {_esc(issue)}")
    mc = q.get("missing_cost_share") or 0
    if mc >= 0.02:
        out.append(f"🛠 Sotuvning {mc * 100:.0f}% ida tannarx yo'q — foyda va marja noto'g'ri chiqadi. "
                   "Mahsulotlarga tannarx yozing.")
    c = comps.get("fresh") or {}
    if c and c.get("score", 100) < 70:
        out.append(f"🛠 Ma'lumot eskirgan: {_esc(c.get('detail'))}")
    cnt = (gaps or {}).get("counts") or {}
    if cnt.get("orders"):
        out.append(f"🧩 {cnt['orders']} ta buyurtmada ma'lumot yetishmaydi (telefon, manzil yoki chek) — /chala")
    if cnt.get("cheques"):
        out.append(f"🧾 {cnt['cheques']} ta karta to'lovida chek kutilmoqda — /chala")
    if rep.get("ready"):
        for key, _ in HORIZONS:
            r = rep["horizons"][key]
            name = LABEL[key].split(" ", 1)[1].lower()
            if r.get("live_n", 0) >= 5 and (r.get("live_wape") or 0) > 0.35:
                out.append(f"📐 {name} prognozi xatosi katta (±{r['live_wape'] * 100:.0f}%) — kutilmagan ulgurji, "
                           "aksiya yoki bot uzilishi bo'lganmi? Shunday kunlar prognozni buzadi.")
            if r.get("calib") in (CALIB_MIN, CALIB_MAX):
                side = "ko'p" if r["calib"] == CALIB_MIN else "kam"
                out.append(f"📐 {name} prognozi doim {side} aytmoqda — tuzatma chegarasida; sotuvda katta o'zgarish "
                           "bo'lgan, model moslashmoqda.")
    return out[:MAX_FIXES]


def text(rep: dict, yesterday_sent: float | None = None, advice_lines: list[str] | None = None,
         fix_lines: list[str] | None = None) -> str:
    if not rep.get("ready"):
        return f"📈 Prognoz uchun hali kunlik tarix yetarli emas ({rep.get('days', 0)} kun)."
    t = date.fromisoformat(rep["today"])
    h = rep["horizons"]
    lines = [f"📈 <b>Prognoz — {t:%d.%m}, {WEEKDAYS[t.weekday()]}</b>", ""]
    y = rep["yesterday"]
    yd = t - timedelta(days=1)
    line = f"Kecha ({yd:%d.%m}): <b>{_mln(y)}</b> sotildi"
    if yesterday_sent:
        line += f" · prognoz {_mln(yesterday_sent)} edi ({_pct(y, yesterday_sent)})"
    lines += [line, ""]
    label = LABEL
    for key, _ in HORIZONS:
        r = h[key]
        when = "" if key == "today" else f" ({_dm(r['start'])}–{_dm(r['end'])})"
        s = f"{label[key]}{when}: <b>~{_mln(r['p50'])}</b> ({_mln(r['p10'])}–{_mln(r['p90'])})"
        if key != "today" and r.get("past"):
            s += f" · o'tgan {r['H']} kunga {_pct(r['p50'], r['past'])}"
        if r["H"] > CAL_MAX_H and (r.get("wf_wape") or 0) >= .4:
            s += " · <i>taxminiy</i>"          # uzun oyna: tarix qisqa, xato katta — yo'nalish sifatida
        lines.append(s)
    acc, cov = [], []
    for key, _ in HORIZONS:
        r = h[key]
        name = label[key].split(" ", 1)[1].lower()
        fl = f" / ~{r['floor'] * 100:.0f}%" if r.get("floor") is not None else ""
        if r.get("live_wape") is not None and r.get("live_n", 0) >= 5:
            acc.append(f"{name} ±{r['live_wape'] * 100:.0f}%{fl} (jonli, {r['live_n']} ta)")
        elif r.get("wf_wape") is not None:
            acc.append(f"{name} ±{r['wf_wape'] * 100:.0f}%{fl}")
        elif r.get("bt_wape") is not None:
            acc.append(f"{name} ±{r['bt_wape'] * 100:.0f}%{fl} (tarixda)")
        if r.get("wf_coverage") is not None and r["H"] <= CAL_MAX_H:
            cov.append(r["wf_coverage"])
    lines += ["", "🎯 O'rtacha xato / tabiiy chegara: " + " · ".join(acc),
              "<i>Tabiiy chegara — eng mukammal model ham undan pastga tusha olmaydi (kunlik buyurtmalar soni va chek "
              "tasodifi); kuniga buyurtma ko'paygan sari pasayadi.</i>"]
    if cov:
        lines.append(f"Oraliq to'g'riligi (bugun–7 kun): {min(cov) * 100:.0f}–{max(cov) * 100:.0f}% (maqsad 80%)")
    if rep.get("stock_lines"):
        lines += ["", "📦 <b>Zaxira — buyurtma berish kerak</b>"] + rep["stock_lines"]
    if advice_lines:
        lines += ["", "🧭 <b>Nimaga e'tibor berish kerak</b>"] + [f"• {a}" for a in advice_lines]
    if fix_lines:
        lines += ["", "🛠 <b>Tuzatish kerak</b>"] + [f"• {f}" for f in fix_lines]
    lines += ["", "<i>Qavsda — 80% ehtimol bilan oraliq. Har kuni butun avvalgi natijalar bilan solishtirib, eng aniq "
              "markaz tanlanadi va oraliq kengligi haqiqiy 80% ga sozlanadi.</i>"]
    body = "\n".join(lines)
    while len(body) > 4000 and (fix_lines or advice_lines):     # Telegram 4096 chegarasi
        if fix_lines:
            fix_lines = fix_lines[:-1]
        else:
            advice_lines = advice_lines[:-1]
        return text(rep, yesterday_sent, advice_lines, fix_lines)
    return body


# ───────────────────────── baza ─────────────────────────

async def ensure_tables(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS forecast_horizon_snapshots (
            made_on DATE NOT NULL,
            horizon INTEGER NOT NULL,
            model TEXT NOT NULL,
            window_start DATE NOT NULL,
            p50 DOUBLE PRECISION NOT NULL,
            PRIMARY KEY (made_on, horizon, model)
        )""")


async def _days(conn) -> list[dict]:
    """Kunlik qator + har kunning aksiya darajasi (chegirma ulushi ÷ 0.1, ≤ 1.5 — haftalik modeldagi bilan bir xil)."""
    import database
    import forecast_3d
    import forecast_data
    days = await forecast_3d._days(conn)
    try:
        tz = timedelta(hours=database.DISPLAY_TZ_OFFSET_HOURS)
        orders = await conn.fetch(
            f"""SELECT created_at, items FROM orders
                 WHERE {database.SALE_SQL} AND COALESCE(source, '') NOT IN ('test', 'b2b') AND created_at IS NOT NULL""")
        stats, _ = forecast_data.order_week_stats([dict(o) for o in orders], lambda ts: (ts + tz).date())
        for d in days:
            r = stats.get(d["day"])
            d["promo"] = min(1.5, (r["disc"] / r["gross"]) / 0.1) if r and r["gross"] else 0.0
    except Exception:
        logger.warning("forecast report: daily discounts unavailable", exc_info=True)
    return days


async def _plan(conn, today: date, n: int = 90) -> list[float]:
    """Bugundan boshlab n kun: rejadagi aksiya darajasi (promo_plan)."""
    import promo_plan
    try:
        plan = await promo_plan.list_plan(conn, today)
    except Exception:
        logger.warning("forecast report: promo plan unavailable", exc_info=True)
        return []
    return [promo_plan.day_units(plan, today + timedelta(days=i)) for i in range(n)]


def _today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=5)).date()


async def _live(conn, days: list[dict], today: date) -> dict[int, list[dict]]:
    by_day = {d["day"]: float(d["value"]) for d in days}
    out: dict[int, list[dict]] = {}
    for r in await conn.fetch("SELECT horizon, model, window_start, p50 FROM forecast_horizon_snapshots"):
        H, ws = int(r["horizon"]), r["window_start"]
        if ws + timedelta(days=H - 1) >= today:
            continue                                   # oyna hali tugamagan
        actual = sum(by_day.get(ws + timedelta(days=i), 0.0) for i in range(H))
        out.setdefault(H, []).append({"model": r["model"], "p50": float(r["p50"]), "actual": actual})
    return out


async def _store(conn, rep: dict, today: date) -> None:
    for _, r in rep["horizons"].items():
        rows = [(m, v) for m, v in r["forecasts"].items()] + [("_raw", r["raw"]), ("_sent", r["p50"]),
                                                               ("_p10", r["p10"]), ("_p90", r["p90"])]
        if r.get("new_p50") is not None:
            rows.append(("_new", r["new_p50"]))
        for m, v in rows:
            await conn.execute(
                """INSERT INTO forecast_horizon_snapshots (made_on, horizon, model, window_start, p50)
                   VALUES ($1, $2, $3, $4, $5) ON CONFLICT (made_on, horizon, model) DO NOTHING""",
                today, r["H"], m, today, float(v))


_CACHE: dict = {}


async def make(store: bool = False, today: date | None = None) -> tuple[dict, str]:
    """(hisobot, xabar matni). store=True — bugungi prognozlar keyingi tekshiruv uchun saqlanadi.
    Hisob og'ir (har ufqda oxirgi EVAL kun walk-forward) — bir kunda bir marta, keyin keshdan."""
    import database
    today = today or _today()
    if not store and _CACHE.get("day") == today:
        return _CACHE["rep"], _CACHE["text"]
    async with database.pool.acquire() as conn:
        await ensure_tables(conn)
        days = await _days(conn)
        plan = await _plan(conn, today)
        live = await _live(conn, days, today)
        y_sent = await conn.fetchval(
            "SELECT p50 FROM forecast_horizon_snapshots WHERE made_on = $1 AND horizon = 1 AND model = '_sent'",
            today - timedelta(days=1))
    rep = await asyncio.to_thread(build, days, today, live, plan)
    if store and rep.get("ready"):
        async with database.pool.acquire() as conn:
            await _store(conn, rep, today)
    y_sent = float(y_sent) if y_sent else None
    di, gaps = await _context()
    if rep.get("ready") and di:
        try:    # 📦 Zaxira — prognozga asoslangan buyurtma tavsiyasi (decision_intel, 2026-12-12)
            import decision_intel
            rep["stock_lines"] = decision_intel.stock_alert_lines(di.get("inventory") or {})
        except Exception:
            logger.warning("forecast report: stock block failed", exc_info=True)
    body = text(rep, y_sent, advice(rep, di, y_sent), fixes(rep, di, gaps))
    if rep.get("ready"):
        _CACHE.update(day=today, rep=rep, text=body)
    return rep, body


async def _context() -> tuple[dict | None, dict | None]:
    """Boshqaruv markazi (xavf, imkoniyat, ma'lumot sifati) va chala buyurtmalar — biri yiqilsa ham prognoz ketadi."""
    di = gaps = None
    try:
        import decision_intel
        di = await asyncio.wait_for(decision_intel.run(), 180)
    except Exception:
        logger.warning("forecast report: decision_intel unavailable", exc_info=True)
    try:
        import order_gaps
        gaps = await asyncio.wait_for(order_gaps.report(), 60)
    except Exception:
        logger.warning("forecast report: order_gaps unavailable", exc_info=True)
    return di, gaps


async def _ever_sent() -> bool:
    """Saqlangan prognoz bormi — yo'q bo'lsa, birinchi xabar 08:00 ni kutmaydi (egasi: "birinchisini hoziroq yubor")."""
    import database
    async with database.pool.acquire() as conn:
        await ensure_tables(conn)
        return bool(await conn.fetchval("SELECT EXISTS (SELECT 1 FROM forecast_horizon_snapshots)"))


async def send(bot, chat_ids, body: str, silent: bool = False) -> int:
    """silent — tunda ovozsiz (bildirishnoma tovushsiz keladi)."""
    sent = 0
    for chat_id in chat_ids:
        try:
            await bot.send_message(chat_id, body, parse_mode="HTML", disable_web_page_preview=True,
                                   disable_notification=silent)
            sent += 1
        except Exception as exc:
            logger.warning("forecast report to %s failed: %s", chat_id, exc)
        await asyncio.sleep(0.05)
    return sent


async def scheduler_loop(bot) -> None:
    """Har kuni 08:00 (Toshkent) — kuniga bir marta (qayta ishga tushsa ham)."""
    import database
    from config import ADMIN_IDS
    await asyncio.sleep(240)
    while True:
        try:
            now = datetime.now(timezone.utc) + timedelta(hours=5)
            key = f"forecast_report_{now:%Y-%m-%d}"
            due = (now.hour, now.minute) >= SEND_AT or not await _ever_sent()   # birinchisi — deploy'dan so'ng darhol
            if due and await database.claim_release_notes(key):
                try:
                    _, body = await make(store=True, today=now.date())
                except Exception:
                    await database.release_release_notes(key)     # hisob yiqilsa — 10 daqiqadan keyin qayta
                    raise
                n = await send(bot, list(ADMIN_IDS), body, silent=not 8 <= now.hour < 22)
                logger.info("forecast report sent to %d admin(s)", n)
        except Exception:
            logger.exception("forecast report tick failed")
        await asyncio.sleep(600)


@router.message(Command("kunlik_prognoz"))
async def cmd_report(message: Message):
    """Hozirgi prognozni faqat so'raganga (saqlamaydi — kunlik 08:00 dagisi saqlanadi)."""
    from config import ADMIN_IDS
    if message.from_user.id not in ADMIN_IDS or message.chat.type != "private":
        return
    try:
        _, body = await make(store=False)
    except Exception:
        logger.exception("forecast report on demand failed")
        await message.answer("⚠️ Prognozni hisoblab bo'lmadi, keyinroq urinib ko'ring.")
        return
    await message.answer(body, parse_mode="HTML", disable_web_page_preview=True)
