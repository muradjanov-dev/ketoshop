"""
🧭 Boshqaruv markazi (owner, 2026-12-07: "Shuni prognoz modelimizga qo'shimcha qilib qur lekin 2 ta birxil narsa
bo'lib qolmasin hammasi chiroyli uslubda dashboard ko'rinishida ... aniq, tushunarli ... lekin murakkab prognozlar va
ehtimollar ham bo'lsin" — "AI Business Decision Intelligence" va "Universal Adaptive BI Engine" promptlari asosida).

«🔮 Prognoz» tabining yangi bo'limlari uchun bitta o'qish → sof funksiyalar:
  quality     ma'lumot sifati 0–100: to'liqlik, to'g'rilik, takrorlanmaslik, yangilik, bog'liqlik, izchillik;
  risks       kunlik chakana sotuv, buyurtmalar va yangi xaridorlarda siljish: EWMA, CUSUM, o'zgarish nuqtasi
              (permutatsiya testi) + blok-bootstrap ehtimoli; yuqori ustuvorlik faqat ≥2 usul kelishganda.
              Marja, chiqimlar, mijoz konsentratsiyasi, tovar tugashi. Ball = ehtimol × ta'sir × shoshilinchlik;
  inventory   har mahsulot: SES / Croston-SBA / TSB — oxirgi 28 kunda bir qadamli xato bo'yicha tanlanadi;
              xavfsizlik zaxirasi, qayta buyurtma nuqtasi, yetkazish muddatida tugash ehtimoli (Monte-Karlo),
              tavsiya miqdori, harakatsiz zaxira, aylanish;
  customers   Kaplan–Meier (1→2-buyurtma va keyingi) + "davolanish ulushi" → har mijozning qaytish ehtimoli,
              segmentlar, 12 oylik CLV (yalpi foyda bo'yicha, taxminiy), kogortalar;
  profit      haftalik yalpi marja va chiqimlar — brauzer foyda prognozini sotuv yo'llaridan quradi;
  kpis/modules/profile/graph — bi_registry.json'dan (sohaga bog'lanmagan reestr) + shu ma'lumotdan holat va dalil.
Hammasi faqat o'qiydi. Yozadiganlari: bi_confirm (egasi profil/KPI ni tasdiqlaydi) va bi_decisions (tavsiyaga qaror).
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import database

logger = logging.getLogger(__name__)

TK = timedelta(hours=5)
REGISTRY = Path(__file__).parent / "bi_registry.json"
_tables_ready = False


def registry() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _day(ts: datetime) -> date:
    return (ts + TK).date()


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _items(raw) -> list:
    if isinstance(raw, list):
        return raw
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except (TypeError, ValueError):
        return []


def _mean(v):
    return sum(v) / len(v) if v else 0.0


def _sd(v):
    if len(v) < 2:
        return 0.0
    m = _mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def _median(v):
    s = sorted(v)
    n = len(s)
    if not n:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _quant(v, p):
    s = sorted(v)
    if not s:
        return 0.0
    i = (len(s) - 1) * p
    lo = int(i)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (i - lo)


def _rng(seed):
    import forecast_engine as fe
    return fe.rng(seed)


def _retail(o: dict) -> bool:
    return o.get("source") not in ("b2b",) and o.get("user_id") not in database.LEADERBOARD_EXCLUDED_USER_IDS


def _consumes_stock(o: dict) -> bool:
    return o.get("source") not in ("manual", "b2b")   # qo'lda va ulgurji buyurtmalar omborga tegmaydi


# ───────────────────────── siljishni aniqlash ─────────────────────────

def detect_shift(vals: list[float], dows: list[int], seed: int = 5, recent: int = 14, base: int = 56) -> dict | None:
    """Oxirgi `recent` kun avvalgi `base` kunga nisbatan siljiganmi. Hafta kuni ta'siri chiqarib tashlanadi.
    Uch usul: EWMA (λ=.3, 2.7σ chegarasi), CUSUM (k=.5, h=4), bitta o'zgarish nuqtasi (199 permutatsiya, p<.05,
    oxirgi 21 kun ichida). Ehtimol: bazadan 7 kunlik bloklar bilan 1000 marta 14 kunlik o'rtacha tanlanadi —
    hozirgi o'rtacha ulardan necha foizidan past (yoki yuqori)."""
    n = len(vals)
    if n < recent + 42:
        return None
    b0 = max(0, n - recent - base)
    bv, bd = vals[b0:n - recent], dows[b0:n - recent]
    if sum(1 for x in bv if x > 0) < 20:
        return None
    allm = _mean(bv) or 1.0
    wf = {}
    for d in range(7):
        xs = [v for v, w in zip(bv, bd) if w == d]
        wf[d] = (_mean(xs) / allm) if xs and _mean(xs) > 0 else 1.0
    adj = [v / wf[w] for v, w in zip(vals, dows)]
    ba, ra = adj[b0:n - recent], adj[n - recent:]
    mu, sd = _mean(ba), _sd(ba) or 1.0
    z = [(x - mu) / sd for x in ra]
    lam, e = .3, 0.0
    lim = 2.7 * math.sqrt(lam / (2 - lam))
    ew = []
    for zi in z:
        e = lam * zi + (1 - lam) * e
        ew.append(e)
    lo = hi = 0.0
    lo_min = hi_max = 0.0
    for zi in z:
        lo = min(0.0, lo + zi + .5)
        hi = max(0.0, hi + zi - .5)
        lo_min, hi_max = min(lo_min, lo), max(hi_max, hi)
    # o'zgarish nuqtasi: oxirgi 56 kunda eng kuchli bitta bo'linish
    seg = adj[-56:]
    m = len(seg)

    def best_split(s):
        tot = sum(s)
        best, at, run = 0.0, None, 0.0
        for t in range(1, m):
            run += s[t - 1]
            if t < 7 or m - t < 7:
                continue
            m1, m2 = run / t, (tot - run) / (m - t)
            stat = abs(m2 - m1) * math.sqrt(t * (m - t) / m)
            if stat > best:
                best, at = stat, t
        return best, at
    stat, at = best_split(seg)
    r = _rng(seed)
    perm_hits = 0
    s2 = list(seg)
    for _ in range(199):
        for i in range(m - 1, 0, -1):          # Fisher–Yates
            j = int(r() * (i + 1))
            s2[i], s2[j] = s2[j], s2[i]
        if best_split(s2)[0] >= stat:
            perm_hits += 1
    cp_p = (perm_hits + 1) / 200
    cp_dir = None
    if at is not None:
        cp_dir = "up" if _mean(seg[at:]) > _mean(seg[:at]) else "down"
    cp_recent = at is not None and (m - at) <= 21
    rmean = _mean(ra)
    # ehtimol: 7 kunlik bloklar (hafta tuzilmasi saqlanadi)
    blocks = [ba[i:i + 7] for i in range(0, len(ba) - 6)]
    below = 0
    N = 1000
    for _ in range(N):
        smp = []
        while len(smp) < recent:
            smp.extend(blocks[int(r() * len(blocks))])
        if _mean(smp[:recent]) > rmean:
            below += 1
    p_low = below / N
    direction = "down" if rmean < mu else "up"
    methods = []
    if (direction == "down" and min(ew[-3:]) < -lim) or (direction == "up" and max(ew[-3:]) > lim):
        methods.append("EWMA")
    if (direction == "down" and lo_min < -4) or (direction == "up" and hi_max > 4):
        methods.append("CUSUM")
    if cp_p < .05 and cp_recent and cp_dir == direction:
        methods.append("O'zgarish nuqtasi")
    base_day = _mean(bv)
    recent_day = _mean(vals[n - recent:])
    return {"dir": direction, "change": (rmean / mu - 1) if mu else 0.0, "p": p_low if direction == "down" else 1 - p_low,
            "methods": methods, "base_day": base_day, "recent_day": recent_day, "cp_p": round(cp_p, 3),
            "cp_days_ago": (m - at) if at is not None else None,
            "ewma": [round(x, 3) for x in ew], "limit": round(lim, 3)}


# ───────────────────────── talab prognozi (mahsulot) ─────────────────────────

def ses(x: list[float], a: float = .2) -> float:
    if not x:
        return 0.0
    lvl = _mean(x[:7]) if len(x) >= 7 else x[0]
    for v in x:
        lvl = a * v + (1 - a) * lvl
    return lvl


