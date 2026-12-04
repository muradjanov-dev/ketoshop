"""Mijozning buyurtmalar tarixi va statistikasi — AI uchun, kod hisoblaydi (egasi, 2026-12-05:
"avvalgi buyurtmalarini tarixini sanasi yoki istalgan statistika bo'yicha so'rashsa shuni ham aytib ber").

AI raqamlarni o'zi qo'shmaydi: sana, soni, jami summa, o'rtacha, oylar bo'yicha, eng ko'p olingan mahsulotlar —
hammasi shu yerda. Faqat shu odamning buyurtmalari: akkauntidagi va tasdiqlangan telefon raqamidagi
(customer_orders.trusted_phones) — boshqa odamniki hech qachon.
"""
from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timedelta

import database

logger = logging.getLogger(__name__)

TZ = timedelta(hours=5)
MAX_ORDERS = 300
LIST_SHOWN = 15
TOP_PRODUCTS = 5
STATUS = {"pending": "qabul qilingan", "confirmed": "tasdiqlangan", "preparing": "tayyorlanmoqda",
          "ready": "tayyor", "shipped": "yo'lda", "delivered": "yetkazilgan", "cancelled": "bekor qilingan"}


def _tk(value) -> datetime | None:
    return value + TZ if isinstance(value, datetime) else None


def _day(value) -> str:
    v = _tk(value)
    return v.strftime("%d.%m.%Y") if v else "?"


def _money(n) -> str:
    return f"{int(round(float(n or 0))):,}".replace(",", " ")


def _qty(v) -> str:
    try:
        return f"{float(v):g}"
    except (TypeError, ValueError):
        return str(v)


def paid_items(order: dict) -> list[dict]:
    raw = order.get("items")
    try:
        items = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except (TypeError, ValueError):
        return []
    return [i for i in items if isinstance(i, dict) and not (i.get("is_bonus") or i.get("is_gift"))]


async def orders_for(user_id: int) -> list[dict]:
    """Akkauntidagi (qo'lda kiritilganlarsiz — ular admin akkauntida) va tasdiqlangan raqamidagi
    buyurtmalar, yangisi birinchi. Telefon bo'yicha topilganidan manzil olib tashlanadi."""
    phones: set[str] = set()
    try:
        import customer_orders
        phones = {p for p in await customer_orders.trusted_phones(user_id) if re.fullmatch(r"\d{9}", p or "")}
    except Exception:
        logger.warning("trusted phones failed for %s", user_id, exc_info=True)
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            r"""SELECT * FROM orders
                 WHERE COALESCE(source, 'bot') <> 'test'
                   AND ((user_id = $1 AND COALESCE(source, 'bot') <> 'manual')
                        OR RIGHT(regexp_replace(COALESCE(phone, ''), '\D', '', 'g'), 9) = ANY($2::text[])
                        OR RIGHT(regexp_replace(COALESCE(secondary_phone, ''), '\D', '', 'g'), 9) = ANY($2::text[])
                        OR (COALESCE(source, '') IN ('manual', 'b2b')
                            AND RIGHT(regexp_replace(COALESCE(customer_name, ''), '\D', '', 'g'), 9) = ANY($2::text[])))
                 ORDER BY created_at DESC LIMIT $3""",
            user_id, sorted(phones), MAX_ORDERS)
    out = []
    for r in rows:
        o = dict(r)
        if o.get("user_id") != user_id:
            o["address"] = None
        out.append(o)
    return out


def _in_period(order: dict, period: str | None) -> bool:
    if not period:
        return True
    when = _tk(order.get("created_at"))
    return bool(when) and when.strftime("%Y-%m").startswith(period)


