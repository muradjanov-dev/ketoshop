"""Kanalga bot kuniga ko'pi bilan MAX_PER_DAY ta post qo'yadi — UNTIL gacha.

Egasi, 2026-11-30: "kanalga 1 kunda 2 tadan ortiq post joylama! 10 kun
davomida, biz faollikni oshirishimiz kerak". Bot kuniga 3–5 ta qo'yardi
(retsept yoki fakt, kun mahsuloti, kontent, «Saytda nima bor?», TOP-10, fikr).

  * Avtomatik post chiqishidan oldin claim(tur) so'raydi. Shu kuni shu turga
    navbat bo'lsa (PLAN) va bot hali 2 ta qo'ymagan bo'lsa — True.
  * Qolgan postlar o'sha kuni chiqmaydi; kun mahsuloti xaridorlarga botda
    odatdagidek boradi.
  * Bot orqali qo'lda chiqarilgan post (admin buyrug'i, admin saytidan matn)
    to'xtatilmaydi, lekin hisobga olinadi (ChannelCapMiddleware) — avtomatlar
    unga joy beradi.
  * Adminlarning o'zi Telegramdan qo'ygan postlarini bot cheklay olmaydi.

07.12 dan (FIVE_FROM) — kuniga 3–5 ta (egasi, 2026-12-07: "kuniga 3-5 tagcha
post yuborishni joriy qil kanalga"). Reja yo'q: har bir avtomat o'z vaqtida
chiqadi, kuniga ko'pi bilan FIVE_MAX ta. CORE (kun mahsuloti, kechki kontent)
har kuni chiqadi — ularning o'rni oldindan band, qolganlari (retsept/fakt,
fikr, «Saytda nima bor?», TOP-10) bo'sh joyga kelgan tartibda. Odatiy kun:
mahsulot + kontent + retsept yoki fakt = 3, ba'zi kunlari 4–5. CHANNEL_CAP=0 —
chegarasiz.
"""
from __future__ import annotations

import contextvars
import logging
import os
import time
from datetime import date, datetime, timedelta

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import (CopyMessage, ForwardMessage, SendAnimation, SendAudio, SendDocument, SendMediaGroup,
                             SendMessage, SendPhoto, SendPoll, SendVideo, SendVoice)

import database

logger = logging.getLogger(__name__)

MAX_PER_DAY = 2
FIRST, UNTIL = date(2026, 11, 30), date(2026, 12, 10)      # bugun + 10 kun
ONE_POST_SECONDS = 120          # rasm va uning matni — bitta post
TZ_OFFSET = timedelta(hours=5)
_POSTS = (SendMessage, SendPhoto, SendVideo, SendAnimation, SendDocument, SendAudio, SendVoice, SendPoll,
          SendMediaGroup, CopyMessage, ForwardMessage)

# Kechki post har kuni; kunduzgisi — kuniga bittadan, navbat bilan. Izohlar (27–30.11)
# eng ko'p TOP-10 da edi (7 ta), mijoz fikrlari va savolli faktlar odamni gapirtiradi.
EVENING = "kontent"
DAYTIME = {
    date(2026, 12, 1): "fikr", date(2026, 12, 2): "fakt", date(2026, 12, 3): "retsept", date(2026, 12, 4): "fakt",
    date(2026, 12, 5): "fikr", date(2026, 12, 6): "fakt", date(2026, 12, 7): "top10", date(2026, 12, 8): "fakt",
    date(2026, 12, 9): "fikr", date(2026, 12, 10): "fakt",
}
# Kunlik top mahsulot (kun mahsuloti) chegaradan tashqarida — har kuni chiqadi va
# rejadagi 2 ta postning o'rnini olmaydi (egasi, 2026-12-06: "kunlik top
# mahsulotlar qoidadan tashqarida bo'lsin").
EXEMPT = {"mahsulot"}

FIVE_FROM = date(2026, 12, 7)
FIVE_MAX = 5
# Egasi, 2026-12-30: "kuniga 3 ta post yetarli, qolganini kamaytir" — shu kundan kuniga ko'pi bilan 3 ta:
# kun mahsuloti + kechki post (CORE) + bitta (retsept/fakt, mijoz fikri, TOP-10 — qaysi biri oldin kelsa).
THREE_FROM = date(2026, 12, 30)
THREE_MAX = 3


def day_max(day: date) -> int:
    return THREE_MAX if day >= THREE_FROM else FIVE_MAX
CORE = ("mahsulot", "kontent")

# 30.11: qoida yozilganda bot 2 ta qo'yib bo'lgan edi (13:02, 16:06).
DONE_ALREADY = {date(2026, 11, 30): 2}

