"""🔥 Steviya / Eritritol aksiyasi: hammaga xabar, yangi kirganlarga ham, qoldiq
tugaguncha.

Egasi, 2026-11-30: "barcha barchaga aksiya haqida xabar ber, ulgurib qoling
degan manoda, botdan va saytga birinchi kirgan har bir insonga"; "Aksiya sana
bilan emas mahsulot soni bilan tugashi bilan aksiya ham tugaydi".

  * Matn har safar bazadan yig'iladi (PRODUCT_IDS): faqat sotuvda bor va
    chegirmadagi mahsulotlar, kartochkadagi narxning o'zi. Sana yo'q —
    "mahsulot tugashi bilan aksiya ham tugaydi".
  * Hech narsa o'zi boshlanmaydi: /aksiya_xabar (adminlar) matnni ko'rsatadi,
    «📣 Hammaga yuborish» → «Ha, yuborilsin» bosilgandagina ketadi.
  * Boshlangach har kimga bir marta, o'z tilida, 09:00–21:00 (Toshkent). Kimga
    ketgani bazada yoziladi: qayta ishga tushsa, qolganlardan davom etadi.
  * Keyin botga yangi kirganlarga ham — kirganidan NEW_AFTER_MIN daqiqa
    o'tib (kutib olish xabarlari ustiga tushmasin), aksiya tugaguncha.
    Saytga kirganlarga popup bor (webapp/index.html, /api/top-offers).
  * Mahsulot qoldig'i 0 bo'lsa, uning chegirmasi o'chiriladi va adminlarga
    aytiladi; hammasi tugasa — xabar ham to'xtaydi. (Qo'lda va ulgurji
    buyurtma ombordan ayirmaydi — qoldiqni admin kiritadi.)
"""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

import database
from config import ADMIN_IDS, WEBAPP_URL

logger = logging.getLogger(__name__)
router = Router(name="aksiya_xabar")

KEY = "steviya_2026_11"
PRODUCT_IDS = (173, 174, 124, 96)          # Steviya 5 kg, 2 kg, 1 kg · Eritritol 1 kg
SEND_FROM, SEND_UNTIL = 9, 21
SEND_DELAY = 0.05                          # ~20 sends a second
CHECK_EVERY = 300
NEW_AFTER_MIN = 60
TZ_OFFSET = timedelta(hours=5)

_TEXT = {
    "uz": ("🔥 <b>Katta chegirma — ulgurib qoling!</b>\n\n{lines}\n\n"
           "⏳ Soni cheklangan: mahsulot tugashi bilan aksiya ham tugaydi.{gift}"),
    "ru": ("🔥 <b>Большая скидка — успейте!</b>\n\n{lines}\n\n"
           "⏳ Количество ограничено: акция действует, пока товар есть в наличии.{gift}"),
}
_BUTTON = {"uz": "🛒 Do'konni ochish", "ru": "🛒 Открыть магазин"}
_SOM = {"uz": "so'm", "ru": "сум"}


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ_OFFSET


def in_window(now: datetime) -> bool:
    return SEND_FROM <= now.hour < SEND_UNTIL


def _money(v) -> str:
    return f"{int(round(float(v))):,}".replace(",", " ")


def _cyr(text: str, lang: str) -> str:
    if lang != "uz_cyr":
        return text
    from translit import lat_to_cyr
    return lat_to_cyr(text)


# ───────────────────────────── mahsulotlar ─────────────────────────────

async def offers() -> list[dict]:
    """[{product, price, percent}] — sotuvda bor va chegirmadagilar, tartib bilan."""
    import bot_discount
    out = []
    for pid in PRODUCT_IDS:
        p = await database.get_product(pid)
        if not p or p.get("is_active") != 1 or p.get("b2b_only") or float(p.get("quantity") or 0) < 1:
            continue
        percent = database.active_discount(p.get("discount_percent"), p.get("discount_until"))
        if not percent:
            continue
        price = database.effective_price(p["price"], percent, p.get("discount_until"))
        shown = await bot_discount.display_price(p)          # what the card and checkout show
        if shown is not None:
            price, percent = shown, bot_discount.shown_percent(p["price"], shown)
        out.append({"product": p, "price": price, "percent": percent})
    return out


async def message_text(lang: str, items: list[dict] | None = None) -> str | None:
    """Xabar `lang` tilida; aksiyada hech narsa qolmagan bo'lsa — None."""
    import gift_campaign
    from locales import localize_product_text
    items = await offers() if items is None else items
    if not items:
        return None
    base = "ru" if lang == "ru" else "uz"
    som = _cyr(_SOM[base], lang)
    lines = []
    for it in items:
        p = it["product"]
        name = html.escape(localize_product_text(p.get("name"), p.get("name_ru"), lang) or "", quote=False)
        lines.append(f"• {name}: <s>{_money(p['price'])}</s> → <b>{_money(it['price'])} {som}</b> (−{it['percent']}%)")
    gift = await gift_campaign.card_line(lang)
    template = _cyr(_TEXT[base].replace("{lines}", "§1").replace("{gift}", "§2"), lang)
    return template.replace("§1", "\n".join(lines)).replace("§2", f"\n\n{gift}" if gift else "")


