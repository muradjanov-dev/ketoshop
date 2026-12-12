"""
Kunlik qator ustidagi ikkinchi prognoz motori — forecast_report.py (har kuni 08:00 adminlarga) uni mavjud motor bilan
birga ishlatadi va har ufqda qaysi markaz (mavjud / shu / ikkalasining o'rtachasi) aniqroq ekanini o'zi tanlaydi.

Mavjud motordan farqi (egasi, 2026-12-11: «modellarimizni yanada aniqroq ishlaydigan qil»):
  * CHAKANA va KATTA buyurtmalar alohida: katta (B2B yoki ≥ model.large_order_sum) kam va tasodifiy — kutilgan
    qiymati (oxirgi 56 kun o'rtachasi × h) qo'shiladi; chakana qator ancha tekis.
  * «Buyurtmalar soni × o'rtacha chek» modellari — soni summadan barqarorroq.
  * O'sish modellari (oxirgi 8 hafta, yarmigacha so'ndirilgan, ±1.5%/kun) — 30 kunlik prognozda asosiy yutuq.
  * Walk-forward: 56-kundan HAR KUN uchun «o'sha kungacha ma'lum ma'lumot bilan» prognoz; model tanlovi va
    og'irliklari faqat o'sha paytgacha TUGAGAN prognozlar xatosidan (butun tarix, yaqinlari og'irroq — yarim
    yemirilish ERR_HALF_LIFE kun) — kelajakni ko'rmaydi.
  * Ansambl: xatosi eng kichik TOP ta modelning 1/xato² og'irlikli o'rtachasi; tuzatma — oxirgi POOL ta tugagan
    prognozning log(haqiqat/prognoz) medianasi, n/(n+20) bilan yumshatilgan, ±15%.

Tadqiqot (prod, 28.09–10.12, haqiqiy walk-forward): o'rtacha xato (WAPE) 7 kun 27.1% (mavjud 27.9%),
30 kun 15.5% (mavjud 20.5%); 1–3 kunda mavjud motor biroz aniqroq — shuning uchun tanlov har kuni ma'lumotdan.
Toza hisob: baza, bot va tarmoq yo'q.
"""
from __future__ import annotations

import math

START = 56              # birinchi prognoz kuni (o'sish uchun 8 hafta tarix)
ERR_HALF_LIFE = 60      # model xatosi og'irligi: 60 kun oldingi natija yarim og'irlikda
TOP = 4
POOL = 30
LARGE_DAYS = 56

NAMES = {
    "m7": "7 kun o'rtachasi", "m14": "14 kun o'rtachasi", "m28": "28 kun o'rtachasi",
    "m7d": "7 kun o'rtachasi × hafta kuni", "m14d": "14 kun o'rtachasi × hafta kuni", "m28d": "28 kun o'rtachasi × hafta kuni",
    "ewm7d": "eksponensial daraja (7 kun) × hafta kuni", "ewm14d": "eksponensial daraja (14 kun) × hafta kuni",
    "ewm14g": "eksponensial daraja + o'sish", "m28g": "28 kun o'rtachasi + o'sish",
    "cnt7": "buyurtmalar soni (7 kun) × chek", "cnt14": "buyurtmalar soni (14 kun) × chek",
    "cnt7g": "buyurtmalar soni (7 kun) × chek + o'sish", "cnt14g": "buyurtmalar soni (14 kun) × chek + o'sish",
}
MODELS = list(NAMES)


def _mean(v):
    return sum(v) / len(v) if v else 0.0


def _median(v):
    s = sorted(v)
    m = len(s) // 2
    return (s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2) if s else 0.0


def series(days: list[dict]) -> dict:
    """forecast_split.series_days qatori → chakana summa / chakana soni / katta summa / jami / hafta kuni."""
    return {"ret": [max(0.0, float(d["value"]) - float(d.get("large_value") or 0)) for d in days],
            "cnt": [max(0.0, float(d.get("orders") or 0) - float(d.get("large_orders") or 0)) for d in days],
            "large": [float(d.get("large_value") or 0) for d in days],
            "total": [float(d["value"]) for d in days],
            "promo": [float(d.get("promo") or 0) for d in days],     # aksiya darajasi: chegirma ulushi ÷ 0.1
            "wd": [d["day"].weekday() for d in days]}


