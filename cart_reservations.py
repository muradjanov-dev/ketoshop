"""
Savat broni — savatdagi mahsulot 6 soat egasiniki (egasi, 2026-10-13; 24 soatdan
6 soatga — 2026-10-16: "mijoz savatida 24 soat emas 6 soat saqlansin keyin
ogohlantirish bilan do'konga qaytarilsin"; database.RESERVE_HOURS).

    "savatga solinishi bilan olindi desin, agar savatda 24 soat turib qolsa
    unda mijozni ogohlantirib sotuvga qaytariladi u savatdan olib, bir vaqtda
    2 ta yoki ko'p odamlar qolgan narsani talashib qolishmasin"

Before this, a cart held nothing: two buyers could both put the last four
packs in their carts, whoever checked out first got them, and the other —
sometimes after already paying by card — was told "only 2 left".

How it works now:
  * the hold itself is in database.py ("Savat broni"): a cart line keeps its
    quantity for its buyer until cart.reserved_until, RESERVE_HOURS after the
    buyer last touched the cart; adding is capped at what nobody else holds,
    and create_order never takes another buyer's hold;
  * before the end the buyer is warned with the end time, the cart and the
    checkout buttons — abandoned_cart.py's warning stage (3 h into a 6 h hold);
  * here: every few minutes expired lines leave the carts (back on sale) and
    the buyer is told which ones, in their language, right away — at night
    silently (owner, 2026-12-05);
  * whoever was refused a held product — or tapped "🔔 Bo'shasa xabar bering"
    on its "⏳ band" card — is on its waitlist and hears "siz so'ragan mahsulot
    sotuvga qaytdi" right after the release (restock_notify.py);
  * /bron — admins see who holds what until when.

Buyers who see a product whose last pieces are all held get "⏳ band" rather
than "sold out" (product_card / Mini App) — owner's choice, 2026-10-13.
"""
import asyncio
import html
import logging
from datetime import datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="cart_reservations")

CHECK_EVERY = 300                  # 5 min — a released pack is back on sale quickly
TZ_OFFSET = timedelta(hours=5)
QUIET_START, QUIET_END = 21, 9     # same quiet hours as abandoned_cart.py
SEND_DELAY = 0.05
MAX_LINES = 10


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ_OFFSET


def _quiet(now_tk: datetime | None = None) -> bool:
    h = (now_tk or _now_tk()).hour
    return h >= QUIET_START or h < QUIET_END


def _t(uz: str, ru: str, lang: str) -> str:
    if lang == "ru":
        return ru
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        return lat_to_cyr(uz)
    return uz


def _qty(v) -> str:
    v = float(v or 0)
    return str(int(v)) if v.is_integer() else f"{v:g}"


def hold_end_text(until_utc: datetime, lang: str, now_utc: datetime | None = None) -> str:
    """'bugun 18:40' / 'ertaga 02:00' (Tashkent) — when a hold runs out."""
    end = until_utc + TZ_OFFSET
    today = ((now_utc or datetime.utcnow()) + TZ_OFFSET).date()
    clock = end.strftime("%H:%M")
    if end.date() == today:
        return _t(f"bugun {clock}", f"сегодня {clock}", lang)
    if end.date() == today + timedelta(days=1):
        return _t(f"ertaga {clock}", f"завтра {clock}", lang)
    return end.strftime("%d.%m %H:%M")


# ───────────────────────────── buyer messages ─────────────────────────────

