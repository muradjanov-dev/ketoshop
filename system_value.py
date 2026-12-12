"""
💰 Tizim foydasi (egasi, 2026-12-12: «tizim biznesga qancha foyda va manfaat va zarardan saqlayotganini qanday aniqlasak
bo'ladi? biznes egasiga baribir raqamlar kerak»).

Har raqam o'z USULI va ISHONCHI bilan — o'ylab topilmaydi, isbot darajasi yashirilmaydi:

  isbotlangan   — nazorat guruhi bilan (A/B): sovg'a olganlar vs olmaganlar (keto_gift holdout).
  model bahosi  — nazorat guruhi yo'q: «choralarsiz nima bo'lardi»ni model aytadi (Kaplan–Meier qaytish ehtimoli);
                  oraliq (80%) bilan.
  kuzatuv       — oldin/keyin farqi; sababni isbotlamaydi (tovar tugashi yo'qotishi, qarorlar jurnali).

Bo'limlar:
  1. Mijozni qaytarish — Keto sovg'a kampaniyalari (keto_ledger kind='gift'): qaytgan mijozlar vs kutilgani
     (nazorat guruhi yoki model), qo'shimcha sotuv × yalpi marja − ishlatilgan Keto (chegirma xarajati).
  2. Tovar tugashi — tugash sabab yo'qotilgan sotuv (haftalik talab bahosi): oxirgi 4 hafta vs oldingi 4 hafta.
  3. Qarorlar jurnali — «Bajarildi» qarorlari: keyingi 28 kun vs oldingi 28 kun.
  4. Xarajat — AI tokenlari (ai_usage, USD → so'm, cbu.uz kursi).
  ROI = isbotlangan + model bahosidagi qo'shimcha foyda ÷ xarajat (kuzatuvlar ROI ga kirmaydi).

Faqat o'qiydi.
"""
from __future__ import annotations

import logging
import math
from datetime import date, datetime, timedelta, timezone

logger = logging.getLogger(__name__)

WINDOW = 30          # sovg'adan keyin necha kun ichida qaytishi kuzatiladi
# Prognoz tizimining o'z AI xarajati (ROI shu bilan): AI xulosa, tashqi signallar, kanal qidiruvi. AI sotuvchi,
# izohlar va boshqalar — boshqa tizimlar, ROI ga kirmaydi (12.12: butun AI $45 ni ROI ga qo'yish noto'g'ri edi).
FORECAST_TAGS = (" · xulosa", " · signallar", " · kanallar")
TZ = timedelta(hours=5)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ───────────────────────── 1. mijozni qaytarish ─────────────────────────

