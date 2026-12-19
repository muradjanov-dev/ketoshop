"""
📮 Pochta (BTS / UzPost / EMU) jo'natmalarini kuzatish (egasi, 2026-12-19: "pochta statusini bilib
tura olamizmi? bts va uzpost tizimlari orqali va mijozga statuslari haqida xabar berib tura olishimiz
kerak, pochtaga mahsulot yetib borgach u yerda kunlab qolib ketyapti").

BTS va UzPost'ning status API si hamkor (shartnoma) kirishi bilan — hozircha ulanmagan. Shu
paytgacha API siz ishlaydigan qism:
  1) Buyurtma «Yo'lda» bo'lganda tugmani bosgan admindan TREK RAQAM so'raladi (shu xabarga javob
     qilib yozadi yoki «Treksiz»). Trek mijozga kuzatish sayti bilan boradi.
  2) Mijozdan so'raladi: BTS — 2, UzPost/EMU — 3 kundan keyin «Posilkangizni oldingizmi?»
     [✅ Oldim] [📭 Hali olmadim] [❓ Xabar kelmadi]. «Hali olmadim» — 2 kundan keyin yana
     (ko'pi bilan MAX_REMINDERS marta). «Oldim» va «Xabar kelmadi» — adminlarga darrov.
  3) STALE_DAYS kundan ko'p olinmay turgan jo'natmalar — adminlarga har kuni bir xabar.
  4) /pochta — ochiq jo'natmalar ro'yxati (necha kundan beri, trek, oxirgi javob).
Kunduzi (HOURS) yuboriladi. Hammasi jim xato: buyurtma ishiga ta'sir qilmaydi.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (CallbackQuery, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup,
                           Message)

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="pochta_kuzatuv")

POST = {"bts": "BTS", "uzpost": "UzPost", "emu": "EMU"}
SITES = {"bts": "https://bts.uz", "uzpost": "https://www.pochta.uz"}
FIRST_ASK_DAYS = {"bts": 2, "uzpost": 3, "emu": 3}
REMIND_EVERY_DAYS = 2
MAX_REMINDERS = 4
STALE_DAYS = 7
HOURS = (10, 20)
CHECK_EVERY = 1800
TZ = timedelta(hours=5)
ASK_MARK = "📮 Trek raqam"
TRACK_RE = re.compile(r"^[A-Za-z0-9\- ]{4,40}$")

_ready = False


def _now() -> datetime:
    return datetime.utcnow()


async def _ensure(conn) -> None:
    global _ready
    if _ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS post_tracking (
            order_id INTEGER PRIMARY KEY,
            method TEXT NOT NULL,
            track TEXT,
            shipped_at TIMESTAMP NOT NULL,
            next_ask_at TIMESTAMP,
            asks INTEGER NOT NULL DEFAULT 0,
            last_answer TEXT,
            answered_at TIMESTAMP,
            picked_at TIMESTAMP,
            closed_at TIMESTAMP,
            stale_alerted_on DATE
        )""")
    _ready = True


async def _exec(sql: str, *args):
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        return await conn.execute(sql, *args)


async def _row(order_id: int) -> dict | None:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        r = await conn.fetchrow("SELECT * FROM post_tracking WHERE order_id = $1", order_id)
    return dict(r) if r else None


def _t(uz: str, ru: str, lang: str) -> str:
    if lang == "ru":
        return ru
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        return lat_to_cyr(uz)
    return uz


def clean_track(text: str | None) -> str | None:
    t = " ".join((text or "").split()).strip()
    return t.upper() if TRACK_RE.match(t) and re.search(r"\d", t) else None


# ─────────────────────────────── matnlar ────────────────────────────────────

def track_text(order_id: int, method: str, track: str, lang: str) -> str:
    name, site = POST.get(method, method), SITES.get(method, "")
    where_uz = f"Holatini {name} saytida shu raqam bilan ko'rishingiz mumkin: {site}\n\n" if site else ""
    where_ru = f"Статус можно посмотреть на сайте {name} по этому номеру: {site}\n\n" if site else ""
    return _t(
        f"📮 <b>#{order_id} posilkangiz {name} ga topshirildi</b>\n\n"
        f"🔎 Trek raqam: <code>@@TRACK@@</code>\n" + where_uz +
        f"Pochta sizga xabar berganda posilkani tezroq olib keting — uzoq qolsa, qaytarib yuborilishi mumkin.",
        f"📮 <b>Посылка #{order_id} передана в {name}</b>\n\n"
        f"🔎 Трек-номер: <code>@@TRACK@@</code>\n" + where_ru +
        f"Когда почта сообщит о прибытии, заберите посылку поскорее — при долгом хранении её могут вернуть.",
        lang).replace("@@TRACK@@", html.escape(track))  # trek kirillga o'girilmasin


