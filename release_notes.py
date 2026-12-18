"""
"Nima yangi" — one message to every admin after a deploy (2026-09-17).

broadcast_updates_script.py does the same job by hand, but it has to be run on
the server with production credentials. This sends the notes from the running
bot itself, so a deploy through GitHub is enough.

Each release has a KEY. The first time a bot with that key runs, the notes go
to every admin — hardcoded and the ones added through the bot (bot.py merges
those into ADMIN_IDS at startup) — once, during daytime. The key is claimed in
the database before sending, so restarts and redeploys never repeat it.

For the next release: change RELEASE_KEY and rewrite NOTES.
"""
import asyncio
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.enums import ParseMode

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)

RELEASE_KEY = "2026-12-18-yolda-km"
TZ_OFFSET = timedelta(hours=5)
SEND_WINDOW = (8, 22)          # never wake admins at night
# True bypasses the daytime window (used 2026-09-25, and 2026-10-22 at 03:00
# when the owner said "hozir yubor"). Tied to this release's key, so the next
# release is back to daytime without anyone remembering to switch it off.
SEND_NOW = RELEASE_KEY in ("2026-10-22-sayt-yangiliklari",
                           "2026-12-16-qayta-faollashtirish",
                           "2026-12-18-savat-kuryer-ai")   # egasi: deploydan keyin darhol ("hozir yubor")
CHECK_EVERY = 300

NOTES = (
    "🆕 <b>Nima yangi (18.12)</b>\n"
    "\n"
    "🚚 <b>Mijozga «buyurtmangiz yo'lda — N km qoldi» xabarlari</b>\n"
    "1. Buyurtma «Yo'lda» bo'lgach, kuryer yaqinlashgan sari mijozga botdan har 1 km da xabar boradi: 10 km dan boshlab … 2 km, 1 km va ~300 m da «kuryer eshik oldida». Har xabarda iliq, ruhlantiruvchi jumla bor (har holatga 200+ xil, bir buyurtmada takrorlanmaydi).\n"
    "2. Ishlashi uchun: buyurtma <b>kuryerga biriktirilgan</b> bo'lishi, kuryerning paneli ochiq yoki botga <b>jonli lokatsiya</b> ulashgan bo'lishi, mijoz manzil pinini yuborgan bo'lishi kerak.\n"
    "3. Mijoz «🔕 Km xabarlari kerak emas» ni bossa, unga boshqa yuborilmaydi. Kechasi (22:00–08:00) yuborilmaydi.\n"
    "\n"
    "📦 Oylik savat: omborda yetmagan mahsulot bo'lsa bot batafsil tushuntiradi va mijoz roziligi bilan ularsiz buyurtma beradi.\n"
    "🤖 AI: mijoz ismi doim «opa»/«aka» bilan.\n"
    "\n"
    "Rahmat 🤝"
)


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ_OFFSET


async def send_if_due(bot: Bot) -> bool:
    if not SEND_NOW and not (SEND_WINDOW[0] <= _now_tk().hour < SEND_WINDOW[1]):
        return False
    if not await database.claim_release_notes(RELEASE_KEY):
        return False                    # already sent for this release
    sent = failed = 0
    for admin_id in list(dict.fromkeys(ADMIN_IDS)):
        try:
            await bot.send_message(admin_id, NOTES, parse_mode=ParseMode.HTML)
            sent += 1
        except Exception as exc:
            failed += 1
            logger.warning("Release notes to admin %s failed: %s", admin_id, exc)
        await asyncio.sleep(0.05)
    # Xodimlar guruhi ham (egasi, 2026-12-16: "barcha adminlarga va guruhga").
    from config import STOCK_GROUP_ID
    if STOCK_GROUP_ID:
        try:
            await bot.send_message(STOCK_GROUP_ID, NOTES, parse_mode=ParseMode.HTML)
            sent += 1
        except Exception as exc:
            failed += 1
            logger.warning("Release notes to group %s failed: %s", STOCK_GROUP_ID, exc)
    logger.info("Release notes %s: %d sent, %d failed", RELEASE_KEY, sent, failed)
    return True


async def scheduler_loop(bot: Bot) -> None:
    while True:
        try:
            if await send_if_due(bot):
                return
        except Exception:
            logger.exception("Release notes check failed")
        await asyncio.sleep(CHECK_EVERY)
