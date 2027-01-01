"""
🧭 CustDev — mijozlar guruhlari bo'yicha «nega?» so'rovi (egasi, 2027-01-01: "mijozlar bilan cast-dev
o'tkazmoqchi bo'lgandik. Ya'ni botga ulanganligini xarid qilmagan, bir marta olgan, keyin xarid qilmagan
va doimiy xarid qiladigan va hokazo" · "ha, qur va matnlarni menga ko'rsat").

GURUHLAR (buyurtmalar butun vaqt bo'yicha; qo'lda/B2B va bekor qilinganlar hisobga kirmaydi):
  yangi     — botga ulangan (kamida NEW_MIN_DAYS kun oldin), hech buyurtma bermagan;
  bir_marta — bitta buyurtma, oxirgisiga ONCE_MIN_DAYS kundan ko'p bo'lgan;
  uzoq      — 2+ buyurtma, oxirgisiga LAPSED_DAYS kundan ko'p bo'lgan;
  doimiy    — 2+ buyurtma, oxirgisi LAPSED_DAYS ichida.
  Yaqinda birinchi marta olganlar so'ralmaydi (ikkinchi buyurtma oqimi ular bilan gaplashyapti).
  Adminlar, ichki akkauntlar, retention_optout va banned_users — hech qachon.

XABAR: bitta savol + tugmalar (javob variantlari) + «✍️ o'zim yozaman». Tugma bosilsa — rahmat va
«bir-ikki og'iz qo'shib yozsangiz» (doimiylarga: «eng ko'p nima yoqadi?»). REPLY_HOURS ichida yozilgan
matn (ko'pi bilan MAX_TEXTS ta) javob sifatida saqlanadi va adminlarga darhol boradi; xabar baribir AI
sotuvchiga ham o'tadi.

XAVFSIZLIK: APPROVED = False bo'lsa hech kimga yuborilmaydi — /custdev faqat adminga guruhlar sonini va
har guruh xabarining ko'rinishini (tugmalari bilan, javob yozilmaydi) ko'rsatadi. Egasi matnlarni
tasdiqlagach APPROVED = True. Bir foydalanuvchiga bir marta (custdev_sends, ROUND); SEND_FROM–SEND_UNTIL
Toshkent vaqtida. Yakuniy hisobot adminlarga 3- va 7-kuni bir martadan; /custdev — istalgan payt.
"""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router()

APPROVED = False                  # egasi matnlarni tasdiqlaguncha — hech kimga yuborilmaydi
ROUND = "2027-01"
NEW_MIN_DAYS = 3
ONCE_MIN_DAYS = 21
LAPSED_DAYS = 60
SEND_FROM, SEND_UNTIL = 10, 20
SEND_DELAY = 0.06
REPLY_HOURS = 72
MAX_TEXTS = 3
REPORT_DAYS = (3, 7)
CHECK_EVERY = 600
TZ = timedelta(hours=5)

SEGMENTS = ("yangi", "bir_marta", "uzoq", "doimiy")
LABEL = {"yangi": "🆕 Hech xarid qilmagan", "bir_marta": "1️⃣ Bir marta olib, qaytmagan",
         "uzoq": "💤 Uzoq vaqtdan beri olmayotgan", "doimiy": "⭐ Doimiy xaridor"}
_CODE = {"yangi": "y", "bir_marta": "b", "uzoq": "u", "doimiy": "d"}
_SEG = {v: k for k, v in _CODE.items()}