def keyboard(lang: str) -> InlineKeyboardMarkup | None:
    if not WEBAPP_URL:
        return None
    label = _cyr(_BUTTON["ru" if lang == "ru" else "uz"], lang)
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, web_app=WebAppInfo(url=WEBAPP_URL))]])


# ───────────────────────────── holat ─────────────────────────────

async def ensure_tables() -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS aksiya_campaigns (
                key TEXT PRIMARY KEY,
                status TEXT NOT NULL,                 -- sending | done (new joiners) | stopped | ended
                started_by BIGINT,
                started_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS aksiya_sends (
                key TEXT NOT NULL,
                user_id BIGINT NOT NULL,
                delivered BOOLEAN NOT NULL DEFAULT FALSE,
                sent_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
                PRIMARY KEY (key, user_id)
            )""")


async def status() -> str | None:
    async with database.pool.acquire() as conn:
        return await conn.fetchval("SELECT status FROM aksiya_campaigns WHERE key = $1", KEY)


async def _start(admin_id: int) -> bool:
    """True — shu bosish boshladi (ikkinchi admin bosgani hisobga o'tmaydi)."""
    async with database.pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO aksiya_campaigns (key, status, started_by) VALUES ($1, 'sending', $2)
               ON CONFLICT (key) DO UPDATE SET status = 'sending'
                     WHERE aksiya_campaigns.status = 'stopped'
               RETURNING TRUE""", KEY, admin_id) is not None


async def _set_status(new: str, *only_from: str) -> bool:
    async with database.pool.acquire() as conn:
        return await conn.fetchval(
            "UPDATE aksiya_campaigns SET status = $2 WHERE key = $1 AND status = ANY($3::text[]) RETURNING TRUE",
            KEY, new, list(only_from)) is not None


async def _counts() -> tuple[int, int]:
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) FILTER (WHERE delivered) AS ok, COUNT(*) FILTER (WHERE NOT delivered) AS bad "
            "FROM aksiya_sends WHERE key = $1", KEY)
    return int(row["ok"] or 0), int(row["bad"] or 0)


async def _waiting() -> list[dict]:
    """Hali olmaganlar; botga endi kirganlar — NEW_AFTER_MIN daqiqadan keyin."""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT user_id, language FROM users
                WHERE created_at <= CURRENT_TIMESTAMP - make_interval(mins => $2)
                  AND user_id NOT IN (SELECT user_id FROM banned_users)
                  AND user_id NOT IN (SELECT user_id FROM aksiya_sends WHERE key = $1)
                ORDER BY user_id""", KEY, NEW_AFTER_MIN)
    return [dict(r) for r in rows]


async def _claim(user_id: int) -> bool:
    async with database.pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO aksiya_sends (key, user_id) VALUES ($1, $2) ON CONFLICT DO NOTHING RETURNING TRUE",
            KEY, user_id) is not None


async def _delivered(user_id: int) -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("UPDATE aksiya_sends SET delivered = TRUE WHERE key = $1 AND user_id = $2", KEY, user_id)


# ───────────────────────────── yuborish ─────────────────────────────

async def _send(bot: Bot, user_id: int, text: str, lang: str) -> bool:
    for _ in range(2):
        try:
            await bot.send_message(user_id, text, parse_mode=ParseMode.HTML, reply_markup=keyboard(lang),
                                   disable_web_page_preview=True)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            return False
        except Exception:
            logger.warning("Aksiya message to %s failed", user_id, exc_info=True)
            return False
    return False


async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML)
        except Exception:
            pass


async def sweep(bot: Bot) -> int:
    """Navbatdagilarga yuboradi. Kech bo'lsa, to'xtatilsa yoki aksiya tugasa — to'xtaydi."""
    state = await status()
    if state not in ("sending", "done"):
        return 0
    sent, texts = 0, {}
    for i, user in enumerate(await _waiting()):
        if not in_window(_now_tk()):
            return sent
        if i % 50 == 0:                                  # stop button, sold out, a new price
            if await status() not in ("sending", "done"):
                return sent
            items, texts = await offers(), {}
            if not items:
                return sent
        lang = user["language"] if user["language"] in ("uz", "uz_cyr", "ru") else "uz"
        if lang not in texts:
            texts[lang] = await message_text(lang, items)
        if not await _claim(user["user_id"]):
            continue
        # The day's other scheduled posts step aside for someone who got this.
        try:
            await database.note_user_push(user["user_id"], "aksiya")
        except Exception:
            logger.debug("push note failed", exc_info=True)
        if await _send(bot, user["user_id"], texts[lang], lang):
            await _delivered(user["user_id"])
            sent += 1
        await asyncio.sleep(SEND_DELAY)
    if state == "sending" and in_window(_now_tk()) and await _set_status("done", "sending"):
        ok, bad = await _counts()
        await _notify_admins(bot, f"📣 <b>Aksiya xabari hammaga yuborildi</b>\n\n✅ {ok} kishiga yetdi\n"
                                  f"⚠️ {bad} kishiga yetmadi — botni bloklagan bo'lishi mumkin\n\n"
                                  "Botga yangi kirganlarga ham boradi, aksiya mahsulotlari tugaguncha. /aksiya_xabar")
    return sent


