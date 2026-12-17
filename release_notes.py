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

RELEASE_KEY = "2026-12-17-keto-savol-savat-bron"
TZ_OFFSET = timedelta(hours=5)
SEND_WINDOW = (8, 22)          # never wake admins at night
# True bypasses the daytime window (used 2026-09-25, and 2026-10-22 at 03:00
# when the owner said "hozir yubor"). Tied to this release's key, so the next
# release is back to daytime without anyone remembering to switch it off.
SEND_NOW = RELEASE_KEY in ("2026-10-22-sayt-yangiliklari",
                           "2026-12-16-qayta-faollashtirish")   # egasi: deploydan keyin darhol
CHECK_EVERY = 300

NOTES = (
    "🆕 <b>Nima yangi (17.12, kechqurun)</b>\n"
    "\n"
    "🧠 <b>Keto savol yana hammaga boradi</b>\n"
    "1. 09.12 dan beri Keto savol 0 ta odamga yetayotgan edi: kunlik/haftalik xabar chegarasi kechki 20:00 dagi savolga joy qoldirmas edi. Endi u chegaradan tashqari — har 2 kunda 20:00 da barcha mijozlarga boradi (o'yin seriyasi eslatmasi kabi). Holat: /savol.\n"
    "2. 18:00 dagi «qiziqish eslatmasi» endi xarid qilmagan mijozlarga ham haftasiga bittagacha yeta oladi (avval umuman yetmas edi). Kuniga 1 ta qoidasi o'zgarmadi.\n"
    "\n"
    "🛒 <b>Savat broni tugaganda</b>\n"
    "3. Yaqinda buyurtma bergan yoki to'lov haqida yozgan mijozga ham endi xabar boradi: avval «buyurtmangiz o'z joyida, xavotir olmang», keyin bron nega tugagani, keyin «kerak bo'lsa savatga qayta soling, to'lagan bo'lsangiz yozing». Sizga avvalgidek «tekshiring» xabari keladi.\n"
    "4. Bron tugagani haqidagi har bir xabarda endi <b>«🔄 Savatga qayta solish»</b> tugmasi bor: mijoz bir bosishda o'sha mahsulotlarni savatga qaytaradi (omborda bori qadar) va buyurtma beradi.\n"
    "\n"
    "G'alati narsa ko'rsangiz — buyurtma raqami va skrinshot yuboring.\n"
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
