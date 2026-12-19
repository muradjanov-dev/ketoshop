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

RELEASE_KEY = "2026-12-19-yangiliklar"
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
    "🆕 <b>Nima yangi (19.12) — pochta jo'natmalari</b>\n"
    "\n"
    "📮 BTS / UzPost buyurtmasini «Yo'lda» qilganingizda bot sizdan <b>trek raqamni</b> so'raydi — o'sha xabarga javob qilib yozing. Trek mijozga kuzatish sayti bilan boradi.\n"
    "📭 BTS — 2, UzPost — 3 kundan keyin mijozdan so'raladi: «Posilkani oldingizmi?» [Oldim / Hali olmadim / Xabar kelmadi]. «Hali olmadim» — har 2 kunda eslatma.\n"
    "✅ Mijoz «Oldim» desa — sizga xabar keladi, buyurtmani «Yetkazildi» qiling. ❓ «Xabar kelmadi» desa — pochtadan tekshiring.\n"
    "⚠️ 7 kundan ko'p turgan posilkalar — har kuni sizga ro'yxat. Hammasi: /pochta\n"
    "\n"
    "Hozir «Yo'lda» turgan pochta buyurtmalari ham kuzatuvga olindi.\n"
    "\n"
    "🔔 <b>Bildirishnoma — bir bosishda:</b> har buyurtmadan keyingi «rahmat» xabari ostida «🔔 Bildirishnomalarni yoqish» tugmasi. Telegram ichida ochilsa — «🌐 Chrome'da ochish». 🧪 /push_sinov — o'zingizga buyurtma yo'lini bot va telefon bildirishnomasi bilan ko'rsatadi.\n"
    "\n"
    "🎁 <b>1 500-buyurtmaga 100 000 Keto:</b> bot sizga nomzodlar kartasini yuboradi — bittasini bosing: Keto tushadi, mijozga tantanali xabar va kanalga e'lon chiqadi.\n"
    "\n"
    "🧑‍🤝‍🧑 <b>Portret kartasi:</b> yetkazilgandan 2 soat keyin mijozga bir marta 3 ta tugmali savol (murojaat, yosh oralig'i, maqsad), javob berganga 100 Keto. Sinash: /portret_karta\n"
    "\n"
    "🛒 Buyurtma kartalarida mahsulotlar endi raqamlangan va kategoriyaga ajratilgan; boshqaruv panelida grafik raqamlari ko'rinadi.\n"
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
