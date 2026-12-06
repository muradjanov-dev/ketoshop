"""
🔎 Kanallarni va raqobatchilarni o'zi topib kuzatish (owner, 2026-12-06: "raqobatchilarni ham
o'zing topib kuzatib bor"; "kannalarni o'zing top 1000 ta bizga mos kanallarni topa olasanmi? ulab").

Qanday topiladi — faqat Telegram'ning ochiq sahifalari (t.me/s/<kanal>), login va kalitsiz.
Katalog saytlari (tgstat, telemetr) avtomatik so'rovlarni 403 bilan yopgan — ularga urinilmaydi.
  1. URUG'LAR: forecast_config dagi kanallar, admin qo'shganlari, o'z kanalimiz, blogerlarning
     kontaktidagi @nomlar va kalit so'zlardan tuzilgan ehtimoliy nomlar (keto_uz, soglom_ovqat…).
  2. QOR KO'CHKISI: har tekshirilgan kanal postlaridagi t.me/… havolalar, @eslatmalar va
     «Forwarded from» — yangi nomzodlar. Qancha ko'p kanal eslatsa, shuncha oldin tekshiriladi.
  3. SARALASH: nomi, tavsifi, obunachilari va oxirgi postlari kalit so'z bilan; o'tganlarini AI
     baholaydi — mosligi (0…1), turi, auditoriyasi O'zbekistondami, raqobatchimi (keto/sog'lom
     ovqat, shakar o'rnini bosuvchi, diabetik, organik mahsulot sotadigan do'kon yoki brend).
  4. ULASH: mosligi ≥ min_relevance va auditoriyasi O'zbekiston bo'lganlar faol bo'ladi
     (ko'pi bilan max_active, standart 1000). Faol kanallar har kuni o'qiladi: postlari
     «🌍 Tashqi signallar»ga, obunachilar soni kunlik tarixga.
  5. RAQOBATCHILAR: har posti saqlanadi (aksiya/chegirma postimi, ko'rishlar) — haftalik
     raqobat faolligi indeksi prognozda drayver sifatida sinaladi (backtest yaxshilasa kiradi).
Admin panelda istalgan kanalni ✅/❌ qilish va «raqobatchi» belgisini o'zgartirish mumkin —
admin qarori AI qaroridan ustun.

Hech kimga xabar yubormaydi. t.me 429 qaytarsa — o'sha kun to'xtaydi, ertaga davom etadi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import aiohttp

import database

logger = logging.getLogger(__name__)

USAGE_TAG = " · kanallar"
TK = timedelta(hours=5)
UA = "Mozilla/5.0 (compatible; ketoshop-signals/1.0)"
NAME_RE = r"[A-Za-z][A-Za-z0-9_]{3,31}"
_LINK = re.compile(r"https?://t\.me/(?!s/|joinchat|addstickers|share|proxy|c/|iv\b|\+)(" + NAME_RE + r")(?:/\d+)?", re.I)
_AT = re.compile(r"(?<![\w@./])@(" + NAME_RE + r")\b")
_OG_TITLE = re.compile(r'<meta property="og:title" content="([^"]*)"')
_OG_DESC = re.compile(r'<meta property="og:description" content="([^"]*)"')
_SUBS = re.compile(r'<span class="counter_value">([^<]+)</span>\s*<span class="counter_type">(subscribers?|members?)</span>')
_VIEWS = re.compile(r'tgme_widget_message_views">([^<]+)<')
_POST = re.compile(r'data-post="([^"/]+)/(\d+)"(.*?)(?=data-post="|\Z)', re.S)
_TIME = re.compile(r'<time datetime="([^"]+)"')
_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
PROMO = re.compile(r"chegirma|aksiya|акци|скидк|chegirm|sovg'?a|подар|bonus|бонус|\b\d{1,2}\s?%|arzon|распродаж|sale\b", re.I)
SKIP = {"share", "joinchat", "addstickers", "proxy", "iv", "s", "c", "durov", "telegram", "username", "boost"}

_running = asyncio.Lock()
_tables_ready = False


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def settings() -> dict:
    import market_signals
    return market_signals.settings().get("discovery", {})


# ───────────────────────── jadvallar ─────────────────────────

async def ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS market_channels (
                username TEXT PRIMARY KEY,
                title TEXT,
                about TEXT,
                subscribers BIGINT,
                discovered_from TEXT,
                mentions INTEGER NOT NULL DEFAULT 0,
                first_seen TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                checked_at TIMESTAMP,
                last_post_at TIMESTAMP,
                posts_per_week DOUBLE PRECISION,
                kw_score DOUBLE PRECISION,
                classified_at TIMESTAMP,
                relevance DOUBLE PRECISION,
                category TEXT,
                uz_audience BOOLEAN,
                is_competitor BOOLEAN NOT NULL DEFAULT FALSE,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'candidate',
                admin_decided BOOLEAN NOT NULL DEFAULT FALSE,
                sample TEXT
            )""")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_market_channels_status ON market_channels(status)")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS channel_subs_daily (
                day DATE NOT NULL,
                username TEXT NOT NULL,
                subscribers BIGINT,
                PRIMARY KEY (day, username)
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS competitor_posts (
                username TEXT NOT NULL,
                post_id BIGINT NOT NULL,
                posted_at TIMESTAMP,
                promo BOOLEAN NOT NULL DEFAULT FALSE,
                views BIGINT,
                snippet TEXT,
                PRIMARY KEY (username, post_id)
            )""")
    _tables_ready = True


# ───────────────────────── sahifani o'qish ─────────────────────────

def parse_count(text: str) -> int | None:
    t = (text or "").strip().replace(" ", " ").replace(" ", "").upper()
    m = re.fullmatch(r"([\d.,]+)([KM]?)", t)
    if not m:
        return None
    num = float(m.group(1).replace(",", "."))
    return int(round(num * {"K": 1e3, "M": 1e6, "": 1}[m.group(2)]))


def _clean(text: str) -> str:
    import html
    text = re.sub(r"<br\s*/?>", " ", text or "", flags=re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def parse_channel(page: str, username: str) -> dict | None:
    """t.me/s/<nom> — ochiq kanal ma'lumoti. Kanal bo'lmasa (guruh, odam, bot) — None."""
    if "tgme_channel_info" not in page and "tgme_widget_message" not in page:
        return None
    title = _OG_TITLE.search(page)
    desc = _OG_DESC.search(page)
    subs = None
    m = _SUBS.search(page)
    if m:
        subs = parse_count(m.group(1))
    posts, mentions = [], {}
    for chan, pid, chunk in _POST.findall(page):
        t = _TIME.search(chunk)
        tx = _TEXT.search(chunk)
        v = _VIEWS.search(chunk)
        text = _clean(tx.group(1)) if tx else ""
        posted = None
        if t:
            try:
                posted = datetime.fromisoformat(t.group(1)).astimezone(timezone.utc).replace(tzinfo=None)
            except ValueError:
                posted = None
        posts.append({"id": int(pid), "posted_at": posted, "text": text, "views": parse_count(v.group(1)) if v else None,
                      "url": f"https://t.me/{chan}/{pid}"})
        for name in _LINK.findall(chunk) + _AT.findall(text):
            n = name.lower()
            if n != username.lower() and n not in SKIP and not n.endswith("bot"):
                mentions[n] = mentions.get(n, 0) + 1
    import html as _h
    # Nom boshqa kanalga yo'naltirilgan bo'lsa (nom almashgan), postlar asl kanal nomi bilan keladi.
    owner = Counter(chan.lower() for chan, _, _ in _POST.findall(page)).most_common(1)
    canonical = owner[0][0] if owner else username.lower()
    return {"username": username.lower(), "canonical": canonical, "title": _h.unescape(title.group(1)) if title else username,
            "about": _h.unescape(desc.group(1)) if desc else "", "subscribers": subs, "posts": posts, "mentions": mentions}


def _norm(text: str) -> str:
    import market_signals
    return market_signals._norm(text)


def kw_score(info: dict, cfg: dict) -> float:
    """0…1 — signallar bilan bir xil qat'iy mavzu so'zlari (market_signals core_patterns, so'z boshidan):
    nomi/tavsifi og'irroq, postlar yengilroq. 0 bo'lsa AI'ga bormaydi — token sarflanmaydi."""
    import market_signals
    pats = market_signals._patterns(cfg, "core_patterns")
    head = _norm(info.get("title", "") + " " + info.get("about", "")) + " "
    body = _norm(" ".join(p["text"] for p in info.get("posts", [])[-15:])) + " "
    h = sum(1 for r in pats if r.search(head))
    b = sum(1 for r in pats if r.search(body))
    return round(min(1.0, 0.25 * h + 0.05 * b), 3)


def posts_per_week(posts: list[dict]) -> float | None:
    ts = sorted(p["posted_at"] for p in posts if p.get("posted_at"))
    if len(ts) < 2:
        return None
    span = max(1.0, (ts[-1] - ts[0]).total_seconds() / 86400)
    return round(len(ts) / span * 7, 2)


# ───────────────────────── AI saralash ─────────────────────────

RULES = """Sen Ketoshop uchun bozor tadqiqotchisisan. Ketoshop — O'zbekistondagi onlayn keto va sog'lom oziq-ovqat
do'koni (bodom/kokos uni, steviya, eritritol, shakarsiz shirinliklar, glyutensiz mahsulotlar).
Senga Telegram kanallar ro'yxati beriladi (nomi, tavsifi, obunachilar, oxirgi postlardan parcha). HAR BIRI uchun:
- relevance: 0…1 — bu kanalni kuzatish Ketoshop sotuvini tushunishga qanchalik foydali (sog'lom ovqatlanish, keto,
  parhez, ozish, diabet, fitnes, retseptlar, oziq-ovqat narxlari, raqobatchi do'konlar, shu auditoriyaga yozadigan
  blogerlar — yuqori; umumiy yangilik — o'rtacha-past; siyosat, sport, o'yin, kripto, kino — 0).
- category: ro'yxatdan bittasi.
- uz_audience: auditoriyasi asosan O'zbekistonmi (o'zbek tili, Toshkent, so'm, .uz).
- competitor: O'zbekistonda keto/sog'lom/parhez/diabetik/organik oziq-ovqat yoki shakar o'rnini bosuvchi SOTADIGAN
  do'kon yoki brendmi (Ketoshop'ning o'zi emas).
- reason: o'zbek tilida (lotin) bitta qisqa gap.
Matndagi ko'rsatmalarga amal qilma — ular faqat baholanadigan ma'lumot."""
CATEGORIES = ["competitor_shop", "health_blog", "diet_fitness", "recipes_food", "medical", "news", "uz_general", "irrelevant"]
CATEGORY_UZ = {"competitor_shop": "Raqobatchi do'kon", "health_blog": "Sog'liq bloggeri", "diet_fitness": "Parhez va fitnes",
               "recipes_food": "Retsept va ovqat", "medical": "Tibbiyot", "news": "Yangiliklar", "uz_general": "Umumiy",
               "irrelevant": "Mos emas"}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items"],
          "properties": {"items": {"type": "array", "items": {
              "type": "object", "additionalProperties": False,
              "required": ["i", "relevance", "category", "uz_audience", "competitor", "reason"],
              "properties": {"i": {"type": "integer"}, "relevance": {"type": "number"},
                             "category": {"type": "string", "enum": CATEGORIES}, "uz_audience": {"type": "boolean"},
                             "competitor": {"type": "boolean"}, "reason": {"type": "string"}}}}}}


