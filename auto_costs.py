"""🤖📣 Sun'iy intellekt va target reklama sarfi — «Chiqimlar»ga avtomatik (egasi, 2026-12-11: "suniy intellekt va
target to'lovlarini ham xarajatlarga qo'shgin").

Har tugagan kun (Toshkent) uchun bittadan qator, kuryer/sovg'a kabi avtomatik (qo'lda tahrirlanmaydi):
  🤖 Sun'iy intellekt — ai_usage.cost_usd yig'indisi (OpenAI, ElevenLabs, Gemini — bot, sayt, Direct, izohlar,
     ovozli buyurtma, prognoz xulosasi...), auto_key 'ai:YYYY-MM-DD'
  📣 Target reklama  — meta_insights_daily.spend_usd (Meta reklama kabineti, forecast_data.fetch_meta_daily har kuni
     07:00 da oxirgi 3 kunni qayta oladi), auto_key 'target:YYYY-MM-DD'
Dollar → so'm Markaziy bank kursi bilan (targets.current_usd_rate). Qator o'sha kun oxiriga yoziladi, shuning uchun
oy/hafta hisobotida o'z kunida turadi. Oxirgi RECHECK_DAYS kun har soatda qayta tekshiriladi (Meta sarfni kech
aniqlaydi); undan eskisi faqat yo'q bo'lsa yoziladi. START dan oldingi kunlar yozilmaydi.
Bugungi (tugamagan) kun yozilmaydi — ertasiga to'liq summa bilan tushadi.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone

import database

logger = logging.getLogger(__name__)

START = date(2026, 12, 1)       # shu oydan boshlab (oy hisoboti to'liq bo'lsin)
RECHECK_DAYS = 4
TK = timedelta(hours=5)
PROVIDERS = {"openai": "OpenAI", "elevenlabs": "ElevenLabs", "gemini": "Gemini", "anthropic": "Anthropic"}


def _today() -> date:
    return (datetime.now(timezone.utc) + TK).date()


def day_end_utc(d: date) -> datetime:
    """Toshkent kunining oxiri (23:59:59) — UTC, tz'siz (expenses.created_at shunday)."""
    return datetime(d.year, d.month, d.day, 23, 59, 59) - TK


def _usd(v: float) -> str:
    return f"${v:,.2f}"


def _som(v: float) -> str:
    return f"{round(v):,}".replace(",", " ")


def ai_name(d: date, usd: float, providers: list[str], rate: float) -> str:
    who = ", ".join(PROVIDERS.get(p, p) for p in providers) or "AI"
    return f"🤖 Sun'iy intellekt {d:%d.%m}: {who} — {_usd(usd)} × {_som(rate)}"


def target_name(d: date, usd: float, rate: float) -> str:
    return f"📣 Target reklama {d:%d.%m}: Meta (Facebook/Instagram) — {_usd(usd)} × {_som(rate)}"


def plan(today: date, ai_rows: dict, meta_rows: dict, rate: float, start: date = START) -> list[dict]:
    """Toza hisob: kun → yoziladigan qatorlar. ai_rows: {day: (usd, [provayder])}, meta_rows: {day: usd}."""
    out = []
    last = today - timedelta(days=1)
    d = start
    while d <= last:
        recent = (today - d).days <= RECHECK_DAYS
        ai = ai_rows.get(d)
        if ai and ai[0] > 0:
            out.append({"auto_key": f"ai:{d.isoformat()}", "kind": "ai", "name": ai_name(d, ai[0], ai[1], rate),
                        "amount": round(ai[0] * rate), "created_at": day_end_utc(d), "update": recent})
        sp = meta_rows.get(d)
        if sp and sp > 0:
            out.append({"auto_key": f"target:{d.isoformat()}", "kind": "target", "name": target_name(d, sp, rate),
                        "amount": round(sp * rate), "created_at": day_end_utc(d), "update": recent})
        d += timedelta(days=1)
    return [r for r in out if r["amount"] > 0]


async def _read(start: date, last: date) -> tuple[dict, dict]:
    ai_rows: dict[date, tuple[float, list[str]]] = {}
    meta_rows: dict[date, float] = {}
    async with database.pool.acquire() as conn:
        for r in await conn.fetch(
                """SELECT day, SUM(cost_usd) AS usd, ARRAY_AGG(DISTINCT COALESCE(provider, '')) AS providers
                     FROM ai_usage WHERE day BETWEEN $1 AND $2 GROUP BY day""", start, last):
            ai_rows[r["day"]] = (float(r["usd"] or 0), sorted(p for p in (r["providers"] or []) if p))
        try:
            for r in await conn.fetch("SELECT day, spend_usd FROM meta_insights_daily WHERE day BETWEEN $1 AND $2",
                                      start, last):
                meta_rows[r["day"]] = float(r["spend_usd"] or 0)
        except Exception:        # jadval hali yaratilmagan (Meta token yo'q) — target yo'q
            logger.info("meta_insights_daily unavailable", exc_info=True)
    return ai_rows, meta_rows


async def sync(today: date | None = None) -> dict:
    """Yetishmagan kunlarni yozadi, oxirgi kunlarni yangilaydi. Qaytaradi: {'new': n, 'updated': n, 'same': n}."""
    import targets
    today = today or _today()
    rate, _ = await targets.current_usd_rate()
    if not rate:
        return {"error": "dollar kursi yo'q"}
    ai_rows, meta_rows = await _read(START, today - timedelta(days=1))
    counts = {"new": 0, "updated": 0, "same": 0}
    for r in plan(today, ai_rows, meta_rows, rate):
        res = await database.book_auto_expense(r["auto_key"], r["kind"], r["name"], float(r["amount"]),
                                               r["created_at"], r["update"])
        counts[res] += 1
    return counts


async def loop(bot=None) -> None:
    """Har soatda (ishga tushgandan 5 daqiqa keyin birinchisi)."""
    await asyncio.sleep(300)
    while True:
        try:
            res = await sync()
            if res.get("new") or res.get("updated"):
                logger.info("auto costs booked: %s", res)
        except Exception:
            logger.exception("auto costs sync failed")
        await asyncio.sleep(3600)
