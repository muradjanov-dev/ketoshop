"""To'lagan, lekin buyurtmasi topilmagan mijoz — yopilguncha adminlarga eslatma (egasi, 2026-11-30).

Bir mijoz to'lab chek yuborgan, AI "operatorga yetkazdik" degan, adminlarga
bitta kartochka borgan va masala unutilgan; mijoz 4 kundan keyin yana so'ragan.

Ish ochiladi: buyurtmaga bog'lanmagan chek kelganda yoki mijoz "to'ladim / pulimni qaytaring" deb
yozsa-yu, oxirgi ORDER_DAYS kunda bekor qilinmagan buyurtmasi bo'lmasa. Yopiladi: chek buyurtmaga
bog'langanda yoki admin «✅ Hal bo'ldi» bossa. Ochiq turganda har REMIND_HOURS soatda (09–21)
eslatiladi, 3 kundan keyin kuniga bir marta. Mijozga hech narsa yuborilmaydi; yozuvlar o'chirilmaydi.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="unpaid_cases")

REMIND_HOURS = 3
OLD_AFTER_DAYS = 3
ORDER_DAYS = 30
HOURS = (9, 21)                       # Toshkent
CHECK_EVERY = 600

PAID = re.compile(
    r"pul\w*\s+(?:o'?tkaz|tashla|to'?la)|to'?lov qildim|to'?lagan|to'?ladim|pulimni|"
    r"пул\w*\s+(?:ўтказ|утказ|ташла|тўла|тула)|тўлов қилдим|тулов килдим|тўладим|туладим|пулимни|"
    r"я оплатил|оплатила|верните\b.{0,20}деньги|заказ\w*.{0,30}оплатил", re.IGNORECASE)
FUTURE = re.compile(r"o'?tkazaman|tashlayman|to'?layman|ўтказаман|утказаман|ташлайман|тўлайман|тулайман|qanday|қандай|кандай|как оплат",
                    re.IGNORECASE)

_table_ready = False


async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS unpaid_cases (
            id SERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            full_name TEXT NOT NULL DEFAULT '',
            username TEXT,
            source TEXT NOT NULL,
            file_kind TEXT,
            file_id TEXT,
            note TEXT NOT NULL DEFAULT '',
            opened_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            reminded_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            closed_at TIMESTAMP,
            closed_by BIGINT,
            closed_how TEXT
        )
    """)
    await conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS unpaid_cases_one_open "
                       "ON unpaid_cases (user_id) WHERE closed_at IS NULL")
    _table_ready = True


def is_paid_claim(text: str | None) -> bool:
    """Mijoz to'lab bo'lganini yozdi ("to'layman", "qanday to'layman?" emas)."""
    text = (text or "").replace("ʻ", "'").replace("’", "'").replace("‘", "'")
    return bool(PAID.search(text)) and not FUTURE.search(text)


async def open_case(user_id: int, full_name: str | None, username: str | None, source: str,
                    file_kind: str | None = None, file_id: str | None = None, note: str = "") -> None:
    """Ochiq ish bo'lsa yangisi ochilmaydi — yangi chek va izoh o'shanga qo'shiladi."""
    if user_id in ADMIN_IDS:
        return
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            await conn.execute(
                """INSERT INTO unpaid_cases (user_id, full_name, username, source, file_kind, file_id, note)
                   VALUES ($1, $2, $3, $4, $5, $6, $7)
                   ON CONFLICT (user_id) WHERE closed_at IS NULL DO UPDATE SET
                       file_kind = COALESCE(EXCLUDED.file_kind, unpaid_cases.file_kind),
                       file_id = COALESCE(EXCLUDED.file_id, unpaid_cases.file_id),
                       note = LEFT(CONCAT_WS(E'\\n', NULLIF(unpaid_cases.note, ''), NULLIF(EXCLUDED.note, '')), 4000)""",
                user_id, full_name or "", username, source, file_kind, file_id, note[:800])
    except Exception:
        logger.warning("unpaid case for %s not saved", user_id, exc_info=True)


async def add_note(user_id: int, text: str) -> None:
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            await conn.execute(
                "UPDATE unpaid_cases SET note = LEFT(CONCAT_WS(E'\\n', NULLIF(note, ''), $2::text), 4000) "
                "WHERE user_id = $1 AND closed_at IS NULL", user_id, (text or "")[:800])
    except Exception:
        logger.warning("unpaid case note for %s not saved", user_id, exc_info=True)


