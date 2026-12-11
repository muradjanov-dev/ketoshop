"""
📅 Rejadagi aksiyalar (egasi, 2026-12-11: «aksiyalarni oldindan kiritish funksiyasini qil»).

Nega: noyabrdagi aksiya haftalarida sotuv 1.5–2 barobar oshdi, prognoz esa buni oldindan bilmagani uchun eng katta
xatolar shu haftalarda bo'ldi. Admin aksiyani oldindan kiritadi: nomi, boshlanish va tugash kuni, o'rtacha chegirma
(sotuvning necha foizi chegirma bo'lib ketadi — masalan, «hamma mahsulotga 10%» → 10).

Prognozga qanday kiradi:
  * Haftalik model (prognoz.js ↔ forecast_engine.py): kelajak haftaning «aksiya darajasi» = max(odatdagi, reja).
    Daraja birligi tarixdagidek: chegirma ulushi ÷ model.discount_unit (0.1), ko'pi bilan 1.5. Aksiya ta'siri
    (koeffitsient) tarixdagi chegirmali haftalardan o'lchangan — reja faqat «qachon va qancha»ni aytadi.
  * Kunlik xabar (forecast_report / forecast_daily): rejadagi kunlarga tarixdan o'lchangan kunlik aksiya ta'siri.
Reja prognozdan boshqa hech narsaga tegmaydi (narx, chegirma, xabar yuborish — yo'q).
"""
from __future__ import annotations

from datetime import date, timedelta

MAX_PCT = 50.0          # o'rtacha chegirma ulushi — 50% dan ko'p bo'lmaydi
MAX_UNITS = 1.5         # tarixdagi chegara bilan bir xil (prognoz.js series: promo ≤ 1.5)
MAX_DAYS = 92
DISCOUNT_UNIT = 0.1


async def ensure_table(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS promo_plan (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            start_day DATE NOT NULL,
            end_day DATE NOT NULL,
            discount_pct DOUBLE PRECISION NOT NULL,
            note TEXT,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")


def _row(r) -> dict:
    return {"id": r["id"], "name": r["name"], "start": r["start_day"].isoformat(), "end": r["end_day"].isoformat(),
            "pct": float(r["discount_pct"]), "note": r["note"] or ""}


async def list_plan(conn, since: date | None = None) -> list[dict]:
    """Rejalar (since dan keyin tugaydiganlar), boshlanishi bo'yicha."""
    await ensure_table(conn)
    rows = await conn.fetch(
        "SELECT id, name, start_day, end_day, discount_pct, note FROM promo_plan "
        "WHERE ($1::date IS NULL OR end_day >= $1) ORDER BY start_day, id", since)
    return [_row(r) for r in rows]


def validate(body: dict, today: date) -> dict:
    """Paneldan kelgan yozuv → toza qiymatlar; xato bo'lsa ValueError (o'zbekcha, panel shuni ko'rsatadi)."""
    name = str(body.get("name") or "").strip()[:120]
    if not name:
        raise ValueError("Aksiya nomini yozing")
    try:
        start = date.fromisoformat(str(body.get("start") or ""))
        end = date.fromisoformat(str(body.get("end") or body.get("start") or ""))
    except ValueError:
        raise ValueError("Sanalarni YYYY-MM-DD ko'rinishida kiriting") from None
    if end < start:
        raise ValueError("Tugash kuni boshlanishidan oldin bo'lmasin")
    if end < today:
        raise ValueError("O'tib ketgan aksiya — prognozga ta'sir qilmaydi (tarixdagisini tizim o'zi biladi)")
    if (end - start).days + 1 > MAX_DAYS:
        raise ValueError(f"Bitta aksiya ko'pi bilan {MAX_DAYS} kun")
    try:
        pct = float(str(body.get("pct")).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("O'rtacha chegirmani foizda yozing (masalan 10)") from None
    if not 0 < pct <= MAX_PCT:
        raise ValueError(f"O'rtacha chegirma 0 dan katta va {MAX_PCT:.0f}% dan oshmasin")
    return {"name": name, "start": start, "end": end, "pct": pct, "note": str(body.get("note") or "").strip()[:300]}


async def add(conn, e: dict) -> int:
    await ensure_table(conn)
    return await conn.fetchval(
        "INSERT INTO promo_plan (name, start_day, end_day, discount_pct, note) VALUES ($1, $2, $3, $4, $5) RETURNING id",
        e["name"], e["start"], e["end"], e["pct"], e["note"] or None)


async def delete(conn, plan_id: int) -> bool:
    await ensure_table(conn)
    return await conn.fetchval("DELETE FROM promo_plan WHERE id = $1 RETURNING id", plan_id) is not None


# ───────────────────────── prognozga ─────────────────────────

def units(pct: float, discount_unit: float = DISCOUNT_UNIT) -> float:
    """O'rtacha chegirma % → aksiya darajasi (tarixdagi disc_share ÷ discount_unit bilan bir xil o'lchov)."""
    return max(0.0, min(MAX_UNITS, (pct / 100) / (discount_unit or DISCOUNT_UNIT)))


def day_units(plan: list[dict], day: date, discount_unit: float = DISCOUNT_UNIT) -> float:
    """Shu kundagi reja darajasi (bir-birini qoplasa — eng kattasi, qo'shilmaydi)."""
    best = 0.0
    for e in plan or []:
        if date.fromisoformat(e["start"]) <= day <= date.fromisoformat(e["end"]):
            best = max(best, units(float(e["pct"]), discount_unit))
    return best


def week_units(plan: list[dict], monday: date, discount_unit: float = DISCOUNT_UNIT) -> float:
    """Hafta darajasi = kunlik darajalar o'rtachasi (3 kunlik aksiya → 3/7). prognoz.js planWeek bilan bir xil."""
    s = 0.0
    for i in range(7):                 # oddiy yig'indi (JS bilan bitma-bit bir xil; Python sum() boshqacha qo'shadi)
        s += day_units(plan, monday + timedelta(days=i), discount_unit)
    return s / 7
