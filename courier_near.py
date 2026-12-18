"""📍 Kuryer buyurtma manziliga yaqinlashganda — botdan xabar (egasi, 2026-12-17: "kuryer manzilga
yaqin kelganda botdan ham qaysi buyurtma bo'yicha manzilga yaqinlashganini aytib xabar kelsin").

Joylashuv ikki yo'ldan keladi:
  * kuryer paneli ochiq — panel har 30 s POST /admin/api/courier/near (admin_web.py);
  * kuryer botga Telegram «jonli lokatsiya»sini yuborgan — har yangilanish edited_message bo'lib
    keladi (panel yopiq bo'lsa ham ishlaydi).
Faol buyurtma (shu kuryerniki yoki hali hech kimga biriktirilmagan) manziliga NEAR_M dan yaqin
bo'lsa — kuryerga bitta xabar: raqam, ism, telefon, manzil, olinadigan summa va manzil pini.
Har kuryer × buyurtma uchun bir marta (release_notes_sent da belgilanadi).
"""
from __future__ import annotations

import html
import logging
import math

from aiogram import Bot, F, Router
from aiogram.types import Message

import courier_board
import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="courier_near")

NEAR_M = 300
ACTIVE = ("confirmed", "preparing", "ready", "shipped", "delivering")


def dist_m(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000.0 * 2 * math.asin(math.sqrt(h))


def near_cards(cards: list[dict], courier_id: int, pos) -> list[tuple[dict, float]]:
    out = []
    for c in cards:
        if c.get("status") not in ACTIVE or not c.get("latitude") or not c.get("longitude"):
            continue
        if c.get("courier_id") not in (None, courier_id):
            continue                                  # boshqa kuryerning buyurtmasi
        d = dist_m(pos, (c["latitude"], c["longitude"]))
        if d <= NEAR_M:
            out.append((c, d))
    return sorted(out, key=lambda x: x[1])


def text_for(card: dict, d: float) -> str:
    method = card.get("payment_method") or "cash"
    if card.get("card_state"):
        money = "💳 Karta — to'lov hali tasdiqlanmagan, topshirishdan oldin adminga qo'ng'iroq qiling"
    elif method == "cash":
        money = f"💵 Mijozdan olinadi: <b>{int(card.get('total') or 0):,} so'm</b>".replace(",", " ")
    else:
        money = "✅ To'langan"
    phones = " · ".join(html.escape(str(p)) for p in (card.get("phone"), card.get("secondary_phone")) if p)
    note = card.get("address_note") or ""
    return (f"📍 <b>Siz #{card['id']} buyurtma manziliga yaqinlashdingiz</b> (~{int(round(d, -1))} m)\n\n"
            f"👤 {html.escape(card.get('customer_name') or '—')}\n"
            f"📞 {phones or '—'}\n"
            f"🏠 {html.escape(card.get('address') or '—')}"
            + (f"\n📝 {html.escape(note)}" if note else "")
            + f"\n{money}")


async def check(bot: Bot, courier_id: int, lat: float, lon: float) -> list[int]:
    """Yaqin buyurtmalar bo'yicha kuryerga xabar; yuborilgan buyurtma raqamlari."""
    snap = await courier_board.board_snapshot(24, "active")
    cards = [c for col in snap.get("columns", []) for c in col.get("cards", [])]
    try:  # 🚚 mijozga «yo'lda — N km qoldi» (yolda_km.py)
        import yolda_km
        await yolda_km.on_position(bot, courier_id, (lat, lon), cards)
    except Exception:
        logger.warning("yolda_km failed for courier %s", courier_id, exc_info=True)
    sent = []
    for card, d in near_cards(cards, courier_id, (lat, lon)):
        key = f"courier-near:{courier_id}:{card['id']}"
        if not await database.claim_release_notes(key):
            continue
        try:
            await bot.send_message(courier_id, text_for(card, d), parse_mode="HTML")
            await bot.send_location(courier_id, card["latitude"], card["longitude"], disable_notification=True)
            sent.append(card["id"])
        except Exception:
            await database.release_release_notes(key)
            logger.warning("Courier near notice to %s for #%s failed", courier_id, card["id"], exc_info=True)
    return sent


async def is_courier(user_id: int) -> bool:
    return user_id in ADMIN_IDS or user_id in await database.get_courier_ids()


async def _courier_live(message: Message) -> bool:
    return (message.chat.type == "private" and message.location is not None
            and bool(message.location.live_period) and await is_courier(message.from_user.id))


@router.message(_courier_live)
async def live_started(message: Message, bot: Bot):
    await message.answer("📡 Jonli lokatsiya qabul qilindi. Buyurtma manziliga ~300 m qolganda qaysi buyurtma "
                         "ekanini, mijozni va telefonini yozaman.")
    await check(bot, message.from_user.id, message.location.latitude, message.location.longitude)


async def _courier_moved(message: Message) -> bool:
    return (message.chat.type == "private" and message.location is not None
            and await is_courier(message.from_user.id))


@router.edited_message(_courier_moved)
async def live_moved(message: Message, bot: Bot):
    await check(bot, message.from_user.id, message.location.latitude, message.location.longitude)