def release_text(items: list[dict], lang: str) -> str:
    from locales import get_display_unit, localize_product_text
    lines = []
    for it in items[:MAX_LINES]:
        name = localize_product_text(it.get("name"), it.get("name_ru"), lang) or it.get("name") or "—"
        unit = get_display_unit(it.get("unit") or "piece", lang)
        lines.append(f"• {'🧺 ' if it.get('is_set') else ''}{html.escape(name, quote=False)} × {_qty(it.get('quantity'))} {unit}")
    if len(items) > MAX_LINES:
        lines.append(_t(f"… va yana {len(items) - MAX_LINES} ta", f"… и ещё {len(items) - MAX_LINES}", lang))
    hours = database.RESERVE_HOURS
    # Egasi, 2026-12-04: "savat broni tugagan mijozlarga bron tugagani haqida muloyim xabar ber" —
    # buyruq ohangisiz (soft requests): avval bron tugagani, keyin nima qilsa bo'lishi.
    # 2026-12-05: "muloyimroq bo'lsin" — iliq, minnatdor ohang.
    return "\n".join([
        _t("🌿 <b>Savatingizdagi bron muddati tugadi</b>",
           "🌿 <b>Бронь вашей корзины закончилась</b>", lang),
        "",
        _t(f"Bu mahsulotlarni {hours} soat davomida siz uchun ehtiyotlab saqlab turdik:",
           f"Эти товары мы бережно держали для вас {hours} ч:", lang),
        *lines,
        "",
        _t("Bron tugagani uchun ular sotuvga qaytarildi. "
           f"Hali kerak bo'lsa, «🔄 Savatga qayta solish» tugmasi bilan bir bosishda qaytarsangiz bo'ladi — "
           f"omborda bo'lsa, yana {hours} soat siz uchun saqlab qo'yamiz 😊",
           "Бронь закончилась, поэтому они вернулись в продажу. "
           "Если ещё нужны, их можно одним нажатием вернуть кнопкой «🔄 Вернуть в корзину» — если они есть "
           f"на складе, мы снова закрепим их за вами на {hours} ч 😊", lang),
        "",
        _t("Buyurtma bergan yoki to'lov qilgan bo'lsangiz, xavotir olmang — buyurtmangiz o'z joyida. "
           "Savol bo'lsa, shu yerga yozsangiz bo'ladi 🙏",
           "Если вы уже оформили заказ или оплатили, не переживайте — заказ на месте. "
           "Если есть вопрос, можно написать сюда 🙏", lang),
    ])


def paying_release_text(items: list[dict], lang: str) -> str:
    """Yaqinda buyurtma bergan / to'lov haqida yozgan mijozga (egasi, 2026-12-17: "savat broni
    tugagan mijozlarga sababini tushuntirib va istasalar qayta savatga solib buyurtma berishlari
    mumkin ekanini bildir odob bilan"). 2026-11-27 dagi xato takrorlanmasin: avval xotirjamlik —
    berilgan buyurtma joyida; keyin sabab; keyin ixtiyoriy qadamlar."""
    lines = release_text(items, lang).split("\n")
    goods = [l for l in lines if l.startswith("• ") or l.startswith("… ")]
    hours = database.RESERVE_HOURS
    return "\n".join([
        _t("🌿 <b>Savatingiz haqida qisqa ma'lumot</b>", "🌿 <b>Коротко о вашей корзине</b>", lang),
        "",
        _t("Avvalo xotirjam bo'ling: buyurtma bergan bo'lsangiz, u o'z joyida — "
           "bu xabar unga hech qanday ta'sir qilmaydi 🙏",
           "Сначала главное: если вы уже оформили заказ, он на месте — "
           "это сообщение на него никак не влияет 🙏", lang),
        "",
        _t(f"Savatda qolgan mahsulotlarni {hours} soat siz uchun band qilib turgan edik. Bron muddati "
           "tugagani uchun ular boshqa mijozlar ham ola olishi uchun sotuvga qaytdi:",
           f"Товары, оставшиеся в корзине, мы держали за вами {hours} ч. Срок брони закончился, "
           "поэтому они вернулись в продажу, чтобы их могли купить и другие:", lang),
        *goods,
        "",
        _t("Agar ular hali kerak bo'lsa, pastdagi tugma bilan bir bosishda savatga qayta solib, buyurtma "
           "berishingiz mumkin. To'lov qilgan bo'lsangiz-u, buyurtma hali rasmiylashmagan bo'lsa — "
           "shu yerga yozsangiz, xodimimiz darhol tekshirib beradi. Rahmat! 😊",
           "Если они ещё нужны, кнопкой ниже их можно одним нажатием вернуть в корзину и оформить заказ. "
           "Если вы оплатили, а заказ ещё не оформлен — напишите сюда, сотрудник сразу проверит. "
           "Спасибо! 😊", lang),
    ])


