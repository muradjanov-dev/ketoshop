"""💸 Boy berilgan sotuv — tugagan mahsulotni kutayotganlar bo'yicha taxmin.

Egasi, 2026-12-21 (kun yakuni ombor ro'yxati ostida): "odamlar qiziqqan lekin yo'q bo'lgan
mahsulotlarni taxmin qil. O'sha qiziqishgan marotaba sotilganda biz necha pul ishlagan bo'lardik?"

Har tugagan mahsulot uchun:
  * kutayotganlar — «kelganda xabar bering» bosganlar (restock_waitlist);
  * bir buyurtmada odatda necha dona olinadi — shu mahsulot savdosidan (oldin 30 kun, bo'lmasa
    butun tarix); savdosi bo'lmasa 1 dona;
  * narx — hozirgi (chegirma bilan) narx; foyda — narx − tannarx. Tannarx kiritilmagan bo'lsa,
    savdodagi haqiqiy foyda ulushidan; u ham bo'lmasa foyda «?».
  * oxirgi 30 kunda sotilgan bo'lsa — kuniga o'rtacha necha pullik sotuv to'xtab turibdi.

Bu taxmin: kutayotgan har kishi qaytib kelib, odatdagicha olsa — shuncha. Hech kim bosmagan,
lekin so'ragan mijozlar bu yerda yo'q, shuning uchun haqiqiy yo'qotish bundan ko'p bo'lishi mumkin.
"""
from __future__ import annotations

import html
import logging

import database

logger = logging.getLogger(__name__)


def _fmt(n: float) -> str:
    return f"{int(round(n)):,}".replace(",", " ")


def _packs_per_order(row: dict | None) -> float:
    if not row or not row.get("orders") or not row.get("qty"):
        return 1.0
    return max(1.0, round(float(row["qty"]) / int(row["orders"]), 1))


def estimate_rows(out_products: list[dict], waiting: dict[int, int], sales30: dict[int, dict],
                  sales_all: dict[int, dict]) -> list[dict]:
    """Pure: products are dicts with id, name, price (effective), cost_price."""
    rows = []
    for p in out_products:
        pid = p["id"]
        n = int(waiting.get(pid, 0))
        r30, rall = sales30.get(pid), sales_all.get(pid)
        per_day = (r30 or {}).get("per_day") or 0
        if not n and not per_day:
            continue
        price = float(p.get("price") or 0)
        cost = float(p.get("cost_price") or 0)
        src = r30 if (r30 and r30.get("qty")) else rall
        if cost > 0:
            unit_profit = price - cost
        elif src and src.get("revenue") and src.get("cost_known", True) and src.get("cost"):
            unit_profit = price * (float(src["profit"]) / float(src["revenue"]))
        else:
            unit_profit = None
        packs = _packs_per_order(src)
        rows.append({
            "id": pid, "name": p["name"], "waiting": n, "packs": packs, "price": price,
            "revenue": n * packs * price,
            "profit": None if unit_profit is None else n * packs * unit_profit,
            "per_day_revenue": float(per_day) * price,
            "per_day_profit": None if unit_profit is None else float(per_day) * unit_profit,
        })
    rows.sort(key=lambda r: (-r["revenue"], -r["per_day_revenue"], r["name"].lower()))
    return rows