# (savol, [variantlar]) — oxirgi variant doim «o'zim yozaman».
TEXT = {
    "uz": {
        "yangi": ("Assalomu alaykum! 😊 Siz Keto shop botiga qo'shilgansiz, lekin hali buyurtma bermagansiz. "
                  "Bitta savolimiz bor: sizni nima to'xtatdi? Rostini aytsangiz, aynan shuni tuzatamiz 🙏",
                  ["💸 Narxlar qimmat tuyuldi", "🔍 Kerakli mahsulotni topmadim", "🚚 Yetkazib berish (muddat yoki narx)",
                   "🤔 Hali ketoni boshlamadim", "🙂 Shunchaki ko'rib chiqyapman", "✍️ Boshqa sabab — o'zim yozaman"]),
        "bir_marta": ("Assalomu alaykum! 😊 Bir marta bizdan xarid qilgandingiz — rahmat! Shundan keyin "
                      "qaytmaganingiz sababini bilmoqchimiz: nima yoqmadi yoki nima yetishmadi? "
                      "Javobingiz biz uchun juda muhim 🙏",
                      ["📦 Mahsulot ta'mi yoki sifati", "💸 Narx qimmat", "🚚 Yetkazib berish yoqmadi",
                       "🛒 Boshqa joydan olyapman", "⏸ Ketoni to'xtatdim", "🙂 Hammasi yaxshi, hali kerak bo'lmadi",
                       "✍️ Boshqa — o'zim yozaman"]),
        "uzoq": ("Assalomu alaykum! 😊 Anchadan beri ko'rinmay qoldingiz — sog'indik! Siz eski mijozimizsiz, "
                 "shuning uchun so'rayapmiz: nega xarid qilishni to'xtatdingiz? 🙏",
                 ["⏸ Ketoni tashladim yoki tanaffus", "🛒 Boshqa joydan olyapman", "💸 Narxlar oshdi",
                  "📦 Kerakli mahsulot yo'q bo'lib qoldi", "🚚 Yetkazib berish bilan muammo", "😕 Xizmat yoqmadi",
                  "✍️ Boshqa — o'zim yozaman"]),
        "doimiy": ("Assalomu alaykum! 😊 Siz doimiy mijozimizsiz — katta rahmat! Bitta savol: Keto shopda "
                   "nimani yaxshilashimiz kerak? 🙏",
                   ["➕ Mahsulot turini ko'paytirish", "🚚 Yetkazib berishni tezlashtirish", "💸 Narx va chegirmalar",
                    "🎁 Sovg'a va bonuslar", "✅ Hammasi zo'r, shunday qoling", "✍️ O'zim yozaman"]),
    },
    "ru": {
        "yangi": ("Здравствуйте! 😊 Вы подключились к боту Keto shop, но ещё ничего не заказали. Один вопрос: "
                  "что вас остановило? Если скажете честно, именно это мы и исправим 🙏",
                  ["💸 Показалось дорого", "🔍 Не нашёл нужный продукт", "🚚 Доставка (сроки или цена)",
                   "🤔 Ещё не начал кето", "🙂 Просто смотрю", "✍️ Другое — напишу сам"]),
        "bir_marta": ("Здравствуйте! 😊 Вы один раз покупали у нас — спасибо! Хотим понять, почему вы не "
                      "вернулись: что не понравилось или чего не хватило? Ваш ответ очень важен 🙏",
                      ["📦 Вкус или качество", "💸 Дорого", "🚚 Не понравилась доставка", "🛒 Покупаю в другом месте",
                       "⏸ Бросил кето", "🙂 Всё хорошо, просто пока не нужно", "✍️ Другое — напишу сам"]),
        "uzoq": ("Здравствуйте! 😊 Давно вас не было — соскучились! Вы наш давний клиент, поэтому спрашиваем: "
                 "почему вы перестали покупать? 🙏",
                 ["⏸ Бросил кето или перерыв", "🛒 Покупаю в другом месте", "💸 Цены выросли",
                  "📦 Нужного продукта не стало", "🚚 Проблемы с доставкой", "😕 Не понравился сервис",
                  "✍️ Другое — напишу сам"]),
        "doimiy": ("Здравствуйте! 😊 Вы наш постоянный клиент — большое спасибо! Один вопрос: что нам "
                   "улучшить в Keto shop? 🙏",
                   ["➕ Больше ассортимента", "🚚 Быстрее доставка", "💸 Цены и скидки", "🎁 Подарки и бонусы",
                    "✅ Всё отлично, так и оставайтесь", "✍️ Напишу сам"]),
    },
}

