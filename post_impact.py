"""
📣 Qaysi post obunachi olib keldi, qaysi biridan keyin faollik kamaydi (owner, 2026-12-06: "kanaldagi qaysi xabar
yoki instagramdagi qaysi postdan keyin follashganini yoki faollik kamayganini ham tahlil qilib bor").

YIG'ISH (faqat o'qiydi, o'z jadvallariga yozadi):
  * Telegram kanal obunachilari — har soatda bot.get_chat_member_count (bot kanal admini; aniq son) → channel_members_hourly.
    Tarix shu kundan boshlanadi.
  * Kanal postlari — ochiq t.me/s/<kanal> sahifasidan (matn, vaqt, ko'rishlar), birinchi marta ~40 sahifa orqaga → channel_posts.
  * Instagram — botdagi Meta ulanishi (meta_comments.identity): postlar (vaqt, matn, like, izoh), obunachilar soni har kuni
    (ig_followers_daily); ruxsat bo'lsa kunlik yangi obunachilar (insights follower_count, oxirgi 30 kun).

TAHLIL: har post uchun keyingi 24 soat (Instagram — 48 soat) ko'rsatkichlari OLDINGI 7 KUNNING AYNAN SHU SOATLARI bilan
(hafta kuni koeffitsienti bilan) solishtiriladi — biznes o'sishi, hafta kuni va kun vaqti ta'siri chiqib ketadi: yangi foydalanuvchilar, bot va saytdagi harakat,
buyurtmalar, Instagram havolasi orqali do'kon ochilishi, kanal obunachilari o'zgarishi (soatlik tarix bo'lsa).
Lift = haqiqiy / odatdagi − 1; ehtimol = Φ(z), z = (haqiqiy − odatdagi) / max(tebranish, √odatdagi), 50% tomonga 20%
tortilgan. Yaqin vaqtda boshqa post ham bo'lsa — "bir nechta post" belgisi (ta'sirni ajratib bo'lmaydi).
Post turlari (retsept, aksiya, fakt, savol, top-10, mahsulot, mijoz fikri) bo'yicha o'rtacha ta'sir va ehtimol.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from datetime import date, datetime, timedelta, timezone

import database

logger = logging.getLogger(__name__)

TK = timedelta(hours=5)
WINDOW_TG, WINDOW_IG = 24, 48
KINDS = [("retsept", r"retsept|рецепт|ретсепт|ретцепт|tayyorla|тайёрла|pishir|пишир"),
         ("aksiya", r"chegirma|aksiya|акци|скидк|sovg'?a|совға|подар|bonus"),
         ("fakt", r"keto fakt|fakt|факт|bilasizmi|биласизми"),
         ("savol", r"savol|савол|so'rovnoma|опрос|\?\s*$|qaysi biri|қайси бири"),
         ("top", r"top[- ]?10|топ[- ]?10|eng ko'p sotil|энг кўп"),
         ("mijoz", r"mijozlarimiz fikri|мижозларимиз фикри|sharh|шарҳ|отзыв"),
         ("mahsulot", r"yangi mahsulot|янги маҳсулот|keldi|келди|kun mahsuloti|кун маҳсулоти|narxi|нархи")]
KIND_UZ = {"retsept": "Retsept", "aksiya": "Aksiya / chegirma", "fakt": "Keto fakt", "savol": "Savol / so'rovnoma",
           "top": "TOP-10", "mijoz": "Mijozlar fikri", "mahsulot": "Mahsulot / narx", "boshqa": "Boshqa"}
METRICS = {"users": "Yangi foydalanuvchilar", "bot": "Botdagi harakat", "site": "Saytdagi harakat", "orders": "Buyurtmalar",
           "ig_opens": "Instagram havolasidan kirish", "members": "Kanal obunachilari o'zgarishi"}
_tables_ready = False


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def kind_of(text: str) -> str:
    t = (text or "").lower().replace("ʻ", "'").replace("’", "'")
    for k, pat in KINDS:
        if re.search(pat, t):
            return k
    return "boshqa"


# ───────────────────────── jadvallar ─────────────────────────

async def ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    async with database.pool.acquire() as conn:
        await conn.execute("""CREATE TABLE IF NOT EXISTS channel_members_hourly (
            at TIMESTAMP PRIMARY KEY, members INTEGER NOT NULL)""")
        await conn.execute("""CREATE TABLE IF NOT EXISTS channel_posts (
            post_id BIGINT PRIMARY KEY, posted_at TIMESTAMP, text TEXT, views BIGINT, kind TEXT,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        await conn.execute("""CREATE TABLE IF NOT EXISTS ig_posts (
            media_id TEXT PRIMARY KEY, posted_at TIMESTAMP, caption TEXT, media_type TEXT, likes INTEGER, comments INTEGER,
            permalink TEXT, kind TEXT, updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        await conn.execute("""CREATE TABLE IF NOT EXISTS ig_followers_daily (
            day DATE PRIMARY KEY, followers INTEGER, new_followers INTEGER)""")
    _tables_ready = True


# ───────────────────────── yig'ish ─────────────────────────

async def snapshot_members(bot) -> int | None:
    from config import REQUIRED_CHANNEL_ID
    try:
        n = await bot.get_chat_member_count(REQUIRED_CHANNEL_ID)
    except Exception as exc:
        logger.warning("channel member count failed: %s", exc)
        return None
    hour = _now().replace(minute=0, second=0, microsecond=0)
    async with database.pool.acquire() as conn:
        await conn.execute("""INSERT INTO channel_members_hourly (at, members) VALUES ($1, $2)
                              ON CONFLICT (at) DO UPDATE SET members = $2""", hour, int(n))
    return int(n)


async def collect_channel_posts(pages: int = 3) -> int:
    """t.me/s/<kanal> — postlar va ko'rishlar (ko'rishlar har safar yangilanadi)."""
    import aiohttp
    import channel_discovery as cd
    from config import REQUIRED_CHANNEL_USERNAME
    name = (REQUIRED_CHANNEL_USERNAME or "").lstrip("@")
    if not name:
        return 0
    posts, before = [], None
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
        for _ in range(pages):
            url = f"https://t.me/s/{name}" + (f"?before={before}" if before else "")
            async with s.get(url, headers={"User-Agent": cd.UA}) as r:
                page = await r.text(errors="replace")
            info = cd.parse_channel(page, name)
            if not info or not info["posts"]:
                break
            posts += info["posts"]
            low = min(p["id"] for p in info["posts"])
            if before is not None and low >= before:
                break
            before = low
            await asyncio.sleep(1)
    async with database.pool.acquire() as conn:
        for p in posts:
            await conn.execute(
                """INSERT INTO channel_posts (post_id, posted_at, text, views, kind, updated_at) VALUES ($1, $2, $3, $4, $5, $6)
                   ON CONFLICT (post_id) DO UPDATE SET views = COALESCE(EXCLUDED.views, channel_posts.views), updated_at = $6""",
                p["id"], p["posted_at"], (p["text"] or "")[:600], p["views"], kind_of(p["text"]), _now())
    return len(posts)


async def collect_instagram(max_media: int = 150) -> dict:
    import aiohttp
    import meta_comments as mc
    out = {"ok": False, "media": 0, "followers": None, "insights": False}
    if not mc.token():
        await mc.load_token()
    if not mc.token():
        out["error"] = "Meta ulanmagan"
        return out
    async with aiohttp.ClientSession() as s:
        try:
            ident = await mc.identity(s)
            ig, tok = ident.get("ig_id"), ident.get("page_token")
            if not ig:
                out["error"] = "Instagram biznes hisob topilmadi"
                return out
            prof = await mc._graph(s, "GET", ig, tok, {"fields": "followers_count,media_count"})
            out["followers"] = prof.get("followers_count")
            media, after = [], None
            while len(media) < max_media:
                q = {"fields": "id,caption,timestamp,like_count,comments_count,media_type,permalink", "limit": 50}
                if after:
                    q["after"] = after
                page = await mc._graph(s, "GET", f"{ig}/media", tok, q)
                media += page.get("data", [])
                after = ((page.get("paging") or {}).get("cursors") or {}).get("after")
                if not after or not (page.get("paging") or {}).get("next"):
                    break
            new_by_day = {}
            try:  # instagram_manage_insights bo'lsa — kunlik yangi obunachilar (oxirgi 30 kun)
                ins = await mc._graph(s, "GET", f"{ig}/insights", tok, {"metric": "follower_count", "period": "day"})
                for m in ins.get("data", []):
                    for v in m.get("values", []):
                        d = _parse_ts(v.get("end_time"))
                        if d:
                            new_by_day[(d + TK).date() - timedelta(days=1)] = int(v.get("value") or 0)
                out["insights"] = bool(new_by_day)
            except Exception as exc:
                logger.info("ig follower insights unavailable: %s", exc)
        except Exception as exc:
            out["error"] = f"{type(exc).__name__}: {getattr(exc, 'message', exc)}"
            return out
    async with database.pool.acquire() as conn:
        for m in media:
            ts = _parse_ts(m.get("timestamp"))
            await conn.execute(
                """INSERT INTO ig_posts (media_id, posted_at, caption, media_type, likes, comments, permalink, kind, updated_at)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                   ON CONFLICT (media_id) DO UPDATE SET likes = $5, comments = $6, updated_at = $9""",
                str(m.get("id")), ts, (m.get("caption") or "")[:600], m.get("media_type"), m.get("like_count"),
                m.get("comments_count"), m.get("permalink"), kind_of(m.get("caption") or ""), _now())
        today = (_now() + TK).date()
        if out["followers"] is not None:
            await conn.execute("""INSERT INTO ig_followers_daily (day, followers) VALUES ($1, $2)
                                  ON CONFLICT (day) DO UPDATE SET followers = $2""", today, int(out["followers"]))
        for d, n in new_by_day.items():
            await conn.execute("""INSERT INTO ig_followers_daily (day, new_followers) VALUES ($1, $2)
                                  ON CONFLICT (day) DO UPDATE SET new_followers = $2""", d, n)
    out.update(ok=True, media=len(media))
    return out


def _parse_ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("+0000", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


async def scheduler_loop(bot=None) -> None:
    """Har 10 daqiqada: yangi soat bo'lsa — obunachilar; har 6 soatda — postlar va Instagram."""
    await asyncio.sleep(150)
    await ensure_tables()
    last_posts = 0.0
    first = True
    while True:
        try:
            if bot is not None:
                await snapshot_members(bot)
            if _now().timestamp() - last_posts > 6 * 3600:
                await collect_channel_posts(40 if first else 3)
                await collect_instagram()
                last_posts, first = _now().timestamp(), False
                __import__("forecast_cache").clear()
        except Exception:
            logger.exception("post impact tick failed")
        await asyncio.sleep(600)


# ───────────────────────── tahlil ─────────────────────────

def _hour(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


def _phi(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def window_effect(series: dict[datetime, float], start: datetime, hours: int, weeks: int = 4, recent_days: int = 7) -> dict | None:
    """series: UTC soat → qiymat. start dan `hours` soat jami vs ODDIY DARAJA: oldingi 14 kunning aynan shu soatlari, chiziqli
    trend post kuniga davom ettirilgan (14 kundan kam bo'lsa — oldingi 7 kun o'rtachasi)
    (biznes o'sishi chiqib ketadi — prod 06.12: 4 hafta oldingi bilan solishtirilganda HAMMA post "+60%" chiqqan edi),
    hafta kuni koeffitsienti bilan (oxirgi `weeks` haftada shu hafta kuni o'rtachasi ÷ hamma kunlar o'rtachasi).
    Kanalda deyarli har kuni post bor — demak bu "post bor/yo'q" emas, "odatdagi kunga nisbatan" ta'sir."""
    def total(t0):
        return sum(series.get(t0 + timedelta(hours=h), 0.0) for h in range(hours))
    if not series:
        return None
    first = min(series)  # bu ko'rsatkich yozila boshlagan soat — undan oldingi kunlar bazaga kirmaydi
    a = total(start)
    pts = [(-k, total(start - timedelta(days=k))) for k in range(1, 2 * recent_days + 1) if start - timedelta(days=k) >= first]
    rec = [v for x, v in pts if x >= -recent_days]
    if len(rec) < 3:
        return None
    same = [total(start - timedelta(days=7 * j)) for j in range(1, weeks + 1) if start - timedelta(days=7 * j) >= first]
    alld = [total(start - timedelta(days=d)) for d in range(1, 7 * weeks + 1) if start - timedelta(days=d) >= first]
    m_all = sum(alld) / len(alld) if alld else 0.0
    f = min(2.0, max(.5, (sum(same) / len(same)) / m_all)) if len(same) >= 2 and m_all > 0 else 1.0
    if len(pts) >= 7:
        # oxirgi 14 kun chiziqli trendi post kuniga davom ettiriladi — tez o'sishda ham "o'sish = post ta'siri" bo'lmasin
        n = len(pts)
        mx = sum(x for x, _ in pts) / n
        my = sum(v for _, v in pts) / n
        sxx = sum((x - mx) ** 2 for x, _ in pts) or 1
        b = sum((x - mx) * (v - my) for x, v in pts) / sxx
        m_rec = max(0.0, my - b * mx)                      # x = 0 — post kuni
        resid = [v - (my + b * (x - mx)) for x, v in pts]
        sd = math.sqrt(sum(r * r for r in resid) / max(1, n - 2)) * f
    else:
        m_rec = sum(rec) / len(rec)
        sd = math.sqrt(sum((v - m_rec) ** 2 for v in rec) / (len(rec) - 1)) * f
    mu = m_rec * f
    z = (a - mu) / max(sd, math.sqrt(max(mu, 1.0)))
    return {"actual": a, "baseline": mu, "lift": (a / mu - 1) if mu > 0 else None, "z": z,
            "p_up": .5 + .8 * (_phi(z) - .5), "weeks": len(same), "days": len(rec), "weekday_factor": f}


def analyse(series: dict[str, dict[datetime, float]], posts: list[dict], now: datetime, platform: str) -> list[dict]:
    """posts: {id, posted_at (UTC), text, views/likes, kind, url}. Faqat oynasi tugagan postlar."""
    hours = WINDOW_TG if platform == "tg" else WINDOW_IG
    out = []
    times = sorted(p["posted_at"] for p in posts if p.get("posted_at"))
    for p in posts:
        t = p.get("posted_at")
        if not t or t + timedelta(hours=hours) > now:
            continue
        start = _hour(t)
        eff = {}
        for m, s in series.items():
            e = window_effect(s, start, hours)
            if e:
                eff[m] = e
        if not eff:
            continue
        near = sum(1 for x in times if x != t and abs((x - t).total_seconds()) < 12 * 3600)
        # Post o'zi ta'sir qila oladigan narsa bilan baholanadi (prod 06.12: yangi foydalanuvchilar asosan reklama/Instagram'dan —
        # kanal postlariga bog'lansa, reklama kuni o'sha kungi 8 ta postning hammasini "eng yaxshi" qilib qo'ygan edi).
        keys = ("bot", "site", "members") if platform == "tg" else ("ig_opens", "users")
        prim = [eff[m]["z"] for m in keys if m in eff]
        zmean = sum(prim) / len(prim) if prim else 0.0
        out.append({**p, "effects": eff, "score_z": zmean, "p_up": .5 + .8 * (_phi(zmean) - .5), "overlap": near})
    return sorted(out, key=lambda r: r["posted_at"], reverse=True)


def by_kind(rows: list[dict]) -> list[dict]:
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r.get("kind") or "boshqa", []).append(r)
    out = []
    for k, rs in groups.items():
        n = len(rs)
        zs = [r["score_z"] for r in rs]
        # Bir kundagi postlarning 24 soatlik oynalari ustma-ust — ular bitta dalil (mustaqil emas).
        # Shuning uchun z avval kun bo'yicha o'rtachalanadi, ishonch kunlar soni bilan hisoblanadi.
        per_day: dict = {}
        for r in rs:
            per_day.setdefault((r["posted_at"] + TK).date(), []).append(r["score_z"])
        day_z = sorted(sum(v) / len(v) for v in per_day.values())
        # mediana — bitta-ikkita juda kuchli kun (reklama, bloger) butun turni "ijobiy" qilib qo'ymasin
        mid = len(day_z) // 2
        zbar = day_z[mid] if len(day_z) % 2 else (day_z[mid - 1] + day_z[mid]) / 2
        n_eff = len(day_z)
        main = "users" if any("ig_opens" in r["effects"] for r in rs) else "bot"
        lifts = sorted(x for x in (r["effects"].get(main, {}).get("lift") for r in rs) if x is not None)
        out.append({"kind": k, "name": KIND_UZ.get(k, k), "posts": n,
                    "users_lift": lifts[len(lifts) // 2] if lifts else None, "lift_metric": main,
                    # 5 kundan kam bo'lsa — xulosa yo'q (bitta-ikkita kun tasodif bo'lishi mumkin)
                    "p_up": .5 + .8 * (_phi(zbar * math.sqrt(n_eff) / 2) - .5) if n_eff >= 5 else None, "days": n_eff,
                    "positive_share": sum(1 for z in zs if z > 0) / n})
    return sorted(out, key=lambda r: -(r["p_up"] or 0))


async def hourly_series(conn, since: datetime, ig: bool = False) -> dict[str, dict[datetime, float]]:
    """Soatlik ko'rsatkichlar (UTC soat). Har biri alohida himoyalangan."""
    q = {
        "users": "SELECT date_trunc('hour', created_at) AS h, COUNT(*) AS n FROM users WHERE created_at >= $1 GROUP BY 1",
        "bot": "SELECT date_trunc('hour', created_at) AS h, COUNT(*) AS n FROM bot_activity WHERE created_at >= $1 GROUP BY 1",
        "site": "SELECT date_trunc('hour', created_at) AS h, COUNT(*) AS n FROM site_activity WHERE created_at >= $1 GROUP BY 1",
        "orders": f"""SELECT date_trunc('hour', created_at) AS h, COUNT(*) AS n FROM orders
                      WHERE created_at >= $1 AND {database.SALE_SQL} AND COALESCE(source, '') NOT IN ('test', 'b2b', 'manual') GROUP BY 1""",
    }
    if ig:
        q["ig_opens"] = "SELECT date_trunc('hour', opened_at) AS h, COUNT(*) AS n FROM shop_link_opens WHERE code = 'instagram' AND opened_at >= $1 GROUP BY 1"
    out = {}
    for k, sql in q.items():
        try:
            out[k] = {r["h"]: float(r["n"]) for r in await conn.fetch(sql, since)}
        except Exception:
            logger.debug("hourly series %s unavailable", k, exc_info=True)
    try:
        rows = await conn.fetch("SELECT at, members FROM channel_members_hourly WHERE at >= $1 ORDER BY at", since)
        if len(rows) > 24:
            d, prev = {}, None
            for r in rows:
                if prev is not None:
                    d[r["at"]] = float(r["members"] - prev)
                prev = r["members"]
            out["members"] = d
    except Exception:
        pass
    return out


async def for_panel(days: int = 120) -> dict:
    try:
        await ensure_tables()
        now = _now()
        since = now - timedelta(days=days + 35)
        async with database.pool.acquire() as conn:
            tg_series = await hourly_series(conn, since)
            ig_series = await hourly_series(conn, since, ig=True)
            tg = [dict(r) for r in await conn.fetch(
                "SELECT post_id, posted_at, text, views, kind FROM channel_posts WHERE posted_at >= $1 ORDER BY posted_at DESC LIMIT 200",
                now - timedelta(days=days))]
            igp = [dict(r) for r in await conn.fetch(
                "SELECT media_id, posted_at, caption, likes, comments, permalink, kind FROM ig_posts WHERE posted_at >= $1 ORDER BY posted_at DESC LIMIT 100",
                now - timedelta(days=days))]
            mem = await conn.fetch("SELECT at, members FROM channel_members_hourly ORDER BY at DESC LIMIT 1")
            mem7 = await conn.fetchrow("SELECT members FROM channel_members_hourly WHERE at <= $1 ORDER BY at DESC LIMIT 1", now - timedelta(days=7))
            igf = await conn.fetch("SELECT day, followers, new_followers FROM ig_followers_daily ORDER BY day DESC LIMIT 60")
    except Exception as exc:
        logger.warning("post impact panel failed: %s", exc)
        return {"error": str(exc)}
    from config import REQUIRED_CHANNEL_USERNAME
    ch = (REQUIRED_CHANNEL_USERNAME or "").lstrip("@")
    tg_rows = analyse(tg_series, [{"id": p["post_id"], "posted_at": p["posted_at"], "text": (p["text"] or "")[:160], "views": p["views"],
                                   "kind": p["kind"], "url": f"https://t.me/{ch}/{p['post_id']}"} for p in tg], now, "tg")
    ig_new = {r["day"]: r["new_followers"] for r in igf if r["new_followers"] is not None}
    ig_rows = analyse(ig_series, [{"id": p["media_id"], "posted_at": p["posted_at"], "text": (p["caption"] or "")[:160], "likes": p["likes"],
                                   "comments": p["comments"], "kind": p["kind"], "url": p["permalink"]} for p in igp], now, "ig")
    for r in ig_rows:  # kunlik yangi obunachilar (insights bo'lsa) — post kuni va keyingi kun
        d = (r["posted_at"] + TK).date()
        r["ig_new_followers"] = sum(ig_new.get(d + timedelta(days=i), 0) for i in range(2)) if ig_new else None

    def slim(rows):
        res = []
        for r in rows:
            res.append({**{k: v for k, v in r.items() if k not in ("effects", "posted_at")}, "posted_at": r["posted_at"].isoformat(),
                        "effects": {m: {"actual": e["actual"], "baseline": round(e["baseline"], 2), "lift": e["lift"],
                                        "p_up": round(e["p_up"], 3)} for m, e in r["effects"].items()}})
        return res
    return {"tg": slim(tg_rows[:80]), "ig": slim(ig_rows[:60]), "tg_kinds": by_kind(tg_rows), "ig_kinds": by_kind(ig_rows),
            "members_now": mem[0]["members"] if mem else None, "members_7d": mem7["members"] if mem7 else None,
            "members_since": None, "ig_followers": igf[0]["followers"] if igf else None,
            "ig_insights": bool(ig_new), "metrics": METRICS, "window_tg": WINDOW_TG, "window_ig": WINDOW_IG}
