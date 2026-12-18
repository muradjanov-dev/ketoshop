"""
🧑‍🤝‍🧑 Portret kartasi — AI suhbatidan tashqarida, faqat tugmalar (egasi, 2026-12-18:
"mijoz portreti so'ralmayaptimi? yoki so'rash uchun yanada qulay bir yo'llarini o'ylab chiqish
kerakmi" → karta taklifi → "100 ta keto berilsin").

30-noyabrdan AI ism va yoshni so'ramaydi (suhbatni buzgan edi). Endi buyurtma yetkazilgach
(DELAY_H soatdan keyin, kunduzi) mijozga BIR MARTA bitta xabar keladi va o'sha xabarning o'zi
qadam-baqadam o'zgaradi:
  1) murojaat — «Nargiza opa» (Telegram ismidan) yoki «faqat «siz» deb»;
  2) yosh guruhi — 18–24 … 55+ (aniq yosh emas — so'rash yengil bo'lsin);
  3) maqsad — bir nechtasini belgilash, «Tayyor».
Har qadamda «O'tkazib yuborish». Kamida bitta javob bergan mijozga REWARD Keto (bir marta).
/malumotlarim da o'chirgan (opted_out) mijozga yuborilmaydi; to'liq portretlilarga ham.
"""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import customer_portrait as cp
import database
import name_gender

logger = logging.getLogger(__name__)
router = Router(name="portret_karta")

REWARD = 100
KIND = "portrait_card"
DELAY_H = 2
WINDOW_D = 7
HOURS = (10, 20)
CHECK_EVERY = 900
PER_TICK = 20
TZ = timedelta(hours=5)
AGE_GROUPS = ("18–24", "25–34", "35–44", "45–54", "55+")
GOAL_KEYS = ("keto", "ozish", "qandsiz", "pishiriq", "pp", "oila")


def sent_key(uid: int) -> str:
    return f"portret-karta:{uid}"


def paid_key(uid: int) -> str:
    return f"portret-karta-keto:{uid}"


def _cyr(text: str, lang: str) -> str:
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        return lat_to_cyr(text)
    return text


def t(uz: str, ru: str, lang: str) -> str:
    return ru if lang == "ru" else _cyr(uz, lang)


# ─────────────────────────────── murojaat ───────────────────────────────────

def address_option(full_name: str | None) -> tuple[str, str] | None:
    """(saqlanadigan ism, jins) — Telegram ismidan, jinsi ishonchli bo'lsa. Aks holda None."""
    first = name_gender.first_word(full_name)
    try:
        first = cp.clean_name(first)
    except cp.Invalid:
        return None
    gender, conf = name_gender.infer(first)
    if gender not in ("m", "f") or conf < 0.8:
        return None
    return first, gender


def honored(name: str, gender: str, lang: str) -> str:
    if lang == "ru":
        return name
    return f"{name} {'aka' if gender == 'm' else 'opa'}"


# ─────────────────────────────── qadamlar ───────────────────────────────────

def intro(lang: str) -> str:
    return t(f"🎁 <b>3 ta qisqa savol — {REWARD} Keto sovg'a</b>\n\nJavoblaringiz bilan sizga mosroq mahsulot va "
             f"retsept tavsiya qilamiz. Faqat tugmani bosasiz, yozish shart emas.",
             f"🎁 <b>3 коротких вопроса — {REWARD} Keto в подарок</b>\n\nПо ответам будем советовать более "
             f"подходящие продукты и рецепты. Только нажать кнопку — писать не нужно.", lang)


def _skip(step: str, lang: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=t("⏭ O'tkazib yuborish", "⏭ Пропустить", lang), callback_data=f"pk:skip:{step}")


def step_name(lang: str, option: tuple[str, str]) -> tuple[str, InlineKeyboardMarkup]:
    name, gender = option
    text = intro(lang) + "\n\n" + t("1️⃣ Sizga qanday murojaat qilaylik?", "1️⃣ Как к вам обращаться?", lang)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"✅ «{honored(name, gender, lang)}»", callback_data="pk:n:yes")],
        [InlineKeyboardButton(text=t("«Siz» deb, ismsiz", "Просто на «вы»", lang), callback_data="pk:n:no")],
        [_skip("n", lang)]])
    return text, kb


