"""
📦 Prognoz uchun tizimning o'zidan olinadigan ma'lumot (owner, 2026-12-06: "ombor tarixini
avtomatik yozib boradigan qil"; "Bizda meta tokeni bor ... shundan foydalan"; "aksiya
belgilanganini tizimdan o'zing ham bilasan"; "foyda marjasini dashboarddagi raqamlardan
olgin"; "tovar tugab qolganini ham o'zing admin paneldan aniqla").

Adminlar hech narsa kiritishi shart emas — hammasi bazadan:

  OMBOR TARIXI   har 30 daqiqada products.quantity → product_stock_daily (kun × mahsulot:
                 oxirgi qoldiq, kun ichidagi eng kami, necha marta tekshirildi, nechtasida 0).
                 Undan oldingi davr uchun restock_waitlist: xaridor «🔔 Kelganda xabar
                 bering» bosgan payt mahsulot tugagan, notified_at — qaytgan payt.
  TOVAR TUGASHI  haftalik oos_share = Σ (mahsulotning sotuvdagi ulushi × tugagan kunlar / 7).
  AKSIYA         buyurtma qatorlarida asl narx va chegirma bor (mahsulot aksiyasi — steviya,
                 botdagi 10%, YANGI5): haftalik disc_share = chegirma so'm / asl narx so'm.
                 Sovg'a va bonus qatorlari (is_gift / is_bonus): gift_share = sovg'ali buyurtmalar
                 ulushi. Kampaniya sanalari (promotions, gift_campaigns) panelda ko'rinadi.
  META           botga ulangan token (meta_ads.token()) bilan reklama hisoblarining kunlik
                 sarfi, ko'rishlar, qamrov, bosishlar → meta_insights_daily.
  MARJA          dashboard'ning o'zi: get_admin_stats(oxirgi 90 kun).net_margin_pct.

Hech kimga xabar yubormaydi, faqat o'qiydi va o'z jadvallariga yozadi.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timedelta, timezone

import database

logger = logging.getLogger(__name__)

TK = timedelta(hours=5)
STOCK_EVERY = 1800          # soniya
DISC_UNIT = 0.10            # «bitta aksiya haftasi» = tushumning 10% i chegirma (08–14.10 dagi kabi)
META_START = date(2026, 4, 27)

_tables_ready = False


def _now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_stock_daily (
                day DATE NOT NULL,
                product_id INTEGER NOT NULL,
                qty_last DOUBLE PRECISION,
                qty_min DOUBLE PRECISION,
                price DOUBLE PRECISION,
                discount_percent INTEGER,
                active BOOLEAN,
                samples INTEGER NOT NULL DEFAULT 0,
                out_samples INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (day, product_id)
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS fx_weekly (
                week DATE NOT NULL,
                ccy TEXT NOT NULL,
                rate DOUBLE PRECISION NOT NULL,
                PRIMARY KEY (week, ccy)
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS meta_insights_daily (
                day DATE PRIMARY KEY,
                spend_usd DOUBLE PRECISION NOT NULL DEFAULT 0,
                impressions BIGINT NOT NULL DEFAULT 0,
                reach BIGINT NOT NULL DEFAULT 0,
                clicks BIGINT NOT NULL DEFAULT 0,
                fetched_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
    _tables_ready = True


# ───────────────────────── ombor tarixi ─────────────────────────

async def snapshot_stock() -> int:
    """Hozirgi qoldiq — bugungi (Toshkent) qatorga qo'shiladi. Faol va sotuvdagi mahsulotlar."""
    await ensure_tables()
    day = (_now_utc() + TK).date()
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, COALESCE(quantity, 0) AS q, price, COALESCE(discount_percent, 0) AS d, is_active
                 FROM products WHERE is_active = 1""")
        for r in rows:
            q = float(r["q"])
            await conn.execute(
                """INSERT INTO product_stock_daily (day, product_id, qty_last, qty_min, price, discount_percent, active,
                                                   samples, out_samples, updated_at)
                   VALUES ($1, $2, $3, $3, $4, $5, TRUE, 1, $6, NOW() AT TIME ZONE 'UTC')
                   ON CONFLICT (day, product_id) DO UPDATE SET
                       qty_last = EXCLUDED.qty_last, qty_min = LEAST(product_stock_daily.qty_min, EXCLUDED.qty_last),
                       price = EXCLUDED.price, discount_percent = EXCLUDED.discount_percent,
                       samples = product_stock_daily.samples + 1,
                       out_samples = product_stock_daily.out_samples + EXCLUDED.out_samples,
                       updated_at = NOW() AT TIME ZONE 'UTC'""",
                day, r["id"], q, float(r["price"] or 0), int(r["d"]), 1 if q <= 0 else 0)
    return len(rows)


async def stock_loop(bot=None) -> None:
    await asyncio.sleep(120)
    while True:
        try:
            await snapshot_stock()
        except Exception:
            logger.exception("stock snapshot failed")
        await asyncio.sleep(STOCK_EVERY)


# ───────────────────────── Meta reklama ─────────────────────────

async def fetch_meta_daily(since: date | None = None) -> dict:
    """Botga ulangan Meta token bilan kunlik sarf/ko'rish — bo'shliqlar to'ldiriladi."""
    import aiohttp
    import meta_ads
    if not meta_ads.token():
        await meta_ads.load_token()
    if not meta_ads.token():
        return {"ok": False, "reason": "Meta token yo'q"}
    await ensure_tables()
    async with database.pool.acquire() as conn:
        last = await conn.fetchval("SELECT MAX(day) FROM meta_insights_daily")
    today = (_now_utc() + TK).date()
    start = since or (last - timedelta(days=3) if last else META_START)  # oxirgi kunlar qayta (Meta kech yangilaydi)
    per_day: dict[date, dict] = {}
    async with aiohttp.ClientSession() as session:
        ids = await meta_ads.account_ids(session)
        for acc in ids:
            params = {"fields": "spend,impressions,reach,clicks", "level": "account", "time_increment": 1, "limit": 500,
                      "time_range": json.dumps({"since": start.isoformat(), "until": today.isoformat()})}
            path = f"act_{acc}/insights"
            try:
                data = await meta_ads._get(session, path, **params)
                while True:
                    for r in data.get("data", []):
                        d = date.fromisoformat(r["date_start"])
                        row = per_day.setdefault(d, {"spend": 0.0, "impressions": 0, "reach": 0, "clicks": 0})
                        row["spend"] += meta_ads._f(r.get("spend"))
                        for k in ("impressions", "reach", "clicks"):
                            row[k] += int(meta_ads._f(r.get(k)))
                    nxt = (data.get("paging") or {}).get("next")
                    if not nxt:
                        break
                    async with session.get(nxt, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                        data = await resp.json(content_type=None)
                    if "error" in data:
                        break
            except Exception as exc:
                logger.warning("meta daily insights act_%s failed: %s", acc, exc)
    async with database.pool.acquire() as conn:
        for d, r in per_day.items():
            await conn.execute(
                """INSERT INTO meta_insights_daily (day, spend_usd, impressions, reach, clicks, fetched_at)
                   VALUES ($1, $2, $3, $4, $5, NOW() AT TIME ZONE 'UTC')
                   ON CONFLICT (day) DO UPDATE SET spend_usd = $2, impressions = $3, reach = $4, clicks = $5,
                                                  fetched_at = NOW() AT TIME ZONE 'UTC'""",
                d, r["spend"], r["impressions"], r["reach"], r["clicks"])
    return {"ok": True, "days": len(per_day), "since": start.isoformat()}


# ───────────────────────── valyuta kurslari ─────────────────────────

FX_CCY = ("USD", "RUB", "CNY", "KZT")  # dollar; Rossiya va Qozog'iston bozori; Xitoy — steviya/eritritol xom ashyosi


async def fetch_fx(first_week: date | None = None) -> dict:
    """Markaziy bank (cbu.uz) arxivi: har haftaning dushanbasidagi kurs, bitta so'rovda hamma valyuta.
    Yo'q haftalarnigina so'raydi; joriy hafta har kuni yangilanadi."""
    import aiohttp
    await ensure_tables()
    today = (_now_utc() + TK).date()
    this_week = today - timedelta(days=today.weekday())
    async with database.pool.acquire() as conn:
        if first_week is None:
            first = await conn.fetchval(f"SELECT MIN(created_at) FROM orders WHERE {database.SALE_SQL}")
            if not first:
                return {"ok": False, "reason": "buyurtma yo'q"}
            d = (first + TK).date()
            first_week = d - timedelta(days=d.weekday())
        have = {r["week"] for r in await conn.fetch("SELECT DISTINCT week FROM fx_weekly WHERE ccy = 'USD'")}
    weeks, w = [], first_week
    while w <= this_week:
        if w not in have or w == this_week:
            weeks.append(w)
        w += timedelta(days=7)
    got = 0
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        for wk in weeks:
            try:
                async with session.get(f"https://cbu.uz/uz/arkhiv-kursov-valyut/json/all/{wk.isoformat()}/",
                                       headers={"User-Agent": "ketoshop-forecast/1.0"}) as resp:
                    rows = await resp.json(content_type=None)
            except Exception as exc:
                logger.warning("cbu fx %s failed: %s", wk, exc)
                continue
            async with database.pool.acquire() as conn:
                for r in rows if isinstance(rows, list) else []:
                    if r.get("Ccy") in FX_CCY:
                        rate = _num(r.get("Rate")) / max(1.0, _num(r.get("Nominal")) or 1.0)
                        if rate > 0:
                            await conn.execute("""INSERT INTO fx_weekly (week, ccy, rate) VALUES ($1, $2, $3)
                                                  ON CONFLICT (week, ccy) DO UPDATE SET rate = $3""", wk, r["Ccy"], rate)
                            got += 1
            await asyncio.sleep(0.2)
    return {"ok": True, "weeks": len(weeks), "rates": got}


# ───────────────────────── haftalik qo'shimchalar ─────────────────────────

def _items(raw) -> list[dict]:
    if isinstance(raw, list):
        return raw
    try:
        v = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return v if isinstance(v, list) else []


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def order_week_stats(orders: list[dict], week_of) -> tuple[dict, dict]:
    """orders: {created_at, items}. Qaytaradi: hafta → {disc, gross, gift_orders, orders}; mahsulot → so'm."""
    weeks: dict = {}
    product_rev: dict[int, float] = {}
    for o in orders:
        w = week_of(o["created_at"])
        row = weeks.setdefault(w, {"disc": 0.0, "gross": 0.0, "gift_orders": 0, "orders": 0})
        row["orders"] += 1
        gift = False
        for it in _items(o["items"]):
            if not isinstance(it, dict):
                continue
            if it.get("is_gift") or it.get("is_bonus"):
                gift = True
                continue
            qty, price = _num(it.get("quantity")), _num(it.get("price"))
            base = _num(it.get("original_price")) or price
            if base <= 0 or qty <= 0:
                continue
            row["gross"] += base * qty
            row["disc"] += max(0.0, base - price) * qty
            pid = it.get("product_id")
            if isinstance(pid, int) and not it.get("is_set"):
                product_rev[pid] = product_rev.get(pid, 0.0) + price * qty
        row["gift_orders"] += 1 if gift else 0
    return weeks, product_rev


def out_days(intervals: list[tuple[datetime, datetime]], logged: dict[date, float], day: date) -> float:
    """Bir mahsulot shu kuni qancha tugagan bo'lgan (0..1): yozilgan kun bo'lsa — o'sha, aks holda waitlist."""
    if day in logged:
        return logged[day]
    start = datetime.combine(day, datetime.min.time())
    end = start + timedelta(days=1)
    secs = sum(max(0.0, (min(b, end) - max(a, start)).total_seconds()) for a, b in intervals)
    return min(1.0, secs / 86400)  # kunning qancha qismi tugagan holda o'tdi


async def weekly_extras(conn, first_week: date, this_week: date) -> dict:
    """Hafta → {disc_share, gift_share, oos_share, meta_impr, meta_spend_usd}. Har bir qism alohida himoyalangan."""
    tz = timedelta(hours=database.DISPLAY_TZ_OFFSET_HOURS)

    def week_of(ts: datetime) -> date:
        d = (ts + tz).date()
        return d - timedelta(days=d.weekday())

    out: dict[date, dict] = {}
    weeks = []
    w = first_week
    while w <= this_week:
        weeks.append(w)
        out[w] = {}
        w += timedelta(days=7)
    product_rev: dict[int, float] = {}
    try:
        orders = await conn.fetch(
            f"""SELECT created_at, items FROM orders
                 WHERE {database.SALE_SQL} AND COALESCE(source, '') NOT IN ('test', 'b2b') AND created_at IS NOT NULL""")
        stats, product_rev = order_week_stats([dict(o) for o in orders], week_of)
        for wk, r in stats.items():
            if wk in out:
                out[wk]["disc_share"] = round(r["disc"] / r["gross"], 5) if r["gross"] else 0.0
                out[wk]["gift_share"] = round(r["gift_orders"] / r["orders"], 5) if r["orders"] else 0.0
    except Exception:
        logger.warning("forecast extras: discounts unavailable", exc_info=True)
    try:
        await ensure_tables()
        total = sum(product_rev.values())
        share = {p: v / total for p, v in product_rev.items() if total and v > 0}
        now = _now_utc()
        qty_now = {r["id"]: float(r["q"]) for r in await conn.fetch("SELECT id, COALESCE(quantity, 0) AS q FROM products")}
        intervals: dict[int, list] = {}
        for r in await conn.fetch("SELECT product_id, created_at, notified_at FROM restock_waitlist"):
            end = r["notified_at"] or (now if qty_now.get(r["product_id"], 1) <= 0 else r["created_at"] + timedelta(days=3))
            intervals.setdefault(r["product_id"], []).append((r["created_at"] + tz, end + tz))
        logged: dict[int, dict[date, float]] = {}
        for r in await conn.fetch("SELECT day, product_id, samples, out_samples FROM product_stock_daily WHERE samples > 0"):
            logged.setdefault(r["product_id"], {})[r["day"]] = r["out_samples"] / r["samples"]
        for wk in weeks:
            s = 0.0
            for pid, sh in share.items():
                days = sum(out_days(intervals.get(pid, []), logged.get(pid, {}), wk + timedelta(days=i)) for i in range(7))
                s += sh * days / 7
            out[wk]["oos_share"] = round(s, 5)
    except Exception:
        logger.warning("forecast extras: stock-outs unavailable", exc_info=True)
    try:
        await ensure_tables()
        for r in await conn.fetch("SELECT week, ccy, rate FROM fx_weekly"):
            if r["week"] in out:
                out[r["week"]]["fx_" + r["ccy"].lower()] = round(float(r["rate"]), 4)
    except Exception:
        logger.warning("forecast extras: fx unavailable", exc_info=True)
    try:  # 🧩 chakana va katta buyurtmalar (forecast_split.py)
        import forecast_split
        cfg = json.loads((__import__("pathlib").Path(__file__).parent / "forecast_config.json").read_text(encoding="utf-8"))
        days = await forecast_split.daily(conn, forecast_split.threshold(cfg))
        for wk, v in forecast_split.weekly(days).items():
            if wk in out:
                out[wk].update(v)
    except Exception:
        logger.warning("forecast extras: split unavailable", exc_info=True)
    try:
        import channel_discovery
        await channel_discovery.ensure_tables()
        for wk, v in (await channel_discovery.competitor_weekly(conn, tz)).items():
            if wk in out:
                out[wk]["comp_index"] = round(v, 4)
    except Exception:
        logger.warning("forecast extras: competitors unavailable", exc_info=True)
    try:
        await ensure_tables()
        for r in await conn.fetch("SELECT day, spend_usd, impressions FROM meta_insights_daily"):
            wk = r["day"] - timedelta(days=r["day"].weekday())
            if wk in out:
                o = out[wk]
                o["meta_impr"] = o.get("meta_impr", 0) + int(r["impressions"] or 0)
                o["meta_spend_usd"] = round(o.get("meta_spend_usd", 0) + float(r["spend_usd"] or 0), 2)
    except Exception:
        logger.warning("forecast extras: meta unavailable", exc_info=True)
    return {"weeks": out, "product_share": product_rev}


async def stock_now(product_rev: dict[int, float] | None = None) -> list[dict]:
    """Hozir tugagan faol mahsulotlar, sotuvdagi ulushi bilan — panel va tavsiyalar uchun."""
    try:
        async with database.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT id, name, COALESCE(quantity, 0) AS q FROM products
                    WHERE is_active = 1 AND (b2b_only IS NOT TRUE) AND COALESCE(quantity, 0) <= 0""")
    except Exception:
        return []
    total = sum((product_rev or {}).values()) or 0
    out = [{"id": r["id"], "name": r["name"], "share": round((product_rev or {}).get(r["id"], 0) / total, 4) if total else 0}
           for r in rows]
    return sorted(out, key=lambda x: -x["share"])[:30]


async def margin() -> dict:
    """Dashboard'dagi sof foyda marjasi — oxirgi 90 kun (tushumdan tannarx va chiqimlar ayirilgan)."""
    end = _now_utc()
    try:
        st = await database.get_admin_stats({"start_utc": end - timedelta(days=90), "end_utc": end})
    except Exception:
        logger.warning("margin unavailable", exc_info=True)
        return {}
    return {"net_pct": st.get("net_margin_pct"), "gross_pct": st.get("gross_margin_pct"), "revenue": st.get("revenue"),
            "profit": st.get("profit"), "expenses": st.get("expenses"), "days": 90,
            "missing_cost": len(st.get("missing_cost_products") or [])}


async def campaigns() -> list[dict]:
    """Tizimdagi aksiya va sovg'a kampaniyalari sanalari — grafikda ko'rsatish uchun."""
    out = []
    try:
        async with database.pool.acquire() as conn:
            for r in await conn.fetch("SELECT name, started_at, ends_at FROM promotions WHERE started_at IS NOT NULL"):
                out.append({"name": r["name"], "kind": "Bonus aksiya", "from": r["started_at"].date().isoformat(),
                            "to": (r["ends_at"] or _now_utc()).date().isoformat()})
            for r in await conn.fetch("SELECT key, started_at, ends_at FROM gift_campaigns"):
                out.append({"name": r["key"], "kind": "Sovg'a", "from": r["started_at"].date().isoformat(),
                            "to": (r["ends_at"] or _now_utc()).date().isoformat()})
    except Exception:
        logger.warning("campaigns unavailable", exc_info=True)
    return out
