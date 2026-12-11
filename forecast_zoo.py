"""
🏆 Modellar to'plami va reytingi (owner, 2026-12-06: "mavjud va mavjud bo'lmagan barcha prognoz qilish
modellaridan foydalanishimiz kerak kamida 10 xilidan, keyin ularni umumlashtirib va har birini alohida
natijalarini ham saqlab qaysi model yaxshi ishlayapti shuni ham kuzatib yaxshilab borishimiz kerak").

14 ta alohida model (hammasi log-sotuvda, kutubxonasiz — prod'da numpy yo'q) + 2 ta ansambl:
  naive        oxirgi hafta
  mean4/mean8  oxirgi 4 / 8 hafta o'rtachasi
  median8      oxirgi 8 hafta medianasi
  drift        butun tarix bo'yicha o'rtacha o'sish
  drift8       oxirgi 8 hafta bo'yicha o'sish
  ses          eksponensial tekislash (daraja)
  holt         Holt, so'nuvchi trend (alpha, beta, phi — eng kichik xato bo'yicha)
  theta        Theta usuli (SES + chiziqli trendning yarmi) — M3 musobaqasi g'olibi
  ar2          o'sishlar bo'yicha AR(2)
  lin12        oxirgi 12 hafta chiziqli regressiyasi, so'nuvchi
  regA         asosiy regressiya (trend, aksiya, Ramazon, AR(1) qoldiq)
  regA_drv     regressiya + isbotlangan drayverlar
  production   hozirgi asosiy prognoz (A va B aralashmasi, prognoz.js bilan bir xil)
  ens_median   alohida modellar medianasi
  regA_all     regressiya + sinalgan HAMMA drayverlar; drv_<kalit> — har drayver alohida (egasi 06.12: "overfitting
               bo'lsa ham test uchun ularni chiqarib tashlama ... vaqt bilan analiz qilib kamaytirib boramiz")
  ens_weighted HAMMA model, og'irlik = 1 / xato² — hech biri chiqarilmaydi (og'irliklar faqat o'sha paytgacha ma'lum
               xatolardan — backtest kelajakni ko'rmaydi)
  ens_top3     xatosi eng kichik 3 model, og'irlik 1 / xato² (11.12: yakka model emas, kichik ansambl barqarorroq)

Har kuni (forecast_engine.daily_run): rolling-origin backtest (12 nuqta × 1–4 hafta) har model uchun,
har model prognozi forecast_model_snapshots ga alohida yoziladi, hafta tugaganda jonli xatosi
hisoblanadi; reyting = backtest va jonli xatoning aralashmasi (jonli nuqta ko'paygan sari jonli
ustunroq). Eng yaxshi model asosiy prognozdan kamida 3% yaxshi bo'lsa, asosiy prognoz markazi
o'shanga suriladi (zoo_shift, ±30% gacha) — noaniqlik oralig'i asosiy simulyatsiyadan qoladi.
Yakka model faqat eng yaxshi ansambldan kamida 5% (SINGLE_EDGE) yaxshi bo'lsagina tanlanadi: 11.12 auditida
AR(2) birinchi o'rinda edi va o'sishni portlovchi davom ettirib markazni +30% chegaragacha surardi.
"""
from __future__ import annotations

import json
import logging
import math

logger = logging.getLogger(__name__)

NAMES = {"naive": "Oddiy (oxirgi hafta)", "mean4": "4 hafta o'rtachasi", "mean8": "8 hafta o'rtachasi",
         "median8": "8 hafta medianasi", "drift": "O'rtacha o'sish (drift)", "drift8": "Oxirgi 8 hafta o'sishi",
         "ses": "Eksponensial tekislash (SES)", "holt": "Holt, so'nuvchi trend", "theta": "Theta usuli",
         "ar2": "AR(2), o'sishlar bo'yicha", "lin12": "12 hafta chiziqli, so'nuvchi", "regA": "Regressiya (trend, aksiya, Ramazon)",
         "regA_drv": "Regressiya + drayverlar", "production": "Hozirgi asosiy prognoz (A+B)",
         "ens_median": "Ansambl: mediana", "ens_weighted": "Ansambl: hamma model, og'irligi 1/xato²",
         "ens_top3": "Ansambl: eng aniq 3 model, og'irligi 1/xato²",
         "regA_all": "Regressiya + hamma drayverlar",
         "split_ses": "Bo'laklar: buyurtmalar soni (SES) × chek + katta", "split_holt": "Bo'laklar: buyurtmalar soni (Holt) × chek + katta",
         "split_mean4": "Bo'laklar: buyurtmalar soni (4 hafta) × chek + katta"}