_claimed_at: contextvars.ContextVar[float] = contextvars.ContextVar("channel_cap_claimed", default=float("-inf"))
_table_ready = False


def _today() -> date:
    return (datetime.utcnow() + TZ_OFFSET).date()


def active(day: date | None = None) -> bool:
    if os.getenv("CHANNEL_CAP", "1").strip() == "0":       # the off switch
        return False
    day = day or _today()
    return FIRST <= day <= UNTIL or day >= FIVE_FROM


def planned(kind: str, day: date) -> bool:
    return kind == EVENING or DAYTIME.get(day) == kind


def privileged() -> None:
    """The next post is one the owner asked for out of turn (2026-12-04: "buni
    imtiyozli shoshilinch post qilib chiqaraver" — the Steviya gift): it goes
    whatever today's count, and it does not take a place of the planned posts."""
    _claimed_at.set(time.monotonic())


async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS channel_cap (
            day DATE NOT NULL,
            kind TEXT NOT NULL,
            at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            PRIMARY KEY (day, kind)
        )""")
    _table_ready = True


async def claim(kind: str) -> bool:
    """Shu avtomatik post bugun chiqsinmi (chiqsa — hisobga yozildi)."""
    day = _today()
    if not active(day):
        return True
    if day >= FIVE_FROM:
        return await _claim_up_to_five(kind, day)
    if kind in EXEMPT:
        privileged()                 # chiqadi, hisobga kirmaydi
        return True
    if not planned(kind, day):
        logger.info("Channel cap: %s is not planned for %s", kind, day)
        return False
    limit = MAX_PER_DAY - DONE_ALREADY.get(day, 0)
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext('channel_cap'))")
                ok = await conn.fetchval(
                    """INSERT INTO channel_cap (day, kind)
                       SELECT $1::date, $2 WHERE (SELECT COUNT(*) FROM channel_cap WHERE day = $1::date) < $3::int
                       ON CONFLICT DO NOTHING RETURNING TRUE""", day, kind, limit) is not None
    except Exception:
        # The owner's limit first: when in doubt, the channel stays quiet.
        logger.exception("Channel cap: claim failed (%s) — not posted", kind)
        return False
    if ok:
        _claimed_at.set(time.monotonic())
    else:
        logger.info("Channel cap: %s skipped, %s already has its posts", kind, day)
    return ok


async def _claim_up_to_five(kind: str, day: date) -> bool:
    """3–5 ta rejimi: CORE har doim (kuniga bir marta), qolgani bo'sh joy bo'lsa."""
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext('channel_cap'))")
                today = {r["kind"] for r in await conn.fetch("SELECT kind FROM channel_cap WHERE day = $1", day)}
                if kind in today:
                    ok = False                                   # bir tur — kuniga bir marta
                elif kind in CORE:
                    ok = True
                else:
                    core_left = sum(1 for c in CORE if c not in today)
                    ok = len(today) + core_left < day_max(day)
                if ok:
                    await conn.execute("INSERT INTO channel_cap (day, kind) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                                       day, kind)
    except Exception:
        # Kun mahsuloti va kechki post kanalning asosi — baza ishlamasa ham chiqadi.
        logger.exception("Channel cap: claim failed (%s)", kind)
        ok = kind in CORE
    if ok:
        _claimed_at.set(time.monotonic())
    else:
        logger.info("Channel cap: %s skipped on %s (%s a day at most)", kind, day, day_max(day))
    return ok


async def release(kind: str) -> None:
    """Post chiqmadi — o'rin qaytadi."""
    if not active():
        return
    try:
        async with database.pool.acquire() as conn:
            await conn.execute("DELETE FROM channel_cap WHERE day = $1 AND kind = $2", _today(), kind)
    except Exception:
        logger.exception("Channel cap: release failed (%s)", kind)


async def note_manual() -> None:
    """Navbatsiz (qo'lda) chiqqan post: rasm va uning matni bitta hisoblanadi."""
    key = f"qo'lda-{int(time.time() // ONE_POST_SECONDS)}"
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        await conn.execute("INSERT INTO channel_cap (day, kind) VALUES ($1, $2) ON CONFLICT DO NOTHING", _today(), key)


class ChannelCapMiddleware(BaseRequestMiddleware):
    """Hech narsani to'xtatmaydi — qo'lda chiqqan postni hisobga yozadi."""

    async def __call__(self, make_request, bot, method):
        result = await make_request(bot, method)
        try:
            from channel_signature import is_channel
            if active() and isinstance(method, _POSTS) and is_channel(method.chat_id) \
                    and not time.monotonic() - _claimed_at.get() < ONE_POST_SECONDS:
                await note_manual()
        except Exception:
            logger.exception("Channel cap: a post was not counted")
        return result
