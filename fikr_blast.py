"""🗣 Mahsulot fikri so'rovi — bir martalik (egasi, 2026-12-05: "hammadan
hoziroq eng ko'p ular olgan mahsulot haqida so'ra, minimum yetib borganiga 4
kun bo'lgan va cheksiz bo'lgan mahsulotlardan" · "javoblarini alohida mijoz
fikri deb botga yubor va qaysi mahsulot haqida bo'lsa izoh shunga birlashtir"
· "bodom uni 500 emas, balki umumiy bodom uni deb so'ra ... og'irlik shart
emas mahsulot nomi muhim" · matnni tasdiqladi: "tasdiqlayman, hammaga yubor").

* Kimga: feedback_coverage dagi har xaridor — yetkazilganiga kamida MIN_DAYS
  kun bo'lgan, hali so'ralmagan va baholanmagan mahsuloti bor bo'lsa.
* Nima haqida: shu mahsulotlar og'irliksiz nom bo'yicha jamlanadi («Bodom uni
  500gr» + «Bodom uni 1000gr» = «Bodom uni»); eng ko'p olingani, teng bo'lsa
  oxirgi olingani. Har xaridorga O'ZINING mahsuloti — bittasi.
* Matn: egasi tasdiqlagan tayyor matn (AI yozmaydi), user tilida, kayfiyat
  qatori bilan. Kunlik xabar chegarasidan tashqari (egasi: "hammaga").
* Javob: xabardan keyin REPLY_HOURS ichida xaridor yozgan matn (birinchi
  javob va undan keyin REPLY_FOLLOW_MIN daqiqa ichidagilar, ko'pi bilan
  MAX_REPLIES) — product_feedback ga shu mahsulot nomi bilan yoziladi va
  adminlarga «🗣 Mijoz fikri — «Bodom uni»» bo'lib boradi. Xabar baribir
  AI sotuvchiga ham o'tadi (u to'xtatilmaydi).
* Bir marta: fikr_blast_sends (round, user_id) avval band qilinadi;
  SEND_FROM–SEND_UNTIL Toshkent vaqtida, LAST_DAY dan keyin boshlanmaydi.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import date, datetime, timedelta

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import Message

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)

ROUND = "2026-12-05"
LAST_DAY = date(2026, 12, 6)
MIN_DAYS = 4
SEND_FROM, SEND_UNTIL = 9, 24      # egasi 05.12 22:40: "hoziroq yubor" — kechqurun ham
SEND_DELAY = 0.06
REPLY_HOURS = 72
REPLY_FOLLOW_MIN = 30
MAX_REPLIES = 3
CHECK_EVERY = 300
TZ = timedelta(hours=5)

TEXT = {
    "uz": ("Assalomu alaykum! 😊 Bizdan olgan «{name}» sizga ma'qul keldimi? Undan nima tayyorladingiz? "
           "Bir-ikki og'iz fikringizni shu yerga yozsangiz, biz uchun katta yordam bo'ladi."),
    "ru": ("Здравствуйте! 😊 Вам понравился «{name}», который вы брали у нас? Что из него приготовили? "
           "Если напишете здесь пару слов, это очень поможет нам."),
}

_WEIGHT = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:kg|кг|gr|g|гр|г|ml|мл|l|л|litr|литр|dona|шт)\b\.?", re.IGNORECASE)
_PARENS = re.compile(r"\([^)]*\)")
_CUT = re.compile(r"\s*(?:\.\s*-|\s-\s|—|–)\s*")


def base_name(name: str | None) -> str:
    """«Bodom uni 500gr» → «Bodom uni»; «STEVIYA 5kg» → «Steviya»;
    «Kepak. -o'rtacha kattalikda (sredniy)» → «Kepak»."""
    text = str(name or "").strip()
    text = _PARENS.sub(" ", text)
    text = _CUT.split(text, maxsplit=1)[0]
    text = _WEIGHT.sub(" ", text)
    text = " ".join(text.split()).strip(" .,-–—")
    if text and text.upper() == text and any(c.isalpha() for c in text):
        text = text.capitalize()
    return text or str(name or "").strip()


def pick(lines: list[dict]) -> dict | None:
    """One customer's lines (feedback_coverage) → the product to ask about:
    {name, product_ids} or None."""
    groups: dict[str, dict] = {}
    for p in lines:
        if not p.get("open") or p.get("days_ago") is None or p["days_ago"] < MIN_DAYS:
            continue
        name = base_name(p.get("name"))
        g = groups.setdefault(name.lower(), {"name": name, "product_ids": [], "times": 0, "newest": 10 ** 9})
        g["product_ids"].append(int(p["product_id"]))
        g["times"] += int(p.get("times") or 1)
        g["newest"] = min(g["newest"], p["days_ago"])
    if not groups:
        return None
    best = max(groups.values(), key=lambda g: (g["times"], -g["newest"]))
    return {"name": best["name"], "product_ids": sorted(set(best["product_ids"]))}


