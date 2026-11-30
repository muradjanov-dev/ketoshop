"""📊 Ovozli buyurtma: qaysi model yaxshiroq? (egasi, 2026-11-30: "hozircha
qoldir, 10 ta buyurtmadan keyin solishtirib ber")

Har bir ovozli buyurtmaning matni va admin saqlagan natijasi voice_samples ga
yoziladi. 10 ta saqlangach, egasiga bir marta hisobot: o'sha matnlar hozirgi
modelga va arzon modelga qayta beriladi, ikkalasi admin saqlagani bilan
solishtiriladi. Buyurtma yaratilmaydi, mijozga hech narsa yuborilmaydi.
/ovoz_solishtir — holat yoki qayta solishtirish (egasi).

Matnda mijoz ma'lumoti bor: faqat bazada, jurnalga yozilmaydi.
"""
from __future__ import annotations

import asyncio
import json
import logging

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message

import database

logger = logging.getLogger(__name__)
router = Router(name="voice_log")

NEED = 10
MAX_SAMPLES = 20
CHEAP = ("gpt-5.4-mini", "low")
STRONG_EFFORT = "medium"
DONE_KEY = "voice_compare_done"
_tasks: set = set()
_lock = asyncio.Lock()


async def _ensure(conn) -> None:
    await conn.execute("CREATE TABLE IF NOT EXISTS voice_samples (id SERIAL PRIMARY KEY, "
                       "created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'), admin_id BIGINT, text TEXT NOT NULL, "
                       "heard_by TEXT, seconds REAL NOT NULL DEFAULT 0, model TEXT, raw TEXT, order_id INTEGER, final TEXT)")


async def heard(admin_id: int, text: str, heard_by: str, seconds: float, model: str, raw: dict) -> int | None:
    """Keeps what was heard and how it was parsed → sample id (None — not kept)."""
    try:
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            return await conn.fetchval(
                "INSERT INTO voice_samples (admin_id, text, heard_by, seconds, model, raw) VALUES ($1, $2, $3, $4, $5, $6) "
                "RETURNING id", admin_id, text, heard_by, float(seconds or 0), model, json.dumps(raw, ensure_ascii=False))
    except Exception:
        logger.warning("Voice order: the sample was not kept", exc_info=True)
        return None


async def saved(bot: Bot, data: dict, order_id: int) -> None:
    """The admin saved this voice order: its final lines. Never in the way of the order."""
    if not data.get("voice") or not data.get("sample"):
        return
    try:
        final = {"phone": data.get("phone") or "",
                 "items": [[int(i["product_id"]), float(i["quantity"])] for i in data.get("items") or [] if i.get("product_id")]}
        async with database.pool.acquire() as conn:
            await _ensure(conn)
            await conn.execute("UPDATE voice_samples SET order_id = $1, final = $2 WHERE id = $3",
                               int(order_id), json.dumps(final), int(data["sample"]))
            n = await conn.fetchval("SELECT COUNT(*) FROM voice_samples WHERE final IS NOT NULL")
        if n >= NEED:
            import ai_sales
            if not (await ai_sales._load_settings()).get(DONE_KEY):
                await ai_sales.set_setting(DONE_KEY, "1")
                task = asyncio.create_task(_first(bot))
                _tasks.add(task)
                task.add_done_callback(_tasks.discard)
    except Exception:
        logger.warning("Voice order: the saved result was not kept", exc_info=True)


async def _samples() -> list[dict]:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch("SELECT id, text, final FROM voice_samples WHERE final IS NOT NULL "
                                "ORDER BY id DESC LIMIT $1", MAX_SAMPLES)
    return [{"id": r["id"], "text": r["text"], "final": json.loads(r["final"])} for r in rows]


# ───────────────────────── solishtirish ─────────────────────────

def score(draft: dict, final: dict) -> dict:
    """One model's draft against what the admin saved."""
    want: dict[int, float] = {}
    for pid, qty in final.get("items") or []:
        want[int(pid)] = want.get(int(pid), 0) + float(qty)
    got: dict[int, float] = {}
    for it in draft["items"]:
        got[int(it["product_id"])] = got.get(int(it["product_id"]), 0) + float(it["quantity"])
    right = sum(1 for p, q in got.items() if abs(want.get(p, -1) - q) < 0.001)
    return {"lines": len(want), "right": right, "wrong": len(got) - right,
            "asked": sum(1 for t in draft["todo"] if t["kind"] == "item"),
            "phone": int(bool(final.get("phone")) and draft["phone"] == final["phone"])}


def total(scores: list[dict]) -> dict:
    keys = ("lines", "right", "wrong", "asked", "phone", "cost", "secs")
    return {k: sum(s.get(k, 0) for s in scores) for k in keys} | {"n": len(scores)}