BASE = ["naive", "mean4", "mean8", "median8", "drift", "drift8", "ses", "holt", "theta", "ar2", "lin12", "regA", "regA_drv", "production"]
ENS = ["ens_median", "ens_weighted", "ens_top3"]
SWITCH = 0.97
SINGLE_EDGE = 0.95
MAX_SHIFT = 0.3


# ───────────────────────── alohida modellar (log qiymatlar) ─────────────────────────

def _mean(v):
    return sum(v) / len(v)


def _lin(y):
    n = len(y)
    xs = list(range(n))
    mx, my = _mean(xs), _mean(y)
    sxx = sum((x - mx) ** 2 for x in xs) or 1
    b = sum((x - mx) * (v - my) for x, v in zip(xs, y)) / sxx
    return my - b * mx, b


def _ses(y):
    best = None
    a = .05
    while a < .96:
        L, sse = y[0], 0.0
        for v in y[1:]:
            e = v - L
            sse += e * e
            L += a * e
        if best is None or sse < best[2]:
            best = (a, L, sse)
        a += .05
    return best[0], best[1]


def m_naive(y, H):
    return [y[-1]] * H


def m_mean(k):
    def f(y, H):
        return [math.log(_mean([math.exp(v) for v in y[-k:]]))] * H
    return f


def m_median8(y, H):
    s = sorted(y[-8:])
    m = len(s) // 2
    v = s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2
    return [v] * H


def m_drift(window=None):
    def f(y, H):
        z = y if window is None else y[-window:]
        slope = (z[-1] - z[0]) / max(1, len(z) - 1)
        return [y[-1] + slope * h for h in range(1, H + 1)]
    return f


def m_ses(y, H):
    return [_ses(y)[1]] * H


def m_holt(y, H):
    best = None
    for a in (.1, .2, .3, .5, .7, .9):
        for b in (.05, .1, .2, .3):
            for phi in (.8, .9, .98):
                L, T, sse = y[0], (y[1] - y[0]) if len(y) > 1 else 0, 0.0
                for v in y[1:]:
                    f = L + phi * T
                    e = v - f
                    sse += e * e
                    Ln = f + a * e
                    T = phi * T + b * (Ln - L - phi * T)
                    L = Ln
                if best is None or sse < best[0]:
                    best = (sse, L, T, phi)
    _, L, T, phi = best
    out, acc = [], 0.0
    for h in range(1, H + 1):
        acc += phi ** h
        out.append(L + acc * T)
    return out


def m_theta(y, H):
    a, level = _ses(y)
    _, b0 = _lin(y)
    n = len(y)
    return [level + 0.5 * b0 * (h - 1 + 1 / a - ((1 - a) ** n) / a) for h in range(1, H + 1)]


def m_ar2(y, H):
    d = [y[i] - y[i - 1] for i in range(1, len(y))]
    if len(d) < 6:
        return m_naive(y, H)
    rows = [(1.0, d[i - 1], d[i - 2], d[i]) for i in range(2, len(d))]
    # 3×3 normal equations with a tiny ridge
    import forecast_engine as fe
    A = [[0.0] * 3 for _ in range(3)]
    bvec = [0.0] * 3
    for c0, c1, c2, t in rows:
        x = (c0, c1, c2)
        for i in range(3):
            bvec[i] += x[i] * t
            for j in range(3):
                A[i][j] += x[i] * x[j]
    for i in (1, 2):
        A[i][i] += 0.1
    inv = fe.invert(A)
    beta = [sum(inv[i][j] * bvec[j] for j in range(3)) for i in range(3)]
    d1, d2, last, out = d[-1], d[-2], y[-1], []
    for _ in range(H):
        nd = max(-0.5, min(0.5, beta[0] + beta[1] * d1 + beta[2] * d2))
        last += nd
        out.append(last)
        d1, d2 = nd, d1
    return out


def m_lin12(y, H):
    z = y[-12:]
    a, b = _lin(z)
    n, out, acc = len(z), [], 0.0
    for h in range(1, H + 1):
        acc += .95 ** h
        out.append(a + b * (n - 1) + b * acc)
    return out


