"""📈 Ketoshop o'sishi — yil boshidan beri necha karra, necha foiz.

Egasi, 2026-12-21: "Yil boshidan beri Ketoshop necha karra o'sdi, necha foizga o'sdi?"

Oyma-oy (Toshkent vaqti): tushum, buyurtmalar, xaridorlar, o'rtacha chek, yangi bot foydalanuvchilari.
Solishtirish — kunlik o'rtacha bilan, chunki joriy oy hali tugamagan:
  * yilning birinchi savdoli oyi  →  oxirgi 30 kun;
  * shu yilning birinchi savdoli oyi → joriy oy (shu kungacha).
Bekor qilingan va test buyurtmalar kirmaydi (database.SALE_SQL); ulgurji va qo'lda kiritilganlar kiradi.

/osish (adminlar) — istalgan payt. Deploydan keyin bir marta adminlarga (egasi so'radi).
"""
from __future__ import annotations

import asyncio
import calendar
import logging
from datetime import datetime, timedelta

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router()

TZ = 5
NOW_KEY = "growth-report-now-2026-12-21"
MONTHS = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr",
          "Oktabr", "Noyabr", "Dekabr"]


def _fmt(n: float) -> str:
    return f"{int(round(n)):,}".replace(",", " ")


def _growth(new: float, old: float) -> str:
    if not old:
        return "—"
    x = new / old
    pct = (x - 1) * 100
    return f"<b>{x:.1f} karra</b> ({'+' if pct >= 0 else ''}{pct:.0f}%)"


async def fetch(year: int) -> dict:
    sale = database.SALE_SQL
    async with database.pool.acquire() as conn:
        months = await conn.fetch(
            f"""SELECT date_trunc('month', created_at + interval '{TZ} hours')::date AS m,
                       COUNT(*) AS orders, COALESCE(SUM(total), 0) AS revenue,
                       COUNT(DISTINCT COALESCE(NULLIF(phone, ''), user_id::text)) AS buyers
                  FROM orders
                 WHERE {sale} AND COALESCE(source, '') <> 'test'
                   AND created_at + interval '{TZ} hours' >= make_date($1, 1, 1)
                 GROUP BY 1 ORDER BY 1""", year)
        users = await conn.fetch(
            f"""SELECT date_trunc('month', created_at + interval '{TZ} hours')::date AS m, COUNT(*) AS n
                  FROM users WHERE created_at + interval '{TZ} hours' >= make_date($1, 1, 1)
                 GROUP BY 1""", year)
        last30 = await conn.fetchrow(
            f"""SELECT COUNT(*) AS orders, COALESCE(SUM(total), 0) AS revenue,
                       COUNT(DISTINCT COALESCE(NULLIF(phone, ''), user_id::text)) AS buyers
                  FROM orders WHERE {sale} AND COALESCE(source, '') <> 'test'
                   AND created_at >= (now() at time zone 'utc') - interval '30 days'""")
    return {"months": [dict(r) for r in months], "users": {r["m"]: int(r["n"]) for r in users},
            "last30": dict(last30) if last30 else {}}


def text_for(data: dict, now_local: datetime) -> str:
    months = data["months"]
    if not months:
        return "📈 Bu yil hali savdo yo'q."
    users = data["users"]
    lines = [f"📈 <b>Ketoshop o'sishi — {now_local.year} yil boshidan</b>", ""]
    for r in months:
        m = r["m"]
        aov = float(r["revenue"]) / r["orders"] if r["orders"] else 0
        cur = (m.year, m.month) == (now_local.year, now_local.month)
        lines.append(f"<b>{MONTHS[m.month]}</b>{' (shu kungacha)' if cur else ''}: {_fmt(r['revenue'])} so'm · "
                     f"{r['orders']} buyurtma · {r['buyers']} xaridor · chek {_fmt(aov)}"
                     + (f" · +{users[m]} yangi foydalanuvchi" if users.get(m) else ""))

    first = months[0]
    fm = first["m"]
    f_days = calendar.monthrange(fm.year, fm.month)[1]
    if (fm.year, fm.month) == (now_local.year, now_local.month):
        return "\n".join(lines + ["", "Solishtirish uchun hali bitta oy bor."])
    f_rev, f_ord, f_buy = float(first["revenue"]) / f_days, first["orders"] / f_days, first["buyers"]

    last = months[-1]
    lm = last["m"]
    cur_days = now_local.day if (lm.year, lm.month) == (now_local.year, now_local.month) \
        else calendar.monthrange(lm.year, lm.month)[1]
    l30 = data["last30"]
    lines += ["", f"⚖️ <b>{MONTHS[fm.month]} bilan solishtirganda</b> (kunlik o'rtacha):"]
    if l30.get("orders"):
        lines.append(f"• Oxirgi 30 kun: tushum {_growth(float(l30['revenue']) / 30, f_rev)}, "
                     f"buyurtmalar {_growth(l30['orders'] / 30, f_ord)}, xaridorlar {_growth(l30['buyers'], f_buy)}")
        lines.append(f"  kuniga ~{_fmt(f_rev)} → ~{_fmt(float(l30['revenue']) / 30)} so'm; "
                     f"{f_ord:.1f} → {l30['orders'] / 30:.1f} buyurtma")
    lines.append(f"• {MONTHS[lm.month]}{' (shu kungacha)' if cur_days != calendar.monthrange(lm.year, lm.month)[1] else ''}: "
                 f"tushum {_growth(float(last['revenue']) / cur_days, f_rev)}, "
                 f"buyurtmalar {_growth(last['orders'] / cur_days, f_ord)}")
    total = sum(float(r["revenue"]) for r in months)
    lines += ["", f"💰 Yil boshidan jami: <b>{_fmt(total)} so'm</b>, {sum(r['orders'] for r in months)} buyurtma.",
              "<i>Bekor qilingan va test buyurtmalar kirmagan. Xaridorlar — oy ichidagi noyob mijozlar "
              "(30 kunda — 30 kun ichidagi).</i>"]
    if fm.month != 1:
        lines.append(f"<i>Bu yil savdo {MONTHS[fm.month]}dan boshlangan — solishtirish shu oydan.</i>")
    return "\n".join(lines)


