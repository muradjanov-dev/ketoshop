"""📦 Oylik savat — progrev (isitish) xabarlari.

Egasi, 2026-12-16: "oylik savat yangiligini barcha foydalanuvchilarga och va
progrev qil, og'riqqa yechim qilib har 2 kunda 1 shu mavzuda turli
rakurslardan reklama qilib progrev qil".

Har foydalanuvchiga INTERVAL_DAYS kunda bitta xabar, har safar boshqa rakurs
(ANGLES: og'riq → oylik savat yechimi). Hammasi aytilgach (8 ta xabar ≈ 16 kun)
shu odamga bu mavzu tugaydi — cheksiz takrorlanmaydi.

Chegaralar:
• har xabar push_cap.claim(uid, "oylik_savat") dan o'tadi — kunlik/haftalik
  umumiy chegara buzilmaydi; o'rin bo'lmasa ertaga yana urinadi;
• faqat 10:00–20:00 (Toshkent);
• oylik savatga allaqachon yozilganlarga yuborilmaydi;
• «🔕 Kerak emas» bosgan yoki botni bloklagan odamga boshqa yuborilmaydi;
• admin: /progrev (holat), /progrev_off, /progrev_on, /progrev_test (hammasini o'ziga ko'rish).

Matnlar bosimsiz: «oxirgi imkoniyat», «shoshiling» kabi gaplar yo'q, faqat haqiqiy
shartlar (oylik_savat.py dagi MIN_SUM, GIFT_FROM, FREE_COURIER_SUM, TIERS bilan bir xil).
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

import database
import oylik_savat

logger = logging.getLogger(__name__)
router = Router(name="oylik_progrev")

TZ = timezone(timedelta(hours=5))
INTERVAL_DAYS = 2
SEND_FROM_HOUR = 10
SEND_TO_HOUR = 20
CHECK_EVERY = 15 * 60
SEND_DELAY = 0.06
KIND = "oylik_savat"
ENABLED_BY_ENV = os.getenv("OYLIK_PROGREV", "on").strip().lower() != "off"


def _som(v) -> str:
    return f"{int(v):,}".replace(",", " ")


def _facts() -> dict:
    top_sum, top_pct = max(oylik_savat.TIERS)
    return {"min": _som(oylik_savat.MIN_SUM), "free": _som(oylik_savat.FREE_COURIER_SUM),
            "gift": _som(oylik_savat.GIFT_FROM),
            "top": _som(top_sum), "pct": top_pct, "remind": oylik_savat.REMIND_DAYS_BEFORE}


# (kalit, {til: matn}) — tartib bilan yuboriladi.
ANGLES: tuple[tuple[str, dict[str, str]], ...] = (
    ("tugab_qoladi", {
        "uz": ("🫙 <b>Oy o'rtasida eritritol yoki un tugab qoldimi?</b>\n\n"
               "Shunda keto ham uziladi: do'kon qidirish, buyurtma, kutish…\n\n"
               "📦 <b>Oylik savat</b> aynan shu uchun: kerakli mahsulotlarni bir marta yig'asiz — "
               "har oy o'zingiz tanlagan kuni uyingizga keladi. Uyda zaxira tugamaydi."),
        "ru": ("🫙 <b>Эритрит или мука закончились посреди месяца?</b>\n\n"
               "И кето прерывается: искать магазин, заказывать, ждать…\n\n"
               "📦 <b>Ежемесячная корзина</b> как раз для этого: собираете нужные продукты один раз — "
               "каждый месяц в выбранный вами день они приезжают домой. Запас дома не заканчивается."),
    }),
    ("vaqt", {
        "uz": ("⏰ <b>Har oy bir xil ro'yxatni qaytadan yig'ish — vaqt.</b> Ba'zan esdan ham chiqadi.\n\n"
               "📦 Oylik savatda ro'yxat bir marta tuziladi. Kelish kunidan {remind} kun oldin "
               "eslatamiz — siz faqat «✅ Olib keling» ni bosasiz."),
        "ru": ("⏰ <b>Каждый месяц собирать один и тот же список — это время.</b> А иногда и забывается.\n\n"
               "📦 В ежемесячной корзине список составляется один раз. За {remind} дня до доставки "
               "напомним — вам остаётся нажать «✅ Привезите»."),
    }),
    ("pul", {
        "uz": ("💰 <b>Keto mahsulotlari arzon emas — bilamiz.</b>\n\n"
               "📦 Oylik savatda:\n"
               "• {gift} so'mdan — 🎁 sovg'a\n"
               "• {top} so'mdan — har oy <b>−{pct}%</b> chegirma\n"
               "• {free} so'mdan — Toshkent ichida yetkazish bepul\n\n"
               "Yiliga qancha tejashingizni savat sahifasi o'zi hisoblab ko'rsatadi."),
        "ru": ("💰 <b>Кето-продукты недешёвые — мы знаем.</b>\n\n"
               "📦 В ежемесячной корзине:\n"
               "• от {gift} сум — 🎁 подарок\n"
               "• от {top} сум — каждый месяц скидка <b>−{pct}%</b>\n"
               "• от {free} сум — бесплатная доставка по Ташкенту\n\n"
               "Сколько вы сэкономите за год, страница корзины посчитает сама."),
    }),
    ("nazorat", {
        "uz": ("🤝 <b>«Obuna» so'zidan cho'chiysizmi?</b> Bizda hech narsa o'zi yechilmaydi "
               "va o'zi jo'natilmaydi.\n\n"
               "• Har oy kelishidan oldin so'raymiz\n"
               "• «⏭ Bu oy kerak emas» — bir oyni o'tkazib yuborasiz\n"
               "• «⏸ To'xtatish» — istalgan payt\n"
               "• Tarkibni xohlagan oyingiz o'zgartirasiz"),
        "ru": ("🤝 <b>Пугает слово «подписка»?</b> У нас ничего не списывается и не отправляется "
               "само.\n\n"
               "• Каждый месяц спрашиваем перед доставкой\n"
               "• «⏭ В этом месяце не нужно» — пропускаете месяц\n"
               "• «⏸ Остановить» — в любой момент\n"
               "• Состав можно менять когда угодно"),
    }),
    ("muntazamlik", {
        "uz": ("🥑 <b>Keto natijasi muntazamlikka bog'liq.</b>\n\n"
               "Uyda kerakli mahsulot bo'lsa, «bugun bir marta mumkin» degan vasvasa kamroq bo'ladi.\n\n"
               "📦 Oylik savat uydagi keto zaxirangizni doim to'liq saqlaydi — siz faqat "
               "ovqatlanishingizga e'tibor berasiz."),
        "ru": ("🥑 <b>Результат кето зависит от регулярности.</b>\n\n"
               "Когда нужные продукты дома, соблазна «сегодня можно разок» меньше.\n\n"
               "📦 Ежемесячная корзина держит ваш кето-запас всегда полным — а вы думаете "
               "только о питании."),
    }),
    ("tanlash", {
        "uz": ("🤔 <b>Nimani olishni bilmayapsizmi?</b>\n\n"
               "Savat sahifasida tayyor <b>«Standart»</b> to'plam bor — eng ko'p olinadigan mahsulotlar. "
               "1 daqiqada tanlaysiz, keyin keraklisini qo'shasiz yoki olib tashlaysiz.\n\n"
               "Savat {min} so'mdan boshlanadi."),
        "ru": ("🤔 <b>Не знаете, что выбрать?</b>\n\n"
               "На странице корзины есть готовый набор <b>«Стандарт»</b> — самые популярные продукты. "
               "Выбираете за 1 минуту, потом добавляете или убираете что нужно.\n\n"
               "Корзина — от {min} сум."),
    }),
    ("sovga", {
        "uz": ("🎁 <b>Sovg'alar ham avvalgidek.</b>\n\n"
               "Oylik savat {gift} so'mdan bo'lsa, botdagi amaldagi sovg'a buyurtmangizga "
               "qo'shiladi. 1 000 000 so'mdan esa chegirma ham, sovg'a ham, Toshkent ichida "
               "bepul yetkazish ham — birga."),
        "ru": ("🎁 <b>Подарки — как и раньше.</b>\n\n"
               "Если ежемесячная корзина от {gift} сум, действующий подарок бота добавляется "
               "к заказу. А от 1 000 000 сум — и скидка, и подарок, и бесплатная доставка "
               "по Ташкенту вместе."),
    }),
    ("oldindan", {
        "uz": ("💳 <b>Keyingi oyni hozirdan hal qilib qo'ymoqchimisiz?</b>\n\n"
               "Oylik savatda keyingi oy savatini oldindan rasmiylashtirib, kartaga to'lab qo'ysangiz "
               "bo'ladi — «💳 Keyingisini oldindan to'lash». Kelish kuni hech narsani o'ylamaysiz, "
               "savat o'zi keladi."),
        "ru": ("💳 <b>Хотите закрыть следующий месяц уже сейчас?</b>\n\n"
               "Корзину следующего месяца можно оформить заранее и оплатить картой — "
               "«💳 Оплатить следующую заранее». В день доставки ни о чём не думаете, "
               "корзина приедет сама."),
    }),
)

FOOTER = {
    "uz": "\n\n👇 Savatni yig'ish — 1 daqiqa. Buyurtma o'zi berilmaydi.",
    "ru": "\n\n👇 Собрать корзину — 1 минута. Заказ сам не оформляется.",
}
BTN_OPEN = {"uz": "📦 Oylik savatni yig'ish", "ru": "📦 Собрать корзину"}
BTN_STOP = {"uz": "🔕 Bu mavzu kerak emas", "ru": "🔕 Эта тема не нужна"}
STOPPED = {"uz": "🔕 Yaxshi, oylik savat haqida boshqa yozmaymiz. Kerak bo'lsa: /oylik_savat",
           "ru": "🔕 Хорошо, больше не пишем про ежемесячную корзину. Если понадобится: /oylik_savat"}


def _lang(lang: str | None) -> str:
    return "ru" if lang == "ru" else "uz"


def message_for(step: int, lang: str | None) -> tuple[str, InlineKeyboardMarkup] | None:
    """step-chi rakurs matni va tugmalari; rakurslar tugagan bo'lsa None."""
    if step < 0 or step >= len(ANGLES):
        return None
    lg = _lang(lang)
    text = ANGLES[step][1][lg].format(**_facts()) + FOOTER[lg]
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    rows = []
    url = oylik_savat.page_url()
    if url:
        rows.append([InlineKeyboardButton(text=BTN_OPEN[lg], web_app=WebAppInfo(url=url))])
    else:
        rows.append([InlineKeyboardButton(text=BTN_OPEN[lg], callback_data="oprog:card")])
    rows.append([InlineKeyboardButton(text=BTN_STOP[lg], callback_data="oprog:stop")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


# ───────────────────────── baza ─────────────────────────

async def _ensure(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS oylik_progrev (
            user_id BIGINT PRIMARY KEY,
            step INT NOT NULL DEFAULT 0,
            last_sent TIMESTAMP,
            last_try DATE,
            stopped BOOLEAN NOT NULL DEFAULT FALSE
        )""")
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS oylik_progrev_state (
            id INT PRIMARY KEY DEFAULT 1,
            enabled BOOLEAN NOT NULL DEFAULT TRUE
        )""")


async def is_enabled() -> bool:
    if not ENABLED_BY_ENV or database.pool is None:
        return False
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        row = await conn.fetchrow("SELECT enabled FROM oylik_progrev_state WHERE id = 1")
    return True if row is None else bool(row["enabled"])


async def set_enabled(on: bool) -> None:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        await conn.execute("""INSERT INTO oylik_progrev_state (id, enabled) VALUES (1, $1)
                              ON CONFLICT (id) DO UPDATE SET enabled = EXCLUDED.enabled""", on)


async def stop_user(user_id: int) -> None:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        await conn.execute("""INSERT INTO oylik_progrev (user_id, stopped) VALUES ($1, TRUE)
                              ON CONFLICT (user_id) DO UPDATE SET stopped = TRUE""", user_id)


def is_due(row: dict | None, now_utc: datetime, today: "datetime.date") -> bool:
    """Bu odamga hozir navbatdagi xabar kerakmi (sof funksiya — testlar uchun)."""
    if row is None:
        return True
    if row.get("stopped") or int(row.get("step") or 0) >= len(ANGLES):
        return False
    if row.get("last_try") == today:
        return False          # bugun allaqachon urinildi (chegara to'lgan bo'lsa ertaga)
    last = row.get("last_sent")
    return last is None or now_utc - last >= timedelta(days=INTERVAL_DAYS) - timedelta(hours=2)


async def _audience(now_utc: datetime, today) -> list[tuple[int, int]]:
    """[(user_id, step)] — bugun navbati kelganlar; obunachilar chiqarib tashlanadi."""
    user_ids = await database.get_all_user_ids()
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        await oylik_savat._ensure(conn)
        rows = {r["user_id"]: dict(r) for r in await conn.fetch("SELECT * FROM oylik_progrev")}
        subs = {r["user_id"] for r in await conn.fetch("SELECT user_id FROM oylik_savat")}
    out = []
    for uid in user_ids:
        if uid in subs:
            continue
        row = rows.get(uid)
        if is_due(row, now_utc, today):
            out.append((uid, int((row or {}).get("step") or 0)))
    return out


async def _record(uid: int, *, sent: bool, today, stopped: bool = False) -> None:
    async with database.pool.acquire() as conn:
        if sent:
            await conn.execute("""
                INSERT INTO oylik_progrev (user_id, step, last_sent, last_try) VALUES ($1, 1, NOW() AT TIME ZONE 'UTC', $2)
                ON CONFLICT (user_id) DO UPDATE SET step = oylik_progrev.step + 1,
                    last_sent = NOW() AT TIME ZONE 'UTC', last_try = $2""", uid, today)
        else:
            await conn.execute("""
                INSERT INTO oylik_progrev (user_id, last_try, stopped) VALUES ($1, $2, $3)
                ON CONFLICT (user_id) DO UPDATE SET last_try = $2,
                    stopped = oylik_progrev.stopped OR $3""", uid, today, stopped)


# ───────────────────────── yuborish ─────────────────────────

async def tick(bot) -> tuple[int, int, int]:
    """(yuborildi, yetmadi, chegara sababli o'tkazildi)."""
    now = datetime.now(TZ)
    if not (SEND_FROM_HOUR <= now.hour < SEND_TO_HOUR) or not await is_enabled():
        return 0, 0, 0
    import push_cap
    today = now.date()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    audience = await _audience(now_utc, today)
    if not audience:
        return 0, 0, 0
    langs = await database.get_user_languages([u for u, _ in audience])
    sent = failed = skipped = 0
    for uid, step in audience:
        msg = message_for(step, langs.get(uid, "uz"))
        if msg is None:
            continue
        try:
            if not await push_cap.claim(uid, KIND):
                skipped += 1
                await _record(uid, sent=False, today=today)
                continue
            text, kb = msg
            try:
                await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb,
                                       disable_web_page_preview=True)
            except TelegramRetryAfter as exc:
                await asyncio.sleep(exc.retry_after + 1)
                await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb,
                                       disable_web_page_preview=True)
            await _record(uid, sent=True, today=today)
            sent += 1
        except (TelegramForbiddenError, TelegramBadRequest):
            failed += 1
            await _record(uid, sent=False, today=today, stopped=True)   # bloklagan / bot ochilmagan
        except Exception:
            logger.exception("Oylik progrev to %s failed", uid)
            failed += 1
            try:
                await _record(uid, sent=False, today=today)
            except Exception:
                pass
        await asyncio.sleep(SEND_DELAY)
    if sent or failed:
        logger.info("Oylik progrev: %d sent, %d failed, %d capped", sent, failed, skipped)
    return sent, failed, skipped


