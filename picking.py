"""🧺 Terish varag'i — buyurtmalarni mahsulot bo'yicha yig'ish (egasi, 2026-12-08:
"buyurtma bo'yicha emas balki mahsulot bo'yicha yo'l yo'lakay terib ketadigan
qilamiz ... bir xil mahsulotlarni alohida ko'rsatadi lekin yonida qaysi buyurtma
raqamiga tegishli ekani ko'rinib turadi").

Qadoqlanadigan buyurtmalar (qabul qilingan, hali tayyor emas) bitta ro'yxatga:
mahsulot oilasi (Bodom uni) → o'lchamlari (1 kg, 500 gr) → har biri qaysi
buyurtmalarga, nechtadan. Tartib — bo'lim (categories.sort_order), keyin nom:
terib yurgan odam bir javondan ikkinchisiga ketma-ket o'tadi. Setlar tarkibiga
yoyiladi, sovg'alar alohida qator. Sahifa: /terish (webapp/terish.html).
"""
from __future__ import annotations

import json

import database
import mystery_gift
from fikr_blast import base_name
from locales import get_delivery_method_name, line_unit

PICK_STATUSES = ("confirmed", "preparing")      # qabul qilingan, hali tayyor emas
NEW_STATUS = "pending"                           # «Yangi ham» belgilansa


def _items(raw) -> list[dict]:
    if isinstance(raw, list):
        return [i for i in raw if isinstance(i, dict)]
    try:
        data = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [i for i in data if isinstance(i, dict)]


def _num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _qty_text(qty: float) -> str:
    return str(int(qty)) if float(qty).is_integer() else f"{qty:.2f}".rstrip("0").rstrip(".")


def build(orders: list[dict], products: dict[int, dict], set_parts: dict[int, list[dict]],
          categories: list[dict] | None = None) -> dict:
    """orders — rows with id/status/items/...; products — {id: {name, unit, category}};
    set_parts — {set_id: [{product_id, quantity, name, unit, category}]}."""
    cat_rank = {c["key"]: (int(c.get("sort_order") or 0), i) for i, c in enumerate(categories or [])}
    cat_name = {c["key"]: c.get("name_uz") or c["key"] for c in categories or []}
    variants: dict[str, dict] = {}
    order_rows = []

    def add(order_id: int, key: str, name: str, qty: float, unit: str, category, *, gift=False, from_set=None):
        v = variants.setdefault(key, {
            "key": key, "name": name, "family": ("🎁 " if gift else "") + base_name(name),
            "category": category, "unit": unit, "gift": gift, "qty": 0.0, "orders": {},
        })
        v["qty"] += qty
        o = v["orders"].setdefault(order_id, {"id": order_id, "qty": 0.0, "sets": []})
        o["qty"] += qty
        if from_set and from_set not in o["sets"]:
            o["sets"].append(from_set)
        return {"key": key, "name": name, "qty": qty, "unit": unit, "set": from_set, "gift": gift}

    for order in orders:
        oid = int(order["id"])
        lines, goods = [], 0.0
        for it in _items(order.get("items")):
            qty = _num(it.get("quantity"))
            if qty <= 0:
                continue
            goods += _num(it.get("price")) * qty
            name = str(it.get("name") or "—").strip()
            gift = bool(it.get("is_gift") or it.get("is_bonus"))
            if it.get("is_set") and not gift:
                set_id = _int_or_none(it.get("set_id") or it.get("product_id") or it.get("id"))
                parts = set_parts.get(set_id) or []
                if parts:
                    for part in parts:
                        pid = int(part["product_id"])
                        pq = _num(part.get("quantity")) * qty
                        lines.append(add(oid, f"p:{pid}", part.get("name") or name, pq,
                                         line_unit({"unit": part.get("unit"), "quantity": pq}, "uz"),
                                         part.get("category"), from_set=name))
                    continue
            pid = _int_or_none(it.get("product_id"))
            prod = products.get(pid) if pid is not None else None
            if gift:
                key = "g:" + name.lower()
            elif pid is not None:
                key = f"p:{pid}"
            else:
                key = "n:" + name.lower()
            lines.append(add(oid, key, name, qty, line_unit(it, "uz"),
                             (prod or {}).get("category"), gift=gift))
        order_rows.append({
            "id": oid, "status": order.get("status"),
            "delivery_method": order.get("delivery_method"),
            "delivery_label": get_delivery_method_name(order.get("delivery_method"), "uz"),
            "created_at": order["created_at"].isoformat() if hasattr(order.get("created_at"), "isoformat") else None,
            "mystery_gift": mystery_gift.qualifies(goods),
            "lines": lines,
        })

    families: dict[str, dict] = {}
    for v in variants.values():
        fam = families.setdefault(v["family"].lower(), {
            "family": v["family"], "category": v["category"], "gift": v["gift"], "variants": []})
        if fam["category"] is None:
            fam["category"] = v["category"]
        v["orders"] = sorted(v["orders"].values(), key=lambda o: o["id"])
        v["order_count"] = len(v["orders"])
        v["qty_text"] = _qty_text(v["qty"])
        for o in v["orders"]:
            o["qty_text"] = _qty_text(o["qty"])
        fam["variants"].append(v)

    def fam_key(f):
        # Sovg'alar oxirida — ular qadoqlashda qo'shiladi; bo'limsizlar sovg'adan oldin.
        rank = cat_rank.get(f["category"], (10 ** 6, 10 ** 6))
        return (f["gift"], rank, f["family"].lower())

    groups = []
    for fam in sorted(families.values(), key=fam_key):
        fam["variants"].sort(key=lambda v: (-v["qty"], v["name"].lower()))
        fam["category_name"] = "🎁 Sovg'alar" if fam["gift"] else cat_name.get(fam["category"], fam["category"] or "Boshqa")
        fam["order_count"] = len({o["id"] for v in fam["variants"] for o in v["orders"]})
        groups.append(fam)

    mystery = [o["id"] for o in order_rows if o["mystery_gift"]]
    return {
        "groups": groups,
        "orders": order_rows,
        "mystery_gift_orders": mystery,
        "totals": {"orders": len(order_rows), "products": len(variants), "families": len(groups),
                   "lines": sum(len(o["lines"]) for o in order_rows)},
    }


