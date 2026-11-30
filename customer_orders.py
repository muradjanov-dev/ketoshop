"""Mijozning BARCHA buyurtmalari — akkaunti va tasdiqlangan telefoni bo'yicha (egasi, 2026-11-30:
"nega buyurtmalarni mijozlarga ko'rib bera olmayapsan? ... axir bazada bo'ladi-ku").

Avval AI faqat Telegram ID bo'yicha qidirardi; admin qo'lda kiritgan buyurtmalar (90 kunda 45%) admin
akkauntiga yozilgan, mijozdan faqat telefon bor — shuning uchun "topilmadi" derdi.

Telefon bo'yicha faqat SHU ODAMNIKI ekani ma'lum raqam qidiriladi, aks holda istalgan kishi birovning
raqamini yozib, uning buyurtmasini ko'rardi:
  * «📞 Raqamni yuborish» tugmasi (Telegram o'z raqami ekanini tasdiqlaydi) — verified_phones;
  * shu akkauntning YETKAZILGAN buyurtmasidagi raqam (kuryer shu raqam bilan topgan).
Qo'lda yozilgan raqam hisobga olinmaydi. Telefon bo'yicha topilganida manzil ko'rsatilmaydi.

Topilmasa — bitta tugma: raqam tasdiqlangach javob modelsiz, darhol. Tasdiqlangan raqam bilan ham
topilmasa — adminlarga kartochka (bir mijozga ALERT_HOURS da bir marta).
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="customer_orders")

DAYS = 120
LIMIT = 20
PENDING_TTL = 24 * 3600
ALERT_HOURS = 6
SHOWN = 5

_pending: dict[int, float] = {}
_alerted: dict[int, float] = {}
_table_ready = False


async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS verified_phones (
            user_id BIGINT NOT NULL,
            phone9 TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'contact',
            verified_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            PRIMARY KEY (user_id, phone9)
        )
    """)
    _table_ready = True


def phone9(raw) -> str | None:
    """Raqamning oxirgi 9 xonasi ("+998 90 123-45-67" → "901234567") yoki None."""
    from phone_utils import normalize_uz_phone
    phone = normalize_uz_phone(raw) if raw else None
    return phone[-9:] if phone else None


def is_own_contact(message) -> bool:
    contact = getattr(message, "contact", None)
    return bool(contact and contact.user_id and contact.user_id == message.from_user.id)


async def remember(message) -> str | None:
    """Tugma orqali kelgan O'Z raqami — tasdiqlangan deb yoziladi. Raqam (9 xona) yoki None."""
    if not is_own_contact(message):
        return None
    phone = phone9(message.contact.phone_number)
    if not phone:
        return None
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            await conn.execute("INSERT INTO verified_phones (user_id, phone9) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                               message.from_user.id, phone)
    except Exception:
        logger.warning("verified phone not saved for %s", message.from_user.id, exc_info=True)
    return phone


async def trusted_phones(user_id: int) -> set[str]:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        out = {r["phone9"] for r in await conn.fetch("SELECT phone9 FROM verified_phones WHERE user_id = $1", user_id)}
        if user_id not in ADMIN_IDS and user_id not in database.LEADERBOARD_EXCLUDED_USER_IDS:
            for r in await conn.fetch(
                    """SELECT DISTINCT phone FROM orders WHERE user_id = $1 AND status = 'delivered'
                          AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b', 'test')
                          AND COALESCE(phone, '') <> '' LIMIT 10""", user_id):
                phone = phone9(r["phone"])
                if phone:
                    out.add(phone)
    return out


async def by_phones(phones) -> list[dict]:
    """Shu raqam(lar)dagi buyurtmalar: telefon, qo'shimcha telefon yoki ism yonida yozilgan raqam."""
    phones = [p for p in phones if re.fullmatch(r"\d{9}", p or "")]
    if not phones:
        return []
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            r"""SELECT * FROM orders
                 WHERE created_at > $2 AND COALESCE(source, 'bot') <> 'test'
                   AND (RIGHT(regexp_replace(COALESCE(phone, ''), '\D', '', 'g'), 9) = ANY($1::text[])
                        OR RIGHT(regexp_replace(COALESCE(secondary_phone, ''), '\D', '', 'g'), 9) = ANY($1::text[])
                        OR RIGHT(regexp_replace(COALESCE(customer_name, ''), '\D', '', 'g'), 9) = ANY($1::text[]))
                 ORDER BY created_at DESC LIMIT $3""",
            phones, datetime.utcnow() - timedelta(days=DAYS), LIMIT)
    return [dict(r) for r in rows]


async def for_customer(user_id: int) -> list[dict]:
    """Akkauntidagi va tasdiqlangan raqamidagi buyurtmalar, yangisi birinchi. Telefon bo'yicha
    topilganida `by_phone` belgisi bor va manzil olib tashlangan."""
    orders = await database.get_user_orders(user_id)
    try:
        own = {o["id"] for o in orders}
        extra = [dict(o, by_phone=True, address=None)
                 for o in await by_phones(await trusted_phones(user_id)) if o["id"] not in own]
    except Exception:
        logger.warning("phone order lookup failed for %s", user_id, exc_info=True)
        return orders
    merged = list(orders) + extra
    if extra:
        merged.sort(key=lambda o: o.get("created_at") or datetime.min, reverse=True)
    return merged


