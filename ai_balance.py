"""OpenAI balansi kamayganda adminlarga ogohlantirish (egasi, 2026-11-26 —
kredit tugab AI bir kun jim qoldi: "ai balansimizda $1 qolganda botdan hamma
adminlarga xabar ber, ai hisobini to'ldirish uchun").

OpenAI oddiy API kaliti bilan balansni ko'rsatmaydi. Shuning uchun:
* /ai_balans 20 — to'ldirgandan keyin balansni botga aytasiz. Bot o'sha
  paytdagi jami OpenAI sarfini (ai_usage, provider='openai') eslab qoladi va
  qoldiqni o'zi hisoblaydi: balans − shundan keyingi sarf.
* Har EVERY soniyada: qoldiq ≤ THRESHOLD bo'lsa — hamma adminlarga bitta
  xabar (yangi /ai_balans gacha qayta yubormaydi).
* Zaxira: OpenAI "kredit tugadi" (credit_balance_exhausted / insufficient_quota)
  qaytarsa — darhol adminlarga, ALERT_GAP da bir martadan ko'p emas.
  Taxmin adashsa ham (auto-recharge) — shu ishlaydi.

2026-11-30 (egasi: "biz qoldiq va budgetni ham kuzatib borishimiz kerak"):
* /ai_balans — bitta oyna: OpenAI, ElevenLabs (eleven_balance.py) va oylik budjet.
* /ai_balans budjet 30 (egasi) — oylik budjet; 80% va 100% da adminlarga xabar.
  Budjet faqat ogohlantiradi, AI'ni to'xtatmaydi.
"""
from __future__ import annotations

import asyncio
import logging
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
import eleven_balance

logger = logging.getLogger(__name__)
router = Router(name="ai_balance")

THRESHOLD = 1.0
EVERY = 600
ALERT_GAP = 3 * 3600
BALANCE_KEY, BASE_KEY, ALERTED_KEY = "balance_usd", "balance_base", "balance_alerted"
BILLING = "https://platform.openai.com/settings/organization/billing/overview"
EXHAUSTED_MARKS = ("credit_balance_exhausted", "insufficient_quota", "no credits remaining",
                   "exceeded your current quota")

_bot: dict = {"bot": None}
_last_exhausted = {"at": 0.0}
_last_eleven_gone = {"at": 0.0}
BUDGET_KEY, BUDGET_ALERT_KEY = "ai_budget_usd", "ai_budget_alert"
BUDGET_LEVELS = (100, 80)
BUDGET_PRESETS = (20, 30, 50, 100)
PACE_DAYS = 7
_tasks: set = set()