def ask_text(row: dict, lang: str) -> str:
    oid, method = row["order_id"], row["method"]
    name = POST.get(method, method)
    days = max(1, (_now() - row["shipped_at"]).days)
    track = (_t("\n🔎 Trek raqam: <code>{t}</code>", "\n🔎 Трек-номер: <code>{t}</code>", lang)
             .format(t=html.escape(row["track"]))) if row.get("track") else ""
    if row.get("asks"):
        head = _t(f"📮 <b>#{oid} posilkangiz pochtada kutyapti</b> ({days} kun)",
                  f"📮 <b>Посылка #{oid} ждёт вас на почте</b> ({days} дн.)", lang)
        body = _t("Iltimos, imkon bo'lishi bilan olib keting — uzoq qolsa, qaytarib yuborilishi mumkin.",
                  "Пожалуйста, заберите её, как только сможете, — при долгом хранении её могут вернуть.", lang)
    else:
        head = _t(f"📮 <b>#{oid} posilkangiz {name} orqali yo'lga chiqqaniga {days} kun bo'ldi</b>",
                  f"📮 <b>Посылка #{oid} отправлена через {name} {days} дн. назад</b>", lang)
        body = _t("Pochtaga yetib keldimi? Posilkani olgan bo'lsangiz, pastdagi tugmani bosing.",
                  "Она уже пришла? Если вы её получили — нажмите кнопку ниже.", lang)
    return f"{head}{track}\n\n{body}"


def ask_keyboard(order_id: int, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=_t("✅ Oldim", "✅ Получил(а)", lang), callback_data=f"pkz:got:{order_id}")],
        [InlineKeyboardButton(text=_t("📭 Hali olmadim", "📭 Ещё не забрал(а)", lang), callback_data=f"pkz:not:{order_id}")],
        [InlineKeyboardButton(text=_t("❓ Pochtadan xabar kelmadi", "❓ Почта не сообщала", lang),
                              callback_data=f"pkz:nonews:{order_id}")],
    ])


# ─────────────────────────────── yo'lga chiqdi ──────────────────────────────

async def on_shipped(bot, order_id: int, by) -> None:
    """order_admin_feed.status_changed chaqiradi (shipped ga o'tganda)."""
    try:
        order = await database.get_order(order_id)
        method = (order or {}).get("delivery_method")
        if method not in POST or (order.get("source") or "bot") in ("manual", "b2b"):
            return
        shipped = order.get("shipped_at") or _now()
        if getattr(shipped, "tzinfo", None):
            shipped = shipped.replace(tzinfo=None)
        await _exec(
            "INSERT INTO post_tracking (order_id, method, shipped_at, next_ask_at) VALUES ($1, $2, $3, $4) "
            "ON CONFLICT (order_id) DO NOTHING",
            order_id, method, shipped, shipped + timedelta(days=FIRST_ASK_DAYS.get(method, 3)))
        admin_id = getattr(by, "id", None)
        targets = [admin_id] if admin_id else list(ADMIN_IDS)
        for chat in targets:
            try:
                await bot.send_message(
                    chat, f"{ASK_MARK} #{order_id} ({POST[method]})\n\nShu xabarga <b>javob qilib</b> trek "
                          f"(nakladnoy) raqamini yozing — mijozga kuzatish havolasi bilan boradi.",
                    parse_mode=ParseMode.HTML, reply_markup=ForceReply(input_field_placeholder="Trek raqam"))
                await bot.send_message(chat, "Trek raqam bo'lmasa:", reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[InlineKeyboardButton(text="⏭ Treksiz davom etish", callback_data=f"pkz:notrack:{order_id}")]]))
            except Exception:
                pass
    except Exception:
        logger.warning("post tracking on_shipped #%s failed", order_id, exc_info=True)


def _is_admin(uid: int) -> bool:
    from handlers.admin import is_admin
    return is_admin(uid)


