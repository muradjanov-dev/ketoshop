"""
🏭 Ichki tizimlar tahlili va 🎯 o'sish nuqtalari (owner, 2026-12-06: "biznesni ichki tizimlarini ham to'liq
tahlil qilgin hossatan distribyutsiyani ham va boshqa barcha bo'lim va featurelarni"; "prognozda faqat
raqamlarni emas balki nimalarga va qaysi mahsulotlarga e'tibor berish kerakligini yoki qaysi jihatlar
bizni biznesni o'stirishini faktlar va ehtimollar bilan ham aytib bersin").

Bitta o'qish (bekor qilinmagan va bekor qilingan buyurtmalar, test'siz) → Toshkent haftalari bo'yicha:
  distribyutsiya   yetkazish usuli (Toshkent kuryeri, pochta/BTS, olib ketish, Yandex), hudud,
                   yetkazish vaqti (yaratilgan → yetkazilgan, mediana soat), bekor qilinish ulushi;
  kanallar         bot / sayt / ilova / qo'lda / ulgurji; qayerdan kelgan (Instagram, bloger, reklama,
                   do'st taklifi, to'g'ridan-to'g'ri); AI sotuvchi bilan gaplashganmi;
  mijozlar         yangi va qaytgan (telefon bo'yicha), o'rtacha chek, to'lov usuli;
  mahsulotlar      har mahsulot tushumi, soni, marjasi (database.line_cost qoidasi), qoldig'i va
                   necha kunga yetishi.
Har bir segment uchun FAKT (oxirgi 4 hafta va oldingi 4 hafta, ulushi) va EHTIMOL: oxirgi 12 haftaning so'mdagi
trendi + qoldiqlarni 400 marta qayta tanlash (bootstrap) → trend o'sish tomonga bo'lish ehtimoli. 🎯 O'sish nuqtalari = kutilgan o'zgarish so'mi × ehtimol bo'yicha tartiblangan tavsiyalar.
Faqat o'qiydi; natija forecast_tuning ichida (kunlik) va AI xulosaga boradi.
"""
from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timedelta, timezone

import database

logger = logging.getLogger(__name__)

TK = timedelta(hours=5)
DELIVERY = {"self": "Toshkent kuryeri", "courier": "Toshkent kuryeri", "uzpost": "Pochta (UzPost/BTS)", "bts": "Pochta (UzPost/BTS)",
            "emu": "Pochta (UzPost/BTS)", "post": "Pochta (UzPost/BTS)", "pickup": "Olib ketish", "yandex": "Yandex yetkazish"}