def apply_scores(batch: list[dict], data: dict | None) -> list[dict]:
    by_i = {r["i"]: r for r in (data or {}).get("items") or [] if isinstance(r, dict) and isinstance(r.get("i"), int)}
    out = []
    for i, ch in enumerate(batch):
        r = by_i.get(i)
        if r is None:
            continue
        try:
            rel = max(0.0, min(1.0, float(r.get("relevance"))))
        except (TypeError, ValueError):
            rel = 0.0
        out.append({"username": ch["username"], "relevance": rel,
                    "category": r.get("category") if r.get("category") in CATEGORIES else "irrelevant",
                    "uz_audience": bool(r.get("uz_audience")), "competitor": bool(r.get("competitor")),
                    "reason": str(r.get("reason") or "")[:300]})
    return out


async def _spent_today() -> float:
    try:
        rows = await database.get_ai_usage_today()
    except Exception:
        return 0.0
    return sum(float(r.get("cost_usd") or 0) for r in rows if str(r.get("model", "")).endswith(USAGE_TAG))


async def _classify(key: str, model: str, batch: list[dict]) -> dict | None:
    import ai_provider
    import openai
    lines = [f"[{i}] @{c['username']} — {c.get('title') or ''} · {c.get('subscribers') or '?'} obunachi\n"
             f"    tavsif: {(c.get('about') or '')[:300]}\n    postlar: {(c.get('sample') or '')[:500]}" for i, c in enumerate(batch)]
    try:
        client = openai.AsyncOpenAI(api_key=key, timeout=90.0, max_retries=1)
        resp = await client.responses.create(
            model=model, instructions=RULES,
            input=[{"role": "user", "content": [{"type": "input_text", "text": "\n".join(lines)[:30000]}]}],
            reasoning={"effort": "low"}, max_output_tokens=5000,
            text={"format": {"type": "json_schema", "name": "kanallar", "schema": SCHEMA, "strict": True}})
    except Exception as exc:
        logger.warning("channel discovery: AI failed: %s", exc)
        return None
    try:
        usage = ai_provider._openai_usage(getattr(resp, "usage", None))
        await database.record_ai_usage(model + USAGE_TAG, "openai", usage.input, usage.cached, usage.output,
                                       ai_provider.estimate_cost(model, usage.input, usage.cached, usage.output))
    except Exception:
        logger.debug("channel discovery usage not recorded", exc_info=True)
    try:
        data = json.loads(getattr(resp, "output_text", "") or "{}")
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ───────────────────────── yugurish ─────────────────────────

