"""📦 Oylik savat — kanaldagi progrev (isitish) postlari.

Egasi, 2026-12-18: "kanalda ham progrev qilish kerak". Botdagi progrev
(oylik_progrev.py) har foydalanuvchiga 2 kunda bitta xabar yuboradi; bu esa
kanalga — xuddi shu rakurslar (og'riq → oylik savat yechimi), 2 kunda bitta post.

Reja holatsiz: START dan boshlab har INTERVAL_DAYS kunda navbatdagi post (avval
barcha shartlar bilan e'lon — INTRO, keyin oylik_progrev.ANGLES tartibida).
Har post bir marta (claim_release_notes kaliti "oylik-kanal-{n}"); kun o'tib
ketsa (bot o'chgan, kanal limiti to'lgan) — o'sha post o'tkazib yuboriladi,
keyingisi o'z kunida chiqadi. Hammasi ≈ 18 kun, keyin to'xtaydi.

Chegaralar:
• channel_cap.claim(KIND) — kanaldagi kunlik postlar soni buzilmaydi; o'rin
  bo'lmasa shu kuni keyinroq yana urinadi;
• faqat POST_HOURS (Toshkent) oralig'ida;
• OYLIK_KANAL=off — o'chirish; /progrev_off botdagi bilan birga buni ham to'xtatadi.

Matn kanal yozuvida (kirill, order_milestone.CHANNEL_LANG kabi), tugma botga
olib boradi: ?start=oylik_savat → oylik savat kartasi (handlers/start.py).
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, datetime, timedelta, timezone

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import database
import oylik_progrev

logger = logging.getLogger(__name__)

TZ = timezone(timedelta(hours=5))
START = date(2026, 12, 18)
INTERVAL_DAYS = 2
# Egasi, 2026-12-27: "oylik savat haqida kamroq eslatmalar yubor kanalga" — shu kundan
# qolgan postlar har SLOW_EVERY kunda bittadan (avval chiqqanlari o'z raqamini saqlaydi).
SLOW_FROM = date(2026, 12, 27)
SLOW_EVERY = 6
POST_HOURS = (12, 20)
CHECK_EVERY = 20 * 60
KIND = "oylik_savat"
PAYLOAD = "oylik_savat"
# Egasi, 2026-12-30: "oylik savat haqida post chiqmasin" — kanal postlari to'xtatildi (OYLIK_KANAL=on — qaytadi).
ENABLED_BY_ENV = os.getenv("OYLIK_KANAL", "off").strip().lower() == "on"

INTRO = (
    "📦 <b>Yangi: Oylik savat</b>\n\n"
    "Keto mahsulotlarini har oy qaytadan qidirib, buyurtma berib yurmang. Kerakli "
    "mahsulotlarni bir marta yig'asiz — har oy o'zingiz tanlagan kuni uyingizga keladi.\n\n"
    "• {min} so'mdan — oylik savat\n"
    "• {gift} so'mdan — 🎁 sovg'a\n"
    "• {top} so'mdan — har oy <b>−{pct}%</b> chegirma va Toshkent ichida yetkazish bepul\n\n"
    "Hech narsa o'zi yechilmaydi: kelishidan {remind} kun oldin bot so'raydi, buyurtma siz "
    "«✅ Olib keling» ni bosgandagina tuziladi. Bir oyni o'tkazib yuborish yoki to'xtatish — "
    "istalgan payt."
)
FOOTER = "\n\n👇 Savatni yig'ish — 1 daqiqa, botda.\n#oylik_savat"
BUTTON = "📦 Oylik savatni yig'ish"


def posts() -> list[str]:
    """Kanal postlari tartibda (lotin, uz): e'lon + botdagi rakurslar."""
    facts = oylik_progrev._facts()
    out = [INTRO.format(**facts)]
    out += [texts["uz"].format(**facts) for _, texts in oylik_progrev.ANGLES]
    return [t + FOOTER for t in out]


def due_step(today: date) -> int | None:
    """Bugun chiqishi kerak bo'lgan post raqami (faqat o'z kunida) yoki None."""
    if today >= SLOW_FROM:
        done = -(-(SLOW_FROM - START).days // INTERVAL_DAYS)    # SLOW_FROM gacha chiqqan postlar soni
        d = (today - SLOW_FROM).days
        if d == 0 or d % SLOW_EVERY:
            return None
        step = done - 1 + d // SLOW_EVERY
        return step if step < len(posts()) else None
    days = (today - START).days
    if days < 0 or days % INTERVAL_DAYS:
        return None
    step = days // INTERVAL_DAYS
    return step if step < len(posts()) else None


def keyboard() -> InlineKeyboardMarkup:
    from config import BOT_USERNAME
    url = f"https://t.me/{BOT_USERNAME}?start={PAYLOAD}"
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=BUTTON, url=url)]])


def to_channel(text: str) -> str:
    from order_milestone import to_channel as _to_channel
    return _to_channel(text)


async def tick(bot, now: datetime | None = None) -> bool:
    now = now or datetime.now(TZ)
    from config import REQUIRED_CHANNEL_ID
    if not ENABLED_BY_ENV or not REQUIRED_CHANNEL_ID or not POST_HOURS[0] <= now.hour < POST_HOURS[1]:
        return False
    step = due_step(now.date())
    if step is None or not await oylik_progrev.is_enabled():
        return False
    key = f"oylik-kanal-{step}"
    if not await database.claim_release_notes(key):
        return False
    import channel_cap
    if not await channel_cap.claim(KIND):
        await database.release_release_notes(key)       # kanal bugun to'la — keyinroq yana
        return False
    text = posts()[step]
    try:
        await bot.send_message(REQUIRED_CHANNEL_ID, to_channel(text), parse_mode="HTML",
                               reply_markup=keyboard(), disable_web_page_preview=True)
    except Exception:
        await database.release_release_notes(key)
        await channel_cap.release(KIND)
        logger.exception("Oylik savat channel post failed (%s)", key)
        return False
    logger.info("Oylik savat channel post %s sent", step)
    return True


async def scheduler_loop(bot) -> None:
    await asyncio.sleep(180)
    while True:
        try:
            await tick(bot)
        except Exception:
            logger.exception("Oylik kanal tick failed")
        await asyncio.sleep(CHECK_EVERY)