def campaign_effect(orders: list[dict], recipients: dict[int, datetime], control: dict[int, datetime] | None,
                    margin: float, keto_used: float, now: datetime) -> dict:
    """Bitta kampaniya. orders — {user_id, created_at, total} (bekor qilinmagan, ichki emas); recipients/control —
    user_id → sovg'a vaqti. Qaytgan = sovg'adan keyin WINDOW kun ichida buyurtma bergan.
    Nazorat guruhi bo'lsa — isbotlangan (farq), bo'lmasa — Kaplan–Meier qaytish ehtimoli bilan kutilgani."""
    import decision_intel as di
    by_user: dict[int, list[dict]] = {}
    for o in orders:
        if o.get("user_id"):
            by_user.setdefault(int(o["user_id"]), []).append(o)
    for v in by_user.values():
        v.sort(key=lambda o: o["created_at"])

    def outcome(group: dict[int, datetime]):
        back, revenue, elapsed = 0, 0.0, []
        for uid, t0 in group.items():
            w = min(WINDOW, max(0.0, (now - t0).total_seconds() / 86400))
            elapsed.append(w)
            after = [o for o in by_user.get(uid, []) if t0 < o["created_at"] <= t0 + timedelta(days=w)]
            if after:
                back += 1
                revenue += sum(float(o.get("total") or 0) for o in after)
        return back, revenue, (sum(elapsed) / len(elapsed) if elapsed else 0.0)

    n = len(recipients)
    back, revenue, days = outcome(recipients)
    out = {"recipients": n, "returned": back, "revenue": round(revenue), "days": round(days, 1),
           "aov": round(revenue / back) if back else None, "keto_used": round(keto_used)}
    if control:
        cb, crev, _ = outcome(control)
        rate_t, rate_c = back / n if n else 0.0, cb / len(control)
        extra = (rate_t - rate_c) * n
        se = math.sqrt(rate_t * (1 - rate_t) / max(n, 1) + rate_c * (1 - rate_c) / max(len(control), 1)) * n
        out.update(method="isbotlangan", control=len(control), control_returned=cb, expected=round(rate_c * n, 1))
    else:
        # Model: shu kungacha bo'lgan qayta xaridlar oraliqlari bo'yicha Kaplan–Meier → har mijoz uchun
        # «r kun jim bo'lgan mijoz keyingi w kunda qaytadi» ehtimoli = (S(r) − S(r + w)) ÷ S(r).
        t_first = min(recipients.values()) if recipients else now
        durations, events = [], []
        for uid, os_ in by_user.items():
            ds = [o["created_at"] for o in os_ if o["created_at"] < t_first]
            for a, b in zip(ds, ds[1:]):
                durations.append((b - a).total_seconds() / 86400)
                events.append(1)
            if len(ds) >= 1:
                durations.append((t_first - ds[-1]).total_seconds() / 86400)
                events.append(0)
        curve = di.kaplan_meier(durations, events, di.KM_MIN_AT_RISK) if durations else []
        ps = []
        for uid, t0 in recipients.items():
            prev = [o["created_at"] for o in by_user.get(uid, []) if o["created_at"] < t0]
            if not prev or not curve:
                continue
            r = (t0 - prev[-1]).total_seconds() / 86400
            w = min(WINDOW, max(0.0, (now - t0).total_seconds() / 86400))
            sr = di.s_at(curve, r)
            ps.append(max(0.0, (sr - di.s_at(curve, r + w)) / sr) if sr > 1e-9 else 0.0)
        expected = sum(ps)
        extra = back - expected
        se = math.sqrt(sum(p * (1 - p) for p in ps))
        out.update(method="model bahosi", expected=round(expected, 1))
    aov = revenue / back if back else 0.0
    profit = extra * aov * margin - keto_used
    out.update(extra_customers=round(extra, 1), extra_low=round(extra - 1.28 * se, 1), extra_high=round(extra + 1.28 * se, 1),
               extra_revenue=round(extra * aov), profit=round(profit),
               profit_low=round((extra - 1.28 * se) * aov * margin - keto_used),
               profit_high=round((extra + 1.28 * se) * aov * margin - keto_used))
    return out


# ───────────────────────── 2. tovar tugashi ─────────────────────────

def stockout_loss(weeks: list[dict]) -> dict | None:
    """Tugash sabab yo'qotilgan sotuv: hafta sotuvi × oos ÷ (1 − oos) (prognoz talabni shunday tiklaydi).
    Oxirgi 4 tugagan hafta vs oldingi 4 hafta — kuzatuv."""
    done = [w for w in weeks if not w.get("partial")]
    if len(done) < 8:
        return None

    def lost(w):
        oos = min(.5, max(0.0, float(w.get("oos_share") or 0)))
        return float(w.get("value") or 0) * oos / (1 - oos)
    last, prev = done[-4:], done[-8:-4]
    a, b = sum(map(lost, last)), sum(map(lost, prev))
    return {"last4": round(a), "prev4": round(b), "change": round(a - b),
            "weeks": [{"week": w["week"], "lost": round(lost(w))} for w in done[-8:]]}


# ───────────────────────── yig'ish ─────────────────────────