async def build() -> str:
    now_local = datetime.utcnow() + timedelta(hours=TZ)
    return text_for(await fetch(now_local.year), now_local)


@router.message(Command("osish"))
async def cmd_osish(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer(await build(), parse_mode="HTML")


# Egasi, 2026-12-21 (hisobotni ko'rib): "bularni faqat Abdurrahman Aka va Nodirbekka jo'natgin".
# Ularning Telegram id si kodda yo'q — ismi bo'yicha topamiz: avval bot adminlari, keyin xodimlar
# guruhining adminlari. Topilmagan ism adminlarga aytiladi (taxmin bilan begona odamga yuborilmaydi).
PEOPLE_KEY = "growth-report-two-2026-12-21"
PEOPLE = {
    "Abdurrahman aka": ("abdurrahm", "abdurahm", "abdurraxm", "abduraxm", "абдуррахм", "абдурахм"),
    "Nodirbek": ("nodirbek", "нодирбек"),
}


def _who(first: str | None, last: str | None, username: str | None) -> str | None:
    name = " ".join(filter(None, (first, last, username))).casefold().replace("'", "").replace("ʻ", "")
    for label, keys in PEOPLE.items():
        if any(k in name for k in keys):
            return label
    return None


async def find_people(bot: Bot) -> dict[str, int]:
    found: dict[str, int] = {}
    for admin_id in ADMIN_IDS:
        try:
            chat = await bot.get_chat(admin_id)
        except Exception:
            continue
        label = _who(chat.first_name, chat.last_name, chat.username)
        if label and label not in found:
            found[label] = admin_id
    if len(found) < len(PEOPLE):
        try:
            from config import STOCK_GROUP_ID
            for m in await bot.get_chat_administrators(STOCK_GROUP_ID):
                if m.user.is_bot:
                    continue
                label = _who(m.user.first_name, m.user.last_name, m.user.username)
                if label and label not in found:
                    found[label] = m.user.id
        except Exception:
            logger.warning("staff group admins unavailable for growth report", exc_info=True)
    return found


async def send_to_people(bot: Bot) -> None:
    if not await database.claim_release_notes(PEOPLE_KEY):
        return
    text = await build()
    found = await find_people(bot)
    result = []
    for label in PEOPLE:
        uid = found.get(label)
        if not uid:
            result.append(f"⚠️ {label} — topilmadi (botga /start bosmagan yoki ismi boshqacha)")
            continue
        try:
            await bot.send_message(uid, text, parse_mode="HTML")
            result.append(f"✅ {label}")
        except Exception as exc:
            result.append(f"⚠️ {label} — yetmadi ({type(exc).__name__})")
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, "📈 O'sish hisoboti yuborildi:\n" + "\n".join(result),
                                   disable_notification=True)
        except Exception:
            pass


async def send_once(bot: Bot) -> None:
    await asyncio.sleep(90)
    try:
        if await database.claim_release_notes(NOW_KEY):      # already sent on 2026-12-21 → skipped
            text = await build()
            for admin_id in ADMIN_IDS:
                try:
                    await bot.send_message(admin_id, text, parse_mode="HTML", disable_notification=True)
                except Exception:
                    pass
    except Exception:
        logger.exception("growth report one-off failed")
    try:
        await send_to_people(bot)
    except Exception:
        logger.exception("growth report to two people failed")