async def load(include_new: bool = False) -> dict:
    statuses = list(PICK_STATUSES) + ([NEW_STATUS] if include_new else [])
    async with database.pool.acquire() as conn:
        orders = [dict(r) for r in await conn.fetch(
            """SELECT id, status, items, delivery_method, created_at FROM orders
               WHERE status = ANY($1::text[]) ORDER BY id""", statuses)]
        pids, set_ids = set(), set()
        for o in orders:
            for it in _items(o.get("items")):
                if it.get("is_set") and not (it.get("is_gift") or it.get("is_bonus")):
                    sid = _int_or_none(it.get("set_id") or it.get("product_id") or it.get("id"))
                    if sid is not None:
                        set_ids.add(sid)
                elif _int_or_none(it.get("product_id")) is not None:
                    pids.add(int(it["product_id"]))
        set_parts: dict[int, list[dict]] = {}
        if set_ids:
            for r in await conn.fetch(
                    """SELECT i.set_id, i.product_id, i.quantity, p.name, p.unit, p.category
                         FROM product_set_items i JOIN products p ON p.id = i.product_id
                        WHERE i.set_id = ANY($1::int[]) ORDER BY i.id""", sorted(set_ids)):
                set_parts.setdefault(int(r["set_id"]), []).append(dict(r))
        products = {}
        if pids:
            products = {int(r["id"]): dict(r) for r in await conn.fetch(
                "SELECT id, name, unit, category FROM products WHERE id = ANY($1::int[])", sorted(pids))}
        categories = [dict(r) for r in await conn.fetch(
            "SELECT key, name_uz, sort_order FROM categories ORDER BY sort_order, id")]
    result = build(orders, products, set_parts, categories)
    result["statuses"] = statuses
    return result