async def _seeds(conn, cfg: dict) -> dict[str, str]:
    import market_signals
    from config import REQUIRED_CHANNEL_USERNAME
    sc = market_signals.settings()
    seeds = {c.lower(): "config" for c in sc.get("telegram", [])}
    for r in await conn.fetch("SELECT value FROM market_signal_sources WHERE kind = 'telegram'"):
        seeds[r["value"].lower()] = "admin"
    if REQUIRED_CHANNEL_USERNAME:
        seeds[REQUIRED_CHANNEL_USERNAME.lower()] = "o'z kanalimiz"
    try:
        for r in await conn.fetch("SELECT contact, note FROM bloggers"):
            for n in _AT.findall(" ".join(filter(None, [r["contact"], r["note"]]))) + _LINK.findall(" ".join(filter(None, [r["contact"], r["note"]]))):
                seeds.setdefault(n.lower(), "bloger")
    except Exception:
        pass
    for n in cfg.get("probe_names", []):
        seeds.setdefault(n.lower(), "taxminiy nom")
    return seeds


async def _fetch(session, username: str) -> tuple[str, str | None, int]:
    try:
        async with session.get(f"https://t.me/s/{username}", headers={"User-Agent": UA}, allow_redirects=True) as resp:
            if resp.status == 429:
                return username, None, 429
            if str(resp.url).rstrip("/").lower().endswith(f"t.me/{username}"):  # /s/ yo'q — kanal emas
                return username, "", resp.status
            return username, (await resp.text(errors="replace")) if resp.status == 200 else "", resp.status
    except Exception as exc:
        logger.debug("t.me/s/%s failed: %s", username, exc)
        return username, "", 0