THANKS = {
    "uz": {"more": "Rahmat! 🙏 Bir-ikki og'iz qo'shib yozsangiz — nima bo'lgani, qaysi mahsulot — aynan shuni "
                   "yaxshilaymiz.",
           "own": "Rahmat! Shu yerga yozib qoldiring — hammasini o'qiymiz 🙏",
           "doimiy": "Rahmat! 🙏 Yana bitta savol: Keto shopda sizga eng ko'p nima yoqadi? Bir-ikki og'iz "
                     "yozsangiz, juda xursand bo'lamiz.",
           "done": "Javobingiz qabul qilingan, rahmat! 🙏"},
    "ru": {"more": "Спасибо! 🙏 Если добавите пару слов — что случилось, какой продукт — именно это и улучшим.",
           "own": "Спасибо! Напишите здесь — мы читаем каждое сообщение 🙏",
           "doimiy": "Спасибо! 🙏 И ещё вопрос: что вам больше всего нравится в Keto shop? Напишите пару слов — "
                     "нам будет очень приятно.",
           "done": "Ваш ответ уже принят, спасибо! 🙏"},
}


def _lang(lang: str | None) -> str:
    return lang if lang in ("uz", "ru", "uz_cyr") else "uz"


def _cyr(text: str, lang: str) -> str:
    if lang != "uz_cyr":
        return text
    from translit import lat_to_cyr
    return lat_to_cyr(text)


def question(segment: str, lang: str | None) -> tuple[str, list[str]]:
    lang = _lang(lang)
    q, opts = TEXT["ru" if lang == "ru" else "uz"][segment]
    return _cyr(q, lang), [_cyr(o, lang) for o in opts]


def thanks(kind: str, lang: str | None) -> str:
    lang = _lang(lang)
    return _cyr(THANKS["ru" if lang == "ru" else "uz"][kind], lang)


def keyboard(segment: str, lang: str | None, preview: bool = False) -> InlineKeyboardMarkup:
    _, opts = question(segment, lang)
    head = "cdp" if preview else "cd"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=o, callback_data=f"{head}:{_CODE[segment]}:{i}")] for i, o in enumerate(opts)])


def segment_of(orders: int, last_days: float | None, joined_days: float | None) -> str | None:
    """Bitta foydalanuvchi → guruh yoki None (so'ralmaydi)."""
    if orders <= 0:
        return "yangi" if joined_days is not None and joined_days >= NEW_MIN_DAYS else None
    if last_days is None:
        return None
    if orders == 1:
        return "bir_marta" if last_days >= ONCE_MIN_DAYS else None
    return "uzoq" if last_days >= LAPSED_DAYS else "doimiy"


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ


def _excluded() -> list[int]:
    return list(set(ADMIN_IDS) | set(database.LEADERBOARD_EXCLUDED_USER_IDS))