async def scheduler_loop(bot) -> None:
    await asyncio.sleep(120)
    while True:
        try:
            await tick(bot)
        except Exception:
            logger.exception("Oylik progrev tick failed")
        await asyncio.sleep(CHECK_EVERY)


# ───────────────────────── tugmalar va admin ─────────────────────────

@router.callback_query(F.data.startswith("oprog:"))
async def cb_progrev(cb: CallbackQuery):
    action = cb.data.split(":", 1)[1]
    lang = await database.get_user_language(cb.from_user.id) or "uz"
    if action == "stop":
        await stop_user(cb.from_user.id)
        await cb.answer()
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await cb.message.answer(STOPPED[_lang(lang)])
        return
    await cb.answer()
    await oylik_savat.send_card(cb.bot, cb.from_user.id, lang)


def _is_admin(message: Message) -> bool:
    from config import ADMIN_IDS
    return message.from_user is not None and message.from_user.id in ADMIN_IDS


async def status_text() -> str:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        st = await conn.fetchrow("""
            SELECT COUNT(*) FILTER (WHERE step > 0) AS reached,
                   COALESCE(SUM(step), 0) AS sent,
                   COUNT(*) FILTER (WHERE stopped) AS stopped,
                   COUNT(*) FILTER (WHERE step >= $1) AS finished
              FROM oylik_progrev""", len(ANGLES))
        await oylik_savat._ensure(conn)
        subs = await conn.fetchval("SELECT COUNT(*) FROM oylik_savat")
    state = "✅ yoqilgan" if await is_enabled() else "⏸ o'chirilgan"
    return (f"📦 <b>Oylik savat progrevi</b> — {state}\n\n"
            f"Har {INTERVAL_DAYS} kunda 1 xabar, {len(ANGLES)} ta rakurs, {SEND_FROM_HOUR}:00–{SEND_TO_HOUR}:00\n"
            f"Jami yuborilgan: <b>{st['sent']}</b> · odam: {st['reached']}\n"
            f"Hammasini olgan: {st['finished']} · to'xtatgan/bloklagan: {st['stopped']}\n"
            f"Oylik savatga yozilganlar: <b>{subs}</b>\n"
            f"{_channel_line()}\n\n"
            "/progrev_off — to'xtatish · /progrev_on — yoqish · /progrev_test — matnlarni ko'rish")