def history_text(orders: list[dict], period: str | None = None, now: datetime | None = None) -> str:
    """AI uchun tayyor raqamlar. `period` — 'YYYY' yoki 'YYYY-MM' (Toshkent vaqti)."""
    period = (period or "").strip()
    if period and not re.fullmatch(r"\d{4}(-\d{2})?", period):
        period = ""
    chosen = [o for o in orders if _in_period(o, period)]
    real = [o for o in chosen if o.get("status") != "cancelled"]
    cancelled = len(chosen) - len(real)
    where = f" ({period} davrida)" if period else ""
    if not real:
        return (f"BUYURTMALAR TARIXI{where}: buyurtma yo'q"
                + (f" (bekor qilingan: {cancelled} ta)" if cancelled else "")
                + ". Mijozga shuni muloyim ayt; telefon yoki admin orqali bergan bo'lsa, buyurtma_holati "
                  "dagi «📞 Raqamni yuborish» yo'lini taklif qil.")
    now = now or datetime.utcnow()
    delivered = [o for o in real if o.get("status") == "delivered"]
    total = sum(float(o.get("total") or 0) for o in real)
    first, last = real[-1], real[0]
    biggest = max(real, key=lambda o: float(o.get("total") or 0))
    lines = [f"BUYURTMALAR TARIXI{where} — raqamlarni KOD hisobladi, o'zgartirmay ayt, o'zing qo'shma/ko'paytirma:",
             f"- Buyurtmalar: {len(real)} ta (yetkazilgan {len(delivered)} ta"
             + (f", bekor qilingan {cancelled} ta hisobga kirmagan" if cancelled else "") + ")",
             f"- Birinchisi: {_day(first.get('created_at'))} (#{first['id']}), oxirgisi: "
             f"{_day(last.get('created_at'))} (#{last['id']}, "
             + (f"{(now - last['created_at']).days} kun oldin)" if (now - last['created_at']).days > 0 else "bugun)")
             if isinstance(last.get("created_at"), datetime) else "",
             f"- Jami summa: {_money(total)} so'm · o'rtacha: {_money(total / len(real))} so'm · eng kattasi: "
             f"{_money(biggest.get('total'))} so'm (#{biggest['id']}, {_day(biggest.get('created_at'))})"]
    months: dict[str, list[float]] = defaultdict(list)
    for o in real:
        when = _tk(o.get("created_at"))
        if when:
            months[when.strftime("%Y-%m")].append(float(o.get("total") or 0))
    if len(months) > 1:
        lines.append("- Oylar bo'yicha: " + "; ".join(
            f"{m}: {len(v)} ta, {_money(sum(v))} so'm" for m, v in sorted(months.items())))
    products: dict[str, dict] = {}
    for o in real:
        for it in paid_items(o):
            name = (it.get("name") or "").strip()
            if not name:
                continue
            p = products.setdefault(name, {"times": 0, "qty": 0.0, "last": o.get("created_at")})
            p["times"] += 1
            p["qty"] += float(it.get("quantity") or 0)
    if products:
        top = sorted(products.items(), key=lambda kv: (-kv[1]["times"], -kv[1]["qty"]))[:TOP_PRODUCTS]
        lines.append("- Eng ko'p olgani: " + "; ".join(
            f"{n} — {v['times']} ta buyurtmada, jami {_qty(v['qty'])} dona" for n, v in top))
    lines.append(f"- Ro'yxat (yangisi birinchi{', oxirgi ' + str(LIST_SHOWN) + ' tasi' if len(chosen) > LIST_SHOWN else ''}):")
    for o in chosen[:LIST_SHOWN]:
        goods = ", ".join(f"{i.get('name')} ×{_qty(i.get('quantity'))}" for i in paid_items(o)[:6])
        status = STATUS.get(o.get("status") or "", o.get("status") or "")
        if o.get("status") == "delivered" and o.get("delivered_at"):
            status += f" {_day(o['delivered_at'])}"
        lines.append(f"  {_day(o.get('created_at'))} #{o['id']} · {status} · {_money(o.get('total'))} so'm"
                     + (f" · {goods}" if goods else ""))
    lines.append("Mijoz so'raganiga qisqa javob ber (hammasini to'kib tashlama): sana so'rasa — sana, nechta "
                 "so'rasa — son, qancha so'rasa — summa. Bekor qilinganlarni xarid deb sanama.")
    return "\n".join(l for l in lines if l)


def remember_line(orders: list[dict], now: datetime | None = None) -> str:
    """MIJOZ XOTIRASI ga: oxirgi yetkazilgan xarid — AI mos joyda eslab o'tishi uchun (egasi, 2026-12-05:
    "ora-orada avvalgi buyurtmalarini ham mention qilib ket, eslab qolganimizni sezib xursand bo'ladilar")."""
    delivered = [o for o in orders if o.get("status") == "delivered"]
    if not delivered:
        return ""
    now = now or datetime.utcnow()
    last = delivered[0]
    goods = ", ".join(i.get("name") for i in paid_items(last)[:3] if i.get("name"))
    when = last.get("delivered_at") or last.get("created_at")
    days = (now - when).days if isinstance(when, datetime) else None
    ago = "" if days is None else (" (bugun)" if days <= 0 else f" ({days} kun oldin)")
    return (f"ESLAB QOLGANINGNI SEZDIR: {len(delivered)} marta xarid qilib, mahsulot olgan mijoz. Oxirgi yetkazilgan "
            f"xaridi: {_day(when)}{ago} — {goods or 'mahsulotlar'}. Suhbatda mos kelganda — har xabarda emas, bitta "
            "suhbatda ko'pi bilan bir marta — avvalgi xaridini tabiiy eslab o't, eslab qolgan sotuvchidek: "
            "'o'tgan safar olgan … tugab qolmadimi?', '… bilan nima pishirdingiz?', 'avvalgidek … ham qo'shaylikmi?'. "
            "Faqat shu yerdagi yoki buyurtmalar_tarixi dagi mahsulot va sanani ayt, o'zingdan to'qima. "
            "'Bazada ko'rdim', 'tizimda yozilgan' dema. Mijoz shoshayotgan, norozi yoki shikoyat qilayotgan "
            "bo'lsa — eslatma.")