PLACED = {"bot": "Bot", "webapp": "Sayt (Mini App)", "app": "Ilova"}
TOUCH = {"instagram": "Instagram", "blogger": "Bloger", "ad": "Reklama havolasi", "referral": "Do'st taklifi", "link": "Maxsus havola"}
PAY = {"cash": "Naqd", "online": "Karta / onlayn", "card": "Karta / onlayn", "click": "Click", "payme": "Payme"}
DIMS = {"delivery": "Yetkazish usuli", "region": "Hudud", "channel": "Buyurtma joyi", "touch": "Mijoz qayerdan kelgan",
        "ai": "AI sotuvchi", "customer": "Yangi / qaytgan mijoz", "payment": "To'lov usuli"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _week(ts: datetime):
    d = (ts + TK).date()
    return d - timedelta(days=d.weekday())


def _items(raw) -> list:
    if isinstance(raw, list):
        return raw
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except (TypeError, ValueError):
        return []


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _phone_key(o: dict) -> str | None:
    digits = re.sub(r"\D", "", o.get("phone") or "")
    if len(digits) >= 9:
        return digits[-9:]
    if o.get("source") not in ("manual", "b2b") and o.get("user_id"):
        return f"u{o['user_id']}"
    return None


def segments_of(o: dict, first_seen: dict) -> dict[str, str]:
    import regions
    origin = o.get("origin")
    if isinstance(origin, str):
        try:
            origin = json.loads(origin)
        except ValueError:
            origin = None
    origin = origin if isinstance(origin, dict) else {}
    src = o.get("source") or ""
    channel = "Qo'lda (admin)" if src == "manual" else "Ulgurji (B2B)" if src == "b2b" else PLACED.get(origin.get("placed") or "bot", "Bot")
    touch = origin.get("touch") or {}
    key = _phone_key(o)
    try:
        region = regions.region_name(regions.region_of(o))
    except Exception:
        region = "Noma'lum"
    return {
        "delivery": DELIVERY.get((o.get("delivery_method") or "").lower(), "Boshqa / ko'rsatilmagan"),
        "region": region,
        "channel": channel,
        "touch": TOUCH.get(touch.get("kind"), "To'g'ridan-to'g'ri") if src not in ("manual", "b2b") else "Admin kiritgan",
        "ai": "AI sotuvchi bilan gaplashgan" if origin.get("ai") else "AI'siz",
        "customer": "Noma'lum" if not key else ("Yangi mijoz" if first_seen.get(key) == o["id"] else "Qaytgan mijoz"),
        "payment": PAY.get((o.get("payment_method") or "").lower(), (o.get("payment_method") or "Noma'lum")),
    }


# ───────────────────────── ehtimol ─────────────────────────

def growth_probability(series: list[float], seed: int = 7, n_boot: int = 400) -> dict:
    """Oxirgi 12 hafta (so'mda, log emas — 0 li haftalar ko'p bo'lgan mahsulotlarda log buziladi) chiziqli trend;
    qoldiqlarni qayta tanlab trend qaytadan baholanadi. p_up = trend o'sish tomonga bo'lish ehtimoli (qiyalik > 0).
    next4 — oxirgi darajadan, qiyalik yarmigacha so'ndirilgan, keyingi 4 hafta jami (mediana, P10, P90)."""
    import forecast_engine as fe
    v = [max(0.0, x) for x in series[-12:]]
    n = len(v)
    if n < 6 or sum(1 for x in v if x > 0) < 4:
        return {"p_up": None, "next4": None}
    xs = list(range(n))
    mx = sum(xs) / n
    sxx = sum((x - mx) ** 2 for x in xs) or 1

    def fit(y):
        m = sum(y) / n
        bb = sum((x - mx) * (u - m) for x, u in zip(xs, y)) / sxx
        return m - bb * mx, bb
    a, b = fit(v)
    infl = math.sqrt(n / (n - 2))  # qoldiqlar biroz kichik chiqadi (2 parametr baholangan) — standart tuzatma
    res = [(u - (a + b * x)) * infl for x, u in zip(xs, v)]
    r = fe.rng(seed)
    ups, sims = 0, []
    for _ in range(n_boot):
        ys = [a + b * x + res[int(r() * n)] for x in xs]
        a2, b2 = fit(ys)
        ups += 1 if b2 > 0 else 0
        anchor = a2 + b2 * (n - 1)
        sims.append(sum(max(0.0, anchor + 0.5 * b2 * h + res[int(r() * n)]) for h in range(1, 5)))
    sims.sort()
    # 12 haftalik notekis tarix — ehtimol 50% tomonga 20% tortiladi: eng ko'pi 90% / 10%, "99%" kabi asossiz da'vo yo'q.
    return {"p_up": .5 + .8 * (ups / n_boot - .5), "next4": sims[len(sims) // 2], "p10": sims[int(.1 * n_boot)], "p90": sims[int(.9 * n_boot)]}


def _summ(series: list[float], total_recent: float) -> dict:
    last4, prev4 = sum(series[-4:]), sum(series[-8:-4])
    g = growth_probability(series)
    return {"last4": round(last4), "prev4": round(prev4), "change": (last4 / prev4 - 1) if prev4 > 0 else None,
            "share": (sum(series[-8:]) / total_recent) if total_recent else 0, "p_up": g["p_up"],
            "next4": round(g["next4"]) if g.get("next4") is not None else None,
            "next4_p10": round(g["p10"]) if g.get("p10") is not None else None, "next4_p90": round(g["p90"]) if g.get("p90") is not None else None,
            "series": [round(v) for v in series[-12:]]}


# ───────────────────────── tahlil ─────────────────────────

def analyse(orders: list[dict], products: dict[int, dict], set_costs: dict, now: datetime) -> dict:
    """orders: bekor qilinganlari ham (status bilan). products: id → {name, cost_price, quantity, category, is_active}."""
    this_week = _week(now)
    sold = [o for o in orders if o.get("status") != "cancelled"]
    if not sold:
        return {"empty": True}
    first_week = min(_week(o["created_at"]) for o in orders)
    weeks = []
    w = first_week
    while w < this_week:          # faqat tugagan haftalar
        weeks.append(w)
        w += timedelta(days=7)
    idx = {w: i for i, w in enumerate(weeks)}
    W = len(weeks)
    # yangi/qaytgan: har mijozning birinchi (bekor qilinmagan) buyurtmasi
    first_seen: dict[str, int] = {}
    for o in sorted(sold, key=lambda o: o["created_at"]):
        k = _phone_key(o)
        if k and k not in first_seen:
            first_seen[k] = o["id"]
    seg: dict[str, dict[str, list[float]]] = {d: {} for d in DIMS}
    cost_map = {pid: p.get("cost_price") or 0 for pid, p in products.items()}
    prod: dict[int, dict] = {}
    ops = [{"orders": 0, "revenue": 0.0, "cancelled": 0, "all": 0, "hours": [], "new": 0, "repeat": 0} for _ in range(W)]
    for o in orders:
        i = idx.get(_week(o["created_at"]))
        if i is None:
            continue
        ops[i]["all"] += 1
        if o.get("status") == "cancelled":
            ops[i]["cancelled"] += 1
            continue
        total = _f(o.get("total"))
        ops[i]["orders"] += 1
        ops[i]["revenue"] += total
        if o.get("delivered_at") and o["delivered_at"] > o["created_at"]:
            ops[i]["hours"].append((o["delivered_at"] - o["created_at"]).total_seconds() / 3600)
        sg = segments_of(o, first_seen)
        if sg["customer"] == "Yangi mijoz":
            ops[i]["new"] += 1
        elif sg["customer"] == "Qaytgan mijoz":
            ops[i]["repeat"] += 1
        for d, name in sg.items():
            seg[d].setdefault(name, [0.0] * W)[i] += total
        if o.get("source") == "b2b":
            continue  # ulgurji mahsulot statistikasini buzmasin (narxi alohida)
        for it in _items(o.get("items")):
            if not isinstance(it, dict) or it.get("is_gift") or it.get("is_bonus"):
                continue
            pid = it.get("product_id")
            if not isinstance(pid, int) or it.get("is_set"):
                continue
            qty, price = _f(it.get("quantity")), _f(it.get("price"))
            p = prod.setdefault(pid, {"rev": [0.0] * W, "qty": [0.0] * W, "cost": 0.0, "known": True, "rev_all": 0.0})
            p["rev"][i] += price * qty
            p["qty"][i] += qty
            try:
                c, known = database.line_cost(it, cost_map, set_costs)
            except Exception:
                c, known = 0.0, False
            p["cost"] += c
            p["rev_all"] += price * qty
            p["known"] = p["known"] and known
    total8 = sum(sum(v[-8:]) for v in seg["delivery"].values()) or 1
    out_seg = {}
    for d, groups in seg.items():
        rows = [{"name": n, **_summ(v, total8)} for n, v in groups.items() if sum(v[-8:]) > 0]
        out_seg[d] = sorted(rows, key=lambda r: -r["share"])
    rev8 = sum(sum(p["rev"][-8:]) for p in prod.values()) or 1
    prow = []
    for pid, p in prod.items():
        if sum(p["rev"][-12:]) <= 0:
            continue
        info = products.get(pid, {})
        s = _summ(p["rev"], rev8)
        qty8 = sum(p["qty"][-8:])
        stock = info.get("quantity")
        days_left = (stock / (qty8 / 56)) if stock is not None and qty8 > 0 else None
        margin = (1 - p["cost"] / p["rev_all"]) if p["rev_all"] > 0 and p["known"] and p["cost"] > 0 else None
        prow.append({"id": pid, "name": info.get("name") or f"#{pid}", "category": info.get("category"), **s,
                     "qty8": round(qty8, 2), "stock": stock, "days_left": round(days_left, 1) if days_left is not None else None,
                     "margin": round(margin, 4) if margin is not None else None, "active": bool(info.get("is_active", 1))})
    prow.sort(key=lambda r: -r["share"])
    ops_out = []
    for w_, o in zip(weeks, ops):
        hrs = sorted(o["hours"])
        ops_out.append({"week": w_.isoformat(), "orders": o["orders"], "revenue": round(o["revenue"]),
                        "aov": round(o["revenue"] / o["orders"]) if o["orders"] else None,
                        "cancel_rate": round(o["cancelled"] / o["all"], 4) if o["all"] else None,
                        "delivery_hours": round(hrs[len(hrs) // 2], 1) if hrs else None,
                        "repeat_share": round(o.get("repeat", 0) / o["orders"], 4) if o["orders"] else None})
    return {"weeks": [w_.isoformat() for w_ in weeks], "segments": out_seg, "dims": DIMS, "products": prow[:60],
            "ops": ops_out[-12:], "growth_points": growth_points(out_seg, prow, ops_out), "generated_at": now.isoformat()}


# "Qolgan hammasi" toifalari — ularning o'sishi "kuchaytiring" degan tavsiya bo'lolmaydi.
RESIDUAL = {"AI'siz", "To'g'ridan-to'g'ri", "Noma'lum", "Boshqa / ko'rsatilmagan", "Admin kiritgan"}


def _pct(v):
    return f"{v * 100:+.0f}%" if v is not None else "—"


def growth_points(segs: dict, prods: list[dict], ops: list[dict]) -> list[dict]:
    """Kutilgan o'zgarish so'mi × ehtimol bo'yicha tartiblangan tavsiyalar — har birida fakt va ehtimol."""
    pts = []
    for p in prods[:40]:
        if p["p_up"] is None or p["next4"] is None:
            continue
        delta = p["next4"] - p["last4"]
        fact = (f"Oxirgi 4 hafta {p['last4'] / 1e6:.1f} mln so'm ({_pct(p['change'])} oldingi 4 haftaga), tushumdagi ulushi "
                f"{p['share'] * 100:.0f}%" + (f", marjasi {p['margin'] * 100:.0f}%" if p["margin"] is not None else "")
                + (f", qoldig'i ≈ {p['days_left']:.0f} kunga" if p["days_left"] is not None else ""))
        falling = p["change"] is not None and p["change"] < -.1   # oxirgi 4 hafta tushgan — "o'smoqda" demaymiz
        if p["p_up"] >= .65 and not falling and p["days_left"] is not None and p["days_left"] < 21:
            pts.append({"kind": "product", "pid": p["id"], "title": f"{p['name']}: o'smoqda, zaxira tez tugaydi", "action": "Zaxirani hozir to'ldiring va reklamani shu mahsulotga qarating.",
                        "fact": fact, "p": p["p_up"], "value": max(delta, p["last4"] * .1)})
        elif p["p_up"] >= .65 and not falling:
            pts.append({"kind": "product", "pid": p["id"], "title": f"{p['name']}: o'sish ehtimoli yuqori", "action": "Kanal posti, bloger va to'plamlarda oldinga chiqaring.",
                        "fact": fact, "p": p["p_up"], "value": max(delta, 0) * ((p["margin"] or .25) / .25)})
        elif (p["p_up"] <= .35 or (p["change"] is not None and p["change"] < -.3)) and p["share"] >= .03:
            pts.append({"kind": "product", "pid": p["id"], "title": f"{p['name']}: tushish xavfi", "action": "Sababini tekshiring: narx, qoldiq, raqobatchi aksiyasi; aksiya yoki to'plam bilan qo'llab-quvvatlang.",
                        "fact": fact, "p": max(1 - p["p_up"], .5), "value": max(-delta, p["last4"] * .1)})
        if p["days_left"] is not None and p["days_left"] < 10 and p["share"] >= .02 and p["active"]:
            pts.append({"kind": "stock", "pid": p["id"], "title": f"{p['name']}: qoldiq ≈ {p['days_left']:.0f} kunga yetadi", "action": "Tugab qolishidan oldin buyurtma bering — tugagan haftalarda sotuv yo'qoladi.",
                        "fact": fact, "p": .9, "value": p["last4"] * .25})
    tl4 = sum(o["revenue"] for o in ops[-4:])
    tp4 = sum(o["revenue"] for o in ops[-8:-4])
    total_change = (tl4 / tp4 - 1) if tp4 > 0 else 0.0
    for d, rows in segs.items():
        for r in rows[:6]:
            # Ulushi juda katta segment butun biznes bilan birga harakatlanadi — tavsiya emas; faqat umumiydan
            # kamida 15 punkt tez yoki sekin o'zgarayotganlari (ya'ni ulushi o'zgarayotganlari) qiziq.
            if r["p_up"] is None or r["share"] < .05 or r["share"] > .8 or r["next4"] is None or r["change"] is None:
                continue
            rel = r["change"] - total_change
            if abs(rel) < .15:
                continue
            delta = r["next4"] - r["last4"]
            fact = (f"{DIMS[d]} — «{r['name']}»: oxirgi 4 hafta {r['last4'] / 1e6:.1f} mln so'm ({_pct(r['change'])}, umumiy sotuv "
                    f"{_pct(total_change)}), ulushi {r['share'] * 100:.0f}%")
            if r["p_up"] >= .7 and delta > 0 and rel > 0 and r["name"] not in RESIDUAL:
                pts.append({"kind": "segment", "title": f"«{r['name']}» o'smoqda ({DIMS[d].lower()})", "action": "Shu yo'nalishni kuchaytiring: reklama, xizmat sifati, zaxira.",
                            "fact": fact, "p": r["p_up"], "value": delta})
            elif r["p_up"] <= .3 and delta < 0 and rel < 0:
                pts.append({"kind": "segment", "title": f"«{r['name']}» pasaymoqda ({DIMS[d].lower()})", "action": "Sababini aniqlang va tuzating — bu yo'qotish.",
                            "fact": fact, "p": 1 - r["p_up"], "value": -delta})
    recent = [o for o in ops[-4:] if o["orders"]]
    before = [o for o in ops[-8:-4] if o["orders"]]
    if recent and before:
        rs = sum(o["repeat_share"] or 0 for o in recent) / len(recent)
        bs = sum(o["repeat_share"] or 0 for o in before) / len(before)
        rev4 = sum(o["revenue"] for o in recent)
        if rs < .4:
            pts.append({"kind": "aspect", "title": "Qaytgan mijozlar ulushi past", "action": "Qayta sotuv: eslatma, Keto keshbek, oylik savat, 2-buyurtma sovg'asi.",
                        "fact": f"Oxirgi 4 haftada buyurtmalarning {rs * 100:.0f}% i qaytgan mijozlardan (oldingi 4 haftada {bs * 100:.0f}%)",
                        "p": .6, "value": rev4 * (.4 - rs)})
        cr = [o["cancel_rate"] for o in recent if o["cancel_rate"] is not None]
        if cr and sum(cr) / len(cr) > .08:
            c = sum(cr) / len(cr)
            pts.append({"kind": "aspect", "title": "Bekor qilinish yuqori", "action": "Bekor qilingan buyurtmalar sababini ko'ring: to'lov, yetkazish vaqti, qoldiq.",
                        "fact": f"Oxirgi 4 haftada buyurtmalarning {c * 100:.0f}% i bekor qilingan", "p": .7, "value": rev4 * c})
        dh = [o["delivery_hours"] for o in recent if o["delivery_hours"] is not None]
        if dh and sorted(dh)[len(dh) // 2] > 48:
            pts.append({"kind": "aspect", "title": "Yetkazish sekin", "action": "Kuryer marshruti va pochta topshirish vaqtini tezlashtiring.",
                        "fact": f"Oxirgi 4 haftada yaratilgandan yetkazilgunga mediana {sorted(dh)[len(dh) // 2]:.0f} soat", "p": .5, "value": rev4 * .05})
    for x in pts:
        x["score"] = x["value"] * x["p"]
        x["p"] = round(x["p"], 3)
        x["value"] = round(x["value"])
    pts.sort(key=lambda x: -x["score"])
    return pts[:12]


async def run() -> dict:
    """Bazadan o'qib tahlil qiladi. Faqat o'qiydi."""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, user_id, phone, total, items, status, created_at, delivered_at, delivery_method, address, latitude,
                      longitude, payment_method, source, origin
                 FROM orders WHERE COALESCE(source, '') <> 'test' AND created_at IS NOT NULL""")
        prows = await conn.fetch("SELECT id, name, cost_price, quantity, category, is_active FROM products")
    try:
        set_costs = await database.get_set_costs()
    except Exception:
        set_costs = {}
    products = {r["id"]: dict(r) for r in prows}
    return analyse([dict(r) for r in rows], products, set_costs, _now())