def dow_factors(y: list[float], wd: list[int], n: int, k: int = 56, shrink: float = .5) -> dict[int, float]:
    """Hafta kuni koeffitsientlari (oxirgi k kun), yarmi 1 ga tortilgan, o'rtachasi 1."""
    lo = max(0, n - k)
    base = _mean(y[lo:n]) or 1.0
    f = {}
    for d in range(7):
        s = [y[i] for i in range(lo, n) if wd[i] == d]
        f[d] = (1 - shrink) * (_mean(s) / base if s else 1.0) + shrink
    m = _mean(list(f.values())) or 1.0
    return {d: v / m for d, v in f.items()}


def ewm_level(y: list[float], n: int, half_life: float) -> float:
    a = 1 - 0.5 ** (1 / half_life)
    L = _mean(y[max(0, n - 14):n])
    for v in y[max(0, n - 120):n]:
        L += a * (v - L)
    return L


def growth_rate(y: list[float], n: int, weeks: int = 8) -> float:
    """Kunlik log o'sish: oxirgi `weeks` haftalik summalar bo'yicha chiziq qiyaligi ÷ 7."""
    ws = [math.log(max(sum(y[n - 7 * k:n - 7 * (k - 1)]), 1.0)) for k in range(weeks, 0, -1)]
    xs = list(range(len(ws)))
    mx, my = _mean(xs), _mean(ws)
    return sum((x - mx) * (v - my) for x, v in zip(xs, ws)) / (sum((x - mx) ** 2 for x in xs) or 1) / 7


def predict(S: dict, n: int, h: int) -> dict[str, float]:
    """Har model → n-kundan boshlab h kunlik CHAKANA summa (faqat S[*][:n] ishlatiladi)."""
    y, c, wd = S["ret"], S["cnt"], S["wd"]
    f = dow_factors(y, wd, n)
    fw = [f[(wd[n - 1] + 1 + i) % 7] for i in range(h)]
    sfw = sum(fw)
    out = {}
    for k in (7, 14, 28):
        lvl = _mean(y[n - k:n])
        out[f"m{k}"] = lvl * h
        out[f"m{k}d"] = lvl * sfw
    for hl in (7, 14):
        out[f"ewm{hl}d"] = ewm_level(y, n, hl) * sfw
    g = max(-.015, min(.015, growth_rate(y, n) * .5))
    L = ewm_level(y, n, 14)
    out["ewm14g"] = sum(L * math.exp(g * (14 + i)) * fw[i] for i in range(h))
    L28 = _mean(y[n - 28:n])
    out["m28g"] = sum(L28 * math.exp(g * (14 + i)) * fw[i] for i in range(h))
    if sum(c[n - 56:n]) <= 0:                      # buyurtmalar soni ma'lum emas — «soni × chek» o'rniga 14 kun
        for k in ("cnt7", "cnt14", "cnt7g", "cnt14g"):
            out[k] = out["m14d"]
        return {m: max(0.0, v) for m, v in out.items()}
    aov = sum(y[n - 56:n]) / sum(c[n - 56:n])
    fc = dow_factors(c, wd, n)
    fwc = [fc[(wd[n - 1] + 1 + i) % 7] for i in range(h)]
    gc = max(-.015, min(.015, growth_rate(c, n) * .5))
    for hl in (7, 14):
        Lc = ewm_level(c, n, hl)
        out[f"cnt{hl}"] = Lc * h * aov
        out[f"cnt{hl}g"] = sum(Lc * math.exp(gc * (hl + i)) * fwc[i] for i in range(h)) * aov
    return {m: max(0.0, v) for m, v in out.items()}