SIMPLE = {"naive": m_naive, "mean4": m_mean(4), "mean8": m_mean(8), "median8": m_median8, "drift": m_drift(),
          "drift8": m_drift(8), "ses": m_ses, "holt": m_holt, "theta": m_theta, "ar2": m_ar2, "lin12": m_lin12}


def forecasts(S, cfg, fut, sel_ex, sig, wA=.5, cands=None, known=math.inf, split=None) -> dict[str, list[float]]:
    """Har bir alohida modelning log prognozi (fut uzunligida). fut — forecast_engine.future yoki backtest haftalari.
    cands — sinalgan barcha drayverlar: egasi (06.12) "overfitting bo'lsa ham test uchun ularni chiqarib tashlama" —
    har biri alohida model ("drv_<kalit>") va hammasi birga ("regA_all") bo'lib reytingda kuzatiladi."""
    import forecast_engine as fe
    y = [math.log(p["v"]) for p in S]
    H = len(fut)
    out = {k: f(y, H) for k, f in SIMPLE.items()}
    cands = list(cands or [])
    if cands:  # kelajak haftalar uchun hamma drayver qiymati (asosiy prognoz faqat tanlanganlarini hisoblaydi)
        fut = [{**w, "x": {**fe.fut_x(S, w["t"], cands, sig, known), **(w.get("x") or {})}} for w in fut]
    f0 = fe.fits(S, cfg, [])
    c0 = fe.centres(f0, [{**w, "x": {}} for w in fut])
    out["regA"] = [c["a"] + c["p"] for c in c0]
    if sel_ex:
        f1 = fe.fits(S, cfg, sel_ex)
        c1 = fe.centres(f1, fut)
        out["regA_drv"] = [c["a"] + c["p"] for c in c1]
    else:
        out["regA_drv"] = list(out["regA"])
        c1 = c0
    out["production"] = [wA * c["a"] + (1 - wA) * c["b"] + c["p"] for c in c1]
    if split:  # 🧩 chakana soni × o'rtacha chek + katta buyurtmalar (forecast_split.py)
        import forecast_split
        for m in ("ses", "holt", "mean4"):
            sf = forecast_split.split_forecast(S, split, H, m)
            if sf is not None:
                out["split_" + m] = sf
    if cands:
        fa = fe.fits(S, cfg, cands)
        out["regA_all"] = [c["a"] + c["p"] for c in fe.centres(fa, fut)]
        for k in cands:
            fk = fe.fits(S, cfg, [k])
            out["drv_" + k] = [c["a"] + c["p"] for c in fe.centres(fk, fut)]
    return out


def name_of(m: str) -> str:
    if m in NAMES:
        return NAMES[m]
    if m.startswith("drv_"):
        import forecast_summary
        return "Regressiya + " + forecast_summary.DRV_UZ.get(m[4:], m[4:]).lower()
    return m


def singles(fc: dict) -> list[str]:
    return [k for k in fc if k not in ENS]


def _ens(fc: dict, weights: dict | None) -> dict:
    H = len(next(iter(fc.values())))
    med, wtd, keys = [], [], singles(fc)
    for h in range(H):
        vals = sorted(fc[k][h] for k in keys)
        m = len(vals) // 2
        med.append(vals[m] if len(vals) % 2 else (vals[m - 1] + vals[m]) / 2)
        if weights:
            tw = sum(weights.values())
            wtd.append(sum(w * fc[k][h] for k, w in weights.items() if k in fc) / tw)
        else:
            wtd.append(med[-1])
    top = dict(sorted(((k, w) for k, w in (weights or {}).items() if k in fc), key=lambda kv: -kv[1])[:3])
    top3 = [sum(w * fc[k][h] for k, w in top.items()) / sum(top.values()) for h in range(H)] if top else list(med)
    return {"ens_median": med, "ens_weighted": wtd, "ens_top3": top3}


def top_weights(err: dict[str, float], k: int | None = None) -> dict[str, float]:
    """Og'irlik = 1 / xato². Hech bir model chiqarib tashlanmaydi (egasi 06.12) — yomoni og'irligi o'z-o'zidan kichik."""
    good = sorted((v, m) for m, v in err.items() if m not in ENS and v is not None and v > 0)
    if k:
        good = good[:k]
    return {m: 1 / (v * v) for v, m in good}


# ───────────────────────── backtest ─────────────────────────