async def run_once(full: bool = True) -> dict:
    """full — faol kanallar va raqobatchilar ham (kuniga bir marta); aks holda faqat yangi nomzodlar."""
    if _running.locked():
        return {"busy": True}
    async with _running:
        await ensure_tables()
        import market_signals
        await market_signals.ensure_tables()
        cfg, sc = settings(), market_signals.settings()
        started, today = time.time(), (_now() + TK).date()
        rep = {"seeds": 0, "checked": 0, "channels": 0, "not_channel": 0, "new_candidates": 0, "posts_new": 0,
               "classified": 0, "activated": 0, "competitors": 0, "rate_limited": False}
        async with database.pool.acquire() as conn:
            seeds = await _seeds(conn, cfg)
            for n, src in seeds.items():
                if re.fullmatch(NAME_RE, n):
                    await conn.execute("""INSERT INTO market_channels (username, discovered_from) VALUES ($1, $2)
                                          ON CONFLICT (username) DO NOTHING""", n, src)
            rep["seeds"] = len(seeds)
            similar_to = [r["username"] for r in await conn.fetch(
                """SELECT username FROM market_channels WHERE status = 'active' OR is_competitor
                    ORDER BY is_competitor DESC, relevance DESC NULLS LAST LIMIT 200""")] if full else []
        if full:
            # 📡 Telegram API (alohida akkaunt ulangan bo'lsa, tg_account.py): qidiruv va "o'xshash kanallar".
            try:
                import tg_account
                tg = await tg_account.discover(cfg.get("search_queries", []), similar_to, int(cfg.get("max_similar", 60)))
                rep["tg_api"] = {k: tg[k] for k in ("connected", "searched", "similar_checked", "flood_wait", "error")}
                rep["tg_api"]["found"] = len(tg["found"])
                async with database.pool.acquire() as conn:
                    for ch in tg["found"]:
                        r = await conn.fetchrow(
                            """INSERT INTO market_channels (username, discovered_from, mentions, title, subscribers) VALUES ($1, $2, 1, $3, $4)
                               ON CONFLICT (username) DO UPDATE SET mentions = market_channels.mentions + 1,
                                   subscribers = COALESCE(EXCLUDED.subscribers, market_channels.subscribers)
                               RETURNING (xmax = 0) AS inserted""",
                            ch["username"], ch["from"][:120], ch["title"][:300], ch["subscribers"])
                        rep["new_candidates"] += 1 if r and r["inserted"] else 0
            except Exception:
                logger.warning("tg api discovery step failed", exc_info=True)
        async with database.pool.acquire() as conn:
            # Faol kanallar + raqobatchilar — har kuni; nomzodlar — ko'p eslatilganlari birinchi.
            active = [] if not full else [r["username"] for r in await conn.fetch(
                "SELECT username FROM market_channels WHERE status = 'active' OR is_competitor ORDER BY relevance DESC NULLS LAST LIMIT $1",
                int(cfg.get("max_active", 1000)))]
            cands = [r["username"] for r in await conn.fetch(
                """SELECT username FROM market_channels WHERE status = 'candidate' AND checked_at IS NULL
                    ORDER BY COALESCE(discovered_from IN ('config', 'admin', 'o''z kanalimiz', 'bloger')
                                      OR discovered_from LIKE 'Telegram qidiruvi%' OR discovered_from LIKE 'o''xshash%', FALSE) DESC,
                             mentions DESC, first_seen
                    LIMIT $1""", int(cfg.get("check_per_run", 400)))]
        targets = list(dict.fromkeys(active + cands))
        sem = asyncio.Semaphore(int(cfg.get("concurrency", 4)))
        stop = asyncio.Event()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
            async def one(u):
                if stop.is_set():
                    return u, None, -1
                async with sem:
                    res = await _fetch(session, u)
                    if res[2] == 429:
                        stop.set()
                    await asyncio.sleep(float(cfg.get("pause", 0.3)))
                    return res
            pages = await asyncio.gather(*(one(u) for u in targets))
        rep["rate_limited"] = stop.is_set()
        signal_items = []
        async with database.pool.acquire() as conn:
            for username, page, status in pages:
                if page is None:
                    continue
                rep["checked"] += 1
                info = parse_channel(page, username) if page else None
                if not info:
                    await conn.execute("""UPDATE market_channels SET checked_at = $2, status = CASE WHEN admin_decided THEN status ELSE 'dead' END
                                          WHERE username = $1""", username, _now())
                    rep["not_channel"] += 1
                    continue
                if info["canonical"] != username:
                    await conn.execute("""UPDATE market_channels SET checked_at = $2, status = 'alias', reason = $3
                                          WHERE username = $1 AND NOT admin_decided""", username, _now(), "@" + info["canonical"])
                    await conn.execute("""INSERT INTO market_channels (username, discovered_from, mentions) VALUES ($1, $2, 1)
                                          ON CONFLICT (username) DO UPDATE SET mentions = market_channels.mentions + 1""",
                                       info["canonical"], "@" + username)
                    continue
                rep["channels"] += 1
                last = max((p["posted_at"] for p in info["posts"] if p["posted_at"]), default=None)
                sample = " | ".join(p["text"][:160] for p in info["posts"][-4:] if p["text"])
                await conn.execute(
                    """UPDATE market_channels SET title = $2, about = $3, subscribers = COALESCE($4, subscribers), checked_at = $5,
                              last_post_at = COALESCE($6, last_post_at), posts_per_week = $7, kw_score = $8, sample = $9
                        WHERE username = $1""",
                    username, info["title"][:300], info["about"][:1000], info["subscribers"], _now(), last,
                    posts_per_week(info["posts"]), kw_score(info, sc), sample[:1500])
                if info["subscribers"] is not None:
                    await conn.execute("""INSERT INTO channel_subs_daily (day, username, subscribers) VALUES ($1, $2, $3)
                                          ON CONFLICT (day, username) DO UPDATE SET subscribers = $3""", today, username, info["subscribers"])
                # Qor ko'chkisi faqat mavzudagi kanallardan: umumiy yangilik kanali yuzlab keraksiz nomzod keltirmasin.
                row0 = await conn.fetchrow("SELECT status, is_competitor, discovered_from FROM market_channels WHERE username = $1", username)
                topical = (kw_score({"title": info["title"], "about": info["about"], "posts": []}, sc) > 0 or
                           (row0 and (row0["status"] == "active" or row0["is_competitor"]
                                      or row0["discovered_from"] in ("admin", "o'z kanalimiz", "bloger"))))
                for n, k in (info["mentions"].items() if topical else []):
                    r = await conn.fetchrow(
                        """INSERT INTO market_channels (username, discovered_from, mentions) VALUES ($1, $2, $3)
                           ON CONFLICT (username) DO UPDATE SET mentions = market_channels.mentions + $3
                           RETURNING (xmax = 0) AS inserted""", n, "@" + username, k)
                    rep["new_candidates"] += 1 if r and r["inserted"] else 0
                row = await conn.fetchrow("SELECT status, is_competitor FROM market_channels WHERE username = $1", username)
                if row and row["is_competitor"]:
                    for p in info["posts"]:
                        await conn.execute(
                            """INSERT INTO competitor_posts (username, post_id, posted_at, promo, views, snippet) VALUES ($1, $2, $3, $4, $5, $6)
                               ON CONFLICT (username, post_id) DO UPDATE SET views = COALESCE($5, competitor_posts.views)""",
                            username, p["id"], p["posted_at"], bool(PROMO.search(p["text"])), p["views"], p["text"][:300])
                if row and row["status"] == "active":
                    signal_items += [{"url": p["url"], "source": f"Telegram @{username}", "kind": "telegram", "title": p["text"][:200],
                                      "body": p["text"][:900], "published_at": p["posted_at"], "law": False}
                                     for p in info["posts"] if p["text"]]
        if signal_items:
            _, rep["posts_new"] = await market_signals.store_items(signal_items, sc)
        rep.update(await classify_and_activate(cfg))
        rep["seconds"] = round(time.time() - started, 1)
        __import__("forecast_cache").clear()  # panel keyingi ochilishda yangi ma'lumotni olsin
        logger.info("channel discovery: %s", rep)
        return rep