def choose(orders: list[dict], number: int | None = None) -> list[dict]:
    """Raqam aytilgan bo'lsa — o'sha; aks holda ochiqlari, ochig'i bo'lmasa oxirgisi."""
    if number:
        return [o for o in orders if int(o.get("id") or 0) == number]
    open_orders = [o for o in orders if o.get("status") not in ("delivered", "cancelled")]
    return open_orders[:SHOWN] or orders[:1]


# ─────────────────────────── raqamni tasdiqlash ─────────────────────────────

def contact_keyboard(lang: str) -> ReplyKeyboardMarkup:
    from ai_sales import _t
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(
        text=_t("📞 Raqamni yuborish", "📞 Отправить номер", lang), request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True)


def wait_for(user_id: int) -> None:
    _pending[user_id] = time.time()


async def ask_in_bot(bot: Bot | None, user_id: int, lang: str) -> bool:
    """Saytdan so'ralgan — tugma botga yuboriladi. False — botga yozib bo'lmadi."""
    from ai_sales import _t
    if bot is None:
        return False
    try:
        await bot.send_message(user_id, _t(
            "Buyurtmangizni topish uchun pastdagi «📞 Raqamni yuborish» tugmasini bossangiz bo'ladi, shu raqamdagi "
            "buyurtmalaringizni darhol ko'rsatamiz 😊",
            "Чтобы найти ваш заказ, нажмите, пожалуйста, кнопку «📞 Отправить номер» ниже — сразу покажем заказы "
            "на этот номер 😊", lang), reply_markup=contact_keyboard(lang))
    except Exception:
        logger.info("order lookup button → %s failed", user_id)
        return False
    wait_for(user_id)
    return True


def order_line(order: dict, lang: str) -> str:
    """Mijozga bitta buyurtma: raqam, sana, holat, usul, mahsulotlar, jami (manzilsiz)."""
    import json
    from ai_sales import _t
    from locales import get_order_status
    items = order.get("items") or "[]"
    try:
        items = json.loads(items) if isinstance(items, str) else items
    except ValueError:
        items = []
    goods = ", ".join(f"{i.get('name')} ×{float(i.get('quantity') or 0):g}"
                      for i in items if not (i.get("is_bonus") or i.get("is_gift")))[:300]
    when = order.get("created_at")
    day = f"{when + timedelta(hours=5):%d.%m}" if isinstance(when, datetime) else ""
    total = f"{int(round(float(order.get('total') or 0))):,}".replace(",", " ")
    line = f"📦 #{order['id']} · {day}\n{get_order_status(order.get('status') or '', lang)}"
    if goods:
        line += f"\n{goods}"
    return line + "\n" + _t(f"Jami: {total} so'm", f"Итого: {total} сум", lang)


async def _waiting(message: Message) -> bool:
    return (message.chat.type == "private" and is_own_contact(message)
            and time.time() - _pending.get(message.from_user.id, 0) < PENDING_TTL)


@router.message(F.contact, _waiting)
async def on_lookup_contact(message: Message, bot: Bot):
    """Buyurtmasini so'ragan mijoz raqamini tasdiqladi — javob modelsiz."""
    import ai_dialog
    from ai_sales import _lang, _t, SUPPORT_PHONES
    from keyboards import persistent_menu_keyboard
    user = message.from_user
    _pending.pop(user.id, None)
    await remember(message)
    lang = await _lang(user.id)
    chosen = choose(await for_customer(user.id))
    if chosen:
        text = (_t("Topdik 😊", "Нашли 😊", lang) + "\n\n"
                + "\n\n".join(order_line(o, lang) for o in chosen))
    else:
        text = _t("Bu raqamda ham buyurtma topilmadi. So'rovingizni xodimimizga yubordik, tekshirib javob beradi. "
                  f"Shoshilinch bo'lsa: {SUPPORT_PHONES}",
                  "По этому номеру заказ тоже не нашёлся. Передали ваш вопрос сотруднику, он проверит и ответит. "
                  f"Если срочно: {SUPPORT_PHONES}", lang)
        await alert_admins(bot, user, "raqami tasdiqlangan")
    await message.answer(text, reply_markup=persistent_menu_keyboard(lang))
    await ai_dialog.record(user.id, "bot", "[Mijoz buyurtmasini topish uchun raqamini tasdiqladi]", text)


async def alert_admins(bot: Bot | None, user, why: str) -> bool:
    """Tasdiqlangan raqam bilan ham topilmadi — odam qarasin."""
    if bot is None or time.time() - _alerted.get(user.id, 0) < ALERT_HOURS * 3600:
        return False
    _alerted[user.id] = time.time()
    try:
        from handlers.support_relay import _to_admins
        phones = ", ".join("+998" + p for p in sorted(await trusted_phones(user.id))) or "—"
        await _to_admins(bot, user, f"🔎 MIJOZ BUYURTMASINI SO'RAYAPTI — bazada topilmadi ({why})\n📞 {phones}\n"
                                    "👉 Buyurtmasini tekshirib, javob bersangiz.")
        return True
    except Exception:
        logger.exception("order lookup alert failed for %s", user.id)
        return False
