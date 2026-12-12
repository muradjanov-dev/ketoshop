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

RELEASE_KEY = "2026-12-12-tuman-kuryer-narxi"
TZ_OFFSET = timedelta(hours=5)
SEND_WINDOW = (8, 22)          # never wake admins at night
# True bypasses the daytime window (used 2026-09-25, and 2026-10-22 at 03:00
# when the owner said "hozir yubor"). Tied to this release's key, so the next
# release is back to daytime without anyone remembering to switch it off.
SEND_NOW = RELEASE_KEY == "2026-10-22-sayt-yangiliklari"
CHECK_EVERY = 300

NOTES = (
    "🆕 <b>Nima yangi (12.12): kuryer narxi endi tumanga qarab</b>\n"
    '\n'
    '🚚 <b>Yangi narxlar</b> (Ketoshop kuryeri, Toshkent)\n'
    "1. <b>Shayxontohur, Olmazor, Chilonzor — 30 000 so'm.</b>\n"
    "2. <b>Qolgan tumanlar — 35 000 so'm.</b> Shahar chekkasi va tumani aniqlanmagan manzil ham 35 000.\n"
    "3. Shahardan tashqarida avvalgidek: 35 000 + har km uchun 3 000 so'm. 800 000 so'mdan yuqori buyurtmada asosiy narx bepul.\n"
    "4. Tuman mijoz yuborgan lokatsiyadan o'zi aniqlanadi (lokatsiya bo'lmasa — manzildagi tuman nomidan).\n"
    '\n'
    "💬 <b>Mijoz nimani ko'radi</b>\n"
    "5. Narx yonida tuman va sabab: <i>«📍 Chilonzor tumani · 🌨⛽ Narx ob-havo va yoqilg'i narxi sababli»</i>. Bot, sayt (Mini App), «🚚 Yetkazib berish shartlari» va AI sotuvchi bir xil narxni aytadi.\n"
    "6. Mijoz «nega qimmatladi?» desa — sabab: ob-havo va yoqilg'i narxi.\n"
    '\n'
    "✏️ <b>Narxni o'zingiz o'zgartirasiz</b> (faqat to'liq adminlar)\n"
    "7. <b>/tuman_narx</b> yozing yoki Admin panel → 📦 Mahsulot va Buyurtma → <b>🏙 Tuman narxlari (kuryer)</b>.\n"
    "8. Kerakli tuman tugmasini bosing → yangi narxni yozing (masalan <code>32000</code> yoki <code>32 000</code>) → ✅. Bepul qilish uchun <code>0</code>.\n"
    "9. «🏙 Hamma tumanga bitta narx» — hammasini birdan o'zgartiradi. «↩️ Boshlang'ich narxlar» — 30 000 / 35 000 ga qaytaradi.\n"
    "10. Yangi narx darhol bot, sayt, qo'lda kiritiladigan buyurtma va AI'ga o'tadi. Allaqachon berilgan buyurtmalar narxi o'zgarmaydi.\n"
    '\n'
    "G'alati narsa ko'rsangiz (masalan tuman noto'g'ri chiqsa) — buyurtma raqami va skrinshot yuboring.\n"
    '\n'
    'Rahmat 🤝'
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