def _channel_line() -> str:
    """Kanaldagi progrev (oylik_kanal.py) jadvali."""
    try:
        import oylik_kanal as k
        last = k.START + timedelta(days=k.INTERVAL_DAYS * (len(k.posts()) - 1))
        return (f"📣 Kanalda: har {k.INTERVAL_DAYS} kunda 1 post, {len(k.posts())} ta, "
                f"{k.START:%d.%m} – {last:%d.%m}, {k.POST_HOURS[0]}:00–{k.POST_HOURS[1]}:00")
    except Exception:
        return ""


@router.message(Command("progrev"))
async def cmd_status(message: Message):
    if not _is_admin(message):
        return
    await message.answer(await status_text(), parse_mode="HTML")


@router.message(Command("progrev_off", "progrev_on"))
async def cmd_toggle(message: Message):
    if not _is_admin(message):
        return
    on = message.text.split()[0].lstrip("/").split("@")[0] == "progrev_on"
    await set_enabled(on)
    await message.answer("✅ Progrev yoqildi." if on else "⏸ Progrev to'xtatildi — hech kimga yuborilmaydi.")


@router.message(Command("progrev_test"))
async def cmd_test(message: Message):
    """Admin hamma rakursni o'ziga ko'radi; hisobga yozilmaydi."""
    if not _is_admin(message):
        return
    lang = await database.get_user_language(message.from_user.id) or "uz"
    for step in range(len(ANGLES)):
        text, kb = message_for(step, lang)
        await message.answer(f"<i>{step + 1}/{len(ANGLES)} · {ANGLES[step][0]}</i>\n\n{text}",
                             parse_mode="HTML", reply_markup=kb)
        await asyncio.sleep(0.3)