async def end_sold_out(bot: Bot) -> list[str]:
    """Qoldig'i tugagan aksiya mahsulotining chegirmasi o'chadi."""
    ended = []
    for pid in PRODUCT_IDS:
        p = await database.get_product(pid)
        if not p or float(p.get("quantity") or 0) > 0 or not int(p.get("discount_percent") or 0):
            continue
        await database.update_product(pid, discount_percent=0, discount_until=None)
        ended.append(p["name"])
        logger.info("Aksiya: %s sold out — its %s%% discount is off", p["name"], p["discount_percent"])
    if ended:
        names = "\n".join(f"• {html.escape(n, quote=False)}" for n in ended)
        await _notify_admins(bot, "🏁 <b>Aksiya tugadi</b> — qoldiq 0 bo'ldi, chegirma o'chirildi:\n" + names +
                                  "\n\nMahsulot qayta kelsa (yoki buyurtma bekor bo'lib qaytsa), to'liq narxda sotiladi.")
        if not await offers() and await _set_status("ended", "sending", "done"):
            await _notify_admins(bot, "🏁 Aksiya mahsulotlarining hammasi tugadi — xabar endi hech kimga bormaydi.")
    return ended


async def scheduler_loop(bot: Bot) -> None:
    await asyncio.sleep(60)
    ready = False
    while True:
        try:
            if not ready:
                await ensure_tables()
                ready = True
            await end_sold_out(bot)
            await sweep(bot)
        except Exception:
            logger.exception("Aksiya tick failed")
        await asyncio.sleep(CHECK_EVERY)


# ───────────────────────────── admin ─────────────────────────────

_STATUS = {None: "hali yuborilmagan", "sending": "yuborilyapti…", "done": "hammaga yuborilgan, yangi kirganlarga boryapti",
           "stopped": "to'xtatilgan", "ended": "tugagan"}


def _buttons(state: str | None) -> InlineKeyboardMarkup | None:
    if state in (None, "stopped"):
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="📣 Hammaga yuborish", callback_data="aksx:ask")]])
    if state in ("sending", "done"):
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="⏹ To'xtatish", callback_data="aksx:stop")]])
    return None


@router.message(Command("aksiya_xabar"))
async def cmd(message: Message):
    if message.chat.type != "private" or message.from_user.id not in ADMIN_IDS:
        return
    await ensure_tables()
    items, state = await offers(), await status()
    if not items:
        await message.answer("🏁 Aksiyada sotuvda bor va chegirmadagi mahsulot qolmagan.")
        return
    for lang in ("uz", "uz_cyr", "ru"):
        await message.answer(await message_text(lang, items), parse_mode=ParseMode.HTML, reply_markup=keyboard(lang))
    ok, bad = await _counts()
    stock = "\n".join(f"• {html.escape(i['product']['name'], quote=False)} — {i['product']['quantity']:g} ta" for i in items)
    await message.answer(
        f"👆 Xabar shunday boradi (har kimga o'z tilida).\n\n<b>Holati:</b> {_STATUS.get(state, state)}\n"
        f"✅ {ok} yetgan · ⚠️ {bad} yetmagan · ⏳ {len(await _waiting())} navbatda\n\n<b>Qoldiq:</b>\n{stock}\n\n"
        f"Faqat {SEND_FROM:02d}:00–{SEND_UNTIL:02d}:00 orasida ketadi. Qoldiq 0 bo'lganda chegirma o'zi o'chadi.",
        parse_mode=ParseMode.HTML, reply_markup=_buttons(state))


@router.callback_query(F.data.startswith("aksx:"))
async def on_button(cb: CallbackQuery):
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer()
        return
    action = cb.data.split(":", 1)[1]
    await ensure_tables()
    if action == "ask":
        await cb.answer()
        await cb.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"✅ Ha, {len(await _waiting())} kishiga yuborilsin", callback_data="aksx:go")],
            [InlineKeyboardButton(text="❌ Yo'q", callback_data="aksx:no")]]))
        return
    if action == "go":
        started = bool(await offers()) and await _start(cb.from_user.id)
        await cb.answer("📣 Boshlandi" if started else "Allaqachon boshlangan yoki aksiya tugagan", show_alert=not started)
        if started:
            logger.info("Aksiya broadcast started by admin %s", cb.from_user.id)
            await cb.message.answer("📣 Yuborish boshlandi — 5 daqiqa ichida ketadi, tugagach hisobot keladi. To'xtatish: /aksiya_xabar")
    elif action == "stop":
        stopped = await _set_status("stopped", "sending", "done")
        await cb.answer("⏹ To'xtatildi" if stopped else "Yuborilmayapti", show_alert=True)
    else:
        await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=_buttons(await status()))
    except Exception:
        pass
