"""Bir martalik: #1471 buyurtma egasiga uzr va vaziyat (egasi, 2026-12-17).

Olmaliq → BTS buyurtmasi bot xatosi bilan «Naqd — yetkazib berishda to'lanadi» bo'lib
tuzilgan edi (pochta naqd qabul qilmaydi; tuzatildi — handlers/cart.cash_allowed).
Egasi: "mijozga vaziyatni tushuntirib xabar yubor, mahsulotlar uchun oldindan to'lov
qilish kerak ekanini va uzr so'rab bu texnik xato bo'lganini bildir, keyin pochta pulini
mijoz o'zi mahsulotni olayotganda to'lashi mumkin yoki ... biz hisoblay oladigan pochta
bo'lsa narxini oldindan hisoblashi mumkin".

Bot ishga tushganda bir marta (claim_release_notes kaliti bilan): buyurtma hali BTS, naqd,
yetkazilmagan va bekor qilinmagan bo'lsagina —
  * buyurtma izohiga "To'lov: KARTA (chek kutilmoqda)" qo'shiladi — kartochkada
    «TO'LANMAGAN», mijoz chek yuborsa ai_sales uni shu buyurtmaga bog'laydi;
  * mijozga uzr xabari (uz/ru) karta raqami bilan;
  * adminlarga nusxa.
Keyingi relizda bu faylni va bot.py dagi chaqiruvni olib tashlasa bo'ladi.
"""
from __future__ import annotations

import asyncio
import html
import logging

import database

logger = logging.getLogger(__name__)

ORDER_ID = 1471
KEY = "2026-12-17-order-1471-prepay-apology"
NOTE = "To'lov: KARTA (chek kutilmoqda)"


def _som(v) -> str:
    return f"{int(round(float(v or 0))):,}".replace(",", " ")


def customer_text(order: dict, lang: str, card: str, recipient: str) -> str:
    total = _som(order.get("total"))
    oid = order["id"]
    if lang == "ru":
        return (f"🙏 <b>Извините — по заказу #{oid} произошла техническая ошибка</b>\n\n"
                "При оформлении бот по ошибке указал оплату «наличными при получении». "
                "Но посылки BTS почта отправляет только после оплаты, поэтому товары нужно "
                "<b>оплатить заранее</b>.\n\n"
                f"💳 Сумма за товары: <b>{total} сум</b>\n<code>{html.escape(card)}</code> — {html.escape(recipient)}\n"
                "После перевода отправьте, пожалуйста, фото чека в этот чат — и мы сразу отправим заказ.\n\n"
                "📦 <b>Стоимость почты</b> в эту сумму не входит: её вы оплатите сами в отделении BTS при "
                "получении посылки. Если удобнее, можем отправить через UzPost — его стоимость мы "
                "посчитаем заранее, и вы оплатите всё сразу. Просто напишите сюда.\n\n"
                "Ещё раз извините за неудобство 🤝")
    text = (f"🙏 <b>Uzr — #{oid} buyurtmangizda texnik xato bo'ldi</b>\n\n"
            "Rasmiylashtirishda bot xato bilan to'lovni «yetkazib berishda naqd» deb ko'rsatib yuborgan. "
            "Lekin BTS pochta posilkani faqat to'lovdan keyin jo'natadi, shuning uchun mahsulotlar uchun "
            "<b>oldindan to'lov</b> qilish kerak bo'ladi.\n\n"
            f"💳 Mahsulotlar summasi: <b>{total} so'm</b>\n<code>{html.escape(card)}</code> — {html.escape(recipient)}\n"
            "O'tkazganingizdan keyin chek rasmini shu chatga yuborsangiz, buyurtmangizni darhol jo'natamiz.\n\n"
            "📦 <b>Pochta xizmati narxi</b> bu summaga kirmaydi: uni posilkani olayotganda BTS bo'limida "
            "o'zingiz to'laysiz. Agar qulayroq bo'lsa, UzPost orqali ham yuborishimiz mumkin — uning narxini "
            "oldindan hisoblab beramiz va hammasini birdaniga to'laysiz. Shunchaki shu yerga yozing.\n\n"
            "Noqulaylik uchun yana bir bor uzr so'raymiz 🤝")
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


def eligible(order: dict | None) -> bool:
    return bool(order) and order.get("delivery_method") == "bts" \
        and (order.get("payment_method") or "cash") == "cash" \
        and order.get("status") not in ("delivered", "cancelled") \
        and "KARTA" not in (order.get("address_note") or "")


async def run_once(bot) -> str:
    if not await database.claim_release_notes(KEY):
        return "already"
    order = await database.get_order(ORDER_ID)
    if not eligible(order):
        logger.info("Order %s notice skipped: no longer a cash BTS order", ORDER_ID)
        return "skipped"
    async with database.pool.acquire() as conn:
        await conn.execute(
            """UPDATE orders SET address_note = CASE WHEN COALESCE(address_note, '') = '' THEN $2
                                                   ELSE address_note || ' · ' || $2 END
                WHERE id = $1 AND COALESCE(address_note, '') NOT LIKE '%KARTA%'""", ORDER_ID, NOTE)
    from config import ADMIN_IDS, PAYMENT_CARD_NUMBER, PAYMENT_RECIPIENT_NAME
    uid = order.get("user_id")
    lang = (await database.get_user_language(uid) or "uz") if uid else "uz"
    text = customer_text(order, lang, PAYMENT_CARD_NUMBER, PAYMENT_RECIPIENT_NAME or "")
    delivered = False
    if uid:
        try:
            await bot.send_message(uid, text, parse_mode="HTML")
            delivered = True
        except Exception as exc:
            logger.warning("Order %s apology to %s failed: %s", ORDER_ID, uid, exc)
    head = (f"📨 <b>#{ORDER_ID} mijoziga uzr xabari {'yuborildi' if delivered else 'YETMADI — telefon qiling'}</b>\n"
            f"To'lov endi «karta — chek kutilmoqda». Chek kelsa, odatdagidek «✅ To'lov tasdiqlandi».\n"
            f"📱 {html.escape(str(order.get('phone') or '—'))}\n\n— Mijozga ketgan matn —\n\n")
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, head + text, parse_mode="HTML", disable_notification=True)
        except Exception:
            pass
        await asyncio.sleep(0.05)
    return "sent" if delivered else "failed"


def _daytime() -> bool:
    from datetime import datetime, timedelta
    return 9 <= (datetime.utcnow() + timedelta(hours=5)).hour < 21


async def start(bot) -> None:
    await asyncio.sleep(45)
    while not _daytime():                    # mijozni tunda bezovta qilmaymiz
        await asyncio.sleep(600)
    try:
        await run_once(bot)
    except Exception:
        logger.exception("Order %s apology failed", ORDER_ID)