def message_text(name: str, lang: str | None) -> str:
    import post_ask
    lang = lang if lang in ("uz", "ru", "uz_cyr") else "uz"
    text = TEXT["ru" if lang == "ru" else "uz"].format(name=name)
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return f"{text}\n\n{post_ask.mood_line(lang)}"


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ


def in_window(now_tk: datetime) -> bool:
    return now_tk.date() <= LAST_DAY and SEND_FROM <= now_tk.hour < SEND_UNTIL


async def ensure_tables() -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS fikr_blast_sends (
                round TEXT NOT NULL,
                user_id BIGINT NOT NULL,
                product_name TEXT NOT NULL,
                product_ids INTEGER[] NOT NULL,
                sent_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                delivered BOOLEAN NOT NULL DEFAULT FALSE,
                PRIMARY KEY (round, user_id)
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_feedback (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                product_name TEXT NOT NULL,
                product_ids INTEGER[] NOT NULL,
                text TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'fikr_blast',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")


async def _claim(uid: int, topic: dict) -> bool:
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO fikr_blast_sends (round, user_id, product_name, product_ids)
               VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING RETURNING user_id""",
            ROUND, uid, topic["name"], topic["product_ids"])
    return row is not None


async def _delivered(uid: int) -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("UPDATE fikr_blast_sends SET delivered = TRUE, sent_at = CURRENT_TIMESTAMP "
                           "WHERE round = $1 AND user_id = $2", ROUND, uid)


async def _send(bot: Bot, uid: int, text: str) -> bool:
    for attempt in range(2):
        try:
            await bot.send_message(uid, html.escape(text, quote=False), parse_mode=ParseMode.HTML)
            return True
        except TelegramRetryAfter as exc:
            if attempt:
                return False
            await asyncio.sleep(exc.retry_after + 1)
        except (TelegramForbiddenError, TelegramBadRequest):
            return False
        except Exception:
            logger.exception("fikr blast to %s failed", uid)
            return False
    return False


async def _mark(uid: int, topic: dict) -> None:
    """The products count as asked (feedback_coverage, feedback_ask) and the
    AI seller knows what we asked."""
    import ai_memory
    try:
        for pid in topic["product_ids"]:
            await ai_memory.remember(uid, "asked", topic["name"], product_id=pid)
        await ai_memory.remember(uid, "eslatma", f"Biz botda «{topic['name']}» ma'qul kelganini va undan nima "
                                                 "tayyorlaganini so'radik. Javob yozsa: samimiy rahmat ayt, "
                                                 "fikri jamoaga yetkazilganini ayt; bitta savol bilan suhbatni "
                                                 "davom ettir.")
    except Exception:
        logger.warning("fikr blast: memory not updated for %s", uid, exc_info=True)


async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        except Exception:
            pass


async def run_once(bot: Bot) -> dict | None:
    """Sends the round once. None — not now / already done."""
    if not in_window(_now_tk()):
        return None
    if not await database.claim_release_notes(f"fikr-blast-{ROUND}"):
        return None
    import feedback_coverage
    report = await feedback_coverage.report()
    plan = [(c, t) for c in report["customers"] if (t := pick(c["products"]))]
    langs = await database.get_user_languages([c["user_id"] for c, _ in plan])
    stats = {"planned": len(plan), "sent": 0, "failed": 0, "skipped": 0}
    for customer, topic in plan:
        uid = customer["user_id"]
        if not await _claim(uid, topic):
            stats["skipped"] += 1
            continue
        if await _send(bot, uid, message_text(topic["name"], langs.get(uid))):
            await _delivered(uid)
            await _mark(uid, topic)
            stats["sent"] += 1
        else:
            stats["failed"] += 1
        await asyncio.sleep(SEND_DELAY)
    await _notify_admins(bot, f"🗣 <b>Mahsulot fikri so'rovi yuborildi</b>\n\n"
                              f"✅ {stats['sent']} ta xaridorga yetdi · ⚠️ {stats['failed']} tasiga yetmadi\n"
                              "Har biriga o'zi eng ko'p olgan mahsuloti haqida. Javoblar shu yerga "
                              "«🗣 Mijoz fikri» bo'lib keladi.")
    logger.info("fikr blast %s: %s", ROUND, stats)
    return stats


async def scheduler_loop(bot: Bot) -> None:
    try:
        await ensure_tables()
    except Exception:
        logger.exception("fikr blast: tables failed")
        return
    await asyncio.sleep(60)
    while _now_tk().date() <= LAST_DAY:
        try:
            if await run_once(bot) is not None:
                return
        except Exception:
            logger.exception("fikr blast tick failed")
        await asyncio.sleep(CHECK_EVERY)


# ───────────────────────── javoblar ─────────────────────────

async def _open_ask(uid: int) -> dict | None:
    """The ask this message answers, or None."""
    async with database.pool.acquire() as conn:
        ask = await conn.fetchrow(
            """SELECT product_name, product_ids, sent_at FROM fikr_blast_sends
                WHERE user_id = $1 AND delivered
                  AND sent_at >= CURRENT_TIMESTAMP - make_interval(hours => $2)
                ORDER BY sent_at DESC LIMIT 1""", uid, REPLY_HOURS)
        if not ask:
            return None
        got = await conn.fetchrow(
            """SELECT COUNT(*) AS n, MIN(created_at) AS first FROM product_feedback
                WHERE user_id = $1 AND source = 'fikr_blast' AND created_at >= $2""", uid, ask["sent_at"])
    if got["n"] >= MAX_REPLIES:
        return None
    if got["first"] and datetime.utcnow() - got["first"] > timedelta(minutes=REPLY_FOLLOW_MIN):
        return None
    return dict(ask)


def _reply_text(message: Message) -> str:
    text = (message.text or message.caption or "").strip()
    return "" if not text or text.startswith("/") else text


async def record_reply(bot: Bot, message: Message) -> bool:
    uid = message.from_user.id
    text = _reply_text(message)
    if not text or uid in ADMIN_IDS:
        return False
    ask = await _open_ask(uid)
    if not ask:
        return False
    async with database.pool.acquire() as conn:
        await conn.execute("INSERT INTO product_feedback (user_id, product_name, product_ids, text) "
                           "VALUES ($1, $2, $3, $4)", uid, ask["product_name"], list(ask["product_ids"]), text)
    who = html.escape(message.from_user.full_name or "—")
    if message.from_user.username:
        who += f" (@{html.escape(message.from_user.username)})"
    await _notify_admins(bot, f"🗣 <b>Mijoz fikri</b> — «{html.escape(ask['product_name'])}»\n\n"
                              f"{html.escape(text[:3500])}\n\n👤 {who} · <code>{uid}</code>")
    return True


async def feedback_rows(limit: int = 500) -> list[dict]:
    """Saved answers, newest first — for the quotes queue and the admin site."""
    if database.pool is None:
        return []
    try:
        async with database.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT f.id, f.user_id, f.product_name, f.product_ids, f.text, f.created_at,
                          u.full_name, u.username
                     FROM product_feedback f LEFT JOIN users u ON u.user_id = f.user_id
                    ORDER BY f.created_at DESC LIMIT $1""", limit)
    except Exception:
        return []
    return [dict(r) for r in rows]


class ReplyMiddleware(BaseMiddleware):
    """dp.message outer: notes an answer to the ask, then lets it through —
    the AI seller still answers it."""

    async def __call__(self, handler, event, data):
        if isinstance(event, Message) and event.chat is not None and event.chat.type == "private" \
                and event.from_user is not None and _reply_text(event) and database.pool is not None:
            try:
                await record_reply(data["bot"], event)
            except Exception:
                logger.exception("fikr blast: reply not recorded")
        return await handler(event, data)


async def report() -> list[dict]:
    """Who was asked about what, whether it reached them, and what they
    answered (owner, 2026-12-05: "kimdan nima mahsulot haqida fikr
    so'ralgani va kimlar javob berganini saqlab bor"). Read-only."""
    await ensure_tables()
    async with database.pool.acquire() as conn:
        sends = await conn.fetch(
            """SELECT s.round, s.user_id, s.product_name, s.product_ids, s.sent_at, s.delivered,
                      u.full_name, u.username
                 FROM fikr_blast_sends s LEFT JOIN users u ON u.user_id = s.user_id
                ORDER BY s.sent_at""")
        replies = await conn.fetch(
            "SELECT user_id, product_name, text, created_at FROM product_feedback ORDER BY created_at")
    by_user: dict[int, list[dict]] = {}
    for r in replies:
        by_user.setdefault(r["user_id"], []).append(
            {"product_name": r["product_name"], "text": r["text"], "at": r["created_at"].isoformat()})
    out = []
    for s in sends:
        answers = [a for a in by_user.get(s["user_id"], []) if a["product_name"] == s["product_name"]]
        out.append({"round": s["round"], "user_id": s["user_id"], "name": s["full_name"] or "—",
                    "username": s["username"], "product": s["product_name"],
                    "product_ids": list(s["product_ids"]), "sent_at": s["sent_at"].isoformat(),
                    "delivered": s["delivered"], "answered": bool(answers), "answers": answers})
    return out