def croston_sba(x: list[float], a: float = .15) -> float:
    nz = [i for i, v in enumerate(x) if v > 0]
    if not nz:
        return 0.0
    zl, pl, q = x[nz[0]], float(nz[0] + 1), 1
    for i in range(nz[0] + 1, len(x)):
        if x[i] > 0:
            zl = a * x[i] + (1 - a) * zl
            pl = a * q + (1 - a) * pl
            q = 1
        else:
            q += 1
    return (1 - a / 2) * zl / max(pl, 1.0)


def tsb(x: list[float], a: float = .15, b: float = .1) -> float:
    nz = [v for v in x if v > 0]
    if not nz:
        return 0.0
    pr, zl = len(nz) / len(x), _mean(nz)
    for v in x:
        if v > 0:
            pr = b * 1 + (1 - b) * pr
            zl = a * v + (1 - a) * zl
        else:
            pr = (1 - b) * pr
    return pr * zl


METHODS = {"SES": ses, "Croston-SBA": croston_sba, "TSB": tsb}


def pick_method(x: list[float], test: int = 28) -> dict:
    """Uchala usul oxirgi `test` kunda bir qadam oldinga bashorat qiladi; o'rtacha mutlaq xatosi eng kichigi tanlanadi."""
    nzd = [v for v in x if v > 0]
    adi = len(x) / len(nzd) if nzd else None
    cv2 = (_sd(nzd) / _mean(nzd)) ** 2 if len(nzd) >= 2 and _mean(nzd) > 0 else 0.0
    kind = ("tekis" if adi is not None and adi < 1.32 and cv2 < .49 else "notekis" if adi is not None and adi < 1.32
            else "uzuq-uzuq" if cv2 < .49 else "bo'lak-bo'lak")
    errs = {}
    start = max(14, len(x) - test)
    for name, fn in METHODS.items():
        e = [abs(fn(x[:t]) - x[t]) for t in range(start, len(x))]
        errs[name] = _mean(e) if e else float("inf")
    best = min(errs, key=lambda k: (round(errs[k], 9), list(METHODS).index(k)))
    return {"method": best, "rate": METHODS[best](x), "mae": errs, "adi": adi, "cv2": cv2, "kind": kind}


def inventory(products: dict, daily_qty: dict, out_days: dict, restock_spells: dict, settings: dict,
              cogs90: float, seed: int = 9, lead_overrides: dict | None = None) -> dict:
    """products: id → {name, quantity, cost_price, price, unit, is_active, b2b_only, category};
    daily_qty: id → [qty] oxirgi D kun (eskidan yangiga, ombordan chiqqanlar); out_days: id → {kun indekslari, tugagan};
    restock_spells: id → [tugagandan qaytgunga kunlar]; lead_overrides: kategoriya → yetkazib kelish muddati (kun,
    admin kiritgan — egasi 2026-12-12: hamma mahsulotda «taxmin 7 kun» edi). Ustunlik: ombor tarixi → admin → taxmin."""
    L0 = float(settings.get("lead_time_days", 7))
    R = float(settings.get("review_days", 14))
    sl = float(settings.get("service_level", .95))
    z = {0.9: 1.2816, 0.95: 1.6449, 0.975: 1.96, 0.99: 2.3263}.get(round(sl, 3), 1.6449)
    paths = int(settings.get("inventory_paths", 300))
    dead_days = int(settings.get("dead_stock_days", 60))
    r = _rng(seed)
    rows, dead, inv_value = [], [], 0.0
    for pid, p in products.items():
        if not p.get("is_active") or p.get("b2b_only"):
            continue
        stock = _f(p.get("quantity"))
        cost = _f(p.get("cost_price"))
        if stock > 0 and cost > 0:
            inv_value += stock * cost
        x_all = daily_qty.get(pid) or []
        outs = out_days.get(pid) or set()
        x = [v for i, v in enumerate(x_all) if i not in outs]   # tugagan kunlar talabni kamaytirib ko'rsatmasin
        sold = sum(x_all)
        if sold <= 0:
            if stock > 0 and len(x_all) >= dead_days - 1:
                dead.append({"id": pid, "name": p.get("name") or f"#{pid}", "stock": stock, "unit": p.get("unit") or "",
                             "value": round(stock * cost) if cost > 0 else None})
            continue
        pm = pick_method(x)
        rate = max(pm["rate"], 0.0)
        sd = _sd(x)
        spells = restock_spells.get(pid) or []
        if len(spells) >= 2:
            L, lsrc = _median(spells), "ombor tarixi"
        elif (lead_overrides or {}).get(p.get("category")):
            L, lsrc = float(lead_overrides[p.get("category")]), "admin"
        else:
            L, lsrc = L0, "taxmin"
        L = max(1.0, L)
        ss = z * sd * math.sqrt(L)
        rop = rate * L + ss
        cover = stock / rate if rate > 0 else None
        # Monte-Karlo: kunlik talab o'tgan kunlardan qayta tanlanadi, o'rtachasi `rate` ga keltiriladi
        mx = _mean(x)
        scale = rate / mx if mx > 0 else 0.0
        firsts = []
        horizon = 90
        if stock <= 0:
            p_out, d50 = 1.0, 0
        else:
            for _ in range(paths):
                cum, day = 0.0, None
                for d in range(1, horizon + 1):
                    cum += x[int(r() * len(x))] * scale
                    if cum >= stock:
                        day = d
                        break
                firsts.append(day if day is not None else horizon + 1)
            p_out = sum(1 for d in firsts if d <= L) / paths
            d50 = _median(firsts)
        order_qty = max(0, math.ceil(rate * (L + R) + ss - stock))
        price = _f(p.get("price"))
        rows.append({"id": pid, "name": p.get("name") or f"#{pid}", "unit": p.get("unit") or "", "category": p.get("category"),
                     "stock": stock, "rate": round(rate, 3), "sd": round(sd, 3), "method": pm["method"], "kind": pm["kind"],
                     "mae": {k: (round(v, 3) if v != float("inf") else None) for k, v in pm["mae"].items()},
                     "lead": round(L, 1), "lead_src": lsrc, "safety": round(ss, 2), "rop": round(rop, 2),
                     "cover": round(cover, 1) if cover is not None else None, "p_out": round(p_out, 3),
                     "days_to_out": d50 if d50 <= horizon else None, "order_qty": order_qty, "below_rop": stock <= rop,
                     "rev_day": round(rate * price), "out_days_56": len(outs)})
    rows.sort(key=lambda x: (-x["p_out"], -x["rev_day"]))
    dead.sort(key=lambda x: -(x["value"] or 0))
    turnover = (cogs90 * 365 / 90) / inv_value if inv_value > 0 and cogs90 > 0 else None
    return {"rows": rows, "dead": dead, "value": round(inv_value), "dead_value": round(sum(d["value"] or 0 for d in dead)),
            "turnover": round(turnover, 2) if turnover else None, "dio": round(365 / turnover) if turnover else None,
            "lead_default": L0, "review_days": R, "service_level": sl,
            "need_order": sum(1 for x in rows if x["below_rop"]), "at_risk": sum(1 for x in rows if x["p_out"] >= .5)}


# ───────────────────────── mijozlar ─────────────────────────

def kaplan_meier(durations: list[float], events: list[int], min_at_risk: int = 1) -> list[tuple[float, float]]:
    """[(t, S(t))] — har bir hodisa vaqtidan keyingi omon qolish (hali keyingi buyurtma bermagan) ulushi.
    min_at_risk: kuzatuvda shundan kam odam qolganda egri to'xtaydi — dumdagi 1–2 kishi egrini
    noldan tushirib, «hamma qaytadi» degan soxta xulosa bermasin."""
    pts = sorted(zip(durations, events))
    at_risk = len(pts)
    s, out, i = 1.0, [(0.0, 1.0)], 0
    while i < len(pts):
        if at_risk < min_at_risk:
            break
        t = pts[i][0]
        d = c = 0
        while i < len(pts) and pts[i][0] == t:
            d += pts[i][1]
            c += 1
            i += 1
        if d and at_risk:
            s *= 1 - d / at_risk
            out.append((t, s))
        at_risk -= c
    return out


KM_MIN_AT_RISK = 10
LOYAL_SHARE = .7
LOST_SHARE = .3


def s_at(curve: list[tuple[float, float]], t: float) -> float:
    s = 1.0
    for tt, v in curve:
        if tt <= t:
            s = v
        else:
            break
    return s