def release_keyboard(lang: str, notice_id: int | None = None) -> InlineKeyboardMarkup:
    rows = []
    if notice_id:
        rows.append([InlineKeyboardButton(text=_t("🔄 Savatga qayta solish", "🔄 Вернуть в корзину", lang),
                                          callback_data=f"bron_back:{notice_id}")])
    rows.append([InlineKeyboardButton(text=_t("🛍 Mahsulotlarga o'tish", "🛍 К товарам", lang),
                                      callback_data="catalog")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _can_put_back(items: list[dict]) -> bool:
    return any(it.get("product_id") or it.get("set_id") for it in items)


async def put_back(user_id: int, items: list[dict]) -> tuple[list[str], list[str]]:
    """Bron tugagan mahsulotlarni savatga qaytaradi — omborda bo'shi qancha bo'lsa.
    (to'liq qaytganlar, qisman/umuman qaytmaganlar) nomlari."""
    full, short = [], []
    for it in items:
        sid = it.get("set_id")
        pid = None if sid else it.get("product_id")
        if not (pid or sid):
            continue
        want = float(it.get("quantity") or 0)
        name = it.get("name") or "—"
        try:
            cart = {(None if c.get("set_id") else c.get("product_id"), c.get("set_id")):
                    float(c.get("cart_quantity") or 0) for c in await database.get_cart(user_id)}
            have = cart.get((pid, sid), 0.0)
            missing = max(0.0, want - have)
            after = await database.add_to_cart(user_id, product_id=pid, quantity=missing, set_id=sid) \
                if missing > 0 else have
        except Exception:
            logger.warning("put back %s/%s for %s failed", pid, sid, user_id, exc_info=True)
            after = 0.0
        (full if float(after or 0) >= want else short).append(name)
    return full, short


async def limit_text(user_id: int, lang: str, product_id: int | None = None,
                     set_id: int | None = None) -> str:
    """Why a cart line can't grow any more: other buyers hold the rest
    ("⏳ band") or the shelf really has no more.

    A buyer refused a product because of a hold has asked for it: they go on
    its waitlist and hear "siz so'ragan mahsulot sotuvga qaytdi" when the hold
    runs out (owner, 2026-10-16) — the text says so."""
    from locales import get_text
    try:
        if set_id is not None:
            async with database.pool.acquire() as conn:
                pids = [p for p, _ in await database._set_components(conn, set_id)]
        else:
            pids = [product_id]
        view = await database.stock_view(pids, user_id)
        if any(v["held"] > 0 for v in view.values()):
            if set_id is not None:
                return get_text("cart_held_limit_set", lang, hours=database.RESERVE_HOURS)
            await wait_for_hold(user_id, product_id, lang, "held")
            return get_text("cart_held_limit", lang, hours=database.RESERVE_HOURS)
    except Exception:
        logger.warning("cart limit reason lookup failed", exc_info=True)
    return get_text("cart_stock_limit", lang)


async def wait_for_hold(user_id: int, product_id: int, lang: str, source: str) -> bool:
    """Put a buyer who couldn't get a held product on its waitlist. True = on
    the list now (or already was). Never raises — a refused add still answers."""
    try:
        import restock_notify
        return await restock_notify.subscribe(user_id, int(product_id), lang, source) in ("added", "already")
    except Exception:
        logger.warning("held-product waitlist failed for %s / %s", user_id, product_id, exc_info=True)
        return False


# ───────────────────────────── release loop ─────────────────────────────

async def _send(bot: Bot, user_id: int, text: str, markup, silent: bool = False) -> bool:
    for attempt in range(2):
        try:
            await bot.send_message(user_id, text, parse_mode=ParseMode.HTML, reply_markup=markup,
                                   disable_web_page_preview=True, disable_notification=silent)
            return True
        except TelegramRetryAfter as exc:
            if attempt:
                return False
            await asyncio.sleep(exc.retry_after + 1)
        except (TelegramForbiddenError, TelegramBadRequest):
            return False
        except Exception:
            logger.exception("Cart release notice to %s failed", user_id)
            return False
    return False


PAYING_HOURS = 48
_PAY_WORDS = (r"(chek|чек|to'?lov|тўлов|тулов|оплат|перевод|pul o'?tkaz|пул ўтказ|пул утказ|"
              r"to'?ladim|тўладим|туладим|оплатил|karta|карта|zakaz|заказ|buyurtma|буюртма)")


async def recently_paying(user_id: int) -> bool:
    """Oxirgi PAYING_HOURS da: buyurtma bergan, to'lov qadamida qolgan yoki to'lov/chek/buyurtma
    haqida yozgan (bot, sayt yordamchisi, operatorga) — "sotuvga qaytarildi" uni chalg'itadi."""
    from datetime import datetime, timedelta
    since = datetime.utcnow() - timedelta(hours=PAYING_HOURS)
    try:
        for o in await database.get_user_orders(user_id):
            created = o.get("created_at")
            if o.get("status") != "cancelled" and isinstance(created, datetime) and created >= since:
                return True
        if await database.get_pending_checkout(user_id):
            return True
        async with database.pool.acquire() as conn:
            hit = await conn.fetchval(
                f"""SELECT 1 FROM support_messages WHERE user_id = $1 AND direction = 'in'
                       AND created_at > NOW() - INTERVAL '{PAYING_HOURS} hours'
                       AND (text ~* $2 OR text LIKE '🖼%') LIMIT 1""", user_id, _PAY_WORDS)
            if hit:
                return True
            if await conn.fetchval("SELECT to_regclass('ai_dialog')"):
                hit = await conn.fetchval(
                    f"""SELECT 1 FROM ai_dialog WHERE user_id = $1
                           AND created_at > (NOW() AT TIME ZONE 'UTC') - INTERVAL '{PAYING_HOURS} hours'
                           AND question ~* $2 LIMIT 1""", user_id, _PAY_WORDS)
                if hit:
                    return True
    except Exception:
        logger.warning("paying check failed for %s — notice held back", user_id, exc_info=True)
        return True                  # shubhada — mijozni chalg'itmaymiz
    return False


async def _tell_admins_paying(bot: Bot, notice: dict) -> None:
    items = ", ".join(f"{i.get('name')} ×{_qty(i.get('quantity'))}" for i in notice["items"][:8])
    try:
        user = await database.get_user(notice["user_id"]) or {}
    except Exception:
        user = {}
    text = (f"🛒 <b>Savat broni tugadi — mijozga tushuntirish xabari yuborildi</b>\n"
            f"👤 {html.escape(user.get('full_name') or '—')} · <code>{notice['user_id']}</code>\n"
            f"Yaqinda buyurtma bergan yoki to'lov/chek haqida yozgan. Savatda edi: {html.escape(items)}\n"
            "👉 To'lov qilgan bo'lsa — buyurtmasi rasmiylashtirilganini tekshiring.")
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML, disable_notification=True)
        except Exception:
            logger.info("paying-hold note to %s failed", admin_id)


async def run_once(bot: Bot) -> dict:
    """Release what expired (any hour — stock must not stay locked overnight) and tell the buyer right
    away. Egasi, 2026-12-05: "savat broni tugagan barcha mijozlarga bron vaqti tugashi bilan xabar yubor" —
    at night (21:00–09:00) the message still goes at once, but silently (no sound), so nobody is woken.
    Returns counters."""
    stats = {"released": 0, "sent": 0, "failed": 0}
    released = await database.release_expired_holds()
    stats["released"] = sum(len(n["items"]) for n in released)
    if released:
        logger.info("Cart holds released: %d lines for %d buyers", stats["released"], len(released))
    night = _quiet()
    if released and not night:
        # Whoever waited for these products hears now, not at the next
        # restock sweep (restock_notify claims each wait, so no double send).
        try:
            import restock_notify
            await restock_notify.run_once(bot)
        except Exception:
            logger.exception("Waitlist sweep after a hold release failed")
    notices = await database.pending_release_notices()
    if not notices:
        return stats
    langs = await database.get_user_languages([n["user_id"] for n in notices])
    for n in notices:
        if not await database.mark_release_notice_sent(n["id"]):
            continue
        # Egasi, 2026-11-27 (Salima opa: "men to'lov qilgan edim-ku, nega savatimdagi mahsulotlar
        # sotuvga qaytarildi?"): yaqinda buyurtma bergan / to'lov haqida yozgan mijozga bu xabar
        # bormaydi — adminlarga "tekshiring" boradi.
        # 2026-12-17: endi ularga ham — avval xotirjamlik, keyin sabab (paying_release_text).
        lang = langs.get(n["user_id"], "uz")
        kb = release_keyboard(lang, n["id"] if _can_put_back(n["items"]) else None)
        if await recently_paying(n["user_id"]):
            stats["held_back"] = stats.get("held_back", 0) + 1
            await _tell_admins_paying(bot, n)
            if await _send(bot, n["user_id"], paying_release_text(n["items"], lang), kb, silent=night):
                stats["sent"] += 1
            else:
                stats["failed"] += 1
            await asyncio.sleep(SEND_DELAY)
            continue
        if await _send(bot, n["user_id"], release_text(n["items"], lang), kb, silent=night):
            stats["sent"] += 1
        else:
            stats["failed"] += 1
        await asyncio.sleep(SEND_DELAY)
    return stats


async def scheduler_loop(bot: Bot) -> None:
    logger.info("Cart hold release loop started (every %ds)", CHECK_EVERY)
    while True:
        try:
            await run_once(bot)
        except Exception:
            logger.exception("Cart hold release tick failed")
        await asyncio.sleep(CHECK_EVERY)


# ───────────────────────────── admin view ─────────────────────────────

def holds_text(rows: list[dict], now_utc: datetime | None = None) -> str:
    if not rows:
        return "🛒 <b>Savatlardagi bron</b>\n\nHozir hech kimning savatida band mahsulot yo'q."
    by_name: dict[str, list[dict]] = {}
    for r in rows:
        by_name.setdefault(("🧺 " if r.get("is_set") else "") + str(r.get("name") or "—"), []).append(r)
    parts = [f"🛒 <b>Savatlardagi bron</b> — {len(rows)} ta qator, {database.RESERVE_HOURS} soatlik",
             "Band mahsulotni boshqa xaridor ololmaydi; muddati tugasa sotuvga qaytadi."]
    for name, holders in by_name.items():
        held = sum(float(h["quantity"] or 0) for h in holders)
        shelf = holders[0].get("shelf")
        head = f"\n<b>{html.escape(name, quote=False)}</b> — band {_qty(held)}"
        if shelf is not None:
            head += f", omborda {_qty(shelf)}"
        parts.append(head)
        for h in holders:
            who = html.escape(h.get("full_name") or str(h["user_id"]), quote=False)
            if h.get("username"):
                who += f" (@{html.escape(h['username'], quote=False)})"
            parts.append(f"  • {who} — {_qty(h['quantity'])}, "
                         f"{hold_end_text(h['reserved_until'], 'uz', now_utc)} gacha")
    return "\n".join(parts)


SHORTEN_TO_HOURS = 1


def holds_keyboard(rows: list[dict]) -> InlineKeyboardMarkup | None:
    """«⏱ … 1 soatga qisqartirish» under /bron while anything is held."""
    if not rows:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=f"⏱ Hozirgi bronlarni {SHORTEN_TO_HOURS} soatga qisqartirish",
        callback_data="bron:short")]])