def backtest(S, cfg, sel_ex, sig, wA=.5, cands=None, split=None) -> dict:
    """Har model uchun rolling-origin: 1..hB hafta oldinga APE; ansambl og'irligi faqat oldingi nuqtalardan."""
    import forecast_engine as fe
    M = cfg["model"]
    hB, n = M["backtest_horizon"], len(S)
    first = max(M["min_train_weeks"], n - hB - M["backtest_origins"] + 1)
    models = None
    ape: dict[str, list] = {}
    byh: dict[str, list] = {}
    seen: dict[str, list[float]] = {}
    for o in range(first, n - hB + 1):
        tr, te = S[:o], S[o:o + hB]
        known = tr[-1]["t"] + 7 * fe.DAY
        fut = [{"t": p["t"], "week": p["week"], "ram": p["ram"], "promo": p["promo"],
                "x": fe.fut_x(tr, p["t"], sel_ex, sig, known), "sig": 0} for p in te]
        fc = forecasts(tr, cfg, fut, sel_ex, sig, wA, cands, known, split)
        fc = {m: v for m, v in fc.items() if models is None or m in models}
        w = top_weights({m: v[0] / v[1] for m, v in seen.items() if v[1]}) if any(v[1] for v in seen.values()) else None
        fc.update(_ens(fc, w))
        if models is None:
            models = list(fc)
            ape = {m: [0.0, 0.0, 0] for m in models}            # Σ|xato|, Σ haqiqiy, soni (WAPE)
            byh = {m: [[0.0, 0.0] for _ in range(hB)] for m in models}
            seen = {m: [0.0, 0.0] for m in models if m not in ENS}
        for m in models:
            for h, p in enumerate(te):
                e = abs(p["v"] - math.exp(fc[m][h]))
                for acc in (ape[m], byh[m][h]) + ((seen[m],) if m not in ENS else ()):
                    acc[0] += e
                    acc[1] += p["v"]
                ape[m][2] += 1
    return {m: {"mape": v[0] / v[1] if v[1] else None, "by_h": [(x[0] / x[1] if x[1] else None) for x in byh[m]], "n": v[2]}
            for m, v in ape.items()}


# ───────────────────────── jonli ─────────────────────────

def live_errors(rows: list[dict]) -> dict[str, dict]:
    """rows: model, h, p50, actual (tugagan haftalar). Model → {mape, n} (1–4 hafta oldinga)."""
    out: dict[str, list[float]] = {}
    for r in rows:
        if r.get("actual") and r["actual"] > 0 and r.get("p50") and 1 <= r["h"] <= 4:
            acc = out.setdefault(r["model"], [0.0, 0.0, 0])
            acc[0] += abs(r["actual"] - r["p50"])
            acc[1] += r["actual"]
            acc[2] += 1
    return {m: {"mape": v[0] / v[1], "n": v[2]} for m, v in out.items()}  # WAPE


def leaderboard(bt: dict, live: dict) -> list[dict]:
    rows = []
    for m in [k for k in bt if k not in ENS] + ENS:
        b = (bt.get(m) or {}).get("mape")
        lv = live.get(m) or {}
        wl = min(1.0, lv.get("n", 0) / 40) if lv.get("mape") is not None else 0.0
        score = (b if b is not None else lv.get("mape")) if wl == 0 else ((1 - wl) * (b if b is not None else lv["mape"]) + wl * lv["mape"])
        rows.append({"model": m, "name": name_of(m), "bt_mape": b, "bt_by_h": (bt.get(m) or {}).get("by_h"),
                     "live_mape": lv.get("mape"), "live_n": lv.get("n", 0), "score": score})
    rows.sort(key=lambda r: (r["score"] is None, r["score"] if r["score"] is not None else 9))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def choose(board: list[dict]) -> tuple[str, dict]:
    """Eng yaxshi model asosiydan kamida 3% yaxshi bo'lsagina tanlanadi; yakka model esa eng yaxshi ansambldan
    kamida 5% yaxshi bo'lsagina (aks holda o'sha ansambl) — bitta modelning tasodifiy omadi markazni surmasin."""
    by = {r["model"]: r for r in board}
    prod = by["production"]["score"]
    best = next((r for r in board if r["score"] is not None), None)
    ens = min((r for r in board if r["model"] in ENS and r["score"] is not None), key=lambda r: r["score"], default=None)
    if best and ens and best["model"] not in ENS and best["model"] != "production" and best["score"] > ens["score"] * SINGLE_EDGE:
        best = ens
    if best and prod is not None and best["model"] != "production" and best["score"] < prod * SWITCH:
        return best["model"], {"best": best["score"], "production": prod}
    return "production", {"best": prod, "production": prod}