async def ensure_tables() -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS custdev_sends (
                round TEXT NOT NULL,
                user_id BIGINT NOT NULL,
                segment TEXT NOT NULL,
                sent_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                delivered BOOLEAN NOT NULL DEFAULT FALSE,
                PRIMARY KEY (round, user_id)
            )""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS custdev_answers (
                id SERIAL PRIMARY KEY,
                round TEXT NOT NULL,
                user_id BIGINT NOT NULL,
                segment TEXT NOT NULL,
                choice TEXT,
                text TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")


async def audience() -> dict[str, list[dict]]:
    """{guruh: [{user_id, language}]} — hozirgi holat bo'yicha."""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT u.user_id, u.language,
                       EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - u.created_at)) / 86400 AS joined_days,
                       COUNT(o.id) AS orders,
                       EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - MAX(o.created_at))) / 86400 AS last_days
                  FROM users u
                  LEFT JOIN orders o ON o.user_id = u.user_id AND o.status <> 'cancelled'
                                    AND {database._REAL_ORDER}
                 WHERE u.user_id <> ALL($1::bigint[])
                   AND NOT EXISTS (SELECT 1 FROM retention_optout r WHERE r.user_id = u.user_id)
                   AND NOT EXISTS (SELECT 1 FROM banned_users b WHERE b.user_id = u.user_id)
                 GROUP BY u.user_id, u.language, u.created_at""", _excluded())
    out: dict[str, list[dict]] = {s: [] for s in SEGMENTS}
    for r in rows:
        seg = segment_of(int(r["orders"] or 0),
                         float(r["last_days"]) if r["last_days"] is not None else None,
                         float(r["joined_days"]) if r["joined_days"] is not None else None)
        if seg:
            out[seg].append({"user_id": r["user_id"], "language": r["language"]})
    return out


async def _claim(uid: int, segment: str) -> bool:
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow("INSERT INTO custdev_sends (round, user_id, segment) VALUES ($1, $2, $3) "
                                  "ON CONFLICT DO NOTHING RETURNING user_id", ROUND, uid, segment)
    return row is not None


async def _delivered(uid: int) -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("UPDATE custdev_sends SET delivered = TRUE, sent_at = CURRENT_TIMESTAMP "
                           "WHERE round = $1 AND user_id = $2", ROUND, uid)


async def _send(bot: Bot, uid: int, segment: str, lang: str | None) -> bool:
    text, _ = question(segment, lang)
    for attempt in range(2):
        try:
            await bot.send_message(uid, html.escape(text, quote=False), parse_mode=ParseMode.HTML,
                                   reply_markup=keyboard(segment, lang))
            return True
        except TelegramRetryAfter as exc:
            if attempt:
                return False
            await asyncio.sleep(exc.retry_after + 1)
        except (TelegramForbiddenError, TelegramBadRequest):
            return False
        except Exception:
            logger.exception("custdev to %s failed", uid)
            return False
    return False


async def _remember(uid: int, segment: str) -> None:
    try:
        import ai_memory
        await ai_memory.remember(uid, "eslatma", "Biz botda CustDev savolini berdik: " + question(segment, "uz")[0]
                                 + " Javob yozsa: samimiy rahmat ayt, fikri jamoaga yetkazilganini ayt; "
                                   "bahslashma, sotishga shoshilma.")
    except Exception:
        logger.warning("custdev: memory not updated for %s", uid, exc_info=True)


async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        except Exception:
            pass


async def run_once(bot: Bot) -> dict | None:
    if not APPROVED:
        return None
    now = _now_tk()
    if not SEND_FROM <= now.hour < SEND_UNTIL:
        return None
    if not await database.claim_release_notes(f"custdev-{ROUND}"):
        return None
    groups = await audience()
    stats = {s: {"sent": 0, "failed": 0} for s in SEGMENTS}
    for seg in SEGMENTS:
        for person in groups[seg]:
            uid = person["user_id"]
            if _now_tk().hour >= SEND_UNTIL:          # kech bo'ldi — qolgani ertaga (claim qilinmagan)
                await database.release_release_notes(f"custdev-{ROUND}")
                return stats
            if not await _claim(uid, seg):
                continue
            if await _send(bot, uid, seg, person["language"]):
                await _delivered(uid)
                await _remember(uid, seg)
                stats[seg]["sent"] += 1
            else:
                stats[seg]["failed"] += 1
            await asyncio.sleep(SEND_DELAY)
    lines = [f"{LABEL[s]}: ✅ {stats[s]['sent']} · ⚠️ {stats[s]['failed']}" for s in SEGMENTS]
    await _notify_admins(bot, "🧭 <b>CustDev so'rovi yuborildi</b>\n\n" + "\n".join(lines)
                         + "\n\nYozma javoblar shu yerga darhol keladi. Natijalar: /custdev")
    logger.info("custdev %s: %s", ROUND, stats)
    return stats


# ───────────────────────── javoblar ─────────────────────────

async def _open_send(uid: int) -> dict | None:
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT segment, sent_at FROM custdev_sends WHERE round = $1 AND user_id = $2 AND delivered
                 AND sent_at >= CURRENT_TIMESTAMP - make_interval(hours => $3)""", ROUND, uid, REPLY_HOURS)
        if not row:
            return None
        n = await conn.fetchval("SELECT COUNT(*) FROM custdev_answers WHERE round = $1 AND user_id = $2 "
                                "AND text IS NOT NULL", ROUND, uid)
    return dict(row) if n < MAX_TEXTS else None


