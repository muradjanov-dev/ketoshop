"""Chala buyurtmalar: har birida aniq nima yetishmaydi (egasi, 2026-12-04: "chala buyurtmalar bo'ladi, masalan faqat
narxi bor, manzil yo'q, manzil bor, mahsulot yo'q savatda yoki raqam yo'q yoki to'lov yo'q — shuni ideal aniqlikda
tekshirib aniqlab nima yetishmayotganini ... va xotiradan mijozlarni buyurtmaga bog'liq statuslarini aytib ber").

To'rt manba, bitta mijoz bo'yicha ro'yxat:
  * buyurtmalar (yetkazilmagan va bekor qilinmagan, oxirgi DAYS kun) — maydonma-maydon tekshiruv (order_gaps);
  * chek kutayotgan karta checkout'lari (pending_checkouts);
  * savati to'la, lekin keyin buyurtma bermagan mijozlar (cart);
  * AI suhbatida turgan mijozlar (ai_sales._sessions — shu jarayon xotirasida): qaysi bosqichda, nima yetishmaydi.
Faqat o'qiydi. GET /admin/api/order-gaps va /chala (adminlar).
"""
from __future__ import annotations

import html
import json
import logging
import re
import time
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

import database

logger = logging.getLogger(__name__)
router = Router(name="order_gaps")

DAYS = 30
CART_DAYS = 14
CART_IDLE = timedelta(minutes=30)
PENDING_STALE = timedelta(hours=2)
CONFIRMED_STALE = timedelta(hours=48)
AI_RECENT = 24 * 3600
POST = {"uzpost", "bts", "emu"}
ONLINE_ONLY = {"yandex_taxi", "uzpost", "bts", "emu"}
DELIVERY_NAMES = {"self": "Toshkent kuryeri", "pickup": "do'kondan olib ketish", "yandex_taxi": "Yandex",
                  "uzpost": "UzPost", "bts": "BTS", "emu": "EMU"}
STATUS_NAMES = {"pending": "yangi (tasdiqlanmagan)", "confirmed": "tasdiqlangan", "preparing": "tayyorlanmoqda",
                "ready": "tayyor", "shipped": "yo'lda", "delivered": "yetkazilgan", "cancelled": "bekor qilingan"}


def _items(raw) -> list[dict] | None:
    try:
        items = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    return items if isinstance(items, list) else None


def _phone_ok(*values) -> bool:
    from phone_utils import normalize_uz_phone
    for v in values:
        for chunk in re.findall(r"\+?\d[\d\s\-()]{7,}\d", str(v or "")):
            if normalize_uz_phone(chunk):
                return True
    return False


def _index_in(address: str) -> bool:
    try:
        import uzpost
        return bool(uzpost.index_in_text(address))
    except Exception:
        return False