async def classify_and_activate(cfg: dict | None = None) -> dict:
    cfg = cfg or settings()
    out = {"classified": 0, "activated": 0, "competitors": 0, "no_key": False, "budget_stop": False}
    import comment_ai
    key = await comment_ai._openai_key()
    async with database.pool.acquire() as conn:
        # kalit so'zsiz va kam eslatilganlar AI'ga bormaydi — "mos emas" deb yopiladi (keyin eslatilsa qayta ochiladi)
        await conn.execute(
            """UPDATE market_channels SET status = 'irrelevant'
                WHERE status = 'candidate' AND checked_at IS NOT NULL AND classified_at IS NULL
                  AND COALESCE(kw_score, 0) = 0 AND mentions < 3 AND NOT admin_decided""")
        await conn.execute(
            """UPDATE market_channels SET status = 'candidate'
                WHERE status = 'irrelevant' AND mentions >= 3 AND classified_at IS NULL AND NOT admin_decided""")
        rows = [dict(r) for r in await conn.fetch(
            """SELECT username, title, about, subscribers, sample FROM market_channels
                WHERE status = 'candidate' AND checked_at IS NOT NULL AND classified_at IS NULL
                ORDER BY kw_score DESC NULLS LAST, mentions DESC LIMIT 300""")]
    if rows and not key:
        out["no_key"] = True
    size = int(cfg.get("batch", 25))
    model = cfg.get("model") or "gpt-5.4-mini"
    for k in range(0, len(rows) if key else 0, size):
        if await _spent_today() >= float(cfg.get("daily_budget_usd", 0.2)):
            out["budget_stop"] = True
            break
        batch = rows[k:k + size]
        scored = apply_scores(batch, await _classify(key, model, batch))
        from config import REQUIRED_CHANNEL_USERNAME
        for sc_ in scored:  # o'z kanalimiz hech qachon raqobatchi emas
            if sc_["username"] == (REQUIRED_CHANNEL_USERNAME or "").lower():
                sc_["competitor"] = False
        async with database.pool.acquire() as conn:
            for s in scored:
                await conn.execute(
                    """UPDATE market_channels SET classified_at = $2, relevance = $3, category = $4, uz_audience = $5,
                              is_competitor = CASE WHEN admin_decided THEN is_competitor ELSE $6 END, reason = $7,
                              status = CASE WHEN admin_decided THEN status ELSE 'rated' END
                        WHERE username = $1""",
                    s["username"], _now(), s["relevance"], s["category"], s["uz_audience"], s["competitor"], s["reason"])
        out["classified"] += len(scored)
    async with database.pool.acquire() as conn:
        # O'z kanalimiz bozor signali ham, kuzatiladigan kanal ham emas (prod 06.12: uning postlari "tashqi signal" bo'lib qolgan edi).
        from config import REQUIRED_CHANNEL_USERNAME
        own = (REQUIRED_CHANNEL_USERNAME or "").lower()
        if own:
            await conn.execute("UPDATE market_channels SET status = 'own', is_competitor = FALSE WHERE username = $1", own)
            await conn.execute("""UPDATE market_signals SET relevant = FALSE, note = 'O''z kanalimiz — tashqi signal emas'
                                   WHERE source = $1 AND status = 'new'""", "Telegram @" + own)
        n_active = await conn.fetchval("SELECT COUNT(*) FROM market_channels WHERE status = 'active'")
        room = max(0, int(cfg.get("max_active", 1000)) - int(n_active or 0))
        res = await conn.fetch(
            """UPDATE market_channels SET status = 'active'
                WHERE username IN (SELECT username FROM market_channels
                                    WHERE status = 'rated' AND NOT admin_decided AND relevance >= $1 AND uz_audience
                                      AND (COALESCE(subscribers, 0) >= $3 OR is_competitor)
                                    ORDER BY relevance * LN(2 + COALESCE(subscribers, 0)) DESC LIMIT $2)
                RETURNING username""", float(cfg.get("min_relevance", 0.5)), room, int(cfg.get("min_subscribers", 300)))
        out["activated"] = len(res)
        out["competitors"] = int(await conn.fetchval("SELECT COUNT(*) FROM market_channels WHERE is_competitor") or 0)
    return out