PROMO_DAY = 0.8         # aksiya kuni: chegirma ulushi ≥ 8% (odatdagi mahsulot chegirmalari ~1–4%)
PROMO_MIN_DAYS = 5      # ta'sirni o'lchash uchun kamida shuncha aksiya kuni
PROMO_MAX_B = 0.8       # log-ta'sir chegarasi (1 birlikda ≤ ×2.2)


def promo_effects(S: dict) -> list[float | None]:
    """Har aksiya kuni uchun log(chakana ÷ oldingi 28 kunning aksiyasiz o'rtachasi) ÷ daraja; boshqa kunlar — None.
    Faqat o'sha kungacha ma'lum ma'lumotdan (kelajakni ko'rmaydi)."""
    y, u = S["ret"], S.get("promo") or [0.0] * len(S["ret"])
    out: list[float | None] = []
    for i in range(len(y)):
        if u[i] < PROMO_DAY:
            out.append(None)
            continue
        base = [y[j] for j in range(max(0, i - 28), i) if u[j] < PROMO_DAY]
        b = _mean(base) if len(base) >= 7 else 0.0
        out.append(math.log(max(y[i], 1.0) / b) / u[i] if b > 0 else None)
    return out


def promo_beta(effects: list[float | None], o: int) -> float:
    """o-kungacha o'lchangan aksiya ta'siri (log, 1 daraja uchun): medianasi, n/(n+10) bilan yumshatilgan, [0, 0.8]."""
    x = [e for e in effects[:o] if e is not None]
    if len(x) < PROMO_MIN_DAYS:
        return 0.0
    return max(0.0, min(PROMO_MAX_B, _median(x) * len(x) / (len(x) + 10)))


def walk(S: dict, h: int, first: int | None = None, plan: list[float] | None = None) -> dict[int, dict]:
    """Walk-forward START..n (n — «bugun»): har kun uchun {p50, best, w, err, bias, actual}. Model og'irliklari va
    tuzatma faqat o'sha kungacha TUGAGAN prognozlardan (o2 + h <= o). `first` — natijasi qaytariladigan birinchi kun
    (oldingilari ham hisoblanadi — xato tarixi uchun).

    📅 Aksiya (2026-12-11): tarixdagi aksiya kunlari ta'siri (promo_beta) o'lchanadi, modellar aksiyadan «tozalangan»
    chakana qatorda ishlaydi va oynadagi aksiya kunlariga ta'sir qaytariladi. Tarixiy oynalarda — o'sha kunlarning
    haqiqiy aksiyasi (reja oldindan kiritilgan deb), bugungi oynada — `plan` (bugundan boshlab kunlik daraja)."""
    n = len(S["ret"])
    U = S.get("promo") or [0.0] * n
    effects = promo_effects(S) if any(U) else [None] * n
    plan = list(plan or [])
    beta_prev, Sx = None, S
    decay = 0.5 ** (1 / ERR_HALF_LIFE)
    E = {m: 0.0 for m in MODELS}
    A = 0.0
    pts: dict[int, dict] = {}
    done: list[int] = []
    for o in range(START, n + 1):
        E = {m: v * decay for m, v in E.items()}
        A *= decay
        o2 = o - h
        if o2 in pts:
            p = pts[o2]
            for m in MODELS:
                E[m] += abs(p["ar"] - p["fc"][m])
            A += p["ar"]
            done.append(o2)
        beta = promo_beta(effects, o)
        if beta != beta_prev:                       # aksiyadan tozalangan qator (ta'sir o'zgarganda qayta)
            adj = [math.exp(-beta * v) for v in U]
            Sx = {**S, "ret": [a * b for a, b in zip(S["ret"], adj)], "cnt": [a * b for a, b in zip(S["cnt"], adj)]}
            beta_prev = beta
        win = [U[d] if d < n else (plan[d - n] if d - n < len(plan) else 0.0) for d in range(o, o + h)]
        lift = _mean([math.exp(beta * v) for v in win]) if beta else 1.0
        fc = {m: v * lift for m, v in predict(Sx, o, h).items()}
        err = {m: max(1e-6, E[m] / A) for m in MODELS} if A > 0 and len(done) >= 10 else {m: 1.0 for m in MODELS}
        best = sorted(MODELS, key=lambda m: (err[m], m))[:TOP]
        w = {m: 1 / err[m] ** 2 for m in best}
        ens = sum(fc[m] * w[m] for m in best) / sum(w.values())
        lr = [pts[i]["lr"] for i in done[-POOL:]]
        bias = max(-.15, min(.15, _median(lr) * len(lr) / (len(lr) + 20))) if len(lr) >= 10 else 0.0
        large = _mean(S["large"][max(0, o - LARGE_DAYS):o]) * h
        ar = sum(S["ret"][o:o + h]) if o + h <= n else None
        pts[o] = {"fc": fc, "ar": ar, "lr": math.log(max(ar, 1.0) / max(ens, 1.0)) if ar is not None else None,
                  "p50": ens * math.exp(bias) + large, "best": best, "w": w, "err": err, "bias": bias, "large": large,
                  "promo_beta": beta, "promo_lift": lift,
                  "actual": sum(S["total"][o:o + h]) if o + h <= n else None}
    if first is not None:
        pts = {o: p for o, p in pts.items() if o >= first}
    return pts