async def total_openai_spend() -> float:
    async with database.pool.acquire() as conn:
        return float(await conn.fetchval(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM ai_usage WHERE provider = 'openai'") or 0)


async def _values() -> dict:
    import ai_sales
    return await ai_sales._load_settings()


async def remaining() -> float | None:
    """Taxminiy qoldiq ($) yoki None — /ai_balans hali berilmagan."""
    values = await _values()
    if not values.get(BALANCE_KEY):
        return None
    balance = float(values[BALANCE_KEY])
    base = float(values.get(BASE_KEY) or 0)
    return balance - (await total_openai_spend() - base)


def low_text(left: float) -> str:
    return (f"⚠️ <b>AI balansi tugayapti</b>\n\n"
            f"OpenAI hisobida taxminan <b>${max(left, 0):.2f}</b> qoldi. Tugasa AI sotuvchi, sayt "
            f"yordamchisi, Instagram izoh va Direct javoblari to'xtaydi.\n\n"
            f"👉 To'ldirish: {BILLING}\n"
            f"To'ldirgach botga yozing: <code>/ai_balans SUMMA</code> (masalan <code>/ai_balans 20</code>)")


EXHAUSTED_TEXT = (f"🛑 <b>AI krediti tugadi</b> — OpenAI so'rovlarni rad etyapti.\n\n"
                  f"AI sotuvchi, sayt yordamchisi va Instagram javoblari hozir ishlamayapti "
                  f"(savollar adminlarga tushadi; AI qaytgach javobsizlariga o'zi javob beradi).\n\n"
                  f"👉 To'ldirish: {BILLING}\n"
                  f"Keyin: <code>/ai_balans SUMMA</code>")


async def notify_admins(text: str) -> int:
    bot = _bot["bot"]
    if bot is None:
        return 0
    from config import ADMIN_IDS
    n = 0
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode="HTML", disable_web_page_preview=True)
            n += 1
        except Exception as exc:
            logger.info("ai balance alert → %s failed: %s", admin_id, exc)
    return n


def is_exhausted(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(mark in text for mark in EXHAUSTED_MARKS)


def note_error(exc: BaseException) -> None:
    """AI chaqiruvi xatosi — kredit tugagan bo'lsa adminlarga (fonda, bloklamasdan)."""
    if not is_exhausted(exc):
        return
    now = time.monotonic()
    if _last_exhausted["at"] and now - _last_exhausted["at"] < ALERT_GAP:
        return
    _last_exhausted["at"] = now
    try:
        asyncio.get_running_loop().create_task(notify_admins(EXHAUSTED_TEXT))
    except RuntimeError:
        pass


def note_eleven_gone() -> None:
    """ElevenLabs refused for lack of credits — admins, at most once per ALERT_GAP."""
    now = time.monotonic()
    if _last_eleven_gone["at"] and now - _last_eleven_gone["at"] < ALERT_GAP:
        return
    _last_eleven_gone["at"] = now
    try:
        _later(notify_admins("🛑 <b>ElevenLabs krediti tugadi</b> — ovozli buyurtmani hozircha OpenAI eshityapti.\n\n"
                             f"👉 To'ldirish: {eleven_balance.MANAGE}"))
    except RuntimeError:
        pass


def _later(coro) -> None:
    try:
        task = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
        raise
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def book_later(model: str, usage, cost: float) -> None:
    """Books a call made by sync code (yurist) into ai_usage, in the background."""
    details = getattr(usage, "input_tokens_details", None)

    async def go():
        try:
            await database.record_ai_usage(model, "openai", int(getattr(usage, "input_tokens", 0) or 0),
                                           int(getattr(details, "cached_tokens", 0) or 0),
                                           int(getattr(usage, "output_tokens", 0) or 0), cost)
        except Exception:
            logger.debug("AI usage not recorded", exc_info=True)
    try:
        _later(go())
    except RuntimeError:
        pass


# ───────────────────────── oylik budjet ─────────────────────────

async def month_spend() -> dict:
    """{"openai": $, "elevenlabs": $, ...} since the 1st (Tashkent)."""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(f"""SELECT provider, SUM(cost_usd) AS usd FROM ai_usage
                                     WHERE day >= date_trunc('month', {database._AI_DAY})::date GROUP BY provider""")
    return {r["provider"]: float(r["usd"] or 0) for r in rows}


async def openai_pace() -> float:
    """Average OpenAI dollars a day over the last PACE_DAYS full days."""
    async with database.pool.acquire() as conn:
        return float(await conn.fetchval(
            f"""SELECT COALESCE(SUM(cost_usd), 0) FROM ai_usage WHERE provider = 'openai'
                   AND day >= {database._AI_DAY} - $1::int AND day < {database._AI_DAY}""", PACE_DAYS) or 0) / PACE_DAYS


def forecast(spent: float, day: int, days: int) -> float:
    return spent / max(1, day) * days


def _month_now() -> tuple[str, int, int]:
    import calendar
    import ai_sales
    now = ai_sales._now_tk()
    return now.strftime("%Y-%m"), now.day, calendar.monthrange(now.year, now.month)[1]


def budget_lines(budget: float, spent: float, day: int, days: int) -> list[str]:
    end = forecast(spent, day, days)
    tail = f" · shu tezlikda oy oxirigacha ≈ ${end:.2f}" if day >= 3 else ""
    if not budget:
        return [f"Oylik budjet qo'yilmagan · oy boshidan sarf <b>${spent:.2f}</b>{tail}"]
    used = spent / budget * 100
    mark = "🛑 " if used >= 100 else "⚠️ " if used >= 80 or (day >= 3 and end > budget) else ""
    return [f"{mark}Sarf <b>${spent:.2f}</b> / ${budget:g} ({used:.0f}%){tail}"]


async def check_budget() -> int:
    """The level just told to the admins (80 / 100), 0 — nothing to tell."""
    import ai_sales
    values = await _values()
    budget = float(values.get(BUDGET_KEY) or 0)
    if not budget:
        return 0
    month, day, days = _month_now()
    spent = sum((await month_spend()).values())
    level = next((x for x in BUDGET_LEVELS if spent >= budget * x / 100), 0)
    was_month, _, was = (values.get(BUDGET_ALERT_KEY) or "").partition(":")
    if not level or (was_month == month and int(was or 0) >= level):
        return 0
    head = "🛑 <b>AI oylik budjeti tugadi</b>" if level >= 100 else f"⚠️ <b>AI oylik budjetining {level}% i sarflandi</b>"
    if await notify_admins(head + "\n\n" + "\n".join(budget_lines(budget, spent, day, days))
                           + "\n\nAI ishlashda davom etadi. Batafsil: /ai_balans"):
        await ai_sales.set_setting(BUDGET_ALERT_KEY, f"{month}:{level}")
        return level
    return 0


async def check() -> str:
    """'none' | 'ok' | 'alerted' | 'already'."""
    import ai_sales
    left = await remaining()
    if left is None:
        return "none"
    if left > THRESHOLD:
        return "ok"
    if (await _values()).get(ALERTED_KEY) == "1":
        return "already"
    if await notify_admins(low_text(left)):
        await ai_sales.set_setting(ALERTED_KEY, "1")
    return "alerted"


async def loop(bot: Bot) -> None:
    _bot["bot"] = bot
    await asyncio.sleep(120)
    while True:
        for step in (check, check_eleven, check_budget):
            try:
                await step()
            except Exception:
                logger.warning("ai balance %s failed", step.__name__, exc_info=True)
        await asyncio.sleep(EVERY)


async def check_eleven() -> list[str]:
    import ai_sales
    return await eleven_balance.check(await _values(), notify_admins, ai_sales.set_setting)


async def status_line() -> str:
    try:
        left = await remaining()
    except Exception:
        return ""
    if left is None:
        return "Balans: noma'lum — to'ldirgach /ai_balans SUMMA"
    mark = "⚠️ " if left <= THRESHOLD else ""
    return f"Balans (taxminiy): {mark}<b>${max(left, 0):.2f}</b> · /ai_balans"


# ───────────────────────── /ai_balans oynasi ─────────────────────────

async def _money_blocks(fresh: bool = False) -> list[list[str]]:
    """OpenAI, ElevenLabs and the budget. A part that cannot be read never hides the others."""
    values = await _values()
    spend: dict = {}
    openai_part = ["🤖 <b>OpenAI</b>"]
    try:
        left, pace, spend = await remaining(), await openai_pace(), await month_spend()
        if left is None:
            openai_part.append("Qoldiq noma'lum — to'ldirgach <code>/ai_balans SUMMA</code>")
        else:
            days = f" — shu tezlikda ≈ {left / pace:.0f} kunga" if pace > 0.005 and left > 0 else ""
            openai_part.append(f"Qoldiq (taxminiy): {'⚠️ ' if left <= THRESHOLD else ''}<b>${max(left, 0):.2f}</b>{days}")
        openai_part.append(f"Kuniga o'rtacha ${pace:.2f} · oy boshidan ${spend.get('openai', 0):.2f}")
    except Exception:
        logger.warning("OpenAI balance could not be read", exc_info=True)
        openai_part.append("Hozir o'qib bo'lmadi")
    eleven_part = ["🎙 <b>ElevenLabs</b> (ovozni eshitish)"]
    try:
        eleven_part += await eleven_balance.lines(values, fresh)
        eleven_part.append(f"Eshitilgani oy boshidan ≈ ${spend.get('elevenlabs', 0):.2f} (API narxida)")
    except Exception:
        logger.warning("ElevenLabs balance could not be read", exc_info=True)
        eleven_part.append("Hozir o'qib bo'lmadi")
    _, day, days_in = _month_now()
    budget_part = ["🎯 <b>Oylik AI budjeti</b> (API sarfi, obuna puli kirmaydi)",
                   *budget_lines(float(values.get(BUDGET_KEY) or 0), sum(spend.values()), day, days_in)]
    return [openai_part, eleven_part, budget_part]


async def report_lines() -> str:
    """For the daily AI report; "" when nothing can be read."""
    try:
        return "\n\n".join("\n".join(b) for b in await _money_blocks())
    except Exception:
        logger.warning("AI balance lines unavailable", exc_info=True)
        return ""


async def panel(fresh: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    blocks = await _money_blocks(fresh)
    text = "💳 <b>AI qoldig'i va budjet</b>\n\n" + "\n\n".join("\n".join(b) for b in blocks) + (
        "\n\n<i>To'ldirgach yozing:</i>\n<code>/ai_balans 20</code> — OpenAI dagi «Credit balance»\n"
        "<code>/ai_balans eleven 5</code> — ElevenLabs ga obunasiz to'ldirilgan pul\n"
        "<code>/ai_balans budjet 30</code> — boshqa budjet\n\n"
        f"<i>Adminlarga xabar: OpenAI ${THRESHOLD:g}, ElevenLabs krediti 80% va 95%, to'lovdan {eleven_balance.PAY_DAYS} kun "
        "oldin, budjet 80% va 100%. Budjet AI'ni to'xtatmaydi.</i>")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎯 ${n}", callback_data=f"aibal:b:{n}") for n in BUDGET_PRESETS],
        [InlineKeyboardButton(text="🔄 Yangilash", callback_data="aibal:r"),
         InlineKeyboardButton(text="🎯 Budjetsiz", callback_data="aibal:b:0")]])
    return text, kb


async def set_budget(amount: float, by: int) -> None:
    import ai_sales
    await ai_sales.set_setting(BUDGET_KEY, f"{amount:g}", by)
    await ai_sales.set_setting(BUDGET_ALERT_KEY, "", by)


@router.callback_query(F.data.startswith("aibal:"))
async def on_button(cb: CallbackQuery):
    import ai_sales
    from config import ADMIN_IDS
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer()
        return
    parts = cb.data.split(":")
    if parts[1] == "b":
        if not ai_sales.is_owner(cb.from_user.id):
            await cb.answer(ai_sales.OWNER_DENIED, show_alert=True)
            return
        await set_budget(float(parts[2]), cb.from_user.id)
        await cb.answer(f"✅ Oylik budjet: ${parts[2]}" if parts[2] != "0" else "✅ Budjet olib tashlandi")
    else:
        await cb.answer("Yangilandi")
    text, kb = await panel(fresh=parts[1] == "r")
    try:
        await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        logger.debug("AI balance panel unchanged", exc_info=True)


@router.message(Command("ai_balans"))
async def cmd_balance(message: Message):
    import ai_sales
    from config import ADMIN_IDS
    if message.from_user.id not in ADMIN_IDS:
        return
    _bot["bot"] = _bot["bot"] or message.bot
    parts = (message.text or "").split()
    if len(parts) < 2:
        text, kb = await panel()
        await message.answer(text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
        return
    kind = parts[1].lower() if parts[1].lower() in ("eleven", "budjet") else ""
    try:
        amount = float((parts[2] if kind else parts[1]).replace(",", ".").lstrip("$"))
        if not 0 <= amount < 100_000:
            raise ValueError
    except (ValueError, IndexError):
        await message.answer("Summa noto'g'ri. Masalan: <code>/ai_balans 20</code>, <code>/ai_balans eleven 5</code> yoki "
                             "<code>/ai_balans budjet 30</code>", parse_mode="HTML")
        return
    if kind == "budjet":
        if not ai_sales.is_owner(message.from_user.id):
            await message.answer(ai_sales.OWNER_DENIED)
            return
        await set_budget(amount, message.from_user.id)
        await message.answer(f"✅ Oylik AI budjeti: <b>${amount:g}</b>. 80% va 100% da hamma adminlarga xabar boradi."
                             if amount else "✅ Budjet olib tashlandi.", parse_mode="HTML")
        return
    if kind == "eleven":
        base = await eleven_balance.spend_total()
        await ai_sales.set_setting(eleven_balance.BALANCE_KEY, f"{amount:.4f}", message.from_user.id)
        await ai_sales.set_setting(eleven_balance.BASE_KEY, f"{base:.6f}", message.from_user.id)
        await ai_sales.set_setting(eleven_balance.ALERTED_KEY, "0", message.from_user.id)
        _last_eleven_gone["at"] = 0.0
        await message.answer(f"✅ ElevenLabs qoldig'i saqlandi: <b>${amount:.2f}</b>.", parse_mode="HTML")
        return
    base = await total_openai_spend()
    await ai_sales.set_setting(BALANCE_KEY, f"{amount:.4f}", message.from_user.id)
    await ai_sales.set_setting(BASE_KEY, f"{base:.6f}", message.from_user.id)
    await ai_sales.set_setting(ALERTED_KEY, "0", message.from_user.id)
    _last_exhausted["at"] = 0.0
    await message.answer(f"✅ Balans saqlandi: <b>${amount:.2f}</b>. Qoldiq ${THRESHOLD:g} ga tushganda "
                         "hamma adminlarga xabar boradi.", parse_mode="HTML")
