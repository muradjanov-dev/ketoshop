"""📋 Fikr qamrovi — kim nima oldi, nima haqida so'raldi, qaysi fikr kanalga chiqdi
(egasi, 2026-12-05: "avval olingan mijoz fikrlarini qanchasi kanalga chiqdi va
qanchasi navbatda hammasini ro'yxatini ber, va xar bir mijoz olgan
mahsulotlardan qaysi biri so'raldi va qaysi biri so'ralmadi, mijoz bo'yicha
hammasini ro'yxat qil, keyingi xabarda qaysi mahsulot haqida fikr so'rashimiz
yaxshi ekanini ayt").

Faqat o'qiydi: GET /admin/api/feedback-coverage. Hech kimga hech narsa
yuborilmaydi, hech narsa yozilmaydi.

* Mahsulot «so'ralgan» — ai_customer_notes da shu mahsulot uchun 'asked' yoki
  'feedback' (AI suhbati va 2 kunlik fikr so'rash, feedback_ask.py), yoki
  24.11 dagi umumiy «ma'qul keldimi?» xabari (review_blast) ketgan va mahsulot
  undan oldin yetkazilgan.
* «Baho bergan» — reviews jadvalida shu mahsulotga bahosi bor.
* Faqat yetkazilgan, o'zi bergan buyurtmalar (qo'lda/B2B emas); adminlar va
  do'kon akkauntlari hisobga kirmaydi.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import database
from config import ADMIN_IDS

FRESH_FROM, FRESH_TO = 2, 60        # feedback_ask.py: yetkazilganiga 2–60 kun bo'lgan mahsulot so'raladi


def _items(raw) -> list[dict]:
    try:
        items = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except (TypeError, ValueError):
        return []
    return [i for i in items if isinstance(i, dict) and not (i.get("is_bonus") or i.get("is_gift"))
            and i.get("product_id")]


def build(orders: list[dict], notes: list[dict], reviews: list[dict], blasts: dict, users: dict,
          now: datetime) -> dict:
    """Pure: who bought what, what was asked or rated, and the best next product to ask about."""
    asked: dict[int, dict[int, str]] = {}
    for n in notes:
        if n.get("product_id") and n.get("kind") in ("asked", "feedback"):
            asked.setdefault(n["user_id"], {})[int(n["product_id"])] = "AI so'radi" if n["kind"] == "asked" else "fikr aytdi"
    rated = {(r["user_id"], int(r["product_id"])): int(r["rating"]) for r in reviews}
    bought: dict[int, dict[int, dict]] = {}
    for o in orders:
        at = o.get("delivered_at") or o.get("created_at")
        for it in _items(o.get("items")):
            pid = int(it["product_id"])
            row = bought.setdefault(o["user_id"], {}).setdefault(pid, {"product_id": pid, "name": it.get("name") or str(pid),
                                                                       "times": 0, "last": at})
            row["times"] += 1
            if at and (row["last"] is None or at > row["last"]):
                row["last"] = at
    customers, products = [], {}
    for uid, items in bought.items():
        blast_at = blasts.get(uid)
        lines = []
        for pid, it in sorted(items.items(), key=lambda kv: kv[1]["last"] or datetime.min, reverse=True):
            how = asked.get(uid, {}).get(pid)
            if not how and blast_at and it["last"] and it["last"] <= blast_at:
                how = "umumiy so'rov (24.11)"
            rating = rated.get((uid, pid))
            age = (now - it["last"]).days if it["last"] else None
            fresh = age is not None and FRESH_FROM <= age <= FRESH_TO
            lines.append({**it, "last": it["last"].isoformat() if it["last"] else None, "days_ago": age,
                          "asked": how, "rating": rating, "open": not how and rating is None, "fresh": fresh})
            p = products.setdefault(pid, {"product_id": pid, "name": it["name"], "buyers": 0, "asked": 0, "rated": 0,
                                          "open": 0, "open_fresh": 0})
            p["buyers"] += 1
            p["asked"] += bool(how)
            p["rated"] += rating is not None
            p["open"] += not how and rating is None
            p["open_fresh"] += (not how and rating is None and fresh)
        u = users.get(uid) or {}
        customers.append({"user_id": uid, "name": u.get("full_name") or "—", "username": u.get("username"),
                          "products": lines, "asked": sum(1 for x in lines if x["asked"]),
                          "rated": sum(1 for x in lines if x["rating"] is not None),
                          "open": sum(1 for x in lines if x["open"])})
    customers.sort(key=lambda c: (-c["open"], c["name"]))
    plist = sorted(products.values(), key=lambda p: (-p["open_fresh"], -p["open"], -p["buyers"]))
    return {"customers": customers, "products": plist, "next": plist[0] if plist and plist[0]["open"] else None,
            "totals": {"customers": len(customers), "lines": sum(len(c["products"]) for c in customers),
                       "asked": sum(c["asked"] for c in customers), "rated": sum(c["rated"] for c in customers),
                       "open": sum(c["open"] for c in customers)}}


async def quotes() -> dict:
    """The «Peshqadam mijozlarimiz fikri» rubric: posted, waiting, skipped, and the queue."""
    import mijozlar_fikri as mf
    async with database.pool.acquire() as conn:
        await mf._ensure(conn)
        picks = [dict(r) for r in await conn.fetch(
            "SELECT key, status, post_text, created_at, decided_at FROM quote_picks ORDER BY created_at")]
    queue = await mf.candidates()
    short = lambda s: " ".join(str(s or "").split())[:220]    # noqa: E731
    return {
        "posted": [{"key": p["key"], "at": (p["decided_at"] or p["created_at"]).isoformat(), "text": short(p["post_text"])}
                   for p in picks if p["status"] == "posted"],
        "approved_waiting": [{"key": p["key"], "text": short(p["post_text"])} for p in picks if p["status"] == "approved"],
        "shown_undecided": [{"key": p["key"], "text": short(p["post_text"])} for p in picks if p["status"] == "shown"],
        "skipped": sum(1 for p in picks if p["status"] == "skipped"),
        "queue": [{"key": c["key"], "source": c["source"], "name": c.get("full_name") or "—", "rating": c.get("rating"),
                   "product": c.get("product_name"), "text": short(c["text"])} for c in queue],
    }


async def report() -> dict:
    internal = sorted(set(database._customer_filter_ids()) | set(ADMIN_IDS))
    async with database.pool.acquire() as conn:
        orders = [dict(r) for r in await conn.fetch(
            """SELECT user_id, items, delivered_at, created_at FROM orders
                WHERE status = 'delivered' AND user_id IS NOT NULL AND user_id <> ALL($1::bigint[])
                  AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b')""", internal)]
        try:
            notes = [dict(r) for r in await conn.fetch(
                "SELECT user_id, kind, product_id FROM ai_customer_notes WHERE kind IN ('asked', 'feedback')")]
        except Exception:
            notes = []
        reviews = [dict(r) for r in await conn.fetch("SELECT user_id, product_id, rating FROM reviews")]
        try:
            blasts = {r["user_id"]: r["sent_at"] for r in await conn.fetch(
                "SELECT user_id, MIN(sent_at) AS sent_at FROM review_blast_sends WHERE delivered GROUP BY user_id")}
        except Exception:
            blasts = {}
        ids = list({o["user_id"] for o in orders})
        users = {r["user_id"]: dict(r) for r in await conn.fetch(
            "SELECT user_id, full_name, username FROM users WHERE user_id = ANY($1::bigint[])", ids)}
    out = build(orders, notes, reviews, blasts, users, datetime.utcnow())
    out["quotes"] = await quotes()
    return out
