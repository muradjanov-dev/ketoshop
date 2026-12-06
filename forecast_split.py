"""
🧩 Sotuvni bo'laklarga ajratish (owner, 2026-12-06: "Agar bu ishlar foydali va effektiv va bezarar bo'lsa qilaver").

  CHAKANA  — bot / sayt / ilova / oddiy qo'lda buyurtmalar: ko'p, mayda, haftadan-haftaga tekisroq.
  KATTA    — ulgurji (B2B) va summasi ≥ model.large_order_sum (standart 1.5 mln) bo'lgan buyurtmalar: kam, lekin
             kelgan haftani sakratadi.
  TUSHUM = BUYURTMALAR SONI × O'RTACHA CHEK — o'sish xaridor ko'payganidanmi yoki savat kattalashganidanmi, alohida.

Kunlik qatlam (Toshkent kuni) — forecast_3d.py (3 kunlik prognoz va tekshiruv) shundan foydalanadi.
Faqat o'qiydi. Bu yerdagi bo'laklar modellar reytingiga yangi modellar bo'lib kiradi (forecast_zoo: split_*)
va asosiy prognozga faqat backtest'da yaxshiroq bo'lsagina ta'sir qiladi — ya'ni zararsiz.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

import database

LARGE_DEFAULT = 1_500_000


def threshold(cfg: dict | None) -> float:
    return float(((cfg or {}).get("model") or {}).get("large_order_sum") or LARGE_DEFAULT)


async def daily(conn, large_sum: float) -> dict[date, dict]:
    """Toshkent kuni → {value, orders, large_value, large_orders} (bekor qilinmagan, test'siz, B2B bilan)."""
    tz = timedelta(hours=database.DISPLAY_TZ_OFFSET_HOURS)
    rows = await conn.fetch(
        f"""SELECT created_at, total, source FROM orders
             WHERE {database.SALE_SQL} AND COALESCE(source, '') <> 'test' AND created_at IS NOT NULL""")
    out: dict[date, dict] = {}
    for r in rows:
        d = (r["created_at"] + tz).date()
        t = float(r["total"] or 0)
        row = out.setdefault(d, {"value": 0.0, "orders": 0, "large_value": 0.0, "large_orders": 0})
        row["value"] += t
        row["orders"] += 1
        if (r["source"] or "") == "b2b" or t >= large_sum:
            row["large_value"] += t
            row["large_orders"] += 1
    return out


def weekly(days: dict[date, dict]) -> dict[date, dict]:
    """Kunlik → dushanba haftasi: retail_value/orders va large_value/orders."""
    out: dict[date, dict] = {}
    for d, r in days.items():
        wk = d - timedelta(days=d.weekday())
        o = out.setdefault(wk, {"retail_value": 0.0, "retail_orders": 0, "large_value": 0.0, "large_orders": 0})
        o["retail_value"] += r["value"] - r["large_value"]
        o["retail_orders"] += r["orders"] - r["large_orders"]
        o["large_value"] += r["large_value"]
        o["large_orders"] += r["large_orders"]
    return {k: {kk: (round(vv) if isinstance(vv, float) else vv) for kk, vv in v.items()} for k, v in out.items()}


def series_days(days: dict[date, dict], first: date | None = None, last: date | None = None) -> list[dict]:
    """Bo'sh kunlar 0 bilan to'ldirilgan uzluksiz kunlik qator."""
    if not days:
        return []
    first = first or min(days)
    last = last or max(days)
    out, d = [], first
    while d <= last:
        r = days.get(d) or {"value": 0.0, "orders": 0, "large_value": 0.0, "large_orders": 0}
        out.append({"day": d, **r})
        d += timedelta(days=1)
    return out


# ───────────────────────── soni × chek va chakana/katta ─────────────────────────

def _aov(v, n):
    return v / n if n else None


def decompose(weeks: list[dict]) -> dict:
    """Panel uchun: oxirgi 8 tugagan hafta jadvali va oxirgi 4 hafta vs oldingi 4 hafta — tushum o'zgarishining
    qancha qismi buyurtmalar sonidan, qanchasi o'rtacha chekdan, qanchasi katta buyurtmalardan."""
    done = [w for w in weeks if not w.get("partial") and "retail_orders" in w]
    if len(done) < 8:
        return {"ready": False}
    rows = [{"week": w["week"], "orders": w["retail_orders"], "aov": _aov(w["retail_value"], w["retail_orders"]),
             "retail": w["retail_value"], "large": w["large_value"], "large_orders": w["large_orders"],
             "total": w["retail_value"] + w["large_value"]} for w in done[-8:]]
    a, b = rows[-4:], rows[:4]
    n1, n0 = sum(r["orders"] for r in a), sum(r["orders"] for r in b)
    r1, r0 = sum(r["retail"] for r in a), sum(r["retail"] for r in b)
    l1, l0 = sum(r["large"] for r in a), sum(r["large"] for r in b)
    aov1, aov0 = _aov(r1, n1), _aov(r0, n0)
    out = {"ready": True, "rows": rows, "orders_last4": n1, "orders_prev4": n0, "aov_last4": aov1, "aov_prev4": aov0,
           "retail_last4": r1, "retail_prev4": r0, "large_last4": l1, "large_prev4": l0,
           "large_share": (l1 / (r1 + l1)) if (r1 + l1) else 0}
    if aov0 and n0:
        # Δ chakana = (N1 − N0)·AOV0 [xaridor soni] + N1·(AOV1 − AOV0) [chek]
        out["delta_from_orders"] = (n1 - n0) * aov0
        out["delta_from_aov"] = n1 * (aov1 - aov0) if aov1 else 0
    out["delta_from_large"] = l1 - l0
    return out


def split_forecast(S: list[dict], extra: dict[str, dict], H: int, model: str = "ses") -> list[float] | None:
    """Log talab prognozi: chakana buyurtmalar soni (log, SES/Holt/4 hafta o'rtachasi) × o'rtacha chek (oxirgi 8 hafta
    medianasi) + katta buyurtmalar (oxirgi 12 hafta o'rtachasi). extra: hafta → retail_/large_ maydonlari.
    S dagi talab tuzatmasi (tovar tugashi) chakanaga qo'llanadi. Ma'lumot yetarli bo'lmasa — None."""
    import forecast_zoo as fz
    rows = [extra.get(p["week"]) for p in S]
    if len(S) < 8 or any(r is None for r in rows[-8:]):
        return None
    orders, aovs, large = [], [], []
    for p, r in zip(S, rows):
        if r is None:
            continue
        lift = p["v"] / p["raw"] if p.get("raw") else 1.0  # tovar tugagan haftada talabga ko'tarish
        n = max(r["retail_orders"], 0) * lift
        orders.append(math.log(max(n, 1.0)))
        if r["retail_orders"] > 0:
            aovs.append(r["retail_value"] / r["retail_orders"])
        large.append(max(0.0, r["large_value"]))
    if len(orders) < 8 or not aovs:
        return None
    f = {"ses": fz.m_ses, "holt": fz.m_holt, "mean4": fz.m_mean(4)}[model]
    n_fc = f(orders, H)
    aov = sorted(aovs[-8:])[len(aovs[-8:]) // 2]
    lg = sum(large[-12:]) / len(large[-12:])
    return [math.log(max(1.0, math.exp(x) * aov + lg)) for x in n_fc]