def p_return(curve, r: float) -> float:
    """Hali qaytmagan mijoz `r` kundan keyin qaytish ehtimoli = (S(r) − S∞) ÷ S(r), S∞ — egri dumi
    (hech qachon qaytmaydiganlar ulushi bahosi)."""
    s_inf = curve[-1][1] if curve else 1.0
    sr = s_at(curve, r)
    if sr <= 1e-9:
        return 0.0
    return max(0.0, min(1.0, (sr - s_inf) / sr))


def customers(orders: list[dict], today: date, gross_margin: float | None, seg_out: dict | None = None) -> dict:
    """seg_out berilsa — unga mijoz kaliti (ia._phone_key) → segment yoziladi (keto_gift shu ro'yxatdan oladi)."""
    import internal_analytics as ia
    per: dict[str, dict] = {}
    for o in orders:
        if o.get("status") == "cancelled" or not _retail(o):
            continue
        k = ia._phone_key(o)
        if not k:
            continue
        c = per.setdefault(k, {"days": set(), "rev": 0.0, "name": "", "phone": "", "orders": 0})
        c["days"].add(_day(o["created_at"]))
        c["rev"] += _f(o.get("total"))
        c["orders"] += 1
        c["name"] = (o.get("customer_name") or c["name"] or "").strip()
        c["phone"] = o.get("phone") or c["phone"]
    if len(per) < 10:
        return {"ready": False, "customers": len(per)}
    d1, e1, dr, er = [], [], [], []
    for c in per.values():
        ds = sorted(c["days"])
        c["ds"] = ds
        if len(ds) >= 2:
            d1.append((ds[1] - ds[0]).days)
            e1.append(1)
            for a, b in zip(ds[1:], ds[2:]):
                dr.append((b - a).days)
                er.append(1)
            dr.append((today - ds[-1]).days)
            er.append(0)
        else:
            d1.append((today - ds[0]).days)
            e1.append(0)
    km1 = kaplan_meier(d1, e1, KM_MIN_AT_RISK)
    kmr = kaplan_meier(dr, er, KM_MIN_AT_RISK) if len(dr) >= 30 else km1
    gaps = [d for d, e in zip(dr, er) if e]
    rates = []
    for c in per.values():
        ds = c["ds"]
        if len(ds) >= 2 and (ds[-1] - ds[0]).days >= 14:
            rates.append((len(ds) - 1) / (ds[-1] - ds[0]).days * 365)
    yr_orders = min(12.0, _median(rates)) if rates else 2.0
    gm = gross_margin if gross_margin and gross_margin > 0 else .3
    seg_names = {"new": "Yangi (30 kun ichida)", "loyal": "Doimiy, faol", "risk": "Xavf ostida", "one": "Bir martalik", "lost": "Yo'qotilgan"}
    segs = {k: {"name": v, "count": 0, "rev": 0.0, "clv": 0.0} for k, v in seg_names.items()}
    rows = []
    # Chegaralar eng yuqori ehtimolga (p_return(·, 0)) nisbatan: hammasi ham qaytmaydi, shuning uchun mutlaq
    # 0.5 chegara deyarli har bir doimiy mijozni «xavf»ga tushirardi. «Faol» — imkonning ≥70% i hali turibdi,
    # «yo'qotilgan» — 30% dan kami qolgan.
    p0_first, p0_rep = p_return(km1, 0), p_return(kmr, 0)
    for key, c in per.items():
        ds = c["ds"]
        rec = (today - ds[-1]).days
        n = len(ds)
        p = p_return(km1 if n == 1 else kmr, rec)
        p0 = p0_first if n == 1 else p0_rep
        aov = c["rev"] / max(1, c["orders"])
        clv = p * yr_orders * aov * gm
        if n == 1 and (today - ds[0]).days <= 30:
            s = "new"
        elif p0 <= 0 or p < LOST_SHARE * p0:
            s = "lost"
        elif n >= 2 and p >= LOYAL_SHARE * p0:
            s = "loyal"
        elif n >= 2:
            s = "risk"
        else:
            s = "one"
        if seg_out is not None:
            seg_out[key] = s
        segs[s]["count"] += 1
        segs[s]["rev"] += c["rev"]
        segs[s]["clv"] += clv
        rows.append({"name": c["name"] or "—", "phone": ("•••• " + "".join(ch for ch in c["phone"] if ch.isdigit())[-4:]) if c["phone"] else "",
                     "orders": n, "recency": rec, "rev": round(c["rev"]), "p": round(p, 3), "clv": round(clv), "seg": s})
    risky = sorted([x for x in rows if x["seg"] == "risk"], key=lambda x: -x["rev"])[:15]
    active180 = [x for x in rows if x["recency"] <= 180]
    churn = sum(1 for x in active180 if x["seg"] == "lost") / len(active180) if active180 else None
    # kogortalar: birinchi buyurtma oyi → 30/60/90/180 kun ichida ikkinchi buyurtma ulushi
    coh: dict[str, list] = {}
    for c in per.values():
        ds = c["ds"]
        key = ds[0].strftime("%Y-%m")
        coh.setdefault(key, []).append(((ds[1] - ds[0]).days if len(ds) >= 2 else None, (today - ds[0]).days))
    cohorts = []
    for key in sorted(coh)[-8:]:
        cs = coh[key]
        row = {"month": key, "size": len(cs)}
        for w in (30, 60, 90, 180):
            eligible = [g for g, age in cs if age >= w]
            row[f"d{w}"] = (sum(1 for g in eligible if g is not None and g <= w) / len(eligible)) if len(eligible) >= 5 else None
        cohorts.append(row)
    curve = lambda km: [{"t": t, "s": round(s_at(km, t), 4)} for t in (0, 7, 14, 21, 30, 45, 60, 90, 120, 180)]
    return {"ready": True, "customers": len(per), "segments": [dict(v, key=k, rev=round(v["rev"]), clv=round(v["clv"])) for k, v in segs.items()],
            "p_second": round(1 - km1[-1][1], 3), "p_next_repeat": round(1 - kmr[-1][1], 3),
            "median_gap": _median(gaps) if gaps else None, "orders_per_year": round(yr_orders, 2), "gross_margin": gm,
            "km_first": curve(km1), "km_repeat": curve(kmr), "churn": round(churn, 4) if churn is not None else None,
            "clv_total": round(sum(x["clv"] for x in rows)), "clv_avg": round(_mean([x["clv"] for x in rows])),
            "at_risk": risky, "at_risk_rev_month": round(sum(x["rev"] / max(1, x["orders"]) for x in risky) * yr_orders / 12),
            "cohorts": cohorts}


# ───────────────────────── ma'lumot sifati ─────────────────────────

