"""
🎉 1 500-buyurtma sovg'asi (egasi, 2026-12-18): "1500-chi buyurtmaga 100.000 ta Ketoni tantanali
ravishda Keto shop nomidan sovg'a qilib topshir, keyin kanalda ham e'lon ber, 100.000 keto =
100.000 so'm buni keyingi buyurtmalarida ishlatsalar bo'ladi 🌿 … va CTA qilib boshqalarga ham
eslatib"; "mijozlarga beriladigan sovg'a va imkoniyatlar alohida ko'rsatib o'tilishi kerak".

100 000 so'mlik sovg'a noto'g'ri odamga ketmasin: «1 500-chi» ikki xil tushunilishi mumkin
(bekor qilinmaganlar sanog'idagi 1 500-chisi — kanal e'lonidagi sanoq — yoki #1500 raqamli
buyurtma). Shuning uchun bot avval adminlarga ikkala nomzodni ko'rsatadi, admin bittasini
bosadi — shundagina Keto tushadi, mijozga tantanali xabar va kanalga e'lon chiqadi.
Hammasi bir marta (claim kalitlari), qayta ishga tushsa takrorlanmaydi.
"""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import database
from config import ADMIN_IDS, BOT_USERNAME, REQUIRED_CHANNEL_ID, WEBAPP_URL

logger = logging.getLogger(__name__)
router = Router(name="order_1500_gift")

NTH = 1500
AMOUNT = 100_000
KIND = "gift_1500"
ASK_KEY = "order-1500-gift-ask"
DONE_KEY = "order-1500-gift-done"
CHECK_EVERY = 600
ADMIN_HOURS = (8, 22)
TZ = timedelta(hours=5)


def _n(v: int) -> str:
    return f"{int(v):,}".replace(",", " ")


# ─────────────────────────────── matnlar ────────────────────────────────────

def customer_text(order_id: int, lang: str) -> str:
    if lang == "ru":
        return (
            f"🎉 <b>Поздравляем! Ваш заказ #{order_id} стал {_n(NTH)}-м заказом Keto Shop!</b>\n\n"
            f"В честь этого события Keto Shop торжественно дарит вам подарок 💚\n\n"
            f"🎁 <b>Ваш подарок</b>\n"
            f"• {_n(AMOUNT)} Keto — уже на вашем счёте\n\n"
            f"✨ <b>Ваши возможности</b>\n"
            f"• 1 Keto = 1 сум: {_n(AMOUNT)} Keto = {_n(AMOUNT)} сум скидки\n"
            f"• Используйте в следующих заказах — в карточке заказа кнопка «Keto»\n"
            f"• Можно потратить сразу или частями, на любые продукты\n\n"
            f"Спасибо, что вы с нами! Пусть каждое блюдо приносит радость и здоровье 🌿"
        )
    text = (
        f"🎉 <b>Tabriklaymiz! #{order_id} buyurtmangiz Keto Shop'ning {_n(NTH)}-buyurtmasi bo'ldi!</b>\n\n"
        f"Shu quvonchli voqea munosabati bilan Keto Shop sizga tantanali ravishda sovg'a topshiradi 💚\n\n"
        f"🎁 <b>Sovg'angiz</b>\n"
        f"• {_n(AMOUNT)} Keto — hisobingizga tushdi\n\n"
        f"✨ <b>Imkoniyatlaringiz</b>\n"
        f"• 1 Keto = 1 so'm: {_n(AMOUNT)} Keto = {_n(AMOUNT)} so'm chegirma\n"
        f"• Keyingi buyurtmalaringizda ishlating — buyurtma kartasida «Keto» tugmasi\n"
        f"• Birdaniga yoki bo'lib-bo'lib, istalgan mahsulotga sarflash mumkin\n\n"
        f"Biz bilan ekaningiz uchun rahmat! Har bir taomingiz quvonch va salomatlik olib kelsin 🌿"
    )
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