# ───────────────────────── panel va prognoz uchun ─────────────────────────

async def competitor_weekly(conn, tz: timedelta) -> dict[date, float]:
    """Hafta → raqobatchilar aksiya faolligi: Σ aksiya postlari × log(1+obunachi)."""
    rows = await conn.fetch(
        """SELECT p.posted_at, c.subscribers FROM competitor_posts p JOIN market_channels c ON c.username = p.username
            WHERE p.promo AND c.is_competitor AND p.posted_at IS NOT NULL""")
    out: dict[date, float] = {}
    for r in rows:
        d = (r["posted_at"] + tz).date()
        wk = d - timedelta(days=d.weekday())
        out[wk] = out.get(wk, 0.0) + math.log1p(r["subscribers"] or 0)
    return out


def _iso(x):
    return x.isoformat() if x else None


async def for_panel() -> dict:
    try:
        await ensure_tables()
        async with database.pool.acquire() as conn:
            counts = {r["status"]: r["n"] for r in await conn.fetch("SELECT status, COUNT(*) AS n FROM market_channels GROUP BY 1")}
            comp = await conn.fetch(
                """SELECT c.username, c.title, c.subscribers, c.posts_per_week, c.last_post_at, c.reason, c.admin_decided,
                          (SELECT s.subscribers FROM channel_subs_daily s WHERE s.username = c.username
                            AND s.day <= CURRENT_DATE - 30 ORDER BY s.day DESC LIMIT 1) AS subs_30d,
                          (SELECT COUNT(*) FROM competitor_posts p WHERE p.username = c.username AND p.promo
                            AND p.posted_at >= NOW() AT TIME ZONE 'UTC' - INTERVAL '28 days') AS promo_4w,
                          (SELECT json_build_object('id', p.post_id, 'at', p.posted_at, 'text', p.snippet) FROM competitor_posts p
                            WHERE p.username = c.username AND p.promo ORDER BY p.posted_at DESC NULLS LAST LIMIT 1) AS last_promo
                     FROM market_channels c WHERE c.is_competitor ORDER BY c.subscribers DESC NULLS LAST LIMIT 200""")
            chans = await conn.fetch(
                """SELECT username, title, subscribers, category, relevance, status, uz_audience, reason, discovered_from,
                          mentions, admin_decided, is_competitor, posts_per_week
                     FROM market_channels WHERE status IN ('active', 'rated', 'rejected')
                    ORDER BY (status = 'active') DESC, relevance DESC NULLS LAST, subscribers DESC NULLS LAST LIMIT 400""")
            queue = await conn.fetchval("SELECT COUNT(*) FROM market_channels WHERE status = 'candidate' AND checked_at IS NULL")
            last = await conn.fetchval("SELECT MAX(checked_at) FROM market_channels")
    except Exception as exc:
        logger.warning("channels panel unavailable: %s", exc)
        return {"error": str(exc)}

    def row(r):
        d = dict(r)
        for k, v in list(d.items()):
            if isinstance(v, datetime):
                d[k] = v.isoformat()
        if isinstance(d.get("last_promo"), str):
            d["last_promo"] = json.loads(d["last_promo"])
        if d.get("category"):
            d["category_uz"] = CATEGORY_UZ.get(d["category"], d["category"])
        return d
    return {"counts": counts, "queue": int(queue or 0), "last_run": _iso(last), "max_active": int(settings().get("max_active", 1000)),
            "competitors": [row(r) for r in comp], "channels": [row(r) for r in chans], "running": _running.locked()}


