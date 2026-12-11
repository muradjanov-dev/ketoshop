"""
🔁 Prognozning o'zini o'zi tekshirishi va yaxshilashi (owner, 2026-12-06: "prognozlar har kuni
avvalgi prognozlar qanchalik to'g'riligini tekshirib boradigan va har kuni o'zini o'zi
yaxshilab boradigan qilgin").

webapp/prognoz.js ning matematik yadrosi — AYNAN shu tartibda, shu tasodifiy sonlar bilan
(mulberry32 + Box–Muller). Server (Python 3.12, Node yo'q) har kuni shu bilan:

  1. SURAT — bazaviy prognozni (slayderlar standart holatda, «Hammasi», 26 hafta)
     forecast_snapshots ga yozadi: qaysi kuni, qaysi hafta uchun, necha hafta oldin, P10/P50/P90,
     ishlatilgan k va bias.
  2. TEKSHIRUV — hafta tugashi bilan har bir surat haqiqiy sotuv bilan solishtiriladi:
     xato (MAPE), 80% oraliq qamrovi, siljish (doim ko'p/kam aytyaptimi) — necha hafta
     oldindan aytilganiga qarab.
  3. YAXSHILASH — har kuni:
       a) model parametrlari (yaqin haftalar og'irligi, trend so'nishi, signal kuchi) rolling
          backtest bo'yicha qaytadan tanlanadi — xato kamida 2% kamaysa almashadi;
       b) oraliq kengligi o'tgan suratlarning haqiqiy qamroviga qarab tuzatiladi (k_live);
       c) prognoz muntazam ko'p yoki kam aytsa — siljish tuzatmasi (bias, ±15% gacha).
     Natija forecast_tuning da; admin panel (prognoz.js) uni o'qib qo'llaydi.

Hech kimga xabar yubormaydi. Paritet: tests/test_forecast_engine.py JS bilan bir xil
natijani tekshiradi — bu faylni o'zgartirsangiz, prognoz.js ni ham o'zgartiring.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import promo_plan

logger = logging.getLogger(__name__)

DAY = 86_400_000  # ms — JS bilan bir xil vaqt birligi
CONFIG = Path(__file__).parent / "forecast_config.json"
VERSION = "2026-12-06.1"
M32 = 0xFFFFFFFF
# Kunlik surat uchun "standart" ssenariy — prognoz.js dagi SL standart qiymatlari.
DEFAULT_P = {"mode": "all", "rad": None, "H": 26, "fx": 0, "inf": 0, "price": 0, "ads": 0, "comp": 0, "dem": 0,
             "promo": 0, "news": 100, "shock": 10}
DRV_KEYS = ["users", "blog", "adu", "spend", "news", "compx", "gift", "oos", "meta", "mspend", "fxusd", "fxrub", "fxcny", "fxkzt"]
NM_KEYS = ["fx", "inf", "price", "ads", "comp", "dem", "promo", "news"]


# ───────────────────────── yordamchilar (JS bilan bir xil) ─────────────────────────

def _imul(a: int, b: int) -> int:
    return (a * b) & M32


def rng(seed: int):
    state = [seed & M32]

    def r() -> float:
        a = (state[0] + 0x6D2B79F5) & M32
        state[0] = a
        t = _imul(a ^ (a >> 15), 1 | a)
        t = ((t + _imul(t ^ (t >> 7), 61 | t)) & M32) ^ t
        return ((t ^ (t >> 14)) & M32) / 4294967296
    return r


def gauss(r) -> float:
    u = 0.0
    while not u:
        u = r()
    return math.sqrt(-2 * math.log(u)) * math.cos(2 * math.pi * r())


def to_d(s: str) -> int:
    d = date.fromisoformat(s[:10])
    return (d - date(1970, 1, 1)).days * DAY


def iso_d(t: int) -> str:
    return (date(1970, 1, 1) + timedelta(milliseconds=t)).isoformat()


def clamp(v, a, b):
    return max(a, min(b, v))


def median(a):
    s = sorted(a)
    m = len(s) >> 1
    if not s:
        return 0
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def quant(sorted_a, p):
    i = (len(sorted_a) - 1) * p
    lo = math.floor(i)
    hi = min(lo + 1, len(sorted_a) - 1)
    return sorted_a[lo] + (sorted_a[hi] - sorted_a[lo]) * (i - lo)


def qset(arr):
    a = sorted(arr)
    return {"p10": quant(a, .1), "p25": quant(a, .25), "p50": quant(a, .5), "p75": quant(a, .75), "p90": quant(a, .9)}


def ranges(lst):
    return [(to_d(x["from"]), to_d(x["to"])) for x in (lst or [])]


def cover(ws, rs):
    d = 0
    for i in range(7):
        t = ws + i * DAY
        if any(r0 <= t <= r1 for r0, r1 in rs):
            d += 1
    return d / 7


def invert(M):
    n = len(M)
    A = [list(r) + [1.0 if i == j else 0.0 for j in range(n)] for i, r in enumerate(M)]
    for c in range(n):
        p = c
        for r in range(c + 1, n):
            if abs(A[r][c]) > abs(A[p][c]):
                p = r
        A[c], A[p] = A[p], A[c]
        d = A[c][c] or 1e-12
        for j in range(2 * n):
            A[c][j] /= d
        for r in range(n):
            if r != c:
                f = A[r][c]
                if f:
                    for j in range(2 * n):
                        A[r][j] -= f * A[c][j]
    return [r[n:] for r in A]


def _js_ts(s: str) -> float:
    """Date.parse(String(x).slice(0, 19) + 'Z') — UTC ms."""
    try:
        dt = datetime.fromisoformat(str(s)[:19]).replace(tzinfo=timezone.utc)
    except ValueError:
        return float("nan")
    return dt.timestamp() * 1000


# ───────────────────────── signallar va ma'lumot ─────────────────────────

def eff_cfg(data):
    t, c = data.get("tuning") or {}, data["config"]
    return {**c, "model": {**c["model"], **(t.get("model") or {})}, "signals": {**(c.get("signals") or {}), **(t.get("signals") or {})},
            "promo_plan": data.get("promo_plan") or []}


def live_k(bt_k, tu):
    if not tu or tu.get("k_live") is None or not tu.get("k_weight"):
        return bt_k
    return (1 - tu["k_weight"]) * bt_k + tu["k_weight"] * tu["k_live"]


def active_signals(data):
    sc = (data.get("config") or {}).get("signals") or {}
    ac = sc.get("auto_confidence") if sc.get("auto_confidence") is not None else .7
    out = []
    for x in ((data.get("signals") or {}).get("signals") or []):
        conf = x.get("confidence")
        if not (x.get("status") == "accepted" or (x.get("status") == "new" and conf is not None and conf >= ac)):
            continue
        t = _js_ts(x.get("published_at"))
        if not math.isfinite(t):
            continue
        out.append({"id": x.get("id"), "t": t, "w": (x.get("direction") or 0) * (x.get("strength") or 0) * (conf or 0),
                    "hz": max(1, x.get("horizon_weeks") or 4)})
    return out


def sig_index(sig, t, before=math.inf):
    """Faol signallarning o'rtacha yo'nalishi Σ w·d / (1 + Σ d) — prognoz.js sigIndex bilan bir xil (yig'indi emas:
    ko'p signal to'yinib doimiy ustama bermasin)."""
    s = d = 0
    mid = t + 3.5 * DAY
    for x in sig:
        if x["t"] >= before:
            continue
        age = (mid - x["t"]) / (7 * DAY)
        if age < 0 or age > x["hz"]:
            continue
        dk = 1 - age / x["hz"]
        s += x["w"] * dk
        d += dk
    return s / (1 + d)


def series(data, mode, sig=None):
    cfg = data["config"]
    ram, pro = ranges(cfg.get("ramadan")), ranges(cfg.get("promos"))
    sig = sig if sig is not None else active_signals(data)
    S = []
    W = [w for w in (data.get("weeks") or []) if not w.get("partial")]

    def fxc(i, k):
        c, p = W[i].get(k), W[max(0, i - 8)].get(k)
        return math.log(c / p) if c and p and c > 0 and p > 0 else 0

    for i, w in enumerate(W):
        v = w["value"]
        if mode != "all":
            v -= w.get("b2b_value", 0)
        if mode == "clean":
            v -= w.get("internal_value", 0)
        t = to_d(w["week"])
        v = max(0, v)
        oos = clamp(w.get("oos_share") or 0, 0, .5)  # prognoz.js bilan bir xil: talab = sotuv ÷ (1 − tugagan ulush)
        dem = v / (1 - oos)
        du = cfg["model"].get("discount_unit") or .1
        disc = clamp((w.get("disc_share") or 0) / du, 0, 1.5)
        S.append({"week": w["week"], "t": t, "v": dem, "raw": v, "lost": dem - v, "orders": w.get("orders"), "ram": cover(t, ram),
                  "promo": max(cover(t, pro), disc),
                  "x": {"users": math.log1p(w.get("new_users") or 0), "blog": math.log1p(w.get("blogger_users") or 0),
                        "adu": math.log1p(w.get("ad_users") or 0), "spend": math.log1p((w.get("ad_spend") or 0) / 1e5),
                        "news": sig_index(sig, t), "gift": w.get("gift_share") or 0, "oos": w.get("oos_share") or 0,
                        "meta": math.log1p((w.get("meta_impr") or 0) / 1000), "mspend": math.log1p(w.get("meta_spend_usd") or 0),
                        "compx": math.log1p(w.get("comp_index") or 0),
                        "fxusd": fxc(i, "fx_usd"), "fxrub": fxc(i, "fx_rub"), "fxcny": fxc(i, "fx_cny"), "fxkzt": fxc(i, "fx_kzt")}})
    while S and S[0]["v"] <= 0:
        S.pop(0)
    pos = [p["v"] for p in S if p["v"] > 0]
    fl = .05 * median(pos)
    for p in S:
        p["floored"] = p["v"] < fl
        if p["v"] < fl:
            p["v"] = fl
    return S


def fut_x(tr, t, ex, sig, before):
    tail = tr[-8:]
    return {k: (sig_index(sig, t, before) if k == "news" else tr[-1]["x"]["oos"] if k == "oos"
                else median([p["x"][k] for p in tail])) for k in ex}


def future(S, cfg, P, H, ex, sig):
    ram, last = ranges(cfg.get("ramadan")), S[-1]["t"]
    k = min(P.get("promo") or 0, H)
    base = median([p["promo"] for p in S[-8:]])  # odatdagi chegirma darajasi
    promo_at = {math.floor((j + .5) * H / k) for j in range(k)}
    out = []
    for h in range(H):
        t = last + 7 * (h + 1) * DAY
        # aksiya: slayder yoki odatdagi daraja, rejadagi aksiya bo'lsa — kattasi (prognoz.js planWeek)
        planned = promo_plan.week_units(cfg.get("promo_plan") or [], date.fromisoformat(iso_d(t)),
                                        cfg["model"].get("discount_unit") or .1)
        out.append({"t": t, "week": iso_d(t), "ram": cover(t, ram), "promo": max(max(1, base) if h in promo_at else base, planned),
                    "planned": planned,
                    "x": fut_x(S, t, ex or [], sig or [], math.inf), "sig": 0 if "news" in (ex or []) else sig_index(sig or [], t)})
    return out


# ───────────────────────── modellar ─────────────────────────

def fit_a(S, cfg, ex=None):
    ex = ex or []
    M, n = cfg["model"], len(S)
    use_p, use_r = any(p["promo"] > 0 for p in S), any(p["ram"] > 0 for p in S)
    st = []
    for k in ex:
        v = [p["x"][k] for p in S]
        mu = _js_sum(v) / n  # sum() emas: 3.12 dan sum() float'larni boshqacha (aniqroq) qo'shadi, JS reduce esa oddiy
        sd = math.sqrt(_js_sum([(b - mu) ** 2 for b in v]) / n) or 1
        st.append({"k": k, "mu": mu, "sd": sd})
    X = []
    for i, p in enumerate(S):
        x = [1, i]
        if use_p:
            x.append(p["promo"])
        if use_r:
            x.append(p["ram"])
        for s in st:
            x.append((p["x"][s["k"]] - s["mu"]) / s["sd"])
        X.append(x)
    Y = [math.log(p["v"]) for p in S]
    k = len(X[0])
    W = [math.pow(.5, (n - 1 - i) / M["half_life_weeks"]) for i in range(n)]
    A = [[0.0] * k for _ in range(k)]
    b = [0.0] * k
    for i, x in enumerate(X):
        for a in range(k):
            b[a] += W[i] * x[a] * Y[i]
            for c in range(k):
                A[a][c] += W[i] * x[a] * x[c]
    for a in range(2, k):
        A[a][a] += M["ridge"]
    inv = invert(A)
    beta = [_js_sum([v * b[j] for j, v in enumerate(r)]) for r in inv]
    res = [y - _js_sum([v * beta[j] for j, v in enumerate(X[i])]) for i, y in enumerate(Y)]
    sw = _js_sum(W)
    s2 = _js_sum([W[i] * r * r for i, r in enumerate(res)]) / sw * n / max(1, n - k)
    nu = de = 0
    for i in range(1, n):
        nu += res[i] * res[i - 1]
        de += res[i - 1] ** 2
    pi = 2 if use_p else -1
    ri = (3 if use_p else 2) if use_r else -1
    e0 = 2 + (1 if use_p else 0) + (1 if use_r else 0)
    return {"beta": beta, "n": n, "sig": max(.02, math.sqrt(s2)), "rw": max(.02, .5 * math.sqrt(s2)),
            "phi": clamp(nu / de if de else 0, -.5, .8), "se": math.sqrt(max(0, inv[1][1] * s2)), "last": res[n - 1],
            "bp": beta[pi] if pi >= 0 else 0, "bpSe": math.sqrt(max(0, inv[pi][pi] * s2)) if pi >= 0 else 0, "useP": use_p,
            "br": beta[ri] if ri >= 0 else None, "ex": [{**s, "b": beta[e0 + j]} for j, s in enumerate(st)]}


def _js_sum(v):
    s = 0
    for x in v:
        s += x
    return s


def fit_b(S, bp):
    y = [math.log(p["v"]) - bp * p["promo"] for p in S]
    best = None
    a = .05
    while a < .96:
        L, sse = y[0], 0
        for i in range(1, len(y)):
            e = y[i] - L
            sse += e * e
            L += a * e
        if best is None or sse < best["sse"]:
            best = {"alpha": a, "L": L, "sse": sse}
        a += .05
    return {"alpha": best["alpha"], "L": best["L"], "sig": max(.02, math.sqrt(best["sse"] / max(1, len(y) - 2)))}


def fits(S, cfg, ex=None):
    A = fit_a(S, cfg, ex)
    return {"A": A, "B": fit_b(S, A["bp"]), "ramL": math.log(1 + cfg["industry"]["ram"]), "d": cfg["model"]["trend_damping"]}


def dsum(d, h):
    return h if d == 1 else d * (1 - math.pow(d, h)) / (1 - d)


def ram_term(f, w):
    return f["A"]["br"] * w["ram"] if f["A"]["br"] is not None else f["ramL"] * w["ram"]


def ex_term(A, w):
    s = 0
    for e in A["ex"]:
        v = w["x"][e["k"]] if w.get("x") and w["x"].get(e["k"]) is not None else e["mu"]
        s += e["b"] * (v - e["mu"]) / e["sd"]
    return s


def centres(f, fut):
    A, B, b = f["A"], f["B"], f["A"]["beta"]
    out = []
    for i, w in enumerate(fut):
        h, rt = i + 1, ram_term(f, w)
        out.append({"a": b[0] + b[1] * (A["n"] - 1 + dsum(f["d"], h)) + math.pow(A["phi"], h) * A["last"] + ex_term(A, w) + rt,
                    "b": B["L"] + rt, "p": A["bp"] * w["promo"]})
    return out


def eff(P, ef, h, w, cfg):
    yr = h / 52
    sc = (cfg or {}).get("signals") or {}
    per = sc["effect_per_signal"] if sc.get("effect_per_signal") is not None else .03
    cap = sc["effect_cap"] if sc.get("effect_cap") is not None else .25
    news = P.get("news") if P.get("news") is not None else 100
    return {"fx": ef["fx"] * math.log(1 + P["fx"] / 100) * yr, "inf": ef["inf"] * P["inf"] / 100 * yr,
            "price": math.log(1 + P["price"] / 100) * (1 + ef["pe"]),
            "ads": ef["ad"] * math.log(max(.05, 1 + P["ads"] / 100)) * min(1, h / 13), "comp": -ef["comp"] * P["comp"] * min(1, h / 26),
            "dem": ef["dem"] * math.log(1 + P["dem"] / 100) * yr,
            "news": (ef["nw"] if ef.get("nw") is not None else 1) * (news / 100) * clamp(per * ((w or {}).get("sig") or 0), -cap, cap)}


def sum_e(E):
    return E["fx"] + E["inf"] + E["price"] + E["ads"] + E["comp"] + E["dem"] + E["news"]


def simulate(S, f, cfg, P, fut, N, seed, k, wA, shift=0):
    r = rng(seed)
    g = lambda: gauss(r)  # noqa: E731
    ind, H = cfg["industry"], len(fut)
    rc = (cfg["radius"].get(P.get("rad")) or {"c": .4})["c"]
    A, B, b = f["A"], f["B"], f["A"]["beta"]
    inn = A["sig"] * math.sqrt(1 - A["phi"] ** 2)
    pm, dec = P["shock"] / 5200, math.pow(.5, 1 / 13)
    paths = []
    for _ in range(N):
        ef = {"fx": ind["fx"] * (1 + .3 * g()), "inf": ind["inf"] * (1 + .3 * g()), "pe": ind["pe"] * (1 + .25 * g()),
              "ad": ind["ad"] * (1 + .4 * g())}
        ef["comp"] = .03 * rc * max(0, 1 + .4 * g())
        ef["dem"] = 1 + .3 * g()
        ef["nw"] = max(0, 1 + .5 * g())
        use_a = r() < wA
        bp = A["bp"] + A["bpSe"] * k * g()
        ds = 1.5 * A["se"] * k * g()
        path = [0.0] * H
        e, lv, lb, sh = A["last"], 0, B["L"], 0
        for h in range(H):
            w = fut[h]
            E = eff(P, ef, h + 1, w, cfg)
            if use_a:
                e = A["phi"] * e + inn * k * g()
                lv += A["rw"] * k * g()
                L = b[0] + b[1] * (A["n"] - 1 + dsum(f["d"], h + 1)) + ds * dsum(f["d"], h + 1) + lv + e + ex_term(A, w)
            else:
                eb = B["sig"] * k * g()
                L = lb + eb
                lb += B["alpha"] * eb
            sh *= dec
            if r() < pm:
                sh += math.log(1 - (.1 + .25 * r()))
            path[h] = math.exp(L + ram_term(f, w) + bp * w["promo"] + sum_e(E) + sh + shift + (w.get("zs") or 0) + (w.get("oosl") or 0))
        paths.append(path)
    return paths


ZERO = {"fx": 0, "inf": 0, "price": 0, "ads": 0, "comp": 0, "dem": 0, "promo": 0, "news": 0, "shock": 0}


def origins(S, cfg, ex, sig, sig_effect=None):
    M = cfg["model"]
    hB, n = M["backtest_horizon"], len(S)
    first = max(M["min_train_weeks"], n - hB - M["backtest_origins"] + 1)
    runs = []
    for o in range(first, n - hB + 1):
        tr, te = S[:o], S[o:o + hB]
        f = fits(tr, cfg, ex)
        known = tr[-1]["t"] + 7 * DAY
        fut = [{"t": p["t"], "week": p["week"], "ram": p["ram"], "promo": p["promo"], "x": fut_x(tr, p["t"], ex, sig, known), "sig": 0}
               for p in te]
        c = centres(f, fut)
        if sig_effect is not None:  # faqat o'zini sozlash: signal kuchini tarixda sinash
            per, cap = sig_effect
            for i, p in enumerate(te):
                add = clamp(per * sig_index(sig, p["t"], known), -cap, cap)
                c[i]["a"] += add
                c[i]["b"] += add
        runs.append({"o": o, "tr": tr, "te": te, "f": f, "fut": fut, "c": c})
    return runs


def point_mape(S, cfg, ex, sig, sig_effect=None):
    """Xato = WAPE (Σ|xato| / Σ haqiqiy) — prognoz.js pointMape bilan bir xil."""
    e = d = 0
    for R in origins(S, cfg, ex, sig, sig_effect):
        for h, p in enumerate(R["te"]):
            e += abs(p["v"] - math.exp(R["c"][h]["a"] + R["c"][h]["p"]))
            d += p["v"]
    return e / d if d else None


PARTS = 3


def point_parts(S, cfg, ex, sig):
    """prognoz.js pointParts: backtest nuqtalari PARTS ta bo'lakda alohida (WAPE)."""
    R = origins(S, cfg, ex, sig)
    acc = [[0, 0] for _ in range(PARTS)]
    for i, r in enumerate(R):
        for h, p in enumerate(r["te"]):
            a = acc[min(PARTS - 1, (i * PARTS) // len(R))]
            a[0] += abs(p["v"] - math.exp(r["c"][h]["a"] + r["c"][h]["p"]))
            a[1] += p["v"]
    d = _js_sum([a[1] for a in acc])
    return {"tot": _js_sum([a[0] for a in acc]) / d if d else None, "parts": [a[0] / a[1] if a[1] else None for a in acc]}


def select(S, cfg, sig):
    M, n = cfg["model"], len(S)
    if n - M["backtest_horizon"] < M["min_train_weeks"]:
        return {"ex": [], "base": None, "best": None, "tried": [], "cands": []}
    cands = []
    for k in DRV_KEYS:
        v = [p["x"][k] for p in S]
        nz = sum(1 for x in v if abs(x) > 1e-9)
        mu = _js_sum(v) / n
        if nz >= 8 and math.sqrt(_js_sum([(b - mu) ** 2 for b in v]) / n) > 1e-6:
            cands.append(k)
    b0 = point_parts(S, cfg, [], sig)
    ex, base, tried = [], b0["tot"], []
    best = b0
    for rnd in range(2):
        pick = None
        for k in cands:
            if k in ex:
                continue
            m = point_parts(S, cfg, ex + [k], sig)
            stable = all(v is None or bp is None or v < bp for v, bp in zip(m["parts"], best["parts"]))
            if rnd == 0:
                tried.append({"k": k, "mape": m["tot"], "stable": stable})
            if m["tot"] < best["tot"] * .97 and stable and (pick is None or m["tot"] < pick[1]["tot"]):
                pick = (k, m)
        if not pick:
            break
        ex.append(pick[0])
        best = pick[1]
    return {"ex": ex, "base": base, "best": best["tot"], "tried": tried, "cands": cands}


def backtest(S, cfg, P, ex, sig):
    hB = cfg["model"]["backtest_horizon"]
    runs = origins(S, cfg, ex or [], sig or [])
    if not runs:
        return None
    eA = eB = d = 0
    for R in runs:
        for h, p in enumerate(R["te"]):
            eA += abs(p["v"] - math.exp(R["c"][h]["a"] + R["c"][h]["p"]))
            eB += abs(p["v"] - math.exp(R["c"][h]["b"] + R["c"][h]["p"]))
            d += p["v"]
    eA, eB = max(.01, eA / d), max(.01, eB / d)
    wA = (1 / eA) / (1 / eA + 1 / eB)
    P0 = {**P, **ZERO}
    z, by_h, by_hd, ape, ape_d, cov = [], [0.0] * hB, [0.0] * hB, 0, 0, 0
    for R in runs:
        paths = simulate(R["tr"], R["f"], cfg, P0, R["fut"], 400, 11 + R["o"], 1, wA)
        R["q"] = [qset([p[h] for p in paths]) for h in range(len(R["fut"]))]
        for h, p in enumerate(R["te"]):
            q = R["q"][h]
            a, c = math.log(p["v"]), math.log(q["p50"])
            half = math.log(q["p90"]) - c if a >= c else c - math.log(q["p10"])
            zz = abs(a - c) / max(1e-6, half)
            z.append(zz)
            if zz <= 1:
                cov += 1
            er = abs(p["v"] - q["p50"])
            ape += er
            ape_d += p["v"]
            by_h[h] += er
            by_hd[h] += p["v"]
    pts = len(z)
    need = quant(sorted(z), .8)
    kk = clamp(need, .7, 2.5) if pts >= 24 else clamp(need, 1, 2.5)
    return {"wA": wA, "eA": eA, "eB": eB, "mape": ape / ape_d, "cov": cov / pts, "pts": pts, "k": kk,
            "origins": len(runs), "byH": [v / dd if dd else 0 for v, dd in zip(by_h, by_hd)]}


def run(data, P, seed=1, paths=None):
    """prognoz.js run() ning grafik va tornado'siz qismi."""
    cfg, sig, tu = eff_cfg(data), active_signals(data), data.get("tuning") or {}
    S = series(data, P["mode"], sig)
    if len(S) < 8:
        return {"error": f"Prognoz uchun kamida 8 to'liq hafta kerak (hozir {len(S)}).", "S": S}
    P = {**P, "rad": P.get("rad") or cfg.get("default_radius", "uz")}
    sel = select(S, cfg, sig)
    bt = backtest(S, cfg, P, sel["ex"], sig)
    ex, H = sel["ex"], P["H"]
    wA = bt["wA"] if bt else .5
    k = live_k(bt["k"] if bt else 1, tu)
    shift = tu.get("bias") or 0
    f = fits(S, cfg, ex)
    fut = future(S, cfg, P, H, ex, sig)
    zs = tu.get("zoo_shift") or {}  # 🏆 modellar reytingi tanlagan model markazi (forecast_zoo.py)
    for w in fut:
        w["zs"] = zs.get(w["week"], 0)
    cur = next((w for w in (data.get("weeks") or []) if w.get("partial")), None)
    oos_now = clamp(cur["oos_share"] if cur and cur.get("oos_share") is not None else S[-1]["x"]["oos"], 0, .5)
    for h, w in enumerate(fut):
        w["oosl"] = math.log(1 - oos_now * (1 if h == 0 else .5)) if h < 2 else 0
    sim = simulate(S, f, cfg, P, fut, paths or cfg["model"]["paths"], seed, k, wA, shift)
    # prognoz.js bilan bir xil: joriy hafta = allaqachon sotilgan + qolgan kunlar ulushi
    now_w = next((w for w in (data.get("weeks") or []) if w.get("partial") and w["week"] == fut[0]["week"]), None)
    if now_w:
        sold = now_w["value"]
        if P["mode"] != "all":
            sold -= now_w.get("b2b_value") or 0
        if P["mode"] == "clean":
            sold -= now_w.get("internal_value") or 0
        sold = max(0, sold)
        rem = clamp((7 - max(0, (data.get("days_into_week") or 1) - .5)) / 7, 0, 1)
        for p in sim:
            p[0] = sold + p[0] * rem
    q = [qset([p[h] for p in sim]) for h in range(H)]
    totals = {}
    for T in (4, 13):  # AI xulosa uchun: 4 hafta va 3 oy jami, o'sish va pasayish ehtimoli
        if T <= H:
            sums = [_js_sum(p[:T]) for p in sim]
            last = S[-T:]
            hist = _js_sum([p["raw"] for p in last]) * T / len(last)
            totals[T] = {**qset(sums), "hist": hist, "p_up": sum(1 for x in sums if x > hist) / len(sums),
                         "p_down10": sum(1 for x in sums if x < .9 * hist) / len(sums)}
    return {"S": S, "fut": fut, "q": q, "bt": bt, "sel": sel, "k": k, "wA": wA, "shift": shift, "cfg": cfg, "f": f,
            "totals": totals}


# ───────────────────────── o'zini sozlash ─────────────────────────

GRID_HALF_LIFE = [6, 9, 13, 20, 30]
GRID_DAMPING = [0.9, 0.94, 0.97, 0.99, 1.0]
GRID_SIGNAL = [0.0, 0.03, 0.06, 0.10]  # signallar o'rtacha yo'nalishi ±1 bo'lganda ta'sir (sig_index)
SWITCH_GAIN = 0.98  # yangi parametr eski xatoning ≤98% ini bersagina almashadi (har kuni sakramasin)


def tune(data, mode="all", current=None):
    """Rolling backtest bo'yicha eng yaxshi parametrlar. current — hozirgi tuning['model']."""
    cfg = eff_cfg({**data, "tuning": {"model": current or {}}})
    sig = active_signals(data)
    S = series(data, mode, sig)
    if len(S) - cfg["model"]["backtest_horizon"] < cfg["model"]["min_train_weeks"]:
        return None
    cur = {"half_life_weeks": cfg["model"]["half_life_weeks"], "trend_damping": cfg["model"]["trend_damping"]}
    cur_m = point_mape(S, cfg, [], sig)
    best, best_m, tried = dict(cur), cur_m, 0
    for hl in GRID_HALF_LIFE:
        for d in GRID_DAMPING:
            c2 = {**cfg, "model": {**cfg["model"], "half_life_weeks": hl, "trend_damping": d}}
            m = point_mape(S, c2, [], sig)
            tried += 1
            if m is not None and m < best_m * SWITCH_GAIN and (best == cur or m < best_m):
                best, best_m = {"half_life_weeks": hl, "trend_damping": d}, m
    # Signal kuchi: tarixdagi signallar bilan (backtest kelajak signallarni ko'rmaydi)
    sc = cfg.get("signals") or {}
    cap = sc.get("effect_cap", .25)
    cfg_b = {**cfg, "model": {**cfg["model"], **best}}
    per_cur = sc.get("effect_per_signal", .03)
    sig_m = {per: point_mape(S, cfg_b, [], sig, (per, cap)) for per in GRID_SIGNAL}
    per_best = per_cur
    if sig and any(abs(p["x"]["news"]) > 1e-9 for p in S):
        cand = min(sig_m, key=lambda p: sig_m[p])
        if sig_m[cand] < sig_m.get(per_cur, sig_m[cand]) * SWITCH_GAIN:
            per_best = cand
    return {"model": best, "mape_before": cur_m, "mape_after": best_m, "grid": tried,
            "signals": {"effect_per_signal": per_best}, "signal_mape": {str(k): v for k, v in sig_m.items()}}


def live_stats(rows, today_week: str | None = None) -> dict:
    """Tugagan haftalar uchun o'tgan suratlar vs haqiqiy sotuv. rows: target_week, h, p10, p50, p90,
    k_used, bias_used, actual, made_on."""
    pts = [r for r in rows if r.get("actual") and r["actual"] > 0 and r.get("p50") and r["p50"] > 0]
    buckets = {"1": (1, 1), "2–4": (2, 4), "5–8": (5, 8), "9–13": (9, 13), "14–26": (14, 26)}
    by = {}
    for name, (lo, hi) in buckets.items():
        b = [r for r in pts if lo <= r["h"] <= hi]
        if not b:
            continue
        by[name] = {"n": len(b), "mape": _js_sum([abs(r["actual"] - r["p50"]) for r in b]) / _js_sum([r["actual"] for r in b]),
                    "coverage": sum(1 for r in b if r["p10"] <= r["actual"] <= r["p90"]) / len(b),
                    "bias": _js_sum([math.log(r["actual"] / r["p50"]) for r in b]) / len(b)}
    # Oraliq: k_used=1 bo'lgandagi "xom" kenglikka nisbatan kerakli k (har surat o'z k sini saqlaydi).
    z_raw, e_raw = [], []
    for r in pts:
        a, c = math.log(r["actual"]), math.log(r["p50"])
        half = math.log(r["p90"]) - c if a >= c else c - math.log(r["p10"])
        if half > 1e-9:
            z_raw.append(abs(a - c) / half * (r.get("k_used") or 1))
        if r["h"] <= 8:
            e_raw.append(a - c + (r.get("bias_used") or 0))  # tuzatmasiz siljish
    out = {"points": len(pts), "by_horizon": by}
    if len(z_raw) >= 20:
        out["k_live"] = clamp(quant(sorted(z_raw), .8), .6, 3.0)
        out["k_weight"] = min(1.0, len(z_raw) / 60)
    if len(e_raw) >= 12:
        mu = _js_sum(e_raw) / len(e_raw)
        sd = math.sqrt(_js_sum([(x - mu) ** 2 for x in e_raw]) / (len(e_raw) - 1)) or 1
        tstat = mu / (sd / math.sqrt(len(e_raw)))
        out["bias_raw"], out["bias_t"] = mu, tstat
        w = min(1.0, len(e_raw) / 40)
        out["bias"] = clamp(mu * w, -.15, .15) if abs(tstat) > 2 else 0.0
    return out


# ───────────────────────── baza ─────────────────────────

_tables_ready = False


async def ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    import database
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS forecast_snapshots (
                id SERIAL PRIMARY KEY,
                made_on DATE NOT NULL,
                mode TEXT NOT NULL,
                target_week DATE NOT NULL,
                h INTEGER NOT NULL,
                p10 DOUBLE PRECISION NOT NULL,
                p50 DOUBLE PRECISION NOT NULL,
                p90 DOUBLE PRECISION NOT NULL,
                k_used DOUBLE PRECISION,
                bias_used DOUBLE PRECISION,
                version TEXT,
                params TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (made_on, mode, target_week)
            )""")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_forecast_snapshots_week ON forecast_snapshots(target_week)")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS forecast_tuning (
                id INTEGER PRIMARY KEY DEFAULT 1,
                data TEXT NOT NULL,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS forecast_tuning_log (
                day DATE PRIMARY KEY,
                data TEXT NOT NULL
            )""")
    _tables_ready = True


async def load_tuning() -> dict:
    import database
    try:
        await ensure_tables()
        async with database.pool.acquire() as conn:
            row = await conn.fetchval("SELECT data FROM forecast_tuning WHERE id = 1")
        return json.loads(row) if row else {}
    except Exception:
        logger.warning("forecast tuning unavailable", exc_info=True)
        return {}


async def evaluation_rows(conn, weeks: list[dict], mode: str = "all") -> list[dict]:
    """Suratlar + shu hafta uchun haqiqiy sotuv (tugagan haftalar, «Hammasi» rejimi)."""
    actual = {w["week"]: w["value"] for w in weeks if not w.get("partial")}
    rows = await conn.fetch(
        """SELECT made_on, target_week, h, p10, p50, p90, k_used, bias_used FROM forecast_snapshots
            WHERE mode = $1 ORDER BY made_on, target_week""", mode)
    out = []
    for r in rows:
        a = actual.get(r["target_week"].isoformat())
        if a is None:
            continue
        out.append({**dict(r), "made_on": r["made_on"].isoformat(), "target_week": r["target_week"].isoformat(), "actual": a})
    return out


def accuracy_trend(rows: list[dict]) -> list[dict]:
    """Har bir tugagan hafta uchun: 1 hafta va 4 hafta oldin qilingan prognoz xatosi (oxirgi surat)."""
    by_week: dict[str, dict] = {}
    for r in rows:
        if r["h"] not in (1, 2, 3, 4):
            continue
        d = by_week.setdefault(r["target_week"], {"week": r["target_week"], "actual": r["actual"]})
        key = "h1" if r["h"] == 1 else "h4" if r["h"] == 4 else None
        if key:
            d[key] = abs(r["actual"] - r["p50"]) / r["actual"]
    return [by_week[k] for k in sorted(by_week)]


async def load_promo_plan() -> list[dict]:
    """📅 Rejadagi aksiyalar (promo_plan.py) — oxirgi 60 kundan beri tugamaganlari; xato bo'lsa bo'sh (prognoz to'xtamasin)."""
    import database
    try:
        async with database.pool.acquire() as conn:
            return await promo_plan.list_plan(conn, (datetime.now(timezone.utc) + timedelta(hours=5)).date() - timedelta(days=60))
    except Exception:
        logger.warning("promo plan unavailable", exc_info=True)
        return []


async def daily_run(today: date | None = None) -> dict:
    """Kunlik: tekshiruv → sozlash → yangi surat. Bir xil kun ikki marta yozilmaydi (UNIQUE)."""
    import database
    import market_signals
    await ensure_tables()
    import forecast_data
    for step in (forecast_data.snapshot_stock, forecast_data.fetch_meta_daily, forecast_data.fetch_fx):
        try:
            await step()
        except Exception:
            logger.warning("forecast daily: %s failed", step.__name__, exc_info=True)
    weekly = await database.get_weekly_sales()
    product_rev = weekly.pop("product_rev", None) or {}
    data = {**weekly, "config": json.loads(CONFIG.read_text(encoding="utf-8")),
            "signals": await market_signals.for_forecast(), "promo_plan": await load_promo_plan()}
    prev = await load_tuning()
    made_on = today or (datetime.now(timezone.utc) + timedelta(hours=5)).date()
    async with database.pool.acquire() as conn:
        rows = await evaluation_rows(conn, data["weeks"])
    live = live_stats(rows)
    tuned = await asyncio.to_thread(tune, data, "all", (prev.get("model") or None))
    tuning = {"version": VERSION, "updated_on": made_on.isoformat(), "live": live,
              "model": (tuned or {}).get("model") or prev.get("model") or {},
              "signals": (tuned or {}).get("signals") or prev.get("signals") or {},
              "tune": tuned and {k: tuned[k] for k in ("mape_before", "mape_after", "grid", "signal_mape")},
              "k_live": live.get("k_live"), "k_weight": live.get("k_weight", 0), "bias": live.get("bias", 0.0)}
    data["tuning"] = tuning
    res = await asyncio.to_thread(run, data, DEFAULT_P, 1)
    if not res.get("error"):
        # 🏆 Modellar reytingi: 14 model + 2 ansambl, har biri alohida saqlanadi; yaxshirog'i markazni suradi.
        try:
            import forecast_zoo
            async with database.pool.acquire() as conn:
                await forecast_zoo.ensure_tables(conn)
                zrows = await forecast_zoo.live_rows(conn, data["weeks"])
            zoo = await asyncio.to_thread(forecast_zoo.evaluate, data, res, zrows)
            tuning["zoo"] = forecast_zoo.compact(zoo)
            async with database.pool.acquire() as conn:
                tuning["zoo"]["stored"] = await forecast_zoo.store(conn, made_on, zoo)
            if zoo["zoo_shift"]:
                tuning["zoo_shift"] = zoo["zoo_shift"]
                res = await asyncio.to_thread(run, data, DEFAULT_P, 1)
        except Exception:
            logger.warning("forecast zoo failed", exc_info=True)
    try:  # ⏱ 3 kunlik prognoz va har kungi jonli tekshiruv (forecast_3d.py)
        import forecast_3d
        tuning["d3"] = await forecast_3d.run(store=True)
    except Exception:
        logger.warning("forecast 3d failed", exc_info=True)
    snap = 0
    if not res.get("error"):
        async with database.pool.acquire() as conn:
            for h, (w, q) in enumerate(zip(res["fut"], res["q"]), start=1):
                r = await conn.fetchrow(
                    """INSERT INTO forecast_snapshots (made_on, mode, target_week, h, p10, p50, p90, k_used, bias_used, version, params)
                       VALUES ($1, 'all', $2, $3, $4, $5, $6, $7, $8, $9, $10)
                       ON CONFLICT (made_on, mode, target_week) DO NOTHING RETURNING id""",
                    made_on, date.fromisoformat(w["week"]), h, q["p10"], q["p50"], q["p90"], res["k"], res["shift"], VERSION,
                    json.dumps({"model": tuning["model"], "signals": tuning["signals"], "ex": res["sel"]["ex"],
                                "wA": res["wA"], "bt_mape": res["bt"] and res["bt"]["mape"]}))
                snap += 1 if r else 0
        tuning["selected_drivers"] = res["sel"]["ex"]
        tuning["bt_mape"] = res["bt"] and res["bt"]["mape"]
    tuning["snapshot_rows"] = snap
    if not res.get("error"):
        try:  # 🤖 AI xulosa — forecast_summary.py (raqamlar kod bilan tekshiriladi)
            import channel_discovery
            import forecast_summary
            try:
                import post_impact
                posts_panel = await post_impact.for_panel()
            except Exception:
                posts_panel = {}
            extra = {"posts": posts_panel, "stock_now": await forecast_data.stock_now(product_rev), "margin": await forecast_data.margin(),
                     "channels": await channel_discovery.for_panel()}
            try:  # 🏭 ichki tizimlar va 🎯 o'sish nuqtalari (internal_analytics.py)
                import internal_analytics
                extra["internal"] = await internal_analytics.run()
            except Exception:
                logger.warning("internal analytics failed", exc_info=True)
            tuning["summary"] = await forecast_summary.make(res, data, tuning, extra)
        except Exception:
            logger.warning("forecast summary failed", exc_info=True)
    async with database.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO forecast_tuning (id, data, updated_at) VALUES (1, $1, NOW() AT TIME ZONE 'UTC')
               ON CONFLICT (id) DO UPDATE SET data = $1, updated_at = NOW() AT TIME ZONE 'UTC'""", json.dumps(tuning))
        await conn.execute(
            "INSERT INTO forecast_tuning_log (day, data) VALUES ($1, $2) ON CONFLICT (day) DO UPDATE SET data = $2",
            made_on, json.dumps(tuning))
    __import__("forecast_cache").clear()  # panel keyingi ochilishda yangi ma'lumotni olsin
    logger.info("forecast daily: snapshot %s rows, live points %s, model %s", snap, live["points"], tuning["model"])
    return tuning


async def for_panel(weeks: list[dict]) -> dict:
    """Admin panel uchun: joriy sozlash, jonli aniqlik, kunlik sozlash tarixi. Faqat o'qiydi."""
    import database
    try:
        await ensure_tables()
        async with database.pool.acquire() as conn:
            rows = await evaluation_rows(conn, weeks)
            log = await conn.fetch("SELECT day, data FROM forecast_tuning_log ORDER BY day DESC LIMIT 60")
            snaps = await conn.fetchval("SELECT COUNT(DISTINCT made_on) FROM forecast_snapshots")
            first = await conn.fetchval("SELECT MIN(made_on) FROM forecast_snapshots")
    except Exception as exc:
        logger.warning("forecast panel unavailable: %s", exc)
        return {"error": str(exc)}
    hist = []
    for r in log:
        d = json.loads(r["data"])
        hist.append({"day": r["day"].isoformat(), "model": d.get("model"), "signals": d.get("signals"),
                     "bt_mape": d.get("bt_mape"), "tune": d.get("tune"), "k_live": d.get("k_live"), "bias": d.get("bias"),
                     "drivers": d.get("selected_drivers"), "live_points": (d.get("live") or {}).get("points")})
    return {"live": live_stats(rows), "trend": accuracy_trend(rows), "history": hist,
            "snapshot_days": int(snaps or 0), "first_snapshot": first.isoformat() if first else None}


async def scheduler_loop(bot=None) -> None:
    """Har kuni 07:00 (Toshkent) — signallar (06:30) dan keyin. Qayta ishga tushsa ham kuniga bir marta."""
    import database
    await asyncio.sleep(300)
    while True:
        try:
            now = datetime.now(timezone.utc) + timedelta(hours=5)
            if (now.hour, now.minute) >= (7, 0) and await database.claim_release_notes(f"forecast_daily_{now:%Y-%m-%d}"):
                await daily_run(now.date())
        except Exception:
            logger.exception("forecast daily tick failed")
        await asyncio.sleep(600)
