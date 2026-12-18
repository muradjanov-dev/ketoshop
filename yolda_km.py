"""🚚 Buyurtma yo'lda — mijozga har 1 km da xabar (egasi, 2026-12-18: "biz mijozlar buyurtmalarini
yo'lga chiqqach har 1km da xabardor qilib tura olamizmi? masalan buyurtmangiz yo'lda 6km qoldi, keyin
5km qoldi va ruhlantiruvchi so'zlardan aytib tursak", "bu mijozni ajoyib bir hissiyotga soladi va
yoqimli kutishiga sababchi bo'ladi").

Kuryer joylashuvi courier_near.check orqali keladi (panel har 30 s yoki Telegram jonli lokatsiya).
Buyurtma «Yo'lda» (shipped), o'z kuryerimiz (self), shu kuryerga biriktirilgan, mijozi botda va
manzil pini bor bo'lsa — kuryerdan manzilgacha to'g'ri chiziq masofasi butun km ga yaxlitlanadi
(yuqoriga): START_KM dan boshlab har km bir marta xabar, ≤ NEAR_M da — «eshik oldida».
Kichik km yuborilgach kattasi qayta chiqmaydi (GPS tebransa ham) — claim_release_notes kalitlari.
Mijoz «🔕 Km xabarlari kerak emas» ni bossa, unga boshqa yuborilmaydi (shu buyurtma va keyingilar).
Kechasi (22–08) yuborilmaydi. Matnlar — yolda_km_texts.py.
"""
from __future__ import annotations

import logging
import math
import random

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

import database
import yolda_km_texts as T

logger = logging.getLogger(__name__)
router = Router(name="yolda_km")

START_KM = 10
NEAR_M = 300
QUIET = (22, 8)
STATUS = "shipped"


def bucket(d_m: float) -> int | str:
    """Masofa → holat: 'near' (≤ NEAR_M) yoki butun km (yuqoriga yaxlitlangan)."""
    if d_m <= NEAR_M:
        return "near"
    return max(1, math.ceil(d_m / 1000))


def status_of(b) -> str:
    return "near" if b == "near" else "one" if b == 1 else "km"


def _tail_plan(oid: int, lang: str) -> dict:
    """Shu buyurtmaning har bosqichi uchun ruhlantiruvchi jumla: holat mavzusidan, buyurtma
    ichida takrorlanmaydi (buyurtmaga xos tartib, oldingi bosqichlarda ishlatilgani o'tkaziladi)."""
    lg = "ru" if lang == "ru" else "uz"
    order = list(T.TAILS[lg])
    random.Random(f"{oid}").shuffle(order)
    used, plan = set(), {}
    for b in list(range(START_KM, 0, -1)) + ["near"]:
        pool = set(T.tails_for(lg, status_of(b)))
        tail = next(t for t in order if t in pool and t not in used)
        used.add(tail)
        plan[b] = tail
    return plan


def pick(oid: int, b, lang: str) -> str:
    """Holat jumlasi + shu holat mavzusidagi ruhlantiruvchi jumla."""
    lg = "ru" if lang == "ru" else "uz"
    leads = T.LEADS[lg][status_of(b)]
    lead = leads[random.Random(f"{oid}:{b}").randrange(len(leads))]
    text = lead.format(oid=oid, km=b if b != "near" else "") + "\n\n" + _tail_plan(oid, lg)[b]
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


def keyboard(lang: str) -> InlineKeyboardMarkup:
    label = "🔕 Не присылать км-уведомления" if lang == "ru" else "🔕 Km xabarlari kerak emas"
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        label = lat_to_cyr(label)
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, callback_data="ykm:off")]])


async def keyboard_for(uid: int, lang: str) -> InlineKeyboardMarkup:
    """🔕 tugmasi; brauzer bildirishnomasi yoqilmagan bo'lsa — «🔔 Telefonga bildirishnoma» ham."""
    kb = keyboard(lang)
    try:
        import web_push
        if not await web_push.has_subscription(uid):
            btn = web_push.page_button(lang, uid)
            if btn:
                kb.inline_keyboard.insert(0, [btn])
    except Exception:
        pass
    return kb


def eligible(card: dict, courier_id: int) -> bool:
    return (card.get("status") == STATUS and card.get("courier_id") == courier_id
            and (card.get("delivery_method") or "self") == "self"
            and bool(card.get("user_id")) and bool(card.get("latitude")) and bool(card.get("longitude")))


def _quiet_now() -> bool:
    from datetime import datetime, timedelta, timezone
    h = (datetime.now(timezone.utc) + timedelta(hours=5)).hour
    return h >= QUIET[0] or h < QUIET[1]


async def _off(user_id: int) -> bool:
    key = f"yolda-km-off:{user_id}"
    if await database.claim_release_notes(key):     # hali o'chirmagan — kalitni qaytaramiz
        await database.release_release_notes(key)
        return False
    return True


async def notify(bot, card: dict, d_m: float) -> bool:
    """Shu buyurtma uchun kerak bo'lsa bitta xabar. True — yuborildi."""
    b = bucket(d_m)
    if b != "near" and b > START_KM:
        return False
    oid, uid = int(card["id"]), int(card["user_id"])
    key = f"yolda-km:{oid}:{b}"
    if not await database.claim_release_notes(key):
        return False
    if _quiet_now() or await _off(uid):
        return False
    # Kattaroq km lar endi chiqmasin (GPS tebransa ham orqaga qaytmaymiz).
    upper = range(1, START_KM + 1) if b == "near" else range(b + 1, START_KM + 1)
    for k in upper:
        await database.claim_release_notes(f"yolda-km:{oid}:{k}")
    lang = await database.get_user_language(uid) or "uz"
    text = pick(oid, b, lang)
    try:
        await bot.send_message(uid, text, parse_mode="HTML", reply_markup=await keyboard_for(uid, lang),
                               disable_notification=b not in ("near", 1))
        import phone_push            # 📲 telefonga ham (Android ilova va brauzer)
        lead, _, tail = text.partition("\n\n")
        phone_push.fire(uid, "buyurtma", {"uz": lead, "ru": lead}, {"uz": tail, "ru": tail}, tag=f"order-{oid}")
        return True
    except Exception:
        logger.info("Yolda km notice #%s to %s failed", oid, uid, exc_info=True)
        return False


async def on_position(bot, courier_id: int, pos, cards: list[dict]) -> list[int]:
    import courier_near
    sent = []
    for c in cards:
        if not eligible(c, courier_id):
            continue
        try:
            if await notify(bot, c, courier_near.dist_m(pos, (c["latitude"], c["longitude"]))):
                sent.append(int(c["id"]))
        except Exception:
            logger.warning("Yolda km failed for #%s", c.get("id"), exc_info=True)
    return sent


@router.callback_query(F.data == "ykm:off")
async def cb_off(cb: CallbackQuery):
    await database.claim_release_notes(f"yolda-km-off:{cb.from_user.id}")
    lang = await database.get_user_language(cb.from_user.id) or "uz"
    await cb.answer("🔕 Хорошо, больше не будем." if lang == "ru" else "🔕 Yaxshi, boshqa yubormaymiz.")
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
