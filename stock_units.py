"""Katta qadoqlar qoldig'i kg'da (egasi, 2026-12-07: «Steviya 5kg: 684 — bu kg … avtomatik 5kg deb
ayira olmaysanmi? kg da qolgancha», tanlovi: «Siz kg ko'rasiz», «Faqat 5kg'lar»).

Ichkarida products.quantity — QADOQ soni (buyurtma, savat broni, bekor qilish, setlar, «N ta qoldi»
shunday ishlaydi va o'zgarmaydi). Nomida 1 kg (1 l) dan katta qadoq bo'lgan mahsulotda (Steviya 5kg)
admin qoldiqni kg'da kiritadi va kg'da ko'radi: kiritishda kg ÷ 5, ko'rsatishda qadoq × 5.
Bitta qadoq sotilsa qoldiq 5 kg kamayadi. 1 kg va undan kichik qadoqlar — o'zgarishsiz (qadoq soni).
"""
from __future__ import annotations

import logging

import pack_math

logger = logging.getLogger(__name__)

MIGRATION_KEY = "qoldiq_kg_katta_qadoq_2026-12-07"


def kg_per_pack(name: str | None, unit: str | None = None) -> float | None:
    """Bir qadoq necha kg (l) — faqat 1 dan katta bo'lsa; aks holda None."""
    try:
        found = pack_math.pack_size(name or "", unit)
    except Exception:
        return None
    if not found:
        return None
    kg = found[0] / 1000.0
    return kg if kg > 1.0 + 1e-9 else None


def _of(p: dict) -> float | None:
    return kg_per_pack(p.get("name"), p.get("unit"))


def to_kg(packs: float, p: dict) -> float:
    f = _of(p)
    return float(packs or 0) * f if f else float(packs or 0)


def from_kg(kg: float, p: dict) -> float:
    """Admin kiritgan kg → bazadagi qadoq soni (katta qadoq bo'lmasa — o'zi)."""
    f = _of(p)
    return round(float(kg or 0) / f, 4) if f else float(kg or 0)


def _num(v: float) -> str:
    v = round(float(v or 0), 1)
    return str(int(v)) if v.is_integer() else f"{v:.1f}"


def stock_text(p: dict, lang: str = "uz") -> str | None:
    """«684 kg (136 qadoq)» — faqat katta qadoqda; boshqasida None (odatdagi ko'rinish qoladi)."""
    f = _of(p)
    if not f:
        return None
    packs = float(p.get("quantity") or 0)
    kg_word = "кг" if lang == "ru" else "kg"
    pack_word = "уп." if lang == "ru" else "qadoq"
    return f"{_num(packs * f)} {kg_word} ({int(packs + 1e-9)} {pack_word})"


async def migrate(conn) -> list[tuple[str, float, float]]:
    """Bir marta: katta qadoqlarning hozirgi qoldig'i (egasi aytganidek kg'da kiritilgan) qadoq soniga
    o'tkaziladi. Kalit va UPDATE bitta tranzaksiyada — ikki marta bo'linmaydi. [(nom, kg, qadoq)]."""
    changed = []
    async with conn.transaction():
        got = await conn.fetchval(
            "INSERT INTO release_notes_sent (key) VALUES ($1) ON CONFLICT DO NOTHING RETURNING key", MIGRATION_KEY)
        if not got:
            return []
        for r in await conn.fetch("SELECT id, name, unit, quantity FROM products"):
            f = kg_per_pack(r["name"], r["unit"])
            if not f or not r["quantity"]:
                continue
            packs = round(float(r["quantity"]) / f, 4)
            await conn.execute("UPDATE products SET quantity = $1 WHERE id = $2", packs, r["id"])
            changed.append((r["name"], float(r["quantity"]), packs))
    for name, kg, packs in changed:
        logger.info("stock_units: %s qoldig'i %s kg → %s qadoq", name, kg, packs)
    return changed


async def notify_admins(bot, changed: list[tuple[str, float, float]]) -> None:
    """Adminlarga bir marta: qaysi mahsulot qoldig'i qanday o'tkazildi (qayta sanash uchun)."""
    import html
    import config
    lines = ["📦 <b>Katta qadoqlar qoldig'i endi kg'da</b>",
             "Sotilganda har qadoq og'irligi ayiriladi (Steviya 5kg → −5 kg). Siz kg'da kiritasiz va ko'rasiz.", ""]
    lines += [f"• {html.escape(n)}: {_num(kg)} kg = {_num(packs)} qadoq" for n, kg, packs in changed]
    lines += ["", "Kiritilgandan beri sotilgan qadoqlar 1 kg deb ayirilgan — aniq bo'lishi uchun qoldiqni bir marta qayta sanab kiritsangiz yaxshi bo'ladi."]
    text = "\n".join(lines)
    for aid in config.ADMIN_IDS:
        try:
            await bot.send_message(aid, text, parse_mode="HTML")
        except Exception:
            pass