@router.callback_query(F.data.startswith("cd:") | F.data.startswith("cdp:"))
async def on_choice(cb: CallbackQuery):
    head, code, idx = (cb.data.split(":") + ["", ""])[:3]
    seg = _SEG.get(code)
    lang = await database.get_user_language(cb.from_user.id)
    if not seg or not idx.isdigit():
        await cb.answer()
        return
    _, opts = question(seg, "uz")
    i = int(idx)
    if i >= len(opts):
        await cb.answer()
        return
    own = i == len(opts) - 1
    reply = thanks("own" if own else ("doimiy" if seg == "doimiy" else "more"), lang)
    if head == "cdp":                                   # adminning ko'rinishi — hech narsa yozilmaydi
        await cb.answer("Ko'rinish: javob yozilmadi")
        await cb.message.answer(f"(ko'rinish) {reply}")
        return
    async with database.pool.acquire() as conn:
        sent = await conn.fetchval("SELECT segment FROM custdev_sends WHERE round = $1 AND user_id = $2",
                                   ROUND, cb.from_user.id)
        done = await conn.fetchval("SELECT 1 FROM custdev_answers WHERE round = $1 AND user_id = $2 "
                                   "AND choice IS NOT NULL", ROUND, cb.from_user.id)
        if sent and not done:
            await conn.execute("INSERT INTO custdev_answers (round, user_id, segment, choice) VALUES ($1, $2, $3, $4)",
                               ROUND, cb.from_user.id, sent, opts[i])
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await cb.message.answer(thanks("done", lang) if done else reply)


def _reply_text(message: Message) -> str:
    text = (message.text or message.caption or "").strip()
    return "" if not text or text.startswith("/") else text


async def record_reply(bot: Bot, message: Message) -> bool:
    uid = message.from_user.id
    text = _reply_text(message)
    if not text or uid in ADMIN_IDS:
        return False
    send = await _open_send(uid)
    if not send:
        return False
    async with database.pool.acquire() as conn:
        await conn.execute("INSERT INTO custdev_answers (round, user_id, segment, text) VALUES ($1, $2, $3, $4)",
                           ROUND, uid, send["segment"], text)
        choice = await conn.fetchval("SELECT choice FROM custdev_answers WHERE round = $1 AND user_id = $2 "
                                     "AND choice IS NOT NULL LIMIT 1", ROUND, uid)
    who = html.escape(message.from_user.full_name or "—")
    if message.from_user.username:
        who += f" (@{html.escape(message.from_user.username)})"
    await _notify_admins(bot, f"🧭 <b>CustDev</b> — {LABEL[send['segment']]}\n"
                              + (f"Tanlovi: {html.escape(choice)}\n" if choice else "")
                              + f"\n{html.escape(text[:3500])}\n\n👤 {who} · <code>{uid}</code>")
    return True


class ReplyMiddleware(BaseMiddleware):
    """dp.message outer: yozma javobni yozib qo'yadi va xabarni o'tkazib yuboradi (AI ham javob beradi)."""

    async def __call__(self, handler, event, data):
        if APPROVED and isinstance(event, Message) and event.chat is not None and event.chat.type == "private" \
                and event.from_user is not None and _reply_text(event) and database.pool is not None:
            try:
                await record_reply(data["bot"], event)
            except Exception:
                logger.exception("custdev: reply not recorded")
        return await handler(event, data)


# ───────────────────────── natijalar ─────────────────────────

