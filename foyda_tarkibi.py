"""
💵 Sof foyda tarkibi (egasi, 2027-01-01: 20:00 hisobotida "Yetkazilgan savdodan sof foyda: −2 802 960" — "nega
minus" · "ha, tarkibini hisobotga qo'sh").

Sof foyda = yetkazilgan savdo − tannarx − shu davrda yozilgan Chiqimlar (database.get_admin_stats). Bu modul
shu uchta raqamni va Chiqimlarning turlari bo'yicha bo'linishini (kuryer, reklama, AI, qo'lda kiritilganlar
kategoriyasi bilan) hamda eng katta qatorlarni beradi — minus qayerdan kelgani hisobotning o'zida ko'rinadi.

  parts(period, stats)  → {"revenue", "cost", "expenses", "profit", "cats": [(nom, summa)], "top": [(nom, summa)]}
  lines(p, short=False) → hisobot qatorlari
  /foyda                → adminga: bugun va oy boshidan, to'liq (eng katta chiqim qatorlari bilan)
"""
from __future__ import annotations

import html
import logging

from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router()

TOP_ROWS = 3
CATS_SHOWN = 5


def _som(v: float) -> str:
    return f"{int(round(v)):,}".replace(",", " ")


async def top_rows(period, limit: int = TOP_ROWS) -> list[tuple[str, float]]:
    start, end = database._period_range(period)
    conds, args = [], []
    if start:
        args.append(start)
        conds.append(f"created_at >= ${len(args)}")
    if end:
        args.append(end)
        conds.append(f"created_at <= ${len(args)}")
    args.append(limit)
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(f"SELECT name, amount FROM expenses{where} ORDER BY amount DESC LIMIT ${len(args)}",
                                *args)
    return [(str(r["name"] or "—"), float(r["amount"] or 0)) for r in rows if float(r["amount"] or 0) > 0]


async def parts(period, stats: dict | None = None, with_top: bool = False) -> dict:
    stats = stats if stats is not None else await database.get_admin_stats(period)
    cats = [(c["name"], float(c["total"])) for c in await database.get_expense_totals_by_category(period)
            if float(c["total"] or 0) > 0]
    return {"revenue": float(stats.get("delivered_revenue", stats.get("revenue")) or 0),
            "cost": float(stats.get("product_cost") or 0),
            "expenses": float(stats.get("expenses") or 0),
            "profit": float(stats.get("profit") or 0),
            "cats": cats,
            "top": await top_rows(period) if with_top else []}


def lines(p: dict, short: bool = False) -> list[str]:
    if not p:
        return []
    out = [f"   = savdo {_som(p['revenue'])} − tannarx {_som(p['cost'])} − chiqimlar {_som(p['expenses'])}"]
    if short or not p["cats"]:
        return out
    shown = p["cats"][:CATS_SHOWN]
    rest = sum(t for _, t in p["cats"][CATS_SHOWN:])
    items = [f"{html.escape(n, quote=False)} {_som(t)}" for n, t in shown]
    if rest:
        items.append(f"boshqalar {_som(rest)}")
    out.append("   Chiqimlar: " + " · ".join(items))
    for name, amount in p["top"]:
        out.append(f"   • {html.escape(name[:80], quote=False)} — {_som(amount)} so'm")
    if p["expenses"] > p["revenue"] > 0:
        out.append("   ⚠️ Bugungi chiqimlar savdodan katta — minus shundan (oylik to'lov bir kunga tushgan bo'lsa, "
                   "oy davomida savdo bilan yopiladi).")
    return out


@router.message(Command("foyda"))
async def cmd_foyda(message: Message):
    if message.chat.type != "private" or message.from_user.id not in ADMIN_IDS:
        return
    from datetime import datetime, timedelta
    today = (datetime.utcnow() + timedelta(hours=5)).date()
    month = {"start": today.replace(day=1).isoformat(), "end": today.isoformat()}
    text = ["💵 <b>Sof foyda tarkibi</b>"]
    for title, period in (("Bugun", "today"), ("Oy boshidan", month)):
        try:
            p = await parts(period, with_top=True)
        except Exception:
            logger.exception("foyda: parts failed")
            continue
        text += ["", f"<b>{title}:</b> {_som(p['profit'])} so'm"] + lines(p)
        missing = (await database.get_admin_stats(period)).get("missing_cost_products") or []
        if missing:
            text.append(f"   ⚠️ Tannarxi kiritilmagan: {html.escape(', '.join(missing[:5]))}")
    await message.answer("\n".join(text), parse_mode=ParseMode.HTML)