def quality(orders: list[dict], products: dict, set_costs: dict, fresh: dict, today: date, now: datetime) -> dict:
    since = now - timedelta(days=90)
    recent = [o for o in orders if o["created_at"] >= since and (o.get("source") or "") != "test"]
    sold = [o for o in recent if o.get("status") != "cancelled"]
    cost_map = {pid: p.get("cost_price") or 0 for pid, p in products.items()}
    rev_known = rev_all = 0.0
    lines = lines_ok = 0
    no_items = bad_vals = 0
    bad_examples, dup_examples, ref_examples = [], [], []
    for o in sold:
        its = [it for it in _items(o.get("items")) if isinstance(it, dict)]
        if not its:
            no_items += 1
        bad = _f(o.get("total")) <= 0
        for it in its:
            q, pr = _f(it.get("quantity")), _f(it.get("price"))
            if q <= 0 or pr < 0:
                bad = True
            if it.get("is_gift") or it.get("is_bonus"):
                continue
            lines += 1
            pid = it.get("product_id")
            if it.get("is_set") or (isinstance(pid, int) and pid in products):
                lines_ok += 1
            elif len(ref_examples) < 5:
                ref_examples.append(o["id"])
            try:
                _, known = database.line_cost(it, cost_map, set_costs)
            except Exception:
                known = False
            v = q * pr
            rev_all += v
            if known:
                rev_known += v
        if bad:
            bad_vals += 1
            if len(bad_examples) < 5:
                bad_examples.append(o["id"])
    import internal_analytics as ia
    seen: dict = {}
    dups = 0
    for o in sorted(sold, key=lambda o: o["created_at"]):
        k = ia._phone_key(o)
        if not k:
            continue
        key = (k, round(_f(o.get("total"))))
        prev = seen.get(key)
        if prev and (o["created_at"] - prev).total_seconds() <= 600:
            dups += 1
            if len(dup_examples) < 5:
                dup_examples.append(o["id"])
        seen[key] = o["created_at"]
    bad_time = sum(1 for o in sold if o.get("delivered_at") and o["delivered_at"] < o["created_at"])
    neg_stock = sum(1 for p in products.values() if p.get("is_active") and _f(p.get("quantity")) < 0)
    active = sum(1 for p in products.values() if p.get("is_active")) or 1
    n = len(sold) or 1

    def age_score(hours, good, ok):
        if hours is None:
            return 30
        return 100 if hours <= good else 70 if hours <= ok else 30
    last_order_h = min(((now - o["created_at"]).total_seconds() / 3600 for o in sold), default=None)
    comps = [
        {"key": "complete", "name": "To'liqlik", "weight": .25,
         "score": round(100 * (.7 * (rev_known / rev_all if rev_all else 1) + .3 * (1 - no_items / n))),
         "detail": f"Sotuvning {100 * rev_known / rev_all:.0f}% ida tannarx ma'lum" if rev_all else "Sotuv yo'q",
         "issues": ([f"{no_items} ta buyurtmada mahsulot qatori yo'q"] if no_items else [])},
        {"key": "valid", "name": "To'g'rilik", "weight": .2, "score": round(100 * (1 - bad_vals / n)),
         "detail": f"{bad_vals} ta buyurtmada 0 yoki manfiy summa/miqdor", "examples": bad_examples},
        {"key": "unique", "name": "Takrorlanmaslik", "weight": .15, "score": round(100 * (1 - dups / n)),
         "detail": f"{dups} ta ehtimoliy takror (bir telefon, bir summa, 10 daqiqa ichida)", "examples": dup_examples},
        {"key": "fresh", "name": "Yangilik", "weight": .15,
         "score": round(_mean([age_score(fresh.get("stock_h"), 2, 26), age_score(last_order_h, 24, 72),
                               age_score(fresh.get("meta_h"), 48, 96) if fresh.get("meta_on") else 100])),
         "detail": "Ombor surati " + (f"{fresh['stock_h']:.0f} soat oldin" if fresh.get("stock_h") is not None else "yo'q")
                   + (f", oxirgi buyurtma {last_order_h:.0f} soat oldin" if last_order_h is not None else "")
                   + (f", Meta {fresh['meta_h'] / 24:.0f} kun oldin" if fresh.get("meta_on") and fresh.get("meta_h") is not None else "")},
        {"key": "ref", "name": "Bog'liqlik", "weight": .15, "score": round(100 * (lines_ok / lines if lines else 1)),
         "detail": f"{lines - lines_ok} ta qator bazada yo'q mahsulotga ishora qiladi", "examples": ref_examples},
        {"key": "consistent", "name": "Izchillik", "weight": .1,
         "score": round(100 * (1 - min(1, bad_time / n + neg_stock / active))),
         "detail": f"{bad_time} ta buyurtma yaratilishidan oldin yetkazilgan, {neg_stock} ta mahsulot qoldig'i manfiy"},
    ]
    score = round(sum(c["score"] * c["weight"] for c in comps))
    return {"score": score, "label": "Ishonchli" if score >= 85 else "Qisman ishonchli" if score >= 70 else "Zaif",
            "components": comps, "orders_90d": len(sold), "missing_cost_share": round(1 - rev_known / rev_all, 4) if rev_all else 0}


# ───────────────────────── foyda (haftalik) ─────────────────────────

def weekly_profit(orders: list[dict], products: dict, set_costs: dict, expenses: list[dict], today: date, weeks: int = 16) -> dict:
    """Tugagan haftalar: sotuv, tannarx (faqat ma'lum qatorlar), yalpi marja, chiqimlar."""
    this_w = today - timedelta(days=today.weekday())
    first = this_w - timedelta(days=7 * weeks)
    cost_map = {pid: p.get("cost_price") or 0 for pid, p in products.items()}
    W = {}
    for o in orders:
        if o.get("status") == "cancelled" or (o.get("source") or "") == "test":
            continue
        d = _day(o["created_at"])
        w = d - timedelta(days=d.weekday())
        if not (first <= w < this_w):
            continue
        x = W.setdefault(w, {"rev": 0.0, "rev_k": 0.0, "cost_k": 0.0, "exp": 0.0})
        x["rev"] += _f(o.get("total"))
        for it in _items(o.get("items")):
            if not isinstance(it, dict):
                continue
            try:
                c, known = database.line_cost(it, cost_map, set_costs)
            except Exception:
                continue
            if known:
                x["rev_k"] += _f(it.get("quantity")) * _f(it.get("price"))
                x["cost_k"] += c
    for e in expenses:
        d = _day(e["created_at"])
        w = d - timedelta(days=d.weekday())
        if first <= w < this_w:
            W.setdefault(w, {"rev": 0.0, "rev_k": 0.0, "cost_k": 0.0, "exp": 0.0})["exp"] += _f(e.get("amount"))
    out = []
    w = first
    while w < this_w:
        x = W.get(w, {"rev": 0.0, "rev_k": 0.0, "cost_k": 0.0, "exp": 0.0})
        out.append({"week": w.isoformat(), "revenue": round(x["rev"]), "margin": round(1 - x["cost_k"] / x["rev_k"], 4) if x["rev_k"] > 0 else None,
                    "expenses": round(x["exp"])})
        w += timedelta(days=7)
    return {"weeks": out}


# ───────────────────────── risklar ─────────────────────────

def _urg(days):
    return 1.0 if days <= 7 else .7 if days <= 30 else .4


def risk_item(cat, title, evidence, p, impact, days, methods, month_rev, action, kind="risk", key=None):
    p = min(.99, max(.01, p))   # 100% ehtimol demaymiz: bu statistik baho, kafolat emas
    imp_n = min(1.0, impact / month_rev) if month_rev > 0 else 0.0
    u = _urg(days)
    score = round(100 * p * (imp_n ** .5) * u)   # √: kichik ta'sirlar ham ko'rinsin, tartibni katta ta'sir hal qiladi
    return {"key": key or f"{kind}:{title}", "kind": kind, "cat": cat, "title": title, "evidence": evidence, "p": round(p, 3),
            "impact": round(impact), "days": days, "urgency": u, "impact_share": round(imp_n, 4), "score": score,
            "methods": methods, "priority": "yuqori" if score >= 30 and (len(methods) >= 2 or "Chegara" in methods or "Monte-Karlo" in methods)
            else "o'rta" if score >= 12 else "past", "action": action}