def order_gaps(o: dict, now: datetime | None = None) -> list[str]:
    """Bitta buyurtmada nima yetishmaydi yoki noto'g'ri — bo'sh ro'yxat: hammasi joyida."""
    now = now or datetime.utcnow()
    gaps: list[str] = []
    source = (o.get("source") or "bot").lower()
    manual = source in ("manual", "b2b")
    items = _items(o.get("items"))
    if not items:
        gaps.append("mahsulot yo'q")
    else:
        for it in items:
            name = it.get("name") or "nomsiz mahsulot"
            free = it.get("is_bonus") or it.get("is_gift") or it.get("gift")
            if float(it.get("quantity") or 0) <= 0:
                gaps.append(f"miqdor 0: {name}")
            if not free and float(it.get("price") or 0) <= 0:
                gaps.append(f"narx yo'q: {name}")
    if float(o.get("total") or 0) <= 0:
        gaps.append("jami summa 0")
    if not _phone_ok(o.get("phone"), o.get("secondary_phone"), o.get("customer_name") if manual else None):
        gaps.append("telefon yo'q yoki noto'g'ri")
    method = (o.get("delivery_method") or "").strip()
    if not method:
        gaps.append("yetkazish usuli tanlanmagan")
    address = (o.get("address") or "").strip()
    has_pin = o.get("latitude") is not None and o.get("longitude") is not None
    if method and method != "pickup":
        if not address and not has_pin:
            gaps.append("manzil yo'q")
        elif method == "self" and not has_pin and len(re.findall(r"\w+", address)) < 3:
            gaps.append("lokatsiya yo'q, manzil ham to'liq emas")
        # Manual orders keep no post_office: the office comes from the pin or an index in the address
        # (manual_order.post_office), so only "none of the three" is a gap.
        if (method == "uzpost" and not (o.get("post_office") or "").strip() and not has_pin
                and not _index_in(address)):
            gaps.append("UzPost bo'limi tanlanmagan")
    payment = (o.get("payment_method") or "").strip()
    status = o.get("status") or "pending"
    if not payment:
        gaps.append("to'lov turi yo'q")
    elif payment != "online" and method in ONLINE_ONLY and not manual:
        gaps.append(f"{DELIVERY_NAMES.get(method, method)} da naqd bo'lmaydi — karta kerak")
    if payment == "online" and not o.get("cheque_file_id") and status == "pending" and not manual:
        gaps.append("to'lov cheki kelmagan")
    created = o.get("created_at")
    if isinstance(created, datetime):
        if status == "pending" and now - created > PENDING_STALE:
            gaps.append(f"{int((now - created).total_seconds() // 3600)} soatdan beri tasdiqlanmagan")
        confirmed = o.get("confirmed_at") or created
        if status in ("confirmed", "preparing", "ready") and method != "pickup" and now - confirmed > CONFIRMED_STALE:
            gaps.append(f"{(now - confirmed).days} kundan beri yo'lga chiqmagan")
    return gaps


def _staff() -> set[int]:
    from config import ADMIN_IDS
    return set(ADMIN_IDS) | set(database.LEADERBOARD_EXCLUDED_USER_IDS)


async def _orders() -> list[dict]:
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT o.*, u.full_name AS u_name, u.username AS u_username FROM orders o
                 LEFT JOIN users u ON u.user_id = o.user_id
                WHERE o.status NOT IN ('delivered', 'cancelled') AND COALESCE(o.source, 'bot') <> 'test'
                  AND o.created_at > NOW() - make_interval(days => $1)
                ORDER BY o.created_at DESC""", DAYS)
    return [dict(r) for r in rows]


async def _pending_checkouts() -> list[dict]:
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT p.user_id, p.data, p.created_at, u.full_name, u.username FROM pending_checkouts p
                 LEFT JOIN users u ON u.user_id = p.user_id
                WHERE p.created_at > (NOW() AT TIME ZONE 'UTC') - INTERVAL '72 hours'
                  AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.user_id = p.user_id AND o.status <> 'cancelled'
                                     AND o.created_at >= p.created_at)""")
    out = []
    for r in rows:
        data = r["data"] if isinstance(r["data"], dict) else json.loads(r["data"] or "{}")
        out.append(dict(r, data=data))
    return out


async def _carts() -> list[dict]:
    """Savati to'la, oxirgi o'zgartirishdan keyin buyurtma bermagan mijozlar (+ ma'lum raqam va manzil)."""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """WITH c AS (
                   SELECT c.user_id, MAX(COALESCE(c.updated_at, NOW() AT TIME ZONE 'UTC')) AS at,
                          SUM(c.quantity * COALESCE(p.price, s.set_price, 0)) AS value,
                          string_agg(COALESCE(p.name, s.name, '?') || ' ×' || rtrim(to_char(c.quantity, 'FM999990.##'), '.'),
                                     ', ' ORDER BY c.id) AS goods
                     FROM cart c LEFT JOIN products p ON p.id = c.product_id
                     LEFT JOIN product_sets s ON s.id = c.set_id
                    GROUP BY c.user_id)
               SELECT c.*, u.full_name, u.username, u.phone AS user_phone,
                      (SELECT o.phone FROM orders o WHERE o.user_id = c.user_id AND COALESCE(o.phone, '') <> ''
                        ORDER BY o.created_at DESC LIMIT 1) AS order_phone,
                      (SELECT o.address FROM orders o WHERE o.user_id = c.user_id AND COALESCE(o.address, '') <> ''
                          AND COALESCE(o.delivery_method, '') <> 'pickup' ORDER BY o.created_at DESC LIMIT 1) AS last_address
                 FROM c LEFT JOIN users u ON u.user_id = c.user_id
                WHERE c.at > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                  AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.user_id = c.user_id AND o.status <> 'cancelled'
                                     AND o.created_at >= c.at - INTERVAL '5 minutes')
                ORDER BY c.at DESC""", CART_DAYS)
    return [dict(r) for r in rows]