async def report(weeks: list[dict] | None = None) -> dict:
    import database
    import decision_intel as di
    now = _now()
    out: dict = {"generated_at": now.isoformat(), "sections": {}}
    try:
        stats = await database.get_admin_stats("90d")
        margin = (stats.get("gross_margin_pct") or 30) / 100
    except Exception:
        margin = .3
    out["margin"] = margin
    internal = set(database.LEADERBOARD_EXCLUDED_USER_IDS)
    async with database.pool.acquire() as conn:
        orders = [dict(r) for r in await conn.fetch(
            f"""SELECT user_id, created_at, total FROM orders
                 WHERE {database.SALE_SQL} AND COALESCE(source, '') NOT IN ('test', 'b2b', 'manual')
                   AND user_id IS NOT NULL""")]
        orders = [o for o in orders if o["user_id"] not in internal]
        gifts = await conn.fetch("SELECT user_id, note, MIN(created_at) AS t, SUM(amount) AS amt FROM keto_ledger "
                                 "WHERE kind = 'gift' GROUP BY user_id, note")
        try:
            groups = await conn.fetch("SELECT campaign, user_id, grp, created_at FROM keto_gift_groups")
        except Exception:
            groups = []
        redeems = [dict(r) for r in await conn.fetch(
            "SELECT user_id, created_at, -amount AS used FROM keto_ledger WHERE kind = 'redeem' AND created_at >= $1",
            now - timedelta(days=150))]
        ai_rows = await conn.fetch("SELECT model, COALESCE(SUM(cost_usd), 0) AS usd FROM ai_usage WHERE day >= $1 "
                                   "GROUP BY model", (now + TZ).date() - timedelta(days=30))
        try:
            usd = await conn.fetchval("SELECT rate FROM fx_weekly WHERE ccy = 'USD' ORDER BY week DESC LIMIT 1")
        except Exception:
            usd = None
    camps: dict[str, dict] = {}
    gift_amt: dict[tuple, float] = {}
    for g in gifts:
        camps.setdefault(g["note"] or "?", {})[int(g["user_id"])] = g["t"]
        gift_amt[(g["note"] or "?", int(g["user_id"]))] = float(g["amt"] or 0)
    ctrl: dict[str, dict] = {}
    for g in groups:
        if g["grp"] == "control":
            ctrl.setdefault(g["campaign"], {})[int(g["user_id"])] = g["created_at"]
    rows = []
    for name, rec in sorted(camps.items(), key=lambda kv: min(kv[1].values())):
        # chegirma xarajati: sovg'adan KEYIN ishlatilgan Keto, har mijozga sovg'a miqdorigacha
        keto_used = sum(min(gift_amt.get((name, uid), 0.0),
                            sum(float(x["used"] or 0) for x in redeems if x["user_id"] == uid and x["created_at"] > t0))
                        for uid, t0 in rec.items())
        try:
            r = campaign_effect(orders, rec, ctrl.get(name), margin, keto_used, now)
            r.update(campaign=name, started=min(rec.values()).isoformat())
            rows.append(r)
        except Exception:
            logger.warning("system value: campaign %s failed", name, exc_info=True)
    out["sections"]["retention"] = rows
    out["sections"]["stockout"] = stockout_loss(weeks or []) if weeks else None
    try:
        decs = await di.decisions_for_panel()
    except Exception:
        decs = []
    done = [d for d in decs if d["status"] == "done"]
    measured = [d for d in done if d.get("actual") is not None]
    out["sections"]["decisions"] = {"total": len(decs), "done": len(done), "measured": len(measured),
                                    "change_sum": round(sum((d["actual"] - (d["baseline"] or 0)) for d in measured)),
                                    "items": [{"title": d["title"], "change": d.get("change"), "review_in": d.get("review_in")}
                                              for d in done[:10]]}
    rate = float(usd) if usd else None
    all_usd = sum(float(r["usd"] or 0) for r in ai_rows)
    fc_usd = sum(float(r["usd"] or 0) for r in ai_rows if str(r["model"]).endswith(FORECAST_TAGS))
    cost_som = fc_usd * rate if rate else None
    out["sections"]["cost"] = {"ai_usd_30d": round(fc_usd, 2), "all_ai_usd_30d": round(all_usd, 2), "usd_rate": rate,
                               "ai_som_30d": round(cost_som) if cost_som is not None else None}
    # ROI faqat to'liq kuzatilgan (WINDOW kun) yoki nazorat guruhli kampaniyalar bilan — erta «0×» adashtirmasin
    ready = [r for r in rows if r["days"] >= WINDOW or r["method"] == "isbotlangan" and r["days"] >= 7]
    proven = sum(r["profit"] for r in ready)
    pending = [r for r in rows if r not in ready]
    out["roi"] = {"benefit": round(proven), "cost": round(cost_som) if cost_som else None,
                  "ratio": round(proven / cost_som, 1) if ready and cost_som and cost_som > 0 else None,
                  "pending": [{"campaign": r["campaign"], "days_left": round(max(0, WINDOW - r["days"]))} for r in pending],
                  "note": "faqat isbotlangan va model bahosidagi foyda (to'liq kuzatilgan kampaniyalar); xarajat — "
                          "prognoz tizimining o'z AI xarajati; kuzatuvlar (tugash, qarorlar) ROI ga kirmaydi"}
    return out