async def results() -> dict:
    async with database.pool.acquire() as conn:
        sends = await conn.fetch("SELECT segment, COUNT(*) FILTER (WHERE delivered) AS d, COUNT(*) AS n "
                                 "FROM custdev_sends WHERE round = $1 GROUP BY segment", ROUND)
        people = await conn.fetch("SELECT segment, COUNT(DISTINCT user_id) AS n FROM custdev_answers "
                                  "WHERE round = $1 GROUP BY segment", ROUND)
        choices = await conn.fetch("SELECT segment, choice, COUNT(*) AS n FROM custdev_answers WHERE round = $1 "
                                   "AND choice IS NOT NULL GROUP BY segment, choice ORDER BY n DESC", ROUND)
        texts = await conn.fetch("SELECT segment, text FROM custdev_answers WHERE round = $1 AND text IS NOT NULL "
                                 "ORDER BY LENGTH(text) DESC LIMIT 40", ROUND)
    out = {s: {"delivered": 0, "answered": 0, "choices": [], "texts": []} for s in SEGMENTS}
    for r in sends:
        if r["segment"] in out:
            out[r["segment"]]["delivered"] = int(r["d"])
    for r in people:
        if r["segment"] in out:
            out[r["segment"]]["answered"] = int(r["n"])
    for r in choices:
        if r["segment"] in out:
            out[r["segment"]]["choices"].append((r["choice"], int(r["n"])))
    for r in texts:
        if r["segment"] in out and len(out[r["segment"]]["texts"]) < 3:
            out[r["segment"]]["texts"].append(r["text"])
    return out


def results_text(res: dict) -> str:
    lines = [f"🧭 <b>CustDev natijalari</b> ({ROUND})"]
    for s in SEGMENTS:
        r = res[s]
        lines += ["", f"<b>{LABEL[s]}</b> — yetdi {r['delivered']}, javob berdi {r['answered']}"]
        total = sum(n for _, n in r["choices"]) or 1
        for choice, n in r["choices"][:7]:
            lines.append(f"  • {html.escape(choice)} — {n} ({round(100 * n / total)}%)")
        for t in r["texts"]:
            lines.append(f"  💬 «{html.escape(t[:200])}»")
    return "\n".join(lines)


async def report_due(bot: Bot) -> None:
    async with database.pool.acquire() as conn:
        first = await conn.fetchval("SELECT MIN(sent_at) FROM custdev_sends WHERE round = $1 AND delivered", ROUND)
    if not first or not SEND_FROM <= _now_tk().hour < 21:
        return
    for day in REPORT_DAYS:
        if datetime.utcnow() - first >= timedelta(days=day) and \
                await database.claim_release_notes(f"custdev-{ROUND}-hisobot-{day}"):
            await _notify_admins(bot, f"📅 {day}-kun\n\n" + results_text(await results()))


@router.message(Command("custdev"))
async def cmd_custdev(message: Message):
    if message.chat.type != "private" or message.from_user.id not in ADMIN_IDS:
        return
    await ensure_tables()
    groups = await audience()
    head = "✅ Tasdiqlangan — yuborilmoqda/yuborilgan." if APPROVED else \
        "⏸ Hali tasdiqlanmagan — hech kimga yuborilmagan. Quyida har guruh xabarining ko'rinishi."
    counts = "\n".join(f"{LABEL[s]}: <b>{len(groups[s])}</b> kishi" for s in SEGMENTS)
    await message.answer(f"🧭 <b>CustDev</b>\n\n{head}\n\n{counts}", parse_mode=ParseMode.HTML)
    if APPROVED:
        await message.answer(results_text(await results()), parse_mode=ParseMode.HTML)
        return
    for s in SEGMENTS:
        text, _ = question(s, "uz")
        await message.answer(f"<i>{LABEL[s]}</i>\n\n{html.escape(text, quote=False)}", parse_mode=ParseMode.HTML,
                             reply_markup=keyboard(s, "uz", preview=True))


async def scheduler_loop(bot: Bot) -> None:
    try:
        await ensure_tables()
    except Exception:
        logger.exception("custdev: tables failed")
        return
    while True:
        try:
            if APPROVED:
                await run_once(bot)
                await report_due(bot)
        except Exception:
            logger.exception("custdev tick failed")
        await asyncio.sleep(CHECK_EVERY)
