"""🎙 ElevenLabs qoldig'i va sarfi (egasi, 2026-11-30: "biz qoldiq va budgetni
ham kuzatib borishimiz kerak api dan").

* subscription(): GET /v1/user/subscription — kredit (ishlatilgan/limit), qachon
  yangilanadi, keyingi to'lov. Kalitda «User: Read» ruxsati bo'lishi kerak.
* Obunasiz (pay as you go) hisobda qolgan pulni ElevenLabs API'si bermaydi —
  OpenAI dagidek: /ai_balans eleven 5, qoldiqni bot sarfdan o'zi hisoblaydi.
* book(): har bir eshitish ai_usage ga yoziladi (soatiga narx bo'yicha).
* check(): kredit 80% / 95%, qo'lda kiritilgan qoldiq ≤ $1 va 3 kun ichidagi
  to'lov — hamma adminlarga, har biri bir marta.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import aiohttp

import database

logger = logging.getLogger(__name__)

SUB_URL = "https://api.elevenlabs.io/v1/user/subscription"
MANAGE = "https://elevenlabs.io/app/subscription"
# elevenlabs.io/pricing/api (2026-11-30): Scribe soatiga $0.20, so'z ro'yxati (keyterms) +$0.05.
HOUR_USD, TERMS_HOUR_USD = 0.20, 0.05
# OpenAI zaxirasi — taxminan $0.006/daqiqa.
OPENAI_MINUTE_USD = 0.006
LEVELS = (95, 80)
PAY_DAYS = 3
LOW_USD = 1.0
FETCH_EVERY = 3600
BALANCE_KEY, BASE_KEY, ALERTED_KEY = "eleven_balance_usd", "eleven_balance_base", "eleven_balance_alerted"
CREDIT_ALERT_KEY, PAY_ALERT_KEY = "eleven_credit_alert", "eleven_pay_alert"

_cache: dict = {"at": 0.0, "sub": None, "error": ""}


class Unavailable(Exception):
    """Why the subscription could not be read (shown to the admin)."""


def cost(who: str, seconds: float, terms: bool = True) -> float:
    """Dollars for hearing this many seconds, at the API list price."""
    if who == "ElevenLabs":
        return seconds / 3600 * (HOUR_USD + (TERMS_HOUR_USD if terms else 0))
    return seconds / 60 * OPENAI_MINUTE_USD


async def cost_line(who: str, seconds: float, gpt: float | None = None) -> str:
    """«💸 Sarf: …» under a heard voice (admin only). gpt — None: no model was asked.
    who "matn" — a typed order (voice_order.TEXT_WHO): nothing was heard, GPT only."""
    typed = who == "matn"
    hear = 0.0 if typed else cost(who, seconds)
    total = hear + (gpt or 0)
    som = ""
    try:
        import targets
        rate, _ = await asyncio.wait_for(targets.current_usd_rate(), 3)
        som = f" (≈ {_num(round(total * rate))} so'm)" if rate else ""
    except Exception:
        logger.debug("USD rate unavailable for the cost line", exc_info=True)
    parts = ([] if typed else [f"eshitish ({who}) ${hear:.4f}"]) + ([f"GPT ${gpt:.4f}"] if gpt is not None else [])
    return f"💸 Sarf: {' + '.join(parts)}" + (f" = <b>${total:.4f}</b>" if len(parts) > 1 else "") + som


async def book(who: str, seconds: float, terms: bool) -> None:
    """One heard voice → today's AI usage. Never in the way of an order."""
    try:
        if who == "ElevenLabs":
            await database.record_ai_usage("scribe · ovozni eshitish", "elevenlabs", 0, 0, 0, cost(who, seconds, terms))
        else:
            await database.record_ai_usage("transcribe · ovozni eshitish", "openai", 0, 0, 0, cost(who, seconds, terms))
    except Exception:
        logger.debug("voice hearing cost not recorded", exc_info=True)


async def subscription(fresh: bool = False) -> dict | None:
    """The subscription object, None without a key. Unavailable otherwise. Cached for an hour."""
    import voice_order
    key = await voice_order.get_key()
    if not key:
        return None
    if not fresh and _cache["at"] and time.monotonic() - _cache["at"] < FETCH_EVERY:
        if _cache["error"]:
            raise Unavailable(_cache["error"])
        return _cache["sub"]
    error, sub = "", None
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async with session.get(SUB_URL, headers={"xi-api-key": key}) as resp:
                if resp.status == 200:
                    sub = await resp.json(content_type=None)
                elif resp.status in (401, 403):
                    error = ("kalitda qoldiqni o'qish ruxsati yo'q — elevenlabs.io → API Keys da shu kalitga "
                             "«User: Read» ruxsatini yoqing")
                else:
                    error = f"ElevenLabs javobi {resp.status}"
    except Exception as exc:
        error = f"ElevenLabs bilan bog'lanib bo'lmadi ({type(exc).__name__})"
    _cache.update(at=time.monotonic(), sub=sub, error=error)
    if error:
        raise Unavailable(error)
    return sub


def _num(v) -> str:
    return f"{int(v):,}".replace(",", " ")


def _day(unix) -> str:
    return (datetime.fromtimestamp(int(unix), timezone.utc) + timedelta(hours=5)).strftime("%d.%m")


def percent(sub: dict) -> float | None:
    limit = float(sub.get("character_limit") or 0)
    return float(sub.get("character_count") or 0) / limit * 100 if limit > 0 else None


