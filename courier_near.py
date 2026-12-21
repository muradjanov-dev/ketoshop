"""📍 Kuryer buyurtma manziliga yaqinlashganda — botdan xabar (egasi, 2026-12-17: "kuryer manzilga
yaqin kelganda botdan ham qaysi buyurtma bo'yicha manzilga yaqinlashganini aytib xabar kelsin").

Joylashuv ikki yo'ldan keladi:
  * kuryer paneli ochiq — panel har 30 s POST /admin/api/courier/near (admin_web.py);
  * kuryer botga Telegram «jonli lokatsiya»sini yuborgan — har yangilanish edited_message bo'lib
    keladi (panel yopiq bo'lsa ham ishlaydi).
Faol buyurtma (shu kuryerniki yoki hali hech kimga biriktirilmagan) manziliga NEAR_M dan yaqin
bo'lsa — kuryerga bitta xabar: raqam, ism, telefon, manzil, olinadigan summa va manzil pini.
Har kuryer × buyurtma uchun bir marta (release_notes_sent da belgilanadi).

Egasi, 2026-12-21: "kuryer uchun yaqin qolganda eslatma ba'zida kelmay qolyapti, buni 1 km va 500 m
qolganda yubor 2 ta" — avval bitta 300 m doira edi; lokatsiya ~30 s da keladi, mashina shu vaqtda
300 m dan ko'p yuradi va doirani "sakrab o'tardi". Endi ikki bosqich: STAGES (1 km, 500 m), har biri
bir marta; birinchi kelgan o'qish 500 m ichida bo'lsa — faqat 500 m xabari (1 km o'tkaziladi).
Manzil pini birinchi xabar bilan keladi.

Kuryerning oxirgi joyi (LAST_POS) xotirada — botdagi «Mening buyurtmalarim» shu joydan eng
yaqinidan boshlab tartiblanadi (route_order), buyurtma raqami bo'yicha emas.
"""
from __future__ import annotations

import html
import logging
import math
import time

from aiogram import Bot, F, Router
from aiogram.types import Message

import courier_board
import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="courier_near")

STAGES = (1000, 500)
NEAR_M = STAGES[0]
POS_TTL = 30 * 60
LAST_POS: dict[int, tuple[float, float, float]] = {}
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


def stage_of(d: float) -> int | None:
    """Masofa tushgan eng kichik bosqich (500 yoki 1000), uzoqroq bo'lsa None."""
    hit = [s for s in STAGES if d <= s]
    return min(hit) if hit else None


def remember(courier_id: int, lat: float, lon: float) -> None:
    LAST_POS[courier_id] = (lat, lon, time.monotonic())


def last_pos(courier_id: int):
    p = LAST_POS.get(courier_id)
    if p and time.monotonic() - p[2] < POS_TTL:
        return (p[0], p[1])
    return None


def _len(path) -> float:
    return sum(dist_m(a, b) for a, b in zip(path, path[1:]))


def route_order(rows: list[dict], start=None) -> list[dict]:
    """Eng yaqinidan boshlab (nearest-next) + 2-opt tuzatish. Lokatsiyasizlar oxirida, eski tartibda.
    start yo'q bo'lsa — eng qisqa yo'l beradigan boshlang'ich buyurtma tanlanadi."""
    pts = [r for r in rows if r.get("latitude") and r.get("longitude")]
    rest = [r for r in rows if r not in pts]
    if len(pts) < 2 and start is None:
        return pts + rest
    P = lambda r: (float(r["latitude"]), float(r["longitude"]))

    def greedy(first, pool):
        out, cur, pool = [], first, list(pool)
        while pool:
            i = min(range(len(pool)), key=lambda k: dist_m(cur, P(pool[k])))
            nx = pool.pop(i)
            out.append(nx)
            cur = P(nx)
        return out

    if start is not None:
        order = greedy(start, pts)
        head = [start]
    else:
        best = None
        for i, r in enumerate(pts):
            cand = [r] + greedy(P(r), pts[:i] + pts[i + 1:])
            ln = _len([P(x) for x in cand])
            if best is None or ln < best[0]:
                best = (ln, cand)
        order, head = best[1], []
    # 2-opt: kesishgan bo'laklarni to'g'rilaymiz (boshlang'ich nuqta joyida qoladi)
    improved, guard = True, 0
    while improved and guard < 50:
        improved, guard = False, guard + 1
        for i in range(len(order) - 1):
            for j in range(i + 1, len(order)):
                path = head + [P(x) for x in order]
                new = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                if _len(head + [P(x) for x in new]) + 1e-6 < _len(path):
                    order, improved = new, True
    return order + rest


def nav_url(rows: list[dict], start=None) -> str | None:
    """Yandex xaritada barcha manzillar bitta marshrutda (shu tartibda)."""
    pts = [(float(r["latitude"]), float(r["longitude"])) for r in rows if r.get("latitude") and r.get("longitude")]
    if start is not None:
        pts = [start] + pts
    if len(pts) < 1:
        return None
    return "https://yandex.uz/maps/?rtext=" + "~".join(f"{a:.6f},{b:.6f}" for a, b in pts) + "&rtt=auto"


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
    left = "1 km" if (stage_of(d) or 0) >= 1000 else "500 m"
    return (f"📍 <b>#{card['id']} buyurtma manziliga {left} qoldi</b> (~{int(round(d, -1))} m)\n\n"
            f"👤 {html.escape(card.get('customer_name') or '—')}\n"
            f"📞 {phones or '—'}\n"
            f"🏠 {html.escape(card.get('address') or '—')}"
            + (f"\n📝 {html.escape(note)}" if note else "")
            + f"\n{money}")


async def check(bot: Bot, courier_id: int, lat: float, lon: float) -> list[int]:
    """Yaqin buyurtmalar bo'yicha kuryerga xabar; yuborilgan buyurtma raqamlari."""
    remember(courier_id, lat, lon)
    snap = await courier_board.board_snapshot(24, "active")
    cards = [c for col in snap.get("columns", []) for c in col.get("cards", [])]
    try:  # 🚚 mijozga «yo'lda — N km qoldi» (yolda_km.py)
        import yolda_km
        await yolda_km.on_position(bot, courier_id, (lat, lon), cards)
    except Exception:
        logger.warning("yolda_km failed for courier %s", courier_id, exc_info=True)
    sent = []
    for card, d in near_cards(cards, courier_id, (lat, lon)):
        stage = stage_of(d)
        key = f"courier-near:{courier_id}:{card['id']}:{stage}"
        if not await database.claim_release_notes(key):
            continue
        first = True
        if stage != STAGES[0]:   # 500 m: 1 km xabari endi kerak emas; u ketmagan bo'lsa — bu birinchi xabar
            first = await database.claim_release_notes(f"courier-near:{courier_id}:{card['id']}:{STAGES[0]}")
        try:
            await bot.send_message(courier_id, text_for(card, d), parse_mode="HTML")
            if first:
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
    await message.answer("📡 Jonli lokatsiya qabul qilindi. Buyurtma manziliga 1 km va 500 m qolganda qaysi "
                         "buyurtma ekanini, mijozni va telefonini yozaman.")
    await check(bot, message.from_user.id, message.location.latitude, message.location.longitude)


async def _courier_moved(message: Message) -> bool:
    return (message.chat.type == "private" and message.location is not None
            and await is_courier(message.from_user.id))


@router.edited_message(_courier_moved)
async def live_moved(message: Message, bot: Bot):
    await check(bot, message.from_user.id, message.location.latitude, message.location.longitude)
