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

RELEASE_KEY = "2026-12-07-prognoz-kanal-keto-ombor"
TZ_OFFSET = timedelta(hours=5)
SEND_WINDOW = (8, 22)          # never wake admins at night
# True bypasses the daytime window (used 2026-09-25, and 2026-10-22 at 03:00
# when the owner said "hozir yubor"). Tied to this release's key, so the next
# release is back to daytime without anyone remembering to switch it off.
SEND_NOW = RELEASE_KEY == "2026-10-22-sayt-yangiliklari"
CHECK_EVERY = 300

NOTES = (
    "🆕 <b>Nima yangi (06–07.12): kanal, prognoz va 🧭 Boshqaruv markazi, Keto sovg'a, ombor kg'da</b>\n"
    '\n'
    '📣 <b>Kanal</b>\n'
    "1. Kanalga endi kuniga <b>3–5 ta post</b> (2 ta cheklov o'rniga). Kun mahsuloti (13:00) va kechki post har kuni chiqadi, retsept, fakt, mijoz fikri va TOP-10 bo'sh joyga.\n"
    "2. Kun mahsuloti mijozlarga ketib, kanalga chiqmay qolsa — 22:00 gacha o'zi bir marta kanalga qo'yiladi (mijozlarga qayta bormaydi).\n"
    "3. «❄️ Qishda…» qatori endi mahsulot nomidan keyin, tepada. Uzun matn rasmga javob (reply) bo'lib ketadi — alohida post bo'lib tushmaydi.\n"
    '\n'
    "🔮 <b>Prognoz</b> (saytda «🔮 Prognoz» bo'limi)\n"
    "4. Tovar tugagan haftalar prognozni buzmaydi: tizim sotuvni emas, talabni o'rganadi.\n"
    "5. ⏱ <b>3 kunlik prognoz</b> va har kungi tekshiruv. Sotuv o'zgarishi «buyurtmalar soni × o'rtacha chek» bo'lib ko'rsatiladi.\n"
    "6. 📣 Qaysi kanal yoki Instagram posti obunachi va faollik olib kelgani — biznesning umumiy o'sishidan ajratib.\n"
    '7. Joriy hafta prognozi = allaqachon sotilgan + qolgan kunlar.\n'
    "8. 🧭 <b>Boshqaruv markazi</b>: risklar (ehtimoli va so'mdagi ta'siri bilan), 📦 zaxira (qachon tugaydi, qancha buyurtma qilish kerak), 👥 mijozlar (qaytish ehtimoli, «xavf ostida»gilar), 💰 foyda prognozi, 🎯 qarorlar jurnali, ma'lumot sifati.\n"
    '\n'
    '✨ <b>Admin sayt</b>\n'
    "9. Raqamlar va grafiklar yengil animatsiya bilan chiqadi, Prognoz bo'limi tezroq ochiladi.\n"
    '\n'
    '🤖 <b>AI sotuvchi</b>\n'
    "10. AI xarajati kamaydi (24 soatlik kesh). Izohlarda AI o'z javobiga qayta javob yozib pul sarflamaydi.\n"
    '\n'
    "🎁 <b>Keto sovg'a</b>\n"
    "11. «Xavf ostida» mijozlarga (2+ marta xarid qilgan, lekin anchadan beri kelmagan) Keto shop nomidan <b>5 000 Keto</b> va tabrik yuborildi. Nechta mijozga ketgani alohida xabarda. Mijoz «Keto kelibdi» desa — shu sovg'a; 1 Keto = 1 so'm, keyingi buyurtmada chegirma.\n"
    '\n'
    '📦 <b>Ombor</b>\n'
    "12. 1 kg'dan katta qadoqlar (<b>Steviya 5kg</b>) qoldig'i endi kg'da: kg'da kiritasiz va ko'rasiz, 1 qadoq sotilsa 5 kg kamayadi. Eritritol 1000gr, Bodom uni 500gr kabilar o'zgarmadi. Steviya 5kg qoldig'ini bir marta qayta sanab, kg'da kiritsangiz yaxshi bo'ladi.\n"
    '\n'
    "G'alati narsa ko'rsangiz — skrinshot yuboring.\n"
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