def next_payment(sub: dict) -> tuple[float, int] | None:
    """(amount, unix time) of the coming payment; None — nothing will be charged."""
    inv = sub.get("next_invoice") or {}
    at, cents = int(inv.get("next_payment_attempt_unix") or 0), int(inv.get("amount_due_cents") or 0)
    if at <= 0 or cents <= 0 or (sub.get("pending_change") or {}).get("kind") == "cancellation":
        return None
    return cents / 100, at


def _money(amount: float, sub: dict) -> str:
    cur = str(sub.get("currency") or "usd").lower()
    return f"${amount:.2f}" if cur == "usd" else f"{amount:.2f} {cur.upper()}"


def sub_lines(sub: dict) -> list[str]:
    tier, used = str(sub.get("tier") or "?"), percent(sub)
    left = max(0, int(sub.get("character_limit") or 0) - int(sub.get("character_count") or 0))
    lines = [f"Tarif: <b>{tier}</b>"]
    if used is not None:
        mark = "⚠️ " if used >= LEVELS[-1] else ""
        line = f"Kredit: {mark}<b>{_num(left)}</b> qoldi ({_num(sub['character_limit'])} dan, {used:.0f}% ishlatildi)"
        reset = sub.get("next_character_count_reset_unix")
        lines.append(line + (f" · {_day(reset)} da yangilanadi" if reset else ""))
    over = (sub.get("current_overage") or {}).get("amount")
    try:
        if over and float(over) > 0:
            lines.append(f"Limitdan ortiq sarf: <b>{over}</b>")
    except ValueError:
        pass
    pay = next_payment(sub)
    if pay:
        lines.append(f"Keyingi to'lov: <b>{_money(pay[0], sub)}</b>, {_day(pay[1])}")
    elif (sub.get("pending_change") or {}).get("kind") == "cancellation":
        lines.append("Obuna bekor qilingan — pul yechilmaydi")
    if sub.get("has_open_invoices") and str(sub.get("status")) == "past_due":
        lines.append("⚠️ To'lov o'tmagan")
    return lines


async def spend_total() -> float:
    async with database.pool.acquire() as conn:
        return float(await conn.fetchval(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM ai_usage WHERE provider = 'elevenlabs'") or 0)


async def remaining(values: dict) -> float | None:
    """Pay as you go: the told balance minus the spend since. None — not told."""
    if not values.get(BALANCE_KEY):
        return None
    return float(values[BALANCE_KEY]) - (await spend_total() - float(values.get(BASE_KEY) or 0))


async def lines(values: dict, fresh: bool = False) -> list[str]:
    import voice_order
    if not await voice_order.get_key():
        return ["Kalit yo'q (/ovoz_kalit) — ovozni OpenAI eshitadi"]
    out: list[str] = []
    try:
        out += sub_lines(await subscription(fresh) or {})
    except Unavailable as exc:
        out.append(f"Qoldiq ko'rinmadi: {exc}")
    left = await remaining(values)
    if left is not None:
        out.append(f"To'ldirilgan puldan (taxminiy): {'⚠️ ' if left <= LOW_USD else ''}<b>${max(left, 0):.2f}</b> qoldi")
    return out


async def check(values: dict, notify, save) -> list[str]:
    """Sends what is due; returns the kinds sent. `notify(text)` → number reached."""
    sent: list[str] = []
    left = await remaining(values)
    if left is not None and left <= LOW_USD and values.get(ALERTED_KEY) != "1":
        if await notify(f"⚠️ <b>ElevenLabs puli tugayapti</b>\n\nTaxminan <b>${max(left, 0):.2f}</b> qoldi. Tugasa ovozli "
                        f"buyurtmani OpenAI eshitadi (o'zbekchani yomonroq).\n\n👉 To'ldirish: {MANAGE}\n"
                        "Keyin: <code>/ai_balans eleven SUMMA</code>"):
            await save(ALERTED_KEY, "1")
            sent.append("balance")
    try:
        sub = await subscription()
    except Unavailable:
        return sent
    if not sub:
        return sent
    used = percent(sub)
    level = next((x for x in LEVELS if used is not None and used >= x), 0)
    if level:
        period = str(sub.get("next_character_count_reset_unix") or "")
        was = (values.get(CREDIT_ALERT_KEY) or "").split(":")
        if was[0] != period or int(was[-1] or 0) < level:
            if await notify(f"⚠️ <b>ElevenLabs krediti {used:.0f}% ishlatildi</b>\n\n" + "\n".join(sub_lines(sub))
                            + "\n\nTugasa ovozli buyurtmani OpenAI eshitadi."):
                await save(CREDIT_ALERT_KEY, f"{period}:{level}")
                sent.append("credit")
    pay = next_payment(sub)
    if pay and 0 < pay[1] - time.time() <= PAY_DAYS * 86400 and values.get(PAY_ALERT_KEY) != str(pay[1]):
        if await notify(f"💸 <b>ElevenLabs {_day(pay[1])} da {_money(pay[0], sub)} yechadi</b>\n\n"
                        f"Obuna kerak bo'lmasa, undan oldin bekor qiling: {MANAGE}\n"
                        "Obunasiz ham ishlaydi: «pay as you go» (ishlatganingizcha to'lash)."):
            await save(PAY_ALERT_KEY, str(pay[1]))
            sent.append("payment")
    return sent