def text_for(rows: list[dict]) -> str:
    if not rows:
        return ""
    waiting_rows = [r for r in rows if r["waiting"]]
    lines = ["💸 <b>Boy berilgan sotuv (taxmin)</b>", ""]
    if waiting_rows:
        lines.append("🔔 <b>Kutayotganlar kelib olsa:</b>")
        for r in waiting_rows:
            profit = f", foyda ~{_fmt(r['profit'])}" if r["profit"] is not None else ", foyda ?"
            packs = f"{r['packs']:g} dona" if r["packs"] != 1 else "1 dona"
            lines.append(f"• {html.escape(r['name'])} — {r['waiting']} kishi × {packs} × {_fmt(r['price'])} = "
                         f"<b>{_fmt(r['revenue'])} so'm</b>{profit}")
        rev = sum(r["revenue"] for r in waiting_rows)
        known = [r for r in waiting_rows if r["profit"] is not None]
        prof = sum(r["profit"] for r in known)
        lines.append("")
        lines.append(f"Jami: <b>~{_fmt(rev)} so'm</b> tushum, <b>~{_fmt(prof)} so'm</b> foyda"
                     + (f" ({len(waiting_rows) - len(known)} ta mahsulotda tannarx yo'q — foydasi hisobga kirmadi)"
                        if len(known) < len(waiting_rows) else ""))
    paced = [r for r in rows if r["per_day_revenue"]]
    if paced:
        day_rev = sum(r["per_day_revenue"] for r in paced)
        day_prof = sum(r["per_day_profit"] or 0 for r in paced)
        lines.append("")
        lines.append(f"📉 Oxirgi 30 kun sur'atida bu mahsulotlar har kuni ~<b>{_fmt(day_rev)} so'm</b> savdo "
                     f"(~{_fmt(day_prof)} so'm foyda) olib kelardi — tugab turgan har kun shuncha.")
        top = sorted(paced, key=lambda r: -r["per_day_revenue"])[:3]
        lines.append("Eng ko'p yo'qotayotganlar: " + ", ".join(
            f"{html.escape(r['name'])} (~{_fmt(r['per_day_revenue'])}/kun)" for r in top))
    lines.append("")
    lines.append("<i>Taxmin: kutayotganlar odatdagidek olsa. «Xabar bering»ni bosmagan, lekin so'raganlar bu "
                 "yerga kirmagan — haqiqiy yo'qotish bundan ko'p bo'lishi mumkin.</i>")
    return "\n".join(lines)


async def rows_for(out_ids: list[int] | None) -> list[dict]:
    """estimate_rows for these sold-out products; [] on any failure (never breaks a report)."""
    try:
        waiting = await database.get_restock_wait_counts()
        s30 = {r["id"]: r for r in (await database.get_product_sales("30d"))["rows"] if r["kind"] == "product"}
        sall = {r["id"]: r for r in (await database.get_product_sales("all"))["rows"] if r["kind"] == "product"}
        products = []
        for pid in out_ids or []:
            p = await database.get_product(pid)
            if not p:
                continue
            discount = database.active_discount(p.get("discount_percent"), p.get("discount_until"))
            products.append({"id": pid, "name": p["name"], "cost_price": p.get("cost_price"),
                             "price": database.effective_price(float(p.get("price") or 0), discount,
                                                               p.get("discount_until"))})
        return estimate_rows(products, waiting, s30, sall)
    except Exception:
        logger.exception("lost demand rows failed")
        return []


def footer_line(rows: list[dict]) -> str:
    """Kun yakuni ro'yxati ostidagi bitta qator (egasi, 2026-12-21: "tagida — shu mahsulotlar
    bo'lganda yana faloncha so'm sotuv / foyda bo'lardi")."""
    waiting_rows = [r for r in rows if r["waiting"]]
    if not waiting_rows:
        return ""
    rev = sum(r["revenue"] for r in waiting_rows)
    prof = sum(r["profit"] for r in waiting_rows if r["profit"] is not None)
    people = sum(r["waiting"] for r in waiting_rows)
    flat = sum(r["waiting"] * r["price"] for r in waiting_rows)
    return (f"💰 <b>Umumiy: {_fmt(flat)} so'm</b> — kutayotgan {people} kishi bittadan olsa.\n"
            f"Odatdagidek olsalar (bir buyurtmada o'rtacha dona bilan) — <b>~{_fmt(rev)} so'm</b> savdo "
            f"va <b>~{_fmt(prof)} so'm</b> foyda bo'lardi.")


async def build_text(out_ids: list[int] | None = None) -> str:
    """out_ids — sold-out product ids (stock_alerts.level_for == 'out')."""
    try:
        waiting = await database.get_restock_wait_counts()
        s30 = {r["id"]: r for r in (await database.get_product_sales("30d"))["rows"] if r["kind"] == "product"}
        sall = {r["id"]: r for r in (await database.get_product_sales("all"))["rows"] if r["kind"] == "product"}
        products = []
        for pid in out_ids or []:
            p = await database.get_product(pid)
            if not p:
                continue
            discount = database.active_discount(p.get("discount_percent"), p.get("discount_until"))
            products.append({"id": pid, "name": p["name"], "cost_price": p.get("cost_price"),
                             "price": database.effective_price(float(p.get("price") or 0), discount,
                                                               p.get("discount_until"))})
        return text_for(estimate_rows(products, waiting, s30, sall))
    except Exception:
        logger.exception("lost demand estimate failed")
        return ""