def risks(daily: dict, weekly: list[dict], inv: dict, cust: dict, qual: dict, conc: dict, month_rev: float) -> dict:
    out, opp, charts = [], [], {}
    for key, label, unit, act_dn, act_up in (
            ("revenue", "Chakana sotuv", "so'm", "Sababini toping: qoldiq, narx, reklama to'xtagani, raqobatchi aksiyasi.",
             "Nima ishlaganini aniqlang (post, aksiya, bloger) va takrorlang."),
            ("orders", "Buyurtmalar soni", "ta", "Trafik va konversiyani tekshiring: bot/sayt xatolari, reklama.",
             "Qaysi kanal ko'proq buyurtma keltirganini ko'ring va kuchaytiring."),
            ("new", "Yangi xaridorlar", "ta", "Yangi mijoz oqimi kamaydi: reklama, bloger, kanal o'sishini tekshiring.",
             "Yangi mijozlar ko'paydi — ularni ikkinchi buyurtmaga olib keling.")):
        s = daily.get(key)
        if not s:
            continue
        sh = detect_shift(s["values"], s["dows"])
        if not sh:
            continue
        charts[key] = {"label": label, "values": [round(v) for v in s["values"][-70:]], "days": s["days"][-70:],
                       "ewma": sh["ewma"], "limit": sh["limit"], "base_day": round(sh["base_day"], 1)}
        if abs(sh["change"]) < .1 or sh["p"] < .7:
            continue
        per_day = abs(sh["base_day"] - sh["recent_day"])
        imp = per_day * 30 * (1 if key == "revenue" else (month_rev / max(1.0, sum(daily["orders"]["values"][-30:])) if key == "orders" else 0))
        if key == "new":
            imp = per_day * 30 * (cust.get("clv_avg") or 0)
        ev = (f"Oxirgi 14 kunda kuniga {sh['recent_day']:,.0f} {unit}, oldingi 8 haftada {sh['base_day']:,.0f} {unit} "
              f"({sh['change'] * 100:+.0f}%, hafta kuni hisobga olingan).").replace(",", " ")
        if sh["dir"] == "down":
            out.append(risk_item("Sotuv", f"{label} pasaymoqda", ev, sh["p"], imp, 0, sh["methods"], month_rev, act_dn, key=f"shift:{key}"))
        else:
            opp.append(risk_item("Sotuv", f"{label} o'smoqda", ev, sh["p"], imp, 0, sh["methods"], month_rev, act_up, kind="opp", key=f"shift:{key}"))
    # marja: oxirgi 4 hafta va oldingi 8 hafta
    ms = [w["margin"] for w in weekly if w["margin"] is not None]
    if len(ms) >= 10:
        a, b = ms[-4:], ms[-12:-4]
        diff = _mean(a) - _mean(b)
        r = _rng(3)
        pool = b + a
        hits = 0
        for _ in range(1000):
            smp = [pool[int(r() * len(pool))] for _ in range(4)]
            if _mean(smp) > _mean(a):
                hits += 1
        p = hits / 1000
        if diff < -.03 and p >= .7:
            rev4 = sum(w["revenue"] for w in weekly[-4:])
            out.append(risk_item("Moliya", "Yalpi marja pasaymoqda",
                                 f"Oxirgi 4 hafta {_mean(a) * 100:.1f}%, oldingi 8 hafta {_mean(b) * 100:.1f}% ({diff * 100:+.1f} punkt).",
                                 p, -diff * rev4, 0, ["Bootstrap"], month_rev,
                                 "Tannarxi oshgan mahsulotlar narxini ko'rib chiqing; chegirma va sovg'alar ulushini tekshiring.", key="margin"))
        elif diff > .03 and p <= .3:
            rev4 = sum(w["revenue"] for w in weekly[-4:])
            opp.append(risk_item("Moliya", "Yalpi marja o'smoqda",
                                 f"Oxirgi 4 hafta {_mean(a) * 100:.1f}%, oldingi 8 hafta {_mean(b) * 100:.1f}%.", 1 - p, diff * rev4, 0,
                                 ["Bootstrap"], month_rev, "Marjasi yuqori mahsulotlarni oldinga chiqaring.", kind="opp", key="margin"))
    ex = [w["expenses"] for w in weekly]
    if len(ex) >= 12 and _mean(ex[-12:-4]) > 0:
        ch = _mean(ex[-4:]) / _mean(ex[-12:-4]) - 1
        if ch > .3:
            out.append(risk_item("Moliya", "Chiqimlar o'smoqda", f"Oxirgi 4 hafta haftasiga {_mean(ex[-4:]):,.0f} so'm, oldingi 8 haftada {_mean(ex[-12:-4]):,.0f} so'm ({ch * 100:+.0f}%).".replace(",", " "),
                                 .6, (_mean(ex[-4:]) - _mean(ex[-12:-4])) * 4.3, 7, ["Chegara"], month_rev,
                                 "«Chiqimlar» bo'limida qaysi tur o'sganini ko'ring.", key="expenses"))
    for x in (inv.get("rows") or [])[:40]:
        if x["p_out"] >= .5 and x["rev_day"] > 0 and x["stock"] > 0:
            out.append(risk_item("Ombor", f"{x['name']}: {x['lead']:.0f} kunda tugashi mumkin",
                                 f"Qoldiq {x['stock']:g} {x['unit']}, kuniga ≈ {x['rate']:.2f} sotiladi ({x['method']}); yetkazish muddatida tugash ehtimoli {x['p_out'] * 100:.0f}%.",
                                 x["p_out"], x["rev_day"] * max(1.0, x["lead"] - (x["days_to_out"] or 0)), x["days_to_out"] or 0, ["Monte-Karlo"], month_rev,
                                 f"Hozir ≈ {x['order_qty']} {x['unit']} buyurtma bering.", key=f"stock:{x['id']}"))
        elif x["stock"] <= 0 and x["rev_day"] > 0:
            out.append(risk_item("Ombor", f"{x['name']}: tugagan", f"Kuniga ≈ {x['rev_day']:,.0f} so'm sotuv yo'qolmoqda.".replace(",", " "), 1.0,
                                 x["rev_day"] * x["lead"], 0, ["Chegara"], month_rev, f"≈ {x['order_qty']} {x['unit']} buyurtma bering.", key=f"stock:{x['id']}"))
    if cust.get("ready") and cust.get("at_risk"):
        n = len(cust["at_risk"])
        avg_p = _mean([x["p"] for x in cust["at_risk"]])
        out.append(risk_item("Mijozlar", f"{n} ta doimiy mijoz ketish xavfida",
                             f"Odatdagi oraliqdan uzoq vaqt buyurtma bermagan, qaytish ehtimoli o'rtacha {avg_p * 100:.0f}%.",
                             1 - avg_p, cust.get("at_risk_rev_month") or 0, 14, ["Kaplan–Meier"], month_rev,
                             "Ularga shaxsiy xabar: eslatma, Keto keshbek yoki sovg'a.", key="churn"))
    if conc.get("top5_share") is not None and conc["top5_share"] > .3:
        out.append(risk_item("Mijozlar", "Sotuv bir necha mijozga bog'liq",
                             f"Oxirgi 90 kunda eng katta 5 mijoz sotuvning {conc['top5_share'] * 100:.0f}% ini bergan (ulgurji bilan).",
                             conc["top5_share"], conc.get("top1_month", 0), 30, ["Chegara"], month_rev,
                             "Chakana va yangi ulgurji mijozlarni ko'paytiring; kattalari bilan munosabatni mustahkamlang.", key="concentration"))
    if qual.get("score", 100) < 70:
        out.append(risk_item("Ma'lumot", "Ma'lumot sifati past", f"Sifat bahosi {qual['score']}/100 — prognoz ishonchi pasayadi.",
                             .8, month_rev * .05, 7, ["Chegara"], month_rev, "«🗂 Profil» bo'limidagi sifat kamchiliklarini tuzating.", key="quality"))
    out.sort(key=lambda x: -x["score"])
    opp.sort(key=lambda x: -x["score"])
    return {"risks": out[:25], "opportunities": opp[:10], "charts": charts}


# ───────────────────────── KPI, modullar, profil ─────────────────────────

def kpis(reg: dict, st_now: dict, st_prev: dict, cust: dict, inv: dict, ops: dict, meta: dict) -> list[dict]:
    def money(st, k):
        v = st.get(k)
        return float(v) if v is not None else None
    vals = {
        "revenue": (money(st_now, "booked_value"), money(st_prev, "booked_value")),
        "gross_profit": (money(st_now, "gross_profit"), money(st_prev, "gross_profit")),
        "gross_margin": ((st_now.get("gross_margin_pct") or 0) / 100 if st_now.get("gross_margin_pct") is not None else None,
                         (st_prev.get("gross_margin_pct") or 0) / 100 if st_prev.get("gross_margin_pct") is not None else None),
        "expenses": (money(st_now, "expenses"), money(st_prev, "expenses")),
        "net_profit": (money(st_now, "profit"), money(st_prev, "profit")),
        "orders": (st_now.get("orders_sold"), st_prev.get("orders_sold")),
        "aov": (st_now.get("aov"), st_prev.get("aov")),
        "cancel_rate": ((st_now["orders_cancelled"] / st_now["orders_total"]) if st_now.get("orders_total") else None,
                        (st_prev["orders_cancelled"] / st_prev["orders_total"]) if st_prev.get("orders_total") else None),
        "new_customers": (ops.get("new_now"), ops.get("new_prev")),
        "repeat_rate": (ops.get("repeat_now"), ops.get("repeat_prev")),
        "churn_rate": (cust.get("churn"), None),
        "clv": (cust.get("clv_avg"), None),
        "inventory_value": (inv.get("value"), None),
        "stock_turnover": (inv.get("turnover"), None),
        "dio": (inv.get("dio"), None),
        "stockout_rate": (ops.get("stockout_rate"), None),
        "dead_stock": (inv.get("dead_value"), None),
        "ad_spend": (meta.get("spend_now"), meta.get("spend_prev")) if meta.get("on") else (None, None),
        "cac": ((meta["spend_now"] / ops["new_now"]) if meta.get("on") and ops.get("new_now") else None, None),
        "delivery_hours": (ops.get("delivery_h"), None),
    }
    out = []
    for k in reg.get("kpis", []):
        now, prev = vals.get(k["id"], (None, None))
        status = "yo'q" if now is None else ("taxminiy" if k.get("estimated") else "bor")
        out.append({**k, "now": now, "prev": prev, "change": (now / prev - 1) if now is not None and prev not in (None, 0) else None,
                    "status": status})
    return out


