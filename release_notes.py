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

RELEASE_KEY = "2026-12-18-savat-kuryer-ai"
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
    "🆕 <b>Nima yangi (17–18.12)</b>\n"
    "\n"
    "🛒 <b>Savat — bu hali buyurtma emas</b>\n"
    "1. Ba'zi mijozlar savatga qo'shishni buyurtma deb o'ylashardi. Endi saytda savatda mahsulot bo'lsa, pastda doim sariq eslatma turadi: «Savatda N ta mahsulot — buyurtma hali berilmagan · Rasmiylashtirish ›». Savat sahifasida esa nima bosish kerakligi aniq yozilgan.\n"
    "2. Botda ham har qo'shishda va savatda: «⚠️ Bu hali buyurtma emas! Savat → «✅ Buyurtma berish» ni bosing…».\n"
    "\n"
    "🤖 <b>AI yordamchi tugmasi xalaqit bermaydi</b>\n"
    "3. Tugma kichraydi, endi tebranmaydi va savatda mahsulot bo'lsa umuman ko'rinmaydi (o'rnida savat eslatmasi turadi). Bosh sahifa va katalogdan tashqari joylarda avvaldan yo'q edi.\n"
    "\n"
    "📦 <b>Oylik savat — katta kartada</b>\n"
    "4. Endi bosh sahifa, katalog va savatda katta yashil karta: «Oylik savat — har oy o'zi keladi · Savatni tuzish ›».\n"
    "\n"
    "⭐ <b>Steviya chegirmasi kamroq</b>\n"
    "5. TOP/steviya banneri va pop-up'i endi har kirganda emas, har mijozga 3 kirishda bir marta chiqadi.\n"
    "\n"
    "🚚 <b>Kuryer paneli</b>\n"
    "6. Yandex xaritadan «⬅️ Kuryer paneliga qaytish» endi botga emas, to'g'ri buyurtmalar doskasiga qaytaradi (admin saytidan kirganlar — /admin dagi Kuryer bo'limiga; botdagi paneldan kirgan kuryer — brauzerda o'z doskasiga, 24 soat parolsiz).\n"
    "7. Kuryerlar (rol orqali berilganlar ham, /addcourier bilan qo'shilganlar ham) botning bosh menyusida endi faqat kuryer tugmalarini ko'radi: Kuryer paneli, Terish paneli, Yangi buyurtmalar, Meniki, Buyurtma qidirish. Web'da avvalgidek faqat doska.\n"
    "\n"
    "8. Yangi kuryer qo'shildi (ID 490549871) — faqat kuryer roli: kuryer paneli, buyurtmalar doskasi va navigatsiya. Dashboard, pul va moliyaviy ma'lumotlar unga ko'rinmaydi.\n"
    "\n"
    "📍 <b>Kuryer manzilga yetganda</b>\n"
    "9. Kuryer panelida turganda joylashuv har 30 soniyada yangilanadi. Faol buyurtma manziliga 300 m dan yaqinlashsa, tepada katta karta chiqadi: «📍 Siz #1471 yonidasiz» — mijoz ismi, 📞 qo'ng'iroq tugmasi, manzil, mijozdan olinadigan summa (yoki «to'langan»), «Kartani ochish».\n"
    "10. Yandex'ga o'tishdan oldingi va qaytgandagi sahifada endi to'xtash joylari ro'yxati bor: har manzil uchun buyurtma raqami, ism, 📞 telefon, manzil va olinadigan summa.\n"
    "\n"
    "🤖 <b>AI sotuvchi</b>\n"
    "11. Kunlik tekshiruvdagi xatolarning bir qismini kod keltirib chiqargan ekan: mijoz gramm, buyurtma, savat yoki «?» haqida so'rasa ham, AI majburan narxli mahsulot ro'yxati yozardi. Endi bunday qilmaydi — avval savolning o'ziga javob beradi.\n"
    "12. «?» kabi qisqa xabarda AI oldingi mavzuni davom ettiradi; buyurtma haqidagi savolda avval buyurtmani tekshiradi; gramm so'ralsa — gramm aytadi.\n"
    "13. Kechki hisobotdagi darsga ✅ bossangiz, dars endi darhol test to'plamida (dars bilan va darssiz) sinaladi. Natija yomonlashsa, dars avtomatik olib tashlanadi va sizga yoziladi.\n"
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
