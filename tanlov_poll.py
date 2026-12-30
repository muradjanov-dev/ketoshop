"""
«Mijozlar eng ko'p tanlayotgan mahsulot» — juda qisqa post, katta raqam bilan, kanalda so'rovnoma (poll)
ko'rinishida (egasi, 2026-12-30: "aynan ma'lum bir mahsulotlarni mijozlar eng ko'p tanlayotganiga ham urg'u
berib juda qisqa postlar chiqar, katta raqamlar bilan va Siz ham Keto shopning bu mahsulotidan tatib
ko'rganmisiz deb savol qoldir" + "poll yasay olasanmi kanalda").

• Bitta xabar: savol — raqam + mahsulot + «Siz ham ... tatib ko'rganmisiz?», 4 ta javob, ostida
  «🛒 Buyurtma berish» tugmasi (do'kon).
• Raqam — butun vaqt davomidagi sotuv (dona) va buyurtmalar soni: katta va haqiqiy.
• Mahsulot — oxirgi 30 kunning TOP ro'yxatidan, navbat bilan (bir xil mahsulot ketma-ket emas).
• Kun — har 2 kunda (keto fakt kunlari), POST_HOUR da, navbat bilan (egasi, 2026-12-30: "2 kunda bir
  qiziqarli pollar tashlab tur real o'g'riqlardan kelib chiqib mijozlar faolligini oshirish uchun"):
  juft navbat — PAINS dagi real og'riq haqida poll, toq navbat — eng ko'p tanlangan mahsulot.
  Kanalda kuniga 3 ta post chegarasi (channel_cap): shu kuni faktning o'rnini poll oladi.
• Bir kunda bir marta (release_notes_sent dagi kalit).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from datetime import date, datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import database
from config import REQUIRED_CHANNEL_ID
from translit import lat_to_cyr

logger = logging.getLogger(__name__)

START = date(2026, 12, 30)        # keto fakt kuni (keto_fakt.START dan juft oraliq)
EVERY_DAYS = 2
POST_HOUR = 15                    # 16:00 faktdan oldin — shu kuni uchinchi o'rinni shu oladi
LAST_HOUR = 21
CHECK_EVERY = 600
KIND = "tanlov"
TOP = 8
QUESTION_MAX = 300

OPTIONS = ("😋 Ҳа, доим оламан", "🙂 Бир марта татиб кўрганман", "🛒 Ҳали йўқ — синаб кўраман",
           "🤔 Биринчи марта эшитяпман")


# Real og'riqlar — mijozlar botga, izohlarga va Direct'ga eng ko'p yozadigan qiyinchiliklar.
# (savol ≤ 300, javob ≤ 100 belgi; kirill — kanal tili)
PAINS = (
    ("🍬 Кетода энг қийини нима?", ("Ширинликдан воз кечиш", "Нонсиз яшаш", "Оила билан алоҳида овқат",
                                    "Меҳмонда, тўйда ўзини тутиш")),
    ("⚖️ Вазн бир жойда тўхтаб қолса, нима қиласиз?", ("Сабр қилиб давом этаман", "Овқатни қайта ҳисоблайман",
                                                     "Спорт қўшаман", "Таслим бўлиб қўяман 😅")),
    ("🍞 Нонни нима билан алмаштирасиз?", ("Бодом уни нони", "Зиғир уни нони", "Кепак нони",
                                          "Умуман емайман", "Ҳали алмаштиролмадим")),
    ("☕ Чой-кофега шакар ўрнига нима соласиз?", ("Стевия", "Эритрит", "Ҳеч нарса", "Ҳали шакар 🙈")),
    ("🤒 Кетонинг биринчи кунларида сизда нима бўлган?", ("Бош оғриғи", "Ҳолсизлик", "Ширинликка ўч",
                                                       "Ҳеч нарса, осон ўтди", "Ҳали бошламадим")),
    ("💸 Кетода энг кўп нимага пул кетади?", ("Гўшт, балиқ", "Ёнғоқлар", "Кето ун ва ширинликлар",
                                            "Сабзавотлар", "Ҳисоблаб кўрмаганман")),
    ("🍽 Оилангиз сиз билан бирга кето овқат ейдими?", ("Ҳа, ҳамма ейди", "Баъзилари", "Йўқ, алоҳида пишираман",
                                                      "Ёлғиз яшайман")),
    ("🌙 Кечқурун очлик тутса, нима ейсиз?", ("Ёнғоқ", "Тухум", "Пишлоқ", "Кето ширинлик", "Чидайман 💪")),
    ("🎉 Тўй ва меҳмондорчиликда кето қиласизми?", ("Ҳа, қатъий", "Озгина бузаман", "Ўша куни дам оламан",
                                                 "Борганим йўқ ҳали")),
    ("📖 Кето бошлашда сизга энг кўп нима етишмаган?", ("Оддий рецептлар", "Маҳсулотлар қаерда сотилиши",
                                                      "Тўғри маслаҳат", "Яқинларнинг қўллови")),
)


def kind_of(day: date) -> str:
    """'pain' yoki 'tanlov' — navbat bilan."""
    return "pain" if ((day - START).days // EVERY_DAYS) % 2 == 0 else "tanlov"


def pain_for(day: date) -> tuple[str, tuple[str, ...]]:
    n = (day - START).days // EVERY_DAYS // 2
    q, opts = PAINS[n % len(PAINS)]
    return f"{q}\n\nОвоз беринг — натижани биргаликда кўрамиз 👇", opts


def _now_tk() -> datetime:
    return datetime.now(timezone(timedelta(hours=5)))


def is_day(day: date) -> bool:
    return day >= START and (day - START).days % EVERY_DAYS == 0


def _big(n: float) -> str:
    return f"{int(round(n)):,}".replace(",", " ")


def question(name: str, packs: float, orders: int) -> str:
    """«🔥 1 240 та! ... » — raqam boshida, qisqa."""
    name = lat_to_cyr(" ".join(str(name).split()))
    if packs >= orders and packs >= 10:
        head = f"🔥 {_big(packs)} та! Мижозларимиз «{name}» ни энг кўп танлаяпти."
    else:
        head = f"🔥 {_big(orders)} та буюртмада «{name}» бор — мижозларимиз уни энг кўп танлаяпти."
    text = f"{head}\n\nСиз ҳам Keto shop'нинг бу маҳсулотидан татиб кўрганмисиз?"
    if len(text) > QUESTION_MAX:
        text = f"🔥 {_big(max(packs, orders))} та! Сиз ҳам Keto shop'нинг бу маҳсулотидан татиб кўрганмисиз?"
    return text


async def totals(product_ids: list[int]) -> dict[int, tuple[float, int]]:
    """Butun vaqt: mahsulot -> (sotilgan dona, buyurtmalar soni). Bekor qilingan, sovg'a/bonus, ichki
    test xaridlar hisobga kirmaydi (get_channel_bestsellers bilan bir xil qoida)."""
    want = set(product_ids)
    out: dict[int, list] = {}
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT items FROM orders WHERE {database.SALE_SQL}
                  AND (source IN ('manual', 'b2b') OR user_id <> ALL($1::bigint[]))""",
            database._activity_excluded_ids())
    for row in rows:
        raw = row["items"]
        items = json.loads(raw) if isinstance(raw, str) else raw
        seen = set()
        for item in items or []:
            if not isinstance(item, dict) or item.get("is_gift") or item.get("is_bonus"):
                continue
            try:
                pid, qty, price = int(item["product_id"]), float(item.get("quantity") or 0), float(item.get("price") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            if pid not in want or qty <= 0 or price <= 0 or not math.isfinite(qty):
                continue
            acc = out.setdefault(pid, [0.0, 0])
            acc[0] += qty
            if pid not in seen:
                acc[1] += 1
                seen.add(pid)
    return {pid: (v[0], v[1]) for pid, v in out.items()}


async def pick(day: date) -> dict | None:
    top = (await database.get_channel_bestsellers(limit=TOP))[:TOP]
    if not top:
        return None
    start = ((day - START).days // EVERY_DAYS // 2) % len(top)
    counts = await totals([p["id"] for p in top])
    for i in range(len(top)):
        p = top[(start + i) % len(top)]
        packs, orders = counts.get(p["id"], (0.0, 0))
        if orders >= 5:                              # kichik raqam — "katta raqam" emas, keyingisi
            return dict(p, packs=packs, orders=orders)
    return None


def keyboard() -> InlineKeyboardMarkup:
    from channel_link import SHOP_URL
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🛒 Буюртма бериш", url=SHOP_URL)]])


async def post(bot: Bot, day: date) -> bool:
    if kind_of(day) == "pain":
        q, opts = pain_for(day)
        markup = None
    else:
        product = await pick(day)
        if not product:
            return False
        q, opts = question(product["name"], product["packs"], product["orders"]), OPTIONS
        markup = keyboard()
    key = f"tanlov-poll:{day.isoformat()}"
    if not await database.claim_release_notes(key):
        return False
    import channel_cap
    if not await channel_cap.claim(KIND):
        await database.release_release_notes(key)
        return False
    try:
        await bot.send_poll(REQUIRED_CHANNEL_ID, q, list(opts), is_anonymous=True, reply_markup=markup)
    except (TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter):
        await database.release_release_notes(key)
        await channel_cap.release(KIND)
        logger.warning("Tanlov poll rejected; retry next tick (%s)", key, exc_info=True)
        return False
    except Exception:
        logger.exception("Tanlov poll delivery uncertain; claim retained (%s)", key)
        return False
    logger.info("Channel poll sent (%s)", key)
    return True


async def _tick(bot: Bot, now: datetime | None = None) -> bool:
    now = now or _now_tk()
    if not REQUIRED_CHANNEL_ID or not is_day(now.date()) or not POST_HOUR <= now.hour < LAST_HOUR:
        return False
    return await post(bot, now.date())


async def scheduler_loop(bot: Bot) -> None:
    logger.info("Tanlov poll scheduler: every %s days from %s, %02d:00", EVERY_DAYS, START, POST_HOUR)
    while True:
        try:
            await _tick(bot)
        except Exception:
            logger.exception("Tanlov poll scheduler failed")
        await asyncio.sleep(CHECK_EVERY)