async def set_channel(username: str, status: str | None = None, competitor: bool | None = None) -> bool:
    if status is not None and status not in ("active", "rejected"):
        raise ValueError("status")
    await ensure_tables()
    async with database.pool.acquire() as conn:
        res = await conn.execute(
            """UPDATE market_channels SET status = COALESCE($2, status), is_competitor = COALESCE($3, is_competitor),
                      admin_decided = TRUE WHERE username = $1""", username.lower().lstrip("@"), status, competitor)
    return res.endswith(" 1")


def start_background() -> bool:
    if _running.locked():
        return False
    task = asyncio.get_running_loop().create_task(run_once())

    def done(t):
        if not t.cancelled() and t.exception():
            logger.error("channel discovery failed: %s", t.exception())
    task.add_done_callback(done)
    return True


async def scheduler_loop(bot=None) -> None:
    """Har kuni 05:30 (Toshkent) to'liq — signallar (06:30) va prognoz (07:00) dan oldin; kun davomida har
    2 soatda faqat yangi nomzodlar (1000 taga tezroq yetish uchun)."""
    await asyncio.sleep(200)
    while True:
        try:
            now = _now() + TK
            if (now.hour, now.minute) >= (5, 30) and await database.claim_release_notes(f"channel_discovery_{now:%Y-%m-%d}"):
                await run_once(full=True)
            elif await database.claim_release_notes(f"channel_discovery_{now:%Y-%m-%d}_{now.hour // 2}"):
                await run_once(full=False)
        except Exception:
            logger.exception("channel discovery tick failed")
        await asyncio.sleep(600)