# ───────────────────────── tabiiy chegara ─────────────────────────

def noise_floor(S: dict, h: int, sims: int | None = None, seed: int = 7, window: int = 60) -> float | None:
    """Mukammal model ham erisha olmaydigan o'rtacha xato (WAPE) shu ufq uchun (egasi, 2026-12-12: «eng yuqori aniqlik
    qayerda?»). Sotuv = tasodifiy buyurtmalar soni (Poisson, oxirgi `window` kun o'rtachasi) × har birining cheki
    (log-normal; tarqalishi kunlik o'rtacha chekning tebranishidan: CV_buyurtma ≈ CV_kun × √λ) + katta buyurtmalar
    (oxirgi 56 kundan qayta tanlash). Chegara = E|haqiqat − mediana| ÷ E[haqiqat]. Biznes o'sib, kuniga buyurtma
    ko'paygan sari chegara pasayadi — model emas, hajm."""
    import random
    n = len(S["ret"])
    if n < window:
        return None
    cnt, ret = S["cnt"][n - window:], S["ret"][n - window:]
    lam = sum(cnt) / window
    if lam <= 0:
        return None
    aovs = [r / c for r, c in zip(ret, cnt) if c > 0]
    mu = _mean(aovs)
    if mu <= 0:
        return None
    cv_day = (sum((x - mu) ** 2 for x in aovs) / len(aovs)) ** .5 / mu
    cv = max(.3, min(2.5, cv_day * math.sqrt(lam)))
    sig = math.sqrt(math.log(1 + cv * cv))
    large = S["large"][max(0, n - LARGE_DAYS):]
    sims = sims or (2000 if h <= 7 else 500)          # uzun oynada ham barqaror, tezroq
    rng = random.Random(seed * 1000 + h)
    totals = []
    for _ in range(sims):
        k, p, lim = 0, 1.0, math.exp(-lam * h) if lam * h < 600 else 0.0
        if lim > 0:
            while True:                                   # Poisson (Knuth) — kichik λh uchun
                p *= rng.random()
                if p < lim:
                    break
                k += 1
        else:
            k = max(0, int(round(rng.gauss(lam * h, math.sqrt(lam * h)))))
        s = sum(mu * math.exp(rng.gauss(-sig * sig / 2, sig)) for _ in range(k))
        s += sum(rng.choice(large) for _ in range(h)) if large else 0.0
        totals.append(s)
    totals.sort()
    med = totals[len(totals) // 2]
    mean = _mean(totals)
    return sum(abs(t - med) for t in totals) / len(totals) / mean if mean > 0 else None