def channel_text(order_id: int) -> str:
    """Lotinda; kanalga order_milestone.to_channel bilan (kanal yozuvida) chiqadi. Mijoz ismi yo'q."""
    return (
        f"🎉 <b>{_n(NTH)}-buyurtma egasiga — {_n(AMOUNT)} Keto sovg'a!</b>\n\n"
        f"Yaqinda {_n(NTH)} ta buyurtma marrasini nishonladik. Shu kuni #{order_id} buyurtmani bergan "
        f"mijozimizga Keto Shop nomidan tantanali ravishda sovg'a topshirdik 🤍\n\n"
        f"🎁 <b>Sovg'a</b>\n"
        f"• {_n(AMOUNT)} Keto tangacha\n\n"
        f"✨ <b>Bu nima beradi?</b>\n"
        f"• 1 Keto = 1 so'm — {_n(AMOUNT)} Keto = {_n(AMOUNT)} so'm\n"
        f"• Keyingi buyurtmalarda chegirma sifatida ishlatiladi 🌿\n\n"
        f"💚 <b>Sizda ham Keto bormi?</b>\n"
        f"Keto tangachalar har bir xaridingizdan va bot ichidagi o'yinlardan yig'iladi. Balansingizni "
        f"botda tekshiring va keyingi buyurtmangizda chegirma sifatida ishlating 👇\n\n"
        f"#ketoshop"
    )


def channel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="🛒 Buyurtma berish va Keto'ni ishlatish", url=f"https://t.me/{BOT_USERNAME}?start=keto1500")]])


def customer_keyboard(lang: str) -> InlineKeyboardMarkup | None:
    if not WEBAPP_URL:
        return None
    label = "🛒 Открыть магазин" if lang == "ru" else "🛒 Do'konni ochish"
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        label = lat_to_cyr(label)
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, web_app=WebAppInfo(url=WEBAPP_URL))]])


# ─────────────────────────────── nomzodlar ──────────────────────────────────

async def candidates() -> list[dict]:
    """[sanoq bo'yicha 1500-chi, #1500 raqamli] — mavjudlari, takrorsiz."""
    async with database.pool.acquire() as conn:
        nth = await conn.fetchrow(
            "SELECT id, user_id, customer_name, total, status, created_at, COALESCE(source, 'bot') AS source "
            "FROM orders WHERE status <> 'cancelled' ORDER BY created_at, id OFFSET $1 LIMIT 1", NTH - 1)
        by_id = await conn.fetchrow(
            "SELECT id, user_id, customer_name, total, status, created_at, COALESCE(source, 'bot') AS source "
            "FROM orders WHERE id = $1", NTH)
    out = []
    if nth:
        out.append({**dict(nth), "why": f"bekor qilinmaganlar sanog'ida {_n(NTH)}-chi (kanal e'lonidagi sanoq)"})
    if by_id and not (nth and nth["id"] == by_id["id"]):
        out.append({**dict(by_id), "why": f"#{NTH} raqamli buyurtma"})
    return out