@router.message(F.reply_to_message & F.reply_to_message.text.startswith(ASK_MARK))
async def track_reply(message: Message):
    if not _is_admin(message.from_user.id):
        return
    m = re.search(r"#(\d+)", message.reply_to_message.text or "")
    if not m:
        return
    order_id = int(m.group(1))
    track = clean_track(message.text)
    if not track:
        await message.reply("❌ Bu trek raqamga o'xshamaydi (4–40 ta harf/raqam). Shu xabarga qayta javob qiling.")
        return
    row = await _row(order_id)
    if not row:
        await message.reply("Bu buyurtma pochta kuzatuvida yo'q.")
        return
    await _exec("UPDATE post_tracking SET track = $2 WHERE order_id = $1", order_id, track)
    order = await database.get_order(order_id)
    sent = False
    if order and order.get("user_id"):
        lang = await database.get_user_language(order["user_id"]) or "uz"
        try:
            await message.bot.send_message(order["user_id"], track_text(order_id, row["method"], track, lang),
                                           parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            sent = True
        except Exception:
            pass
    await message.reply(f"✅ #{order_id} trek: <code>{html.escape(track)}</code>"
                        + (" — mijozga yuborildi." if sent else " — saqlandi (mijozga yetmadi)."),
                        parse_mode=ParseMode.HTML)


# ─────────────────────────────── mijoz javobi ───────────────────────────────

async def _notify_admins(bot, text: str) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML)
        except Exception:
            pass


@router.callback_query(F.data.startswith("pkz:"))
async def cb(cb: CallbackQuery):
    parts = (cb.data or "").split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        await cb.answer()
        return
    action, order_id = parts[1], int(parts[2])
    if action == "notrack":
        await cb.answer("Xo'p")
        try:
            await cb.message.edit_text(f"#{order_id}: treksiz. Mijozdan {STALE_DAYS} kun ichida so'raymiz.")
        except Exception:
            pass
        return
    row = await _row(order_id)
    order = await database.get_order(order_id)
    if not row or not order or int(order.get("user_id") or 0) != cb.from_user.id:
        await cb.answer()
        return
    lang = await database.get_user_language(cb.from_user.id) or "uz"
    who = html.escape(order.get("customer_name") or str(cb.from_user.id))
    track = f", trek <code>{html.escape(row['track'])}</code>" if row.get("track") else ""
    days = max(0, (_now() - row["shipped_at"]).days)
    if action == "got":
        await _exec("UPDATE post_tracking SET last_answer='got', answered_at=$2, picked_at=$2, closed_at=$2, "
                    "next_ask_at=NULL WHERE order_id=$1", order_id, _now())
        reply = _t("💚 Rahmat! Yoqimli ishtaha va salomatlik tilaymiz 🌿",
                   "💚 Спасибо! Приятного аппетита и крепкого здоровья 🌿", lang)
        await _notify_admins(cb.bot, f"📮✅ #{order_id} — mijoz posilkani OLDI ({who}, {days} kun{track}).\n"
                                     f"Buyurtmani «Yetkazildi» qilib qo'ying.")
    elif action == "not":
        asks = int(row.get("asks") or 0)
        nxt = _now() + timedelta(days=REMIND_EVERY_DAYS) if asks < MAX_REMINDERS else None
        await _exec("UPDATE post_tracking SET last_answer='not', answered_at=$2, next_ask_at=$3 WHERE order_id=$1",
                    order_id, _now(), nxt)
        reply = _t("Xo'p! Pochtadan xabar kelgach, iltimos, tezroq olib keting 🙏 Yana eslatib turamiz.",
                   "Хорошо! Как только почта сообщит, заберите, пожалуйста, поскорее 🙏 Мы ещё напомним.", lang)
    elif action == "nonews":
        await _exec("UPDATE post_tracking SET last_answer='nonews', answered_at=$2, next_ask_at=$3 WHERE order_id=$1",
                    order_id, _now(), _now() + timedelta(days=REMIND_EVERY_DAYS))
        reply = _t("Tushunarli, hozir pochtadan tekshirib, sizga xabar beramiz 🙏",
                   "Понятно, сейчас уточним на почте и сообщим вам 🙏", lang)
        await _notify_admins(cb.bot, f"📮❓ #{order_id} — mijozga pochtadan xabar KELMAGAN ({who}, {days} kun"
                                     f"{track}). Pochtadan tekshirib, mijozga yozing.")
    else:
        await cb.answer()
        return
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await cb.message.answer(reply)


# ─────────────────────────────── jadval ─────────────────────────────────────

async def _open_rows(conn) -> list[dict]:
    await _ensure(conn)
    rows = await conn.fetch(
        "SELECT t.*, o.status, o.user_id, o.customer_name FROM post_tracking t JOIN orders o ON o.id = t.order_id "
        "WHERE t.closed_at IS NULL ORDER BY t.shipped_at")
    return [dict(r) for r in rows]