def evaluate(data: dict, res: dict, live_rows: list[dict]) -> dict:
    """Kunlik: backtest, jonli xato, reyting, tanlov, kelajak haftalar uchun har model prognozi va zoo_shift."""
    import forecast_engine as fe
    cfg = res["cfg"]
    S, fut, sel = res["S"], res["fut"], res["sel"]
    sig = fe.active_signals(data)
    wA = res["wA"]
    cands = sel.get("cands") or []
    split = {w["week"]: w for w in (data.get("weeks") or []) if "retail_orders" in w}
    bt = backtest(S, cfg, sel["ex"], sig, wA, cands, split)
    live = live_errors(live_rows)
    board = leaderboard(bt, live)
    fc = forecasts(S, cfg, fut, sel["ex"], sig, wA, cands, split=split)
    fc = {m: v for m, v in fc.items() if m in bt}
    w = top_weights({r["model"]: r["score"] for r in board if r["model"] not in ENS})
    fc.update(_ens(fc, w))
    chosen, scores = choose(board)
    tw = sum(w.values()) or 1
    for r in board:
        r["weight"] = round(w.get(r["model"], 0) / tw, 4) if r["model"] not in ENS else None
    shift = {}
    if chosen != "production":
        hB = cfg["model"]["backtest_horizon"]
        for h, wk in enumerate(fut):
            d = fc[chosen][h] - fc["production"][h]
            # Reyting faqat 1..hB hafta oldinga tekshirilgan: undan keyin surish so'nadi va 2*hB haftada tugaydi
            # (prod 06.12: AR(2) "tezlanishi" 26 haftaga cho'zilib, 3 oylik prognozni 672 mln ga chiqargan edi).
            fade = 1.0 if h < hB else max(0.0, 1 - (h + 1 - hB) / hB)
            shift[wk["week"]] = round(max(-MAX_SHIFT, min(MAX_SHIFT, d)) * fade, 6)
    return {"leaderboard": board, "chosen": chosen, "scores": scores, "zoo_shift": shift, "models": len(singles(fc)),
            "future": {m: [round(math.exp(v)) for v in fc[m]] for m in fc},
            "weeks": [w["week"] for w in fut], "ensembles": len(ENS)}


async def ensure_tables(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS forecast_model_snapshots (
            made_on DATE NOT NULL,
            model TEXT NOT NULL,
            target_week DATE NOT NULL,
            h INTEGER NOT NULL,
            p50 DOUBLE PRECISION NOT NULL,
            PRIMARY KEY (made_on, model, target_week)
        )""")


async def live_rows(conn, weeks: list[dict]) -> list[dict]:
    actual = {w["week"]: w["value"] for w in weeks if not w.get("partial")}
    rows = await conn.fetch("SELECT model, target_week, h, p50 FROM forecast_model_snapshots")
    out = []
    for r in rows:
        a = actual.get(r["target_week"].isoformat())
        if a is not None:
            out.append({"model": r["model"], "h": r["h"], "p50": r["p50"], "actual": a})
    return out


async def store(conn, made_on, zoo: dict) -> int:
    from datetime import date as _d
    n = 0
    for m, vals in zoo["future"].items():
        for h, (wk, v) in enumerate(zip(zoo["weeks"], vals), start=1):
            if h > 13:
                break
            r = await conn.fetchrow(
                """INSERT INTO forecast_model_snapshots (made_on, model, target_week, h, p50) VALUES ($1, $2, $3, $4, $5)
                   ON CONFLICT DO NOTHING RETURNING 1""", made_on, m, _d.fromisoformat(wk), h, float(v))
            n += 1 if r else 0
    return n


def compact(zoo: dict) -> dict:
    """forecast_tuning ga — panel uchun yetarli, og'ir emas."""
    return {k: zoo[k] for k in ("leaderboard", "chosen", "scores", "models", "ensembles")} | {
        "future": {m: v[:13] for m, v in zoo["future"].items()}, "weeks": zoo["weeks"][:13]}


def dumps(x) -> str:
    return json.dumps(x)