def step_age(lang: str, first: bool) -> tuple[str, InlineKeyboardMarkup]:
    q = t("2️⃣ Yoshingiz qaysi oraliqda?", "2️⃣ Сколько вам лет?", lang)
    text = (intro(lang) + "\n\n" + q) if first else q
    rows = [[InlineKeyboardButton(text=g, callback_data=f"pk:a:{i}") for i, g in enumerate(AGE_GROUPS)],
            [_skip("a", lang)]]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def step_goals(lang: str, chosen: set[str]) -> tuple[str, InlineKeyboardMarkup]:
    text = t("3️⃣ Nima uchun olasiz? Bir nechtasini belgilashingiz mumkin, keyin «Tayyor».",
             "3️⃣ Для чего покупаете? Можно отметить несколько, затем «Готово».", lang)
    rows, row = [], []
    for g in GOAL_KEYS:
        label = cp.goal_labels([g], "ru" if lang == "ru" else "uz")[0]
        label = _cyr(label, lang)
        row.append(InlineKeyboardButton(text=("✅ " if g in chosen else "") + label, callback_data=f"pk:g:{g}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text=t("✔️ Tayyor", "✔️ Готово", lang), callback_data="pk:g:done"),
                 _skip("g", lang)])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def chosen_goals(markup: InlineKeyboardMarkup | None) -> set[str]:
    out = set()
    for row in (markup.inline_keyboard if markup else []):
        for b in row:
            data = b.callback_data or ""
            if data.startswith("pk:g:") and b.text.startswith("✅ "):
                out.add(data.split(":")[2])
    return out


def finish_text(lang: str, paid: bool) -> str:
    if paid:
        return t(f"💚 Sizga rahmat! 🎁 <b>{REWARD} Keto</b> hisobingizga tushdi — keyingi buyurtmada "
                 f"chegirma sifatida ishlatsangiz bo'ladi (1 Keto = 1 so'm).\n\nNima saqlanganini ko'rish va "
                 f"o'chirish: /malumotlarim",
                 f"💚 Спасибо! 🎁 <b>{REWARD} Keto</b> уже на счёте — можно использовать как скидку в "
                 f"следующем заказе (1 Keto = 1 сум).\n\nПосмотреть и удалить данные: /malumotlarim", lang)
    return t("Xo'p, hech narsa saqlanmadi. Xaridingiz uchun rahmat! 💚",
             "Хорошо, ничего не сохранили. Спасибо за покупку! 💚", lang)


# ─────────────────────────────── saqlash ────────────────────────────────────

async def save_age_group(uid: int, group: str) -> bool:
    if group not in AGE_GROUPS:
        return False
    async with database.pool.acquire() as conn:
        await cp._ensure(conn)
        if await cp.is_opted_out(uid, conn):
            return False
        await conn.execute(
            "INSERT INTO customer_portrait (user_id, age_group, age_collected_at, updated_at) "
            "VALUES ($1, $2, NOW() AT TIME ZONE 'UTC', NOW() AT TIME ZONE 'UTC') "
            "ON CONFLICT (user_id) DO UPDATE SET age_group = EXCLUDED.age_group, "
            "age_collected_at = EXCLUDED.age_collected_at, updated_at = EXCLUDED.updated_at", uid, group)
    return True


async def pay(uid: int) -> bool:
    if not await database.claim_release_notes(paid_key(uid)):
        return False
    try:
        return await database.credit_keto(uid, None, REWARD, KIND, "Portret kartasi")
    except Exception:
        await database.release_release_notes(paid_key(uid))
        logger.exception("portrait card keto for %s failed", uid)
        return False


async def _answered(uid: int) -> bool:
    p = await cp.get(uid) or {}
    return bool(p.get("display_name") or p.get("age") is not None or p.get("age_group")
                or p.get("goals") or p.get("gender_source") == "stated")


# ─────────────────────────────── yuborish ───────────────────────────────────

async def first_step(uid: int, full_name: str | None, lang: str) -> tuple[str, InlineKeyboardMarkup]:
    p = await cp.get(uid) or {}
    option = None if p.get("display_name") else address_option(full_name)
    if option:
        return step_name(lang, option)
    if p.get("age") is None and not p.get("age_group"):
        return step_age(lang, True)
    text, kb = step_goals(lang, set())
    return intro(lang) + "\n\n" + text, kb