def modules(reg: dict, have: dict) -> list[dict]:
    out = []
    for m in reg.get("modules", []):
        miss = [n for n in m["needs"] if not have.get(n)]
        opt_miss = [n for n in m.get("optional", []) if not have.get(n)]
        if m.get("not_relevant"):
            st = "kerak emas"
        elif miss:
            st = "o'chiq"
        elif opt_miss:
            st = "qisman"
        else:
            st = "faol"
        out.append({**m, "status": st, "missing": miss, "optional_missing": opt_miss})
    return out


DATA_NAMES = {"orders": "buyurtmalar", "cost_price": "tannarx", "expenses": "chiqimlar", "bank": "bank ko'chirmasi", "origin": "buyurtma manbasi",
              "meta": "Meta reklama", "posts": "postlar", "phones": "mijoz telefonlari", "stock": "qoldiq", "stock_history": "ombor tarixi",
              "delivery": "yetkazish ma'lumoti", "signals": "tashqi signallar", "fx": "valyuta kursi", "competitors": "raqobatchilar",
              "purchase_orders": "xarid buyurtmalari", "suppliers": "yetkazib beruvchilar", "production": "ishlab chiqarish",
              "payroll": "ish haqi", "subscriptions": "obunalar"}


def profile(seg: dict, ops: dict, cust: dict, inv: dict, have: dict, weekly: list[dict], confirms: dict) -> list[dict]:
    def share(dim, top=4):
        rows = seg.get(dim) or []
        return ", ".join(f"{r['name']} {r['share'] * 100:.0f}%" for r in rows[:top]) or "—"
    b2b = next((r["share"] for r in (seg.get("channel") or []) if r["name"] == "Ulgurji (B2B)"), 0)
    rev = [w["revenue"] for w in weekly]
    growth = (sum(rev[-4:]) / sum(rev[-12:-8]) - 1) if len(rev) >= 12 and sum(rev[-12:-8]) > 0 else None
    stage = ("tez o'smoqda" if growth is not None and growth > .3 else "o'smoqda" if growth is not None and growth > .05
             else "barqaror" if growth is not None and growth > -.05 else "pasaymoqda" if growth is not None else "noma'lum")
    f = [
        ("industry", "Soha", "Chakana savdo + e-tijorat (keto va sog'lom oziq-ovqat)" + (" + ulgurji" if b2b > .02 else ""),
         f"Buyurtma joyi: {share('channel')}", .9, "buyurtmalar"),
        ("model", "Biznes modeli", "Mahsulot sotish (gibrid: Telegram bot, Mini App sayt, qo'lda va ulgurji)",
         f"Kanallar: {share('channel')}", .9, "orders.source, origin"),
        ("revenue_model", "Daromad modeli", "Har buyurtma uchun to'lov; obuna yo'q", "Obuna/MRR jadvallari yo'q", .8, "sxema"),
        ("cost", "Xarajat tuzilmasi", "Asosiy xarajat — mahsulot tannarxi; keyin kuryer, sovg'a, reklama",
         f"Tannarx ma'lum sotuv ulushi {(1 - (ops.get('missing_cost_share') or 0)) * 100:.0f}%", .7, "products.cost_price, expenses"),
        ("channels", "Sotuv kanallari", share("channel"), "Oxirgi 8 hafta tushumidagi ulush", .95, "orders.origin"),
        ("acquisition", "Mijoz qayerdan keladi", share("touch"), "orders.origin.touch", .7, "orders.origin"),
        ("segments", "Mijoz segmentlari", ", ".join(f"{s['name']} {s['count']}" for s in (cust.get("segments") or []) if s["count"]) or "—",
         "Kaplan–Meier qaytish ehtimoli bo'yicha", .7 if cust.get("ready") else .3, "orders.phone"),
        ("delivery", "Yetkazish", share("delivery"), "Oxirgi 8 hafta", .95, "orders.delivery_method"),
        ("geo", "Bozor hududi", share("region"), "Manzil va lokatsiyadan", .8, "orders.address"),
        ("inventory", "Ombor modeli", f"Tayyor tovar zaxirasi (make-to-stock), {len(inv.get('rows') or [])} ta sotilayotgan mahsulot",
         f"Ombor qiymati ≈ {(inv.get('value') or 0) / 1e6:.1f} mln so'm", .85, "products.quantity"),
        ("supply", "Ta'minot", "Import va mahalliy yetkazib beruvchilar (xarid buyurtmalari tizimda yo'q)",
         "Yetkazib beruvchi jadvali yo'q — yetkazish muddati taxmin", .4, "—"),
        ("currency", "Valyuta ta'siri", "Import tovarlar orqali dollarga bog'liq (ulushi tizimda belgilanmagan)",
         "Dollar kursi drayver sifatida backtest'da sinaladi", .5, "fx_weekly"),
        ("stage", "O'sish bosqichi", stage, f"Oxirgi 4 hafta 8 hafta oldingiga nisbatan {growth * 100:+.0f}%" if growth is not None else "Tarix qisqa",
         .7 if growth is not None else .3, "buyurtmalar"),
        ("data", "Ma'lumot mavjudligi", ", ".join(DATA_NAMES.get(k, k) for k, v in have.items() if v) or "—",
         "Yo'q: " + (", ".join(DATA_NAMES.get(k, k) for k, v in have.items() if not v) or "—"), 1.0, "tizim"),
    ]
    return [{"key": k, "name": n, "value": v, "evidence": e, "confidence": c, "source": s,
             "verified": (confirms.get(f"profile:{k}") or {}).get("status") or "tasdiqlanmagan",
             "note": (confirms.get(f"profile:{k}") or {}).get("note") or ""} for k, n, v, e, c, s in f]


# ───────────────────────── qarorlar ─────────────────────────