@router.message(Command("bron"), F.from_user.id.in_(ADMIN_IDS))
async def cmd_holds(message: Message):
    from bot_discount import send_long
    rows = await database.live_holds()
    await send_long(message.bot, message.chat.id, holds_text(rows))
    markup = holds_keyboard(rows)
    if markup:
        await message.answer(
            f"Hozirgi bronlar tezroq sotuvga qaytsinmi? Qoida ({database.RESERVE_HOURS} soat) "
            "yangi bronlar uchun o'zgarmaydi.", reply_markup=markup)


@router.callback_query(F.data == "bron:short", F.from_user.id.in_(ADMIN_IDS))
async def on_shorten_ask(callback: CallbackQuery):
    await callback.message.edit_text(
        f"⏱ Hozir savatlarda turgan barcha bronlar {SHORTEN_TO_HOURS} soatdan keyin tugaydi va mahsulotlar "
        f"sotuvga qaytadi (mijozga xabar boradi). Yangi bronlar avvalgidek {database.RESERVE_HOURS} soat. "
        "Tasdiqlaysizmi?",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Ha, qisqartirish", callback_data="bron:short:yes"),
            InlineKeyboardButton(text="❌ Yo'q", callback_data="bron:short:no")]]))
    await callback.answer()


@router.callback_query(F.data.in_({"bron:short:yes", "bron:short:no"}), F.from_user.id.in_(ADMIN_IDS))
async def on_shorten(callback: CallbackQuery):
    if callback.data.endswith(":no"):
        await callback.message.edit_text("Bronlar o'zgarmadi.")
        await callback.answer()
        return
    changed = await database.shorten_live_holds(SHORTEN_TO_HOURS)
    await callback.message.edit_text(
        f"✅ {changed} ta savat qatorining broni {SHORTEN_TO_HOURS} soatga qisqartirildi — "
        f"{SHORTEN_TO_HOURS} soatdan keyin sotuvga qaytadi. Mijoz savatiga tegsa, uning broni "
        f"yana {database.RESERVE_HOURS} soatga yangilanadi. Ko'rish: /bron")
    await callback.answer()