def text(rep: dict) -> str:
    """Adminlarga qisqa hisobot."""
    som = lambda v: f"{int(round(v)):,}".replace(",", " ")  # noqa: E731
    lines = ["💰 <b>Tizim foydasi</b> — raqamlar usuli bilan", ""]
    ret = rep["sections"].get("retention") or []
    if ret:
        lines.append("👥 <b>Mijozni qaytarish (Keto sovg'a)</b>")
        for r in ret:
            how = "✅ isbotlangan (nazorat guruhi)" if r["method"] == "isbotlangan" else "📐 model bahosi (nazorat guruhisiz)"
            lines.append(f"• {r['campaign']}: {r['recipients']} mijoz, {r['days']:g} kunda {r['returned']} tasi qaytdi "
                         f"(kutilgan {r['expected']:g}) → qo'shimcha ~{r['extra_customers']:g} mijoz "
                         f"[{r['extra_low']:g}…{r['extra_high']:g}], foyda ~{som(r['profit'])} so'm "
                         f"[{som(r['profit_low'])}…{som(r['profit_high'])}]. {how}")
    so = rep["sections"].get("stockout")
    if so:
        lines += ["", "📦 <b>Tovar tugashi</b> (kuzatuv)",
                  f"• Yo'qotilgan sotuv: oxirgi 4 hafta {som(so['last4'])} so'm, oldingi 4 hafta {som(so['prev4'])} so'm "
                  f"({'+' if so['change'] >= 0 else '−'}{som(abs(so['change']))})."]
    dc = rep["sections"].get("decisions") or {}
    if dc.get("done"):
        lines += ["", "🎯 <b>Qarorlar</b> (kuzatuv: oldin/keyin)",
                  f"• Bajarilgan {dc['done']} ta, natijasi o'lchangan {dc['measured']} ta."]
    c = rep["sections"].get("cost") or {}
    roi = rep.get("roi") or {}
    lines += ["", "💸 <b>Prognoz tizimi xarajati</b> (AI xulosa, signallar, kanallar, 30 kun): ${:.2f}".format(
        c.get("ai_usd_30d") or 0) + (f" ≈ {som(c['ai_som_30d'])} so'm" if c.get("ai_som_30d") else "")
        + (" · butun AI (sotuvchi, izohlar va b.): ${:.2f}".format(c["all_ai_usd_30d"]) if c.get("all_ai_usd_30d") else "")]
    if roi.get("ratio") is not None:
        lines.append(f"📈 <b>ROI</b>: {roi['ratio']:g}× (foyda {som(roi['benefit'])} ÷ xarajat {som(roi['cost'])})")
    elif roi.get("pending"):
        lines.append("📈 <b>ROI</b>: hali erta — " + ", ".join(
            f"{p['campaign']} {p['days_left']} kundan keyin baholanadi" for p in roi["pending"]))
    lines += ["", "<i>✅ isbotlangan — nazorat guruhi bilan; 📐 model bahosi — «chorasiz nima bo'lardi»ni model aytadi; "
                  "kuzatuv — sababni isbotlamaydi.</i>"]
    return "\n".join(lines)


async def scheduler_loop(bot) -> None:
    """Har oyning 1-kuni 10:00 (Toshkent) — adminlarga «💰 Tizim foydasi», bir marta (claim kaliti)."""
    import asyncio
    import database
    from config import ADMIN_IDS
    await asyncio.sleep(300)
    while True:
        try:
            now = _now() + TZ
            if now.day == 1 and 10 <= now.hour < 21 and await database.claim_release_notes(f"system_value_{now:%Y-%m}"):
                weeks = (await database.get_weekly_sales()).get("weeks") or []
                body = text(await report(weeks))
                for aid in dict.fromkeys(ADMIN_IDS):
                    try:
                        await bot.send_message(aid, body, parse_mode="HTML", disable_web_page_preview=True)
                    except Exception as exc:
                        logger.warning("system value to %s failed: %s", aid, exc)
        except Exception:
            logger.exception("system value tick failed")
        await asyncio.sleep(1800)