async def load_lead_times() -> dict[str, float]:
    """Kategoriya → yetkazib kelish muddati (kun), admin kiritgan."""
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bi_lead_times (
                category TEXT PRIMARY KEY,
                days DOUBLE PRECISION NOT NULL,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
        return {r["category"]: float(r["days"]) for r in await conn.fetch("SELECT category, days FROM bi_lead_times")}


async def set_lead_time(category: str, days) -> dict[str, float]:
    """Kategoriya uchun yetkazib kelish muddati; bo'sh/0 — o'chiriladi (taxminga qaytadi)."""
    category = str(category or "").strip()[:60]
    if not category:
        raise ValueError("Kategoriya tanlanmagan")
    await load_lead_times()
    async with database.pool.acquire() as conn:
        if days in (None, "", 0, "0"):
            await conn.execute("DELETE FROM bi_lead_times WHERE category = $1", category)
        else:
            try:
                d = float(str(days).replace(",", "."))
            except ValueError:
                raise ValueError("Kunni son bilan yozing") from None
            if not 1 <= d <= 120:
                raise ValueError("Yetkazib kelish muddati 1 dan 120 kungacha")
            await conn.execute(
                "INSERT INTO bi_lead_times (category, days) VALUES ($1, $2) ON CONFLICT (category) DO UPDATE "
                "SET days = EXCLUDED.days, updated_at = CURRENT_TIMESTAMP", category, d)
    return await load_lead_times()


def stock_alert_lines(inv: dict, limit: int = 5) -> list[str]:
    """08:00 xabari uchun (egasi 2026-12-12: tugash yo'qotishi 4 haftada 0,23 → 2,14 mln): prognozga asoslangan
    «buyurtma berish kerak» (yetkazib kelish muddatida tugash ehtimoli yoki qoldiq buyurtma nuqtasidan past) va
    tugaganlar — kunlik yo'qotish bilan. Chegarali (5 tadan kam) ogohlantirish emas: tez sotiladigan mahsulotda
    u kech, sekinida erta bo'ladi."""
    rows = inv.get("rows") or []
    som = lambda v: f"{int(round(v)):,}".replace(",", " ")  # noqa: E731
    num = lambda v: (f"{v:.1f}".rstrip("0").rstrip(".") if v != int(v) else str(int(v)))  # noqa: E731
    review = float(inv.get("review_days") or 14)
    # tugash ehtimoli yuqori YOKI qoldiq buyurtma nuqtasidan past va yetkazib kelish + ko'rib chiqish ichida tugaydi
    need = [x for x in rows if x["stock"] > 0 and x["order_qty"] > 0 and (
        x["p_out"] >= .3 or x["below_rop"] and x.get("cover") is not None and x["cover"] <= x["lead"] + review)]
    need.sort(key=lambda x: (-(x["p_out"] * max(x["rev_day"], 1)), -x["rev_day"]))
    outs = sorted((x for x in rows if x["stock"] <= 0 and x["rev_day"] >= 1000), key=lambda x: -x["rev_day"])

    def unit(x):
        """Qadoqli mahsulot va donalar — «ta» (do'kon butun qadoq sotadi); vaznli — o'z birligi."""
        import pack_math
        u = str(x.get("unit") or "")
        if pack_math.pack_size(x.get("name") or "") or u in ("piece", "dona", "bundle", "jar", "banka", "bog'lam", ""):
            return "ta"
        return {"liter": "l", "litr": "l"}.get(u, u)
    lines = []
    for x in need[:limit]:
        cover = f"~{round(x['cover'])} kunga" if x.get("cover") is not None else ""
        lines.append(f"🛒 {x['name']} — {num(x['stock'])} {unit(x)} qoldi, {cover} (yetkazib kelish {num(x['lead'])} kun"
                     f"{'*' if x['lead_src'] == 'taxmin' else ''}, tugash ehtimoli {round(x['p_out'] * 100)}%) → "
                     f"<b>{x['order_qty']} {unit(x)}</b> buyurtma")
    for x in outs[:limit]:
        lines.append(f"🚫 {x['name']} — tugagan, kuniga ~{som(x['rev_day'])} so'm sotuv yo'qotilyapti → "
                     f"<b>{x['order_qty']} {unit(x)}</b> buyurtma")
    if any(x["lead_src"] == "taxmin" for x in need[:limit]):
        lines.append("<i>* yetkazib kelish muddati taxminiy (7 kun) — panelda «📦 Zaxira» → kategoriya bo'yicha kiriting.</i>")
    return lines


async def ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bi_confirm (
                key TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                note TEXT,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bi_decisions (
                id SERIAL PRIMARY KEY,
                rec_key TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                note TEXT,
                expected DOUBLE PRECISION,
                metric TEXT,
                baseline DOUBLE PRECISION,
                decided_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                done_at TIMESTAMP
            )""")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_bi_decisions_key ON bi_decisions(rec_key)")
    _tables_ready = True


STATUSES = {"accepted": "Qabul qilindi", "deferred": "Keyinroq", "rejected": "Rad etildi", "done": "Bajarildi"}


def metric_of(rec_key: str) -> str:
    """Qaror natijasi qaysi ko'rsatkichda o'lchanadi: mahsulot tavsiyasi — o'sha mahsulot sotuvi, qolgani — chakana sotuv."""
    parts = rec_key.split(":")
    if parts[0] in ("product", "stock") and len(parts) > 1 and parts[1].isdigit():
        return f"product:{parts[1]}"
    return "retail"


async def _metric_sum(conn, metric: str, start: datetime, end: datetime) -> float:
    rows = await conn.fetch(
        """SELECT total, items, source, user_id FROM orders WHERE created_at >= $1 AND created_at < $2
             AND status <> 'cancelled' AND COALESCE(source, '') NOT IN ('test', 'b2b')""", start, end)
    if metric == "retail":
        return sum(_f(r["total"]) for r in rows if r["user_id"] not in database.LEADERBOARD_EXCLUDED_USER_IDS)
    pid = int(metric.split(":")[1])
    s = 0.0
    for r in rows:
        for it in _items(r["items"]):
            if isinstance(it, dict) and it.get("product_id") == pid:
                s += _f(it.get("quantity")) * _f(it.get("price"))
    return s


async def record_decision(rec_key: str, title: str, status: str, note: str = "", expected: float | None = None) -> dict:
    if status not in STATUSES:
        raise ValueError("Holat noto'g'ri")
    await ensure_tables()
    metric = metric_of(rec_key)
    now = _now()
    async with database.pool.acquire() as conn:
        baseline = await _metric_sum(conn, metric, now - timedelta(days=28), now) if status == "done" else None
        row = await conn.fetchrow(
            """INSERT INTO bi_decisions (rec_key, title, status, note, expected, metric, baseline, decided_at, done_at)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING id""",
            rec_key[:200], title[:300], status, (note or "")[:1000], expected, metric, baseline, now, now if status == "done" else None)
    return {"id": row["id"], "status": status}


async def decisions_for_panel() -> list[dict]:
    """Har tavsiyaning oxirgi qarori; bajarilganlarda 28 kundan keyin natija: keyingi 28 kun ÷ oldingi 28 kun."""
    await ensure_tables()
    now = _now()
    out = []
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT DISTINCT ON (rec_key) id, rec_key, title, status, note, expected, metric, baseline, decided_at, done_at
                 FROM bi_decisions ORDER BY rec_key, decided_at DESC""")
        for r in rows:
            d = dict(r)
            d["actual"] = d["change"] = None
            if d["status"] == "done" and d["done_at"] and d["baseline"] is not None:
                age = (now - d["done_at"]).days
                d["review_in"] = max(0, 28 - age)
                if age >= 28:
                    d["actual"] = await _metric_sum(conn, d["metric"], d["done_at"], d["done_at"] + timedelta(days=28))
                    d["change"] = (d["actual"] / d["baseline"] - 1) if d["baseline"] else None
            d["decided_at"] = d["decided_at"].isoformat()
            d["done_at"] = d["done_at"].isoformat() if d["done_at"] else None
            out.append(d)
    out.sort(key=lambda d: d["decided_at"], reverse=True)
    return out


async def set_confirm(key: str, status: str, note: str = "") -> None:
    if status not in ("approved", "rejected", ""):
        raise ValueError("Holat noto'g'ri")
    await ensure_tables()
    async with database.pool.acquire() as conn:
        if not status:
            await conn.execute("DELETE FROM bi_confirm WHERE key = $1", key[:200])
        else:
            await conn.execute(
                """INSERT INTO bi_confirm (key, status, note, updated_at) VALUES ($1, $2, $3, NOW() AT TIME ZONE 'UTC')
                   ON CONFLICT (key) DO UPDATE SET status = EXCLUDED.status, note = EXCLUDED.note, updated_at = EXCLUDED.updated_at""",
                key[:200], status, (note or "")[:500])


# ───────────────────────── yig'ish ─────────────────────────

def daily_series(orders: list[dict], today: date, days: int = 120) -> dict:
    start = today - timedelta(days=days)
    idx = {start + timedelta(days=i): i for i in range(days)}   # bugun kirmaydi (tugamagan)
    rev, cnt, new = [0.0] * days, [0.0] * days, [0.0] * days
    import internal_analytics as ia
    first: dict[str, date] = {}
    for o in sorted(orders, key=lambda o: o["created_at"]):
        if o.get("status") == "cancelled" or not _retail(o) or (o.get("source") or "") == "test":
            continue
        d = _day(o["created_at"])
        k = ia._phone_key(o)
        is_new = bool(k) and k not in first
        if k and is_new:
            first[k] = d
        i = idx.get(d)
        if i is None:
            continue
        rev[i] += _f(o.get("total"))
        cnt[i] += 1
        if is_new:
            new[i] += 1
    days_l = [start + timedelta(days=i) for i in range(days)]
    dows = [d.weekday() for d in days_l]
    iso = [d.isoformat() for d in days_l]
    # do'kon ochilishidan oldingi bo'sh kunlar siljish testini buzmasin
    lead = next((i for i, v in enumerate(cnt) if v > 0), days)
    cut = lambda v: v[lead:]
    return {k: {"values": cut(v), "dows": cut(dows), "days": cut(iso)} for k, v in (("revenue", rev), ("orders", cnt), ("new", new))}


async def run(segments: dict | None = None) -> dict:
    """segments — internal_analytics natijasi (bo'lsa qayta hisoblanmaydi). Bitta o'qish va hamma bo'limlar. Faqat o'qiydi (bi_* jadvallarni yaratishdan tashqari)."""
    import forecast_data
    import internal_analytics as ia
    await ensure_tables()
    await forecast_data.ensure_tables()
    reg = registry()
    st = reg.get("settings", {})
    now = _now()
    today = _day(now)
    D = int(st.get("demand_days", 56))
    async with database.pool.acquire() as conn:
        orders = [dict(r) for r in await conn.fetch(
            """SELECT id, user_id, customer_name, phone, total, items, status, created_at, delivered_at, delivery_method, source
                 FROM orders WHERE COALESCE(source, '') <> 'test' AND created_at IS NOT NULL""")]
        prows = await conn.fetch("SELECT id, name, unit, price, cost_price, quantity, category, is_active, b2b_only FROM products")
        stock_rows = await conn.fetch(
            "SELECT day, product_id, samples, out_samples FROM product_stock_daily WHERE day >= $1 ORDER BY day",
            today - timedelta(days=180))
        stock_upd = await conn.fetchval("SELECT MAX(updated_at) FROM product_stock_daily")
        meta_rows = await conn.fetch("SELECT day, spend_usd, fetched_at FROM meta_insights_daily WHERE day >= $1", today - timedelta(days=60))
        expenses = [dict(r) for r in await conn.fetch("SELECT amount, created_at FROM expenses WHERE created_at >= $1", now - timedelta(days=200))]
        confirms = {r["key"]: dict(r) for r in await conn.fetch("SELECT key, status, note FROM bi_confirm")}
    try:
        set_costs = await database.get_set_costs()
    except Exception:
        set_costs = {}
    products = {r["id"]: dict(r) for r in prows}
    cost_map = {pid: p.get("cost_price") or 0 for pid, p in products.items()}
    # ombordan chiqqan kunlik miqdor (oxirgi D kun, bugunsiz)
    start = today - timedelta(days=D)
    daily_qty: dict[int, list[float]] = {}
    cogs90 = 0.0
    for o in orders:
        if o.get("status") == "cancelled":
            continue
        d = _day(o["created_at"])
        for it in _items(o.get("items")):
            if not isinstance(it, dict):
                continue
            if o["created_at"] >= now - timedelta(days=90):
                try:
                    c, _ = database.line_cost(it, cost_map, set_costs)
                    cogs90 += c
                except Exception:
                    pass
            if not _consumes_stock(o) or not (start <= d < today) or it.get("is_set"):
                continue
            pid = it.get("product_id")
            if isinstance(pid, int):
                daily_qty.setdefault(pid, [0.0] * D)[(d - start).days] += _f(it.get("quantity"))
    for pid, p in products.items():
        if p.get("is_active") and pid not in daily_qty:
            daily_qty[pid] = [0.0] * D
    out_days: dict[int, set] = {}
    by_prod: dict[int, list] = {}
    for r in stock_rows:
        full_out = r["samples"] and r["out_samples"] >= r["samples"]
        by_prod.setdefault(r["product_id"], []).append((r["day"], bool(full_out)))
        if full_out and start <= r["day"] < today:
            out_days.setdefault(r["product_id"], set()).add((r["day"] - start).days)
    spells: dict[int, list] = {}
    for pid, seq in by_prod.items():
        run_start = None
        for d, o in seq:
            if o and run_start is None:
                run_start = d
            elif not o and run_start is not None:
                spells.setdefault(pid, []).append((d - run_start).days)
                run_start = None
    lead_times = await load_lead_times()
    inv = inventory(products, daily_qty, out_days, spells, st, cogs90, lead_overrides=lead_times)
    inv["lead_times"] = lead_times
    inv["categories"] = sorted({p.get("category") for p in products.values()
                                if p.get("is_active") and not p.get("b2b_only") and p.get("category")})
    gm = None
    try:
        st_now = await database.get_admin_stats({"start_utc": now - timedelta(days=30), "end_utc": now})
        st_prev = await database.get_admin_stats({"start_utc": now - timedelta(days=60), "end_utc": now - timedelta(days=30)})
        gm = (st_now.get("gross_margin_pct") or 0) / 100 or None
    except Exception:
        logger.warning("admin stats unavailable", exc_info=True)
        st_now, st_prev = {}, {}
    cust = customers(orders, today, gm)
    fresh = {"stock_h": (now - stock_upd).total_seconds() / 3600 if stock_upd else None,
             "meta_on": bool(meta_rows), "meta_h": (now - max(r["fetched_at"] for r in meta_rows)).total_seconds() / 3600 if meta_rows else None}
    qual = quality(orders, products, set_costs, fresh, today, now)
    weekly = weekly_profit(orders, products, set_costs, expenses, today)["weeks"]
    daily = daily_series(orders, today)
    # konsentratsiya (ulgurji bilan, 90 kun)
    by_c: dict[str, float] = {}
    for o in orders:
        if o.get("status") == "cancelled" or o["created_at"] < now - timedelta(days=90) or o.get("user_id") in database.LEADERBOARD_EXCLUDED_USER_IDS:
            continue
        k = ia._phone_key(o) or f"o{o['id']}"
        by_c[k] = by_c.get(k, 0.0) + _f(o.get("total"))
    tot90 = sum(by_c.values())
    top = sorted(by_c.values(), reverse=True)
    conc = {"top5_share": sum(top[:5]) / tot90 if tot90 else None, "top1_month": (top[0] / 3) if top else 0}
    month_rev = sum(daily["revenue"]["values"][-30:]) if daily.get("revenue") else 0.0
    rk = risks(daily, weekly, inv, cust, qual, conc, month_rev or 1.0)
    # operatsion ko'rsatkichlar (KPI uchun)
    n30 = daily["new"]["values"][-30:] if daily.get("new") else []
    n60 = daily["new"]["values"][-60:-30] if daily.get("new") else []
    sold30 = [o for o in orders if o.get("status") != "cancelled" and o["created_at"] >= now - timedelta(days=30) and _retail(o)]
    sold60 = [o for o in orders if o.get("status") != "cancelled" and now - timedelta(days=60) <= o["created_at"] < now - timedelta(days=30) and _retail(o)]

    def repeat_share(lst, before):
        seen_first: dict[str, datetime] = {}
        for o in sorted(orders, key=lambda o: o["created_at"]):
            if o.get("status") == "cancelled" or not _retail(o):
                continue
            k = ia._phone_key(o)
            if k and k not in seen_first:
                seen_first[k] = o["created_at"]
        keyed = [(ia._phone_key(o), o) for o in lst]
        keyed = [(k, o) for k, o in keyed if k]
        return sum(1 for k, o in keyed if seen_first.get(k) and seen_first[k] < o["created_at"]) / len(keyed) if keyed else None
    hrs = sorted((o["delivered_at"] - o["created_at"]).total_seconds() / 3600 for o in sold30 if o.get("delivered_at") and o["delivered_at"] > o["created_at"])
    active_prod = [p for p in products.values() if p.get("is_active") and not p.get("b2b_only")]
    meta_now = sum(_f(r["spend_usd"]) for r in meta_rows if r["day"] >= today - timedelta(days=30))
    meta_prev = sum(_f(r["spend_usd"]) for r in meta_rows if today - timedelta(days=60) <= r["day"] < today - timedelta(days=30))
    ops = {"new_now": sum(n30), "new_prev": sum(n60) if len(n60) == 30 else None,
           "repeat_now": repeat_share(sold30, now), "repeat_prev": repeat_share(sold60, now),
           "delivery_h": round(hrs[len(hrs) // 2], 1) if hrs else None,
           "stockout_rate": sum(1 for p in active_prod if _f(p.get("quantity")) <= 0) / len(active_prod) if active_prod else None,
           "missing_cost_share": qual.get("missing_cost_share")}
    have = {"orders": bool(orders), "cost_price": qual.get("missing_cost_share", 1) < .5, "expenses": bool(expenses), "bank": False,
            "origin": True, "meta": bool(meta_rows), "posts": True, "phones": cust.get("ready", False), "stock": True,
            "stock_history": len({r["day"] for r in stock_rows}) >= 14, "delivery": True, "signals": True, "fx": True,
            "competitors": True, "purchase_orders": False, "suppliers": False, "production": False, "payroll": False, "subscriptions": False}
    seg = segments
    if seg is None:
        try:
            seg = (await ia.run()).get("segments", {})
        except Exception:
            seg = {}
    return {"version": reg.get("version"), "generated_at": now.isoformat(), "quality": qual, "risks": rk, "inventory": inv,
            "customers": cust, "weekly": weekly,
            "kpis": kpis(reg, st_now, st_prev, cust, inv, ops, {"on": bool(meta_rows), "spend_now": meta_now, "spend_prev": meta_prev}),
            "modules": modules(reg, have), "profile": profile(seg, ops, cust, inv, have, weekly, confirms),
            "graph": reg.get("graph", {}), "kpi_confirm": {k[4:]: v["status"] for k, v in confirms.items() if k.startswith("kpi:")},
            "decisions": await decisions_for_panel(), "statuses": STATUSES,
            "settings": st}