async def send_card(bot, uid: int, full_name: str | None) -> bool:
    lang = await database.get_user_language(uid) or "uz"
    text, kb = await first_step(uid, full_name, lang)
    try:
        await bot.send_message(uid, text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    except Exception:
        logger.info("portrait card to %s failed", uid, exc_info=True)
        return False


_DUE_SQL = """
    SELECT DISTINCT ON (o.user_id) o.user_id, u.full_name
    FROM orders o
    JOIN users u ON u.user_id = o.user_id
    LEFT JOIN customer_portrait p ON p.user_id = o.user_id
    WHERE o.status = 'delivered'
      AND o.delivered_at BETWEEN (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                             AND (NOW() AT TIME ZONE 'UTC') - make_interval(hours => $2)
      AND COALESCE(o.source, 'bot') NOT IN ('manual', 'b2b')
      AND o.user_id <> ALL($3::bigint[])
      AND p.opted_out_at IS NULL
      AND NOT (p.user_id IS NOT NULL AND (p.age IS NOT NULL OR p.age_group IS NOT NULL)
               AND cardinality(COALESCE(p.goals, '{}')) > 0)
      AND NOT EXISTS (SELECT 1 FROM release_notes_sent r WHERE r.key = 'portret-karta:' || o.user_id)
    ORDER BY o.user_id
    LIMIT $4
"""


async def due() -> list[dict]:
    async with database.pool.acquire() as conn:
        await cp._ensure(conn)
        rows = await conn.fetch(_DUE_SQL, WINDOW_D, DELAY_H, cp._excluded_ids(), PER_TICK)
    return [dict(r) for r in rows]


async def tick(bot) -> int:
    now = datetime.utcnow() + TZ
    if not HOURS[0] <= now.hour < HOURS[1]:
        return 0
    sent = 0
    for row in await due():
        uid = int(row["user_id"])
        if not await database.claim_release_notes(sent_key(uid)):
            continue
        if await send_card(bot, uid, row.get("full_name")):
            sent += 1
        await asyncio.sleep(0.1)
    return sent


async def scheduler_loop(bot) -> None:
    await asyncio.sleep(120)
    while True:
        try:
            await tick(bot)
        except Exception:
            logger.exception("portrait card tick failed")
        await asyncio.sleep(CHECK_EVERY)


# ─────────────────────────────── tugmalar ───────────────────────────────────

async def _show(cb: CallbackQuery, text: str, kb: InlineKeyboardMarkup | None) -> None:
    try:
        await cb.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except Exception:
        pass


async def _after(cb: CallbackQuery, step: str, lang: str) -> None:
    """Keyingi qadam yoki yakun."""
    uid = cb.from_user.id
    p = await cp.get(uid) or {}
    if step == "n" and p.get("age") is None and not p.get("age_group"):
        await _show(cb, *step_age(lang, False))
        return
    if step in ("n", "a") and not p.get("goals"):
        await _show(cb, *step_goals(lang, set()))
        return
    if not await _answered(uid):
        await _show(cb, finish_text(lang, False), None)
    elif await pay(uid):
        await _show(cb, finish_text(lang, True), None)
    else:  # Keto avval berilgan
        await _show(cb, t("💚 Sizga rahmat! Javoblaringiz saqlandi.", "💚 Спасибо! Ответы сохранены.", lang), None)


@router.callback_query(F.data.startswith("pk:"))
async def cb(cb: CallbackQuery):
    uid = cb.from_user.id
    lang = await database.get_user_language(uid) or "uz"
    parts = (cb.data or "").split(":")
    kind, val = (parts + ["", ""])[1:3]
    await cb.answer()
    if await cp.is_opted_out(uid):
        await _show(cb, finish_text(lang, False), None)
        return
    if kind == "skip":
        await _after(cb, val, lang)
        return
    if kind == "n":
        if val == "yes":
            option = address_option(cb.from_user.full_name)
            if option:
                try:
                    await cp.save(uid, name=option[0], stated_gender=option[1])
                except cp.Invalid:
                    pass
        await _after(cb, "n", lang)
        return
    if kind == "a":
        try:
            await save_age_group(uid, AGE_GROUPS[int(val)])
        except (ValueError, IndexError):
            pass
        await _after(cb, "a", lang)
        return
    if kind == "g":
        chosen = chosen_goals(cb.message.reply_markup if cb.message else None)
        if val == "done":
            if chosen:
                try:
                    await cp.save(uid, goals=sorted(chosen))
                except cp.Invalid:
                    pass
            await _after(cb, "g", lang)
            return
        if val in GOAL_KEYS:
            chosen ^= {val}
            text, kb = step_goals(lang, chosen)
            try:
                await cb.message.edit_reply_markup(reply_markup=kb)
            except Exception:
                pass


@router.message(Command("portret_karta"))
async def cmd_test(message: Message):
    """Admin: kartani o'ziga ko'rish (sinov)."""
    from handlers.admin import is_admin
    if message.chat.type != "private" or not is_admin(message.from_user.id):
        return
    await send_card(message.bot, message.from_user.id, message.from_user.full_name)