async def tick(bot) -> None:
    now_tk = _now() + TZ
    if not HOURS[0] <= now_tk.hour < HOURS[1]:
        return
    async with database.pool.acquire() as conn:
        rows = await _open_rows(conn)
    stale = []
    for r in rows:
        if r["status"] in ("delivered", "cancelled"):
            await _exec("UPDATE post_tracking SET closed_at=$2, next_ask_at=NULL WHERE order_id=$1",
                        r["order_id"], _now())
            continue
        if r.get("next_ask_at") and r["next_ask_at"] <= _now() and r.get("user_id"):
            lang = await database.get_user_language(r["user_id"]) or "uz"
            try:
                await bot.send_message(r["user_id"], ask_text(r, lang), parse_mode=ParseMode.HTML,
                                       reply_markup=ask_keyboard(r["order_id"], lang))
                try:
                    import phone_push
                    lead = ask_text(r, lang).split("\n")[0]
                    phone_push.fire(int(r["user_id"]), "buyurtma", {"uz": lead, "ru": lead},
                                    {"uz": "Pochta", "ru": "Почта"}, tag=f"order-{r['order_id']}")
                except Exception:
                    pass
            except Exception:
                logger.info("post ask #%s failed", r["order_id"], exc_info=True)
            asks = int(r.get("asks") or 0) + 1
            nxt = _now() + timedelta(days=REMIND_EVERY_DAYS) if asks <= MAX_REMINDERS else None
            await _exec("UPDATE post_tracking SET asks=$2, next_ask_at=$3 WHERE order_id=$1", r["order_id"], asks, nxt)
        if (_now() - r["shipped_at"]).days >= STALE_DAYS and r.get("stale_alerted_on") != now_tk.date():
            stale.append(r)
    if stale:
        await _exec("UPDATE post_tracking SET stale_alerted_on=$2 WHERE order_id = ANY($1::int[])",
                    [r["order_id"] for r in stale], now_tk.date())
        await _notify_admins(bot, "📮⚠️ <b>Pochtada uzoq turgan posilkalar</b>\n\n" + "\n".join(line(r) for r in stale)
                             + "\n\nMijozga qo'ng'iroq qiling yoki pochtadan tekshiring. Ro'yxat: /pochta")


_ANS = {"got": "✅ oldi", "not": "📭 hali olmagan", "nonews": "❓ xabar kelmagan"}


def line(r: dict) -> str:
    days = max(0, (_now() - r["shipped_at"]).days)
    parts = [f"#{r['order_id']} · {POST.get(r['method'], r['method'])} · {days} kun"]
    if r.get("track"):
        parts.append(f"<code>{html.escape(r['track'])}</code>")
    parts.append(html.escape(r.get("customer_name") or "—"))
    parts.append(_ANS.get(r.get("last_answer"), "javob yo'q"))
    return "• " + " · ".join(parts)


@router.message(Command("pochta"))
async def cmd_list(message: Message):
    if message.chat.type != "private" or not _is_admin(message.from_user.id):
        return
    async with database.pool.acquire() as conn:
        rows = [r for r in await _open_rows(conn) if r["status"] not in ("delivered", "cancelled")]
    if not rows:
        await message.answer("📮 Ochiq pochta jo'natmalari yo'q.")
        return
    await message.answer(f"📮 <b>Pochtadagi jo'natmalar — {len(rows)} ta</b>\n\n" + "\n".join(line(r) for r in rows)
                         + "\n\nTrek qo'shish: buyurtma «Yo'lda» bo'lganda kelgan «📮 Trek raqam» xabariga javob qiling.",
                         parse_mode=ParseMode.HTML)


async def backfill() -> int:
    """Kuzatuv yoqilgunga qadar «Yo'lda» bo'lgan pochta buyurtmalari ham kuzatuvga olinadi."""
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        res = await conn.execute(
            "INSERT INTO post_tracking (order_id, method, shipped_at, next_ask_at) "
            "SELECT id, delivery_method, COALESCE(shipped_at, created_at), "
            "       GREATEST(COALESCE(shipped_at, created_at) + make_interval(days => "
            "                CASE WHEN delivery_method = 'bts' THEN $1 ELSE $2 END), NOW() AT TIME ZONE 'UTC') "
            "FROM orders WHERE status = 'shipped' AND delivery_method = ANY($3::text[]) "
            "AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b') ON CONFLICT (order_id) DO NOTHING",
            FIRST_ASK_DAYS["bts"], FIRST_ASK_DAYS["uzpost"], list(POST))
    try:
        return int(str(res).split()[-1])
    except (ValueError, IndexError):
        return 0


async def scheduler_loop(bot) -> None:
    await asyncio.sleep(150)
    try:
        await backfill()
    except Exception:
        logger.exception("post tracking backfill failed")
    while True:
        try:
            await tick(bot)
        except Exception:
            logger.exception("post tracking tick failed")
        await asyncio.sleep(CHECK_EVERY)