def admin_card(cands: list[dict]) -> tuple[str, InlineKeyboardMarkup]:
    lines = [f"🎁 <b>{_n(NTH)}-buyurtma sovg'asi — {_n(AMOUNT)} Keto</b>\n",
             "Kimga topshiramiz? Bosgan zahoti Keto tushadi, mijozga tantanali xabar va kanalga e'lon chiqadi.\n"]
    rows = []
    for c in cands:
        warn = ""
        if c["status"] == "cancelled":
            warn = " ⚠️ bekor qilingan"
        elif c["source"] in ("manual", "b2b") or not c["user_id"] or int(c["user_id"]) in ADMIN_IDS:
            warn = " ⚠️ ichki/admin buyurtma"
        lines.append(f"• <b>#{c['id']}</b> — {html.escape(c.get('customer_name') or '—')}, "
                     f"{_n(c.get('total') or 0)} so'm, {c['created_at']:%d.%m.%Y %H:%M}{warn}\n  <i>{c['why']}</i>")
        if c["user_id"]:
            rows.append([InlineKeyboardButton(text=f"✅ #{c['id']} ga topshirish", callback_data=f"o1500:give:{c['id']}")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────── topshirish ─────────────────────────────────

async def give(bot, order_id: int) -> str:
    """'ok' | 'done' (allaqachon) | 'missing' | 'channel_failed'."""
    order = await database.get_order(order_id)
    if not order or not order.get("user_id"):
        return "missing"
    if not await database.claim_release_notes(DONE_KEY):
        return "done"
    uid = int(order["user_id"])
    try:
        ok = await database.credit_keto(uid, None, AMOUNT, KIND, f"{_n(NTH)}-buyurtma sovg'asi (#{order_id})")
    except Exception:
        await database.release_release_notes(DONE_KEY)
        raise
    if not ok:
        return "done"
    lang = await database.get_user_language(uid) or "uz"
    try:
        await bot.send_message(uid, customer_text(order_id, lang), parse_mode=ParseMode.HTML,
                               reply_markup=customer_keyboard(lang))
    except Exception:
        logger.warning("1500 gift message to %s failed", uid, exc_info=True)
    try:
        import phone_push
        phone_push.fire(uid, "aksiya", {"uz": f"🎁 {_n(AMOUNT)} Keto sovg'a!", "ru": f"🎁 {_n(AMOUNT)} Keto в подарок!"},
                        {"uz": f"#{order_id} — Keto Shop'ning {_n(NTH)}-buyurtmasi. Keyingi buyurtmada ishlating 🌿",
                         "ru": f"#{order_id} — {_n(NTH)}-й заказ Keto Shop. Используйте в следующем заказе 🌿"})
    except Exception:
        pass
    if not REQUIRED_CHANNEL_ID:
        return "ok"
    try:
        from order_milestone import to_channel
        await bot.send_message(REQUIRED_CHANNEL_ID, to_channel(channel_text(order_id)), parse_mode=ParseMode.HTML,
                               reply_markup=channel_keyboard(), disable_web_page_preview=True)
    except Exception:
        logger.exception("1500 gift channel post failed")
        return "channel_failed"
    return "ok"


@router.callback_query(F.data.startswith("o1500:give:"))
async def cb_give(cb: CallbackQuery):
    from handlers.admin import is_admin
    if not is_admin(cb.from_user.id):
        await cb.answer()
        return
    try:
        order_id = int(cb.data.rsplit(":", 1)[1])
    except ValueError:
        await cb.answer()
        return
    await cb.answer("⏳")
    res = await give(cb.bot, order_id)
    msg = {
        "ok": f"✅ #{order_id} egasiga {_n(AMOUNT)} Keto topshirildi, mijozga xabar va kanalga e'lon chiqdi.",
        "channel_failed": f"✅ #{order_id} egasiga {_n(AMOUNT)} Keto topshirildi, mijozga xabar ketdi. ⚠️ Kanalga e'lon chiqmadi.",
        "done": "Sovg'a allaqachon topshirilgan.",
        "missing": f"#{order_id} buyurtma topilmadi.",
    }[res]
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    for admin_id in ADMIN_IDS:
        try:
            await cb.bot.send_message(admin_id, f"{msg}\n(bosgan: {html.escape(cb.from_user.full_name or '')})")
        except Exception:
            pass
    if res in ("ok", "channel_failed"):
        try:
            await cb.bot.send_message(cb.from_user.id, "📣 Kanal e'loni matni:\n\n" + channel_text(order_id),
                                      parse_mode=ParseMode.HTML)
        except Exception:
            pass


async def tick(bot) -> bool:
    now = datetime.utcnow() + TZ
    if not ADMIN_HOURS[0] <= now.hour < ADMIN_HOURS[1]:
        return False
    cands = await candidates()
    if not any(c["user_id"] for c in cands):
        return False
    if not await database.claim_release_notes(ASK_KEY):
        return True
    text, kb = admin_card(cands)
    sent = 0
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML, reply_markup=kb)
            sent += 1
        except Exception:
            pass
    if not sent:
        await database.release_release_notes(ASK_KEY)
    return bool(sent)


async def scheduler_loop(bot) -> None:
    await asyncio.sleep(90)
    while True:
        try:
            if await tick(bot):
                return
        except Exception:
            logger.exception("1500 gift tick failed")
        await asyncio.sleep(CHECK_EVERY)