async def close_case(user_id: int, by: int, how: str) -> None:
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            await conn.execute(
                "UPDATE unpaid_cases SET closed_at = NOW() AT TIME ZONE 'UTC', closed_by = $2, closed_how = $3 "
                "WHERE user_id = $1 AND closed_at IS NULL", user_id, by, how)
    except Exception:
        logger.warning("unpaid case for %s not closed", user_id, exc_info=True)


async def from_text(user, text: str | None) -> bool:
    """Suhbatda "to'ladim / pulimni qaytaring" — buyurtmasi bo'lmasa ish ochiladi."""
    if user is None or not is_paid_claim(text):
        return False
    try:
        async with database.pool.acquire() as conn:
            has = await conn.fetchval(
                "SELECT 1 FROM orders WHERE user_id = $1 AND status <> 'cancelled' AND created_at > $2 LIMIT 1",
                user.id, datetime.utcnow() - timedelta(days=ORDER_DAYS))
    except Exception:
        logger.warning("unpaid case order lookup failed for %s", user.id, exc_info=True)
        return False
    if has:
        return False
    await open_case(user.id, getattr(user, "full_name", "") or "", getattr(user, "username", None), "yozdi",
                    note=text or "")
    return True


def due(case: dict, now: datetime) -> bool:
    every = timedelta(days=1) if now - case["opened_at"] > timedelta(days=OLD_AFTER_DAYS) \
        else timedelta(hours=REMIND_HOURS)
    return now - case["reminded_at"] >= every


def card(case: dict, now: datetime) -> str:
    hours = int((now - case["opened_at"]).total_seconds() // 3600)
    age = f"{hours // 24} kun" if hours >= 48 else f"{hours} soat"
    who = html.escape(case.get("full_name") or "—")
    if case.get("username"):
        who += f" (@{html.escape(case['username'])})"
    why = "chek yubordi" if case["source"] == "chek" else "to'laganini yozdi"
    note = f"\n💬 «{html.escape((case.get('note') or '')[-500:])}»" if case.get("note") else ""
    return (f"🚨 <b>To'lagan mijoz javob kutyapti — {age}</b>\n👤 {who} · 🆔 <code>{case['user_id']}</code>\n"
            f"🧾 {why}, buyurtmasi topilmagan{note}\n👉 To'lovni tekshirib, buyurtmasini rasmiylashtiring yoki "
            "pulini qaytaring.")


def keyboard(case_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Hal bo'ldi", callback_data=f"tolov_hal:{case_id}")]])


async def remind(bot: Bot, now: datetime | None = None) -> int:
    now = now or datetime.utcnow()
    if not HOURS[0] <= (now + timedelta(hours=5)).hour < HOURS[1]:
        return 0
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        cases = [dict(r) for r in await conn.fetch(
            "SELECT * FROM unpaid_cases WHERE closed_at IS NULL ORDER BY opened_at LIMIT 30")]
    sent = 0
    for case in cases:
        if not due(case, now):
            continue
        reached = 0
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(admin_id, card(case, now), parse_mode="HTML",
                                       reply_markup=keyboard(case["id"]))
                reached += 1
            except Exception as exc:
                logger.info("unpaid reminder → %s failed: %s", admin_id, exc)
        if reached:
            async with database.pool.acquire() as conn:
                await conn.execute("UPDATE unpaid_cases SET reminded_at = $2 WHERE id = $1", case["id"], now)
            sent += 1
    return sent


async def scheduler_loop(bot: Bot) -> None:
    await asyncio.sleep(150)
    while True:
        try:
            await remind(bot)
        except Exception:
            logger.exception("unpaid cases tick failed")
        await asyncio.sleep(CHECK_EVERY)


@router.callback_query(F.data.startswith("tolov_hal:"))
async def cb_close(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer()
        return
    case_id = int(callback.data.split(":")[1])
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        done = await conn.fetchval(
            "UPDATE unpaid_cases SET closed_at = NOW() AT TIME ZONE 'UTC', closed_by = $2, closed_how = 'admin' "
            "WHERE id = $1 AND closed_at IS NULL RETURNING id", case_id, callback.from_user.id)
    await callback.answer("Yopildi ✅" if done else "Allaqachon yopilgan")
    try:
        await callback.message.edit_text(
            callback.message.html_text + f"\n\n✅ Hal qildi: {html.escape(callback.from_user.full_name or '')}",
            parse_mode="HTML")
    except Exception:
        pass