async def _ai_stages() -> dict[int, dict]:
    """AI suhbatidagi mijozlar (oxirgi AI_RECENT soniya): karta ochiqmi, raqam va lokatsiya bormi."""
    import ai_sales
    out: dict[int, dict] = {}
    now = time.time()
    for uid, s in list(ai_sales._sessions.items()):
        if now - float(s.get("last") or 0) > AI_RECENT or s.get("placed"):
            continue
        card = False
        state = s.get("fsm")
        if state is not None:
            try:
                card = await ai_sales.ai_card_open(state)
            except Exception:
                card = False
        out[uid] = {"card": card, "phone": bool(s.get("phone")), "location": bool(s.get("location")),
                    "last": now - float(s.get("last") or now)}
    return out


def _who(name, username, uid) -> str:
    return f"{name or '—'}" + (f" (@{username})" if username else "") + f" · {uid}"


async def report(now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    staff = _staff()
    ai = await _ai_stages()
    people: dict[int, dict] = {}

    def person(uid, name, username):
        return people.setdefault(uid, {"user_id": uid, "who": _who(name, username, uid), "stage": "", "missing": [],
                                       "orders": [], "next": ""})

    for o in await _orders():
        if o["user_id"] in staff and (o.get("source") or "bot") not in ("manual", "b2b"):
            continue
        gaps = order_gaps(o, now)
        if not gaps:
            continue
        name = o.get("customer_name") if (o.get("source") or "") in ("manual", "b2b") else o.get("u_name")
        key = o["user_id"] if (o.get("source") or "bot") not in ("manual", "b2b") else -o["id"]
        p = person(key, name, None if key < 0 else o.get("u_username"))
        p["orders"].append({"id": o["id"], "status": STATUS_NAMES.get(o.get("status"), o.get("status")),
                            "source": o.get("source") or "bot", "delivery": DELIVERY_NAMES.get(o.get("delivery_method"), o.get("delivery_method") or "—"),
                            "total": float(o.get("total") or 0), "created_at": o["created_at"].isoformat() if o.get("created_at") else None,
                            "missing": gaps})
        p["stage"] = p["stage"] or f"buyurtma #{o['id']} — {STATUS_NAMES.get(o.get('status'), o.get('status'))}"
        p["missing"] += [f"#{o['id']}: {g}" for g in gaps]
    checkout_users: set[int] = set()
    for c in await _pending_checkouts():
        if c["user_id"] in staff:
            continue
        p = person(c["user_id"], c.get("full_name"), c.get("username"))
        d = c["data"]

        def get(key):   # handlers/cart.py saves the snapshot as pending_* keys
            return d.get(f"pending_{key}", d.get(key))
        miss = ["to'lov cheki kelmagan (karta checkout)"]
        if not _phone_ok(get("phone"), get("secondary_phone")):
            miss.append("telefon yo'q")
        if get("delivery_method") not in (None, "pickup") and not (get("address") or get("latitude")):
            miss.append("manzil yo'q")
        checkout_users.add(c["user_id"])
        total = get("total")
        p["stage"] = p["stage"] or ("karta bilan to'lov — chek kutilmoqda"
                                    + (f" ({int(float(total)):,} so'm)".replace(",", " ") if total else ""))
        p["missing"] += miss
        p["next"] = p["next"] or "chekni so'rash yoki admin «📦 yaratish»"
    for c in await _carts():
        if c["user_id"] in staff or c["user_id"] in checkout_users:   # savati checkout nusxasida bor
            continue
        idle = now - c["at"] if isinstance(c.get("at"), datetime) else timedelta(0)
        if idle < CART_IDLE:
            continue
        p = person(c["user_id"], c.get("full_name"), c.get("username"))
        miss = ["buyurtma berilmagan (savat to'la)"]
        if not _phone_ok(c.get("user_phone"), c.get("order_phone")):
            miss.append("telefon ma'lum emas")
        if not c.get("last_address"):
            miss.append("manzil ma'lum emas (yoki olib ketadi)")
        st = ai.get(c["user_id"])
        if st:
            if st["card"]:
                stage = "AI kartani ochgan — mijoz «✅ Tasdiqlash» ni bosmagan"
            elif not st["phone"]:
                stage = "AI suhbatida — raqam so'ralmagan yoki yuborilmagan"
            elif not st["location"]:
                stage = "AI suhbatida — raqam bor, lokatsiya yo'q"
            else:
                stage = "AI suhbatida — raqam va lokatsiya bor, karta ochilmagan"
        else:
            hours = int(idle.total_seconds() // 3600)
            stage = f"savatda turibdi, {hours} soatdan beri harakat yo'q" if hours else "savatda turibdi"
        p["stage"] = p["stage"] or stage
        p["missing"] += miss
        p["cart"] = {"goods": c.get("goods"), "value": float(c.get("value") or 0),
                     "updated_at": c["at"].isoformat() if isinstance(c.get("at"), datetime) else None}
        p["next"] = p["next"] or ("kartani tasdiqlashni eslatish" if st and st["card"] else
                                  "savat eslatmasi yoki xodim qo'ng'irog'i")
    for uid, st in ai.items():
        if uid in staff or uid in people:
            continue
        if st["card"]:
            p = person(uid, None, None)
            p["stage"] = "AI kartani ochgan — tasdiqlanmagan (savat bo'sh ko'rinadi)"
            p["missing"] = ["karta tasdiqlanmagan"]
    rows = sorted(people.values(), key=lambda p: (not p["orders"], p["who"]))
    counts = {"people": len(rows), "orders": sum(len(p["orders"]) for p in rows),
              "carts": sum(1 for p in rows if p.get("cart")),
              "cheques": sum(1 for p in rows if any("chek" in m for m in p["missing"]))}
    return {"at": now.isoformat(), "hold_hours": database.RESERVE_HOURS, "counts": counts, "people": rows}


def report_text(r: dict, limit: int = 40) -> str:
    c = r["counts"]
    lines = [f"🧩 <b>Chala buyurtmalar</b> — {c['people']} mijoz",
             f"Buyurtmada kamchilik: {c['orders']} · savatda qolgan: {c['carts']} · chek kutilmoqda: {c['cheques']}", ""]
    for p in r["people"][:limit]:
        lines.append(f"• <b>{html.escape(p['who'])}</b> — {html.escape(p['stage'])}")
        for m in p["missing"][:6]:
            lines.append(f"   ✖️ {html.escape(m)}")
        if p.get("cart"):
            lines.append(f"   🛒 {html.escape((p['cart']['goods'] or '')[:160])} · ~{int(p['cart']['value']):,} so'm".replace(",", " "))
    if len(r["people"]) > limit:
        lines.append(f"… va yana {len(r['people']) - limit} ta — /admin/api/order-gaps")
    if not r["people"]:
        lines.append("Hammasi joyida: chala buyurtma yo'q ✅")
    return "\n".join(lines)


@router.message(Command("chala"), F.chat.type == "private")
async def cmd_gaps(message: Message):
    from config import ADMIN_IDS
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        text = report_text(await report())
    except Exception:
        logger.exception("order gaps report failed")
        text = "Chala buyurtmalar ro'yxatini hozir olib bo'lmadi."
    from admin_web import split_admin_message
    for part in split_admin_message(text):
        await message.answer(part, parse_mode="HTML", disable_web_page_preview=True)
