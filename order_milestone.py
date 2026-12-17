"""
🎉 Buyurtmalar soni marrasi — kanalga bitta e'lon (egasi, 2026-12-17):
"1 500 ta buyurtmaga yetganimizda kanalga dollar emas, buyurtma sonini e'lon
qil … oxirgi 6 oyda kuniga 8–9 ta buyurtma … bu biz uchun sharaf, kelasi
yilda ham organik, tabiiy va foydali mahsulotlarni uyingizgacha yetkazishdan
to'xtamaymiz … oxirida keto maslahatlar … faqat raqamlarni ayt".

Counts orders that were not cancelled — only real numbers from the DB, no
money. When the count first reaches a milestone (1 500, then every 500), one
post goes to the channel in daytime and a copy goes to the admins. The
milestone is claimed in release_notes_sent first, so a restart never posts
twice; a failed post gives the claim back and is retried on the next tick.
"""
import asyncio
import html
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.enums import ParseMode

import database
from config import ADMIN_IDS, REQUIRED_CHANNEL_ID

logger = logging.getLogger(__name__)

FIRST = 1500
STEP = 500
WINDOW_DAYS = 180                # "oxirgi 6 oy"
POST_HOURS = (10, 21)            # Tashkent, [from, to)
CHECK_EVERY = 600
TZ_OFFSET = timedelta(hours=5)
CHANNEL_LANG = "uz_cyr"

TIPS = (
    "Suv va tuz: ketozning birinchi haftalarida kuniga 2–2,5 litr suv iching va ovqatga bir "
    "chimdim tuz qo'shing — bosh og'rig'i va holsizlik («keto gripp»)dan saqlaydi.",
    "Yashirin uglevodlarni tekshiring: soslar, kolbasa va «shakarsiz» yozuvli mahsulotlarning "
    "tarkibini o'qing — shakar ko'pincha boshqa nom bilan yozilgan bo'ladi.",
    "Tolani unutmang: ko'katlar, karam, bodring va psillium hazmni yengillashtiradi va "
    "to'qlik hissini uzaytiradi.",
    "Yog'dan qo'rqmang, lekin sifatlisini tanlang: sariyog', zaytun moyi, avokado, yong'oqlar.",
)


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ_OFFSET


def milestone_for(total: int) -> int | None:
    """The largest milestone `total` has reached (1500, 2000, 2500…), or None."""
    if total < FIRST:
        return None
    return FIRST + (total - FIRST) // STEP * STEP


def _n(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def _per_day(orders: int, days: int) -> str:
    rate = orders / max(days, 1)
    return f"{rate:.1f}".replace(".", ",")


async def stats() -> dict:
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) AS total, COUNT(DISTINCT user_id) AS customers, "
            "MIN(created_at) AS first_at, "
            "COUNT(*) FILTER (WHERE created_at >= NOW() - make_interval(days => $1)) AS recent "
            "FROM orders WHERE status <> 'cancelled'", WINDOW_DAYS)
    first_at = row["first_at"]
    days = 0
    if first_at is not None:
        first = first_at.replace(tzinfo=None) if getattr(first_at, "tzinfo", None) else first_at
        days = max((datetime.utcnow() - first).days, 1)
    return {"total": int(row["total"] or 0), "customers": int(row["customers"] or 0),
            "recent": int(row["recent"] or 0), "days": days}


def post_text(milestone: int, st: dict, today=None) -> str:
    """Latin source; the channel copy is transliterated by `to_channel`."""
    today = today or _now_tk().date()
    window = min(WINDOW_DAYS, st["days"] or WINDOW_DAYS)
    ahead = (f"Kelasi {today.year + 1}-yilda ham" if today.month == 12 else "Bundan keyin ham")
    tips = "\n".join(f"{i}. {tip}" for i, tip in enumerate(TIPS, 1))
    return (
        f"🎉 <b>{_n(milestone)} ta buyurtma!</b>\n\n"
        f"Do'konimizdagi buyurtmalar soni {_n(milestone)} tadan oshdi.\n\n"
        f"📊 <b>Raqamlarda:</b>\n"
        f"• Jami buyurtmalar: {_n(st['total'])} ta\n"
        f"• Buyurtma bergan mijozlar: {_n(st['customers'])} ta\n"
        f"• Oxirgi {window // 30} oyda: {_n(st['recent'])} ta buyurtma — kuniga o'rtacha "
        f"{_per_day(st['recent'], window)} ta\n\n"
        f"Bu biz uchun katta sharaf. Ishonchingiz uchun rahmat! 🤍\n"
        f"{ahead} organik, tabiiy va foydali mahsulotlarni uyingizgacha yetkazishdan "
        f"to'xtamaymiz.\n\n"
        f"🥑 <b>Keto bo'yicha maslahatlar:</b>\n{tips}\n\n"
        f"#ketoshop"
    )


def to_channel(text: str, lang: str = CHANNEL_LANG) -> str:
    if lang != "uz_cyr":
        return text
    from keto_fakt import to_channel_script
    return to_channel_script(text, lang)


async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML,
                                   disable_web_page_preview=True)
        except Exception:
            pass


async def tick(bot: Bot) -> bool:
    now = _now_tk()
    if not REQUIRED_CHANNEL_ID or not POST_HOURS[0] <= now.hour < POST_HOURS[1]:
        return False
    st = await stats()
    milestone = milestone_for(st["total"])
    if milestone is None:
        return False
    key = f"order-milestone-{milestone}"
    if not await database.claim_release_notes(key):
        return False
    text = post_text(milestone, st, now.date())
    try:
        await bot.send_message(REQUIRED_CHANNEL_ID, to_channel(text),
                               parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    except Exception:
        await database.release_release_notes(key)
        logger.exception("Order milestone post failed (%s)", key)
        return False
    await _notify_admins(bot, f"📣 <b>Kanalga {html.escape(_n(milestone))} ta buyurtma "
                              f"e'loni chiqdi:</b>\n\n{text}")
    return True


async def scheduler_loop(bot: Bot) -> None:
    logger.info("Order milestone watcher started (from %d, every %d)", FIRST, STEP)
    await asyncio.sleep(60)
    while True:
        try:
            await tick(bot)
        except Exception:
            logger.exception("Order milestone tick failed")
        await asyncio.sleep(CHECK_EVERY)