# ───────────────────────────── «🔄 Savatga qayta solish» ─────────────────────────────

@router.callback_query(F.data.startswith("bron_back:"))
async def cb_put_back(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await database.get_user_language(user_id) or "uz"
    try:
        notice = await database.get_release_notice(int(callback.data.split(":", 1)[1]))
    except Exception:
        notice = None
    if not notice or int(notice["user_id"]) != user_id:
        await callback.answer()
        return
    await callback.answer("⏳")
    full, short = await put_back(user_id, notice["items"])
    lines = []
    if full:
        lines.append(_t("✅ Savatingizga qaytdi:", "✅ Вернули в корзину:", lang))
        lines += [f"• {html.escape(n, quote=False)}" for n in full]
    if short:
        if lines:
            lines.append("")
        lines.append(_t("😔 Bular hozir omborda yetarli emas (bori qo'shildi):",
                        "😔 Этого сейчас недостаточно на складе (добавили сколько есть):", lang))
        lines += [f"• {html.escape(n, quote=False)}" for n in short]
    if not lines:
        lines.append(_t("Mahsulotlarni katalogdan tanlashingiz mumkin 🛍", "Товары можно выбрать в каталоге 🛍", lang))
    lines += ["", _t(f"Ular yana {database.RESERVE_HOURS} soat siz uchun band 😊",
                     f"Они снова закреплены за вами на {database.RESERVE_HOURS} ч 😊", lang)] if full else []
    from locales import get_text
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=get_text("btn_view_cart", lang), callback_data="cart")]])
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=kb)
