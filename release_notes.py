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

RELEASE_KEY = "2026-12-02-chiqim-ovoz-rollar"
TZ_OFFSET = timedelta(hours=5)
SEND_WINDOW = (8, 22)          # never wake admins at night
# True bypasses the daytime window (used 2026-09-25, and 2026-10-22 at 03:00
# when the owner said "hozir yubor"). Tied to this release's key, so the next
# release is back to daytime without anyone remembering to switch it off.
SEND_NOW = RELEASE_KEY == "2026-10-22-sayt-yangiliklari"
CHECK_EVERY = 300

NOTES = (
    "🆕 <b>Nima yangi (30.11–02.12): ovozli buyurtma va xarajat, rollar, kuryer tugmalari, chiqimlar</b>\n"
    "\n"
    "📉 <b>Chiqimlar</b>\n"
    "1. Saytda «📉 Chiqimlar» → «＋ Yangi chiqim»: kategoriya ro'yxatida endi <b>🚚 Kuryer, 🎁 Sovg'a, 🎁 Aksiya bonusi</b> ham bor. "
    "Ular buyurtmadan o'zi yoziladi; endi qo'shimcha xarajatini qo'lda ham kiritsa bo'ladi va hisobda bitta qatorga qo'shiladi. "
    "Avtomatik yozilganini qayta kiritmang.\n"
    "\n"
    "🎤 <b>Ovozli buyurtma va xarajat</b> (bosh menyudagi tugma, faqat adminlarda)\n"
    "2. Ovozli xabar yuborasiz: buyurtmani ham, xarajatni ham («rasxodga 425 ming, benzin uchun») bot o'zi ajratadi.\n"
    "3. Keyin hammasi bitta oynada: mahsulot, soni, narxi, mijoz, manzil, to'lov — har birini tugma, matn yoki ovoz bilan o'zgartirasiz. "
    "Siz tasdiqlamaguncha hech narsa saqlanmaydi. Xarajat kategoriyasi bilan yoziladi.\n"
    "4. Har ovoz ostida u qancha turgani yoziladi (so'mda).\n"
    "\n"
    "🚚 <b>Buyurtma tugmalari</b>\n"
    "5. Kuryer doskasida, kuryer kartochkasida va admin kartochkasida: <b>📦 Tayyor → 🚚 Yo'lga chiqdi → 🏁 Yetkazildi</b>. "
    "«Tayyor» bosilsa mijozga «buyurtmangiz tayyor» xabari boradi.\n"
    "\n"
    "👥 <b>Xodim rollari</b>\n"
    "6. Foydalanuvchilar → Adminlar ro'yxati → <b>«rollari»</b>: kuryer, buyurtmalar, mahsulotlar, hisobotlar, mijozlar, marketing va "
    "boshqalar. Bir odamga bir nechta rol beriladi, u faqat o'shalarni ko'radi.\n"
    "\n"
    "📊 <b>Dashboard</b>\n"
    "7. Saytdagi Dashboard soddalashdi: tepada 4 ta asosiy raqam, «E'tibor bering» qatori, pul hisobi; qolgan bo'limlar bosilganda "
    "ochiladi. Hech bir raqam olib tashlanmadi.\n"
    "\n"
    "🎁 <b>Eritritol sovg'asi</b>\n"
    "8. 04.12 soat 09:00 gacha o'chiq, keyin faqat <b>200 000 so'm va undan yuqori</b> buyurtmaga.\n"
    "\n"
    "💳 <b>AI qoldig'i</b>\n"
    "9. /ai_balans — OpenAI va ovoz uchun qoldiq hamda oylik budjet bitta oynada.\n"
    "\n"
    "G'alati narsa ko'rsangiz — skrinshot yuboring.\n"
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