def verdict(strong: dict, cheap: dict) -> str:
    if strong["wrong"] != cheap["wrong"]:
        better = strong["wrong"] < cheap["wrong"]
        return (f"👉 {'Kuchli' if better else 'Arzon'} model kamroq xato qildi ({min(strong['wrong'], cheap['wrong'])} ta, "
                f"ikkinchisi {max(strong['wrong'], cheap['wrong'])} ta). "
                + ("Kuchlisini qoldiring." if better else "Arzoniga o'tsa bo'ladi."))
    if strong["right"] != cheap["right"]:
        better = strong["right"] > cheap["right"]
        return (f"👉 Xatolar teng, lekin {'kuchli' if better else 'arzon'} model ko'proq qatorni o'zi topdi "
                f"({max(strong['right'], cheap['right'])} ta, ikkinchisi {min(strong['right'], cheap['right'])} ta). "
                + ("Kuchlisini qoldirish o'rinli." if better else "Arzoniga o'tsa bo'ladi."))
    if strong["phone"] > cheap["phone"]:
        return "👉 Mahsulotda farq yo'q, telefonni kuchli model ko'proq to'g'ri oldi."
    return "👉 Farq yo'q. Arzon modelga o'tsa bo'ladi."


def report(strong_name: str, strong: dict, cheap: dict) -> str:
    def block(icon: str, name: str, t: dict) -> list[str]:
        n = max(1, t["n"])
        return [f"{icon} <b>{name}</b>",
                f"   to'g'ri: <b>{t['right']}</b> / {t['lines']} qator · xato: <b>{t['wrong']}</b> · so'radi: {t['asked']}",
                f"   telefon to'g'ri: {t['phone']} / {t['n']}",
                f"   1 buyurtma: ${t['cost'] / n:.4f} · {t['secs'] / n:.0f} soniya · 130 tasi ≈ ${t['cost'] / n * 130:.2f}"]
    return "\n".join([f"📊 <b>Ovozli buyurtma: ikki model solishtirildi</b> ({strong['n']} ta buyurtma)", "",
                      *block("💪", f"Hozirgi: {strong_name}", strong), "", *block("💵", f"Arzon: {CHEAP[0]}", cheap), "",
                      verdict(strong, cheap), "",
                      f"<i>Siz saqlagan buyurtmalarga qarab hisoblandi. Ovozda aytilmagan, keyin qo'shilgan mahsulotlar ikkala "
                      f"modelga ham bir xil ta'sir qiladi. {strong['n']} ta buyurtma — kam namuna. Hech narsa o'zgartirilmadi.</i>"])


async def compare(samples: list[dict]) -> str:
    """Both models over the same texts, without the learned picks (they would give the answers away)."""
    import voice_order
    catalog = await voice_order.products()
    strong_model = voice_order._model()
    results: dict[int, list[dict]] = {0: [], 1: []}
    for s in samples:
        pair = []
        try:
            for model, effort in ((strong_model, STRONG_EFFORT), CHEAP):
                raw, cost, secs = await voice_order.ask(s["text"], catalog, {}, model, effort, " · ovoz solishtirish")
                pair.append(score(voice_order.build(raw, catalog, s["text"], {}), s["final"]) | {"cost": cost, "secs": secs})
        except Exception:
            logger.warning("Voice comparison: sample %s skipped", s["id"], exc_info=True)
            continue
        for i in (0, 1):
            results[i].append(pair[i])
    if not results[0]:
        raise RuntimeError("nothing compared")
    return report(strong_model, total(results[0]), total(results[1]))


async def _first(bot: Bot) -> None:
    import ai_sales
    try:
        async with _lock:
            text = await compare(await _samples())
    except Exception:
        logger.warning("Voice comparison failed", exc_info=True)
        try:
            await ai_sales.set_setting(DONE_KEY, "")          # the next saved order tries again
        except Exception:
            logger.warning("Voice comparison flag not cleared", exc_info=True)
        return
    for owner in ai_sales.OWNER_IDS:
        try:
            await bot.send_message(owner, text, parse_mode="HTML")
        except Exception:
            logger.info("Voice comparison report not delivered to %s", owner)


@router.message(Command("ovoz_solishtir"))
async def cmd_compare(message: Message):
    import ai_sales
    from config import ADMIN_IDS
    if not ai_sales.is_owner(message.from_user.id):
        if message.from_user.id in ADMIN_IDS:
            await message.answer(ai_sales.OWNER_DENIED)
        return
    samples = await _samples()
    if len(samples) < NEED:
        await message.answer(f"📊 Hozircha {len(samples)} / {NEED} ta ovozli buyurtma saqlandi. {NEED} taga yetganda "
                             "ikki modelni o'zim solishtirib, natijani yuboraman.")
        return
    if _lock.locked():
        await message.answer("⏳ Solishtirish ketyapti.")
        return
    wait = await message.answer(f"⏳ {len(samples)} ta buyurtma ikki modelda tekshirilyapti, bir necha daqiqa…")
    try:
        async with _lock:
            text = await compare(samples)
    except Exception:
        logger.warning("Voice comparison failed", exc_info=True)
        text = "⚠️ Solishtirib bo'lmadi, keyinroq qayta urinib ko'ring."
    await wait.edit_text(text, parse_mode="HTML")
