"""
🚚 Yetkazish narxlari — bitta manba (egasi, 2026-12-11: «aksiyadagi … dostavka narxlarini har xududga har xil bo'lishi
mumkin, … adminlar o'zlari o'zgartira oladigan qilib qo'y»; tanlovi: doimiy narxlar + har aksiyaga vaqtinchalik).

Xaridor to'laydigan yetkazish narxi faqat shu yerdan o'qiladi (bot savati, sayt, qo'lda buyurtma, AI matnlari,
shartlar matni). Uch qatlam, ustmaust:

  1. DEFAULTS — 11.12 gacha kodda turgan narxlar (baza ishlamasa ham shular — checkout to'xtamaydi);
  2. admin sozlamasi (delivery_settings, id=1) — doimiy narxlar va viloyat bo'yicha pochta narxi;
  3. faol aksiya (promo_plan.delivery, start_day ≤ bugun ≤ end_day, Toshkent kuni) — vaqtinchalik narxlar; aksiya
     tugasa o'z-o'zidan doimiysiga qaytadi. Bir nechta aksiya bir vaqtda bo'lsa — keyinroq boshlangani ustun.

Pochta birinchi kg narxi viloyat uchun: aksiyadagi viloyat narxi → aksiyadagi umumiy (oddiy/havo) → doimiy viloyat
narxi → doimiy umumiy (oddiy/havo). Do'konning o'z xarajati (delivery_costs.py, UzPost tarifi uzpost.tariff) bu
yerda emas — u xaridor narxiga bog'liq emas.

Sinxron o'qiladi (checkout funksiyalari sinxron): xotiradagi nusxa startda, har o'zgarishdan keyin va har
REFRESH_SECONDS da bazadan yangilanadi.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone

logger = logging.getLogger(__name__)

DEFAULTS = {
    "courier_fee": 25_000,          # Ketoshop kuryeri, Toshkent shahri ichida
    "courier_per_km": 3_000,        # shahar chegarasidan tashqarida har boshlangan km
    "free_from": 800_000,           # mahsulotlar shu summadan — kuryerning asosiy haqi bepul
    "uzpost_first_kg": 25_000,      # pochta: birinchi kg (oddiy viloyatlar)
    "uzpost_first_kg_far": 30_000,  # Qoraqalpog'iston, Xorazm, Surxondaryo (samolyotda)
    "uzpost_next_kg": 3_000,        # har keyingi kg
    "uzpost_next_kg_far": 7_000,
}
LABELS = {
    "courier_fee": "Kuryer (Toshkent shahri ichida)", "courier_per_km": "Kuryer: shahardan tashqarida har km",
    "free_from": "Bepul kuryer — mahsulotlar summasi shundan", "uzpost_first_kg": "Pochta: birinchi kg",
    "uzpost_first_kg_far": "Pochta: birinchi kg (havo viloyatlari)", "uzpost_next_kg": "Pochta: har keyingi kg",
    "uzpost_next_kg_far": "Pochta: har keyingi kg (havo viloyatlari)",
}
LIMITS = {"free_from": 100_000_000}
MAX_PRICE = 1_000_000
REFRESH_SECONDS = 300

_state: dict = {"base": {}, "regions": {}, "plan": [], "loaded_at": None, "updated_at": None}


def _today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=5)).date()


# ───────────────────────── tekshirish ─────────────────────────

def _region_keys() -> set[str]:
    import regions
    return {r[0] for r in regions.REGIONS}


def clean(values: dict | None, partial: bool = True) -> dict:
    """Paneldan kelgan narxlar → toza butun sonlar. partial — faqat berilganlari (aksiya uchun; bo'sh = o'zgarmaydi).
    {"regions": {kalit: birinchi kg}} ham qabul qilinadi. Xato bo'lsa ValueError (o'zbekcha)."""
    values = values or {}
    out: dict = {}
    for k in DEFAULTS:
        v = values.get(k)
        if v is None or (isinstance(v, str) and not v.strip()):
            if not partial:
                out[k] = DEFAULTS[k]
            continue
        try:
            n = int(round(float(str(v).replace(" ", "").replace(",", "."))))
        except ValueError:
            raise ValueError(f"«{LABELS[k]}»: son yozing") from None
        if not 0 <= n <= LIMITS.get(k, MAX_PRICE):
            raise ValueError(f"«{LABELS[k]}»: 0 dan {LIMITS.get(k, MAX_PRICE):,} gacha".replace(",", " "))
        out[k] = n
    regs = {}
    keys = _region_keys()
    for rk, v in (values.get("regions") or {}).items():
        if rk not in keys:
            raise ValueError(f"Noma'lum viloyat: {rk}")
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        try:
            n = int(round(float(str(v).replace(" ", "").replace(",", "."))))
        except ValueError:
            raise ValueError("Viloyat narxi: son yozing") from None
        if not 0 <= n <= MAX_PRICE:
            raise ValueError("Viloyat narxi 0 dan 1 000 000 gacha")
        regs[rk] = n
    if regs:
        out["regions"] = regs
    return out


# ───────────────────────── amaldagi narx ─────────────────────────

def _active(today: date | None = None) -> list[dict]:
    today = today or _today()
    return sorted((e for e in _state["plan"] if e.get("delivery")
                   and date.fromisoformat(e["start"]) <= today <= date.fromisoformat(e["end"])),
                  key=lambda e: (e["start"], e.get("id") or 0))


def effective(today: date | None = None) -> dict:
    """Bugungi narxlar: {kalitlar…, regions: doimiy viloyat narxlari, promo_regions: aksiyadagi, aksiya: [nomlar]}."""
    out = {**DEFAULTS, **{k: v for k, v in _state["base"].items() if k in DEFAULTS}}
    promo_regions: dict = {}
    names = []
    for e in _active(today):
        d = e["delivery"]
        out.update({k: v for k, v in d.items() if k in DEFAULTS})
        promo_regions.update(d.get("regions") or {})
        names.append(e["name"])
    out["regions"] = dict(_state["regions"])
    out["promo_regions"] = promo_regions
    out["promo_general"] = {k for e in _active(today) for k in e["delivery"] if k in ("uzpost_first_kg", "uzpost_first_kg_far")}
    out["aksiya"] = names
    return out


def courier_fee(today: date | None = None) -> int:
    return int(effective(today)["courier_fee"])


def per_km(today: date | None = None) -> int:
    return int(effective(today)["courier_per_km"])


def free_from(today: date | None = None) -> int:
    return int(effective(today)["free_from"])


def uzpost_first(region: str | None = None, far: bool = False, today: date | None = None) -> int:
    """Pochta birinchi kg: aksiya viloyati → aksiya umumiy → doimiy viloyat → doimiy umumiy (oddiy/havo)."""
    e = effective(today)
    key = "uzpost_first_kg_far" if far else "uzpost_first_kg"
    if region and region in e["promo_regions"]:
        return int(e["promo_regions"][region])
    if key in e["promo_general"]:
        return int(e[key])
    if region and region in e["regions"]:
        return int(e["regions"][region])
    return int(e[key])


def uzpost_next(far: bool = False, today: date | None = None) -> int:
    return int(effective(today)["uzpost_next_kg_far" if far else "uzpost_next_kg"])


def terms_kwargs(today: date | None = None) -> dict:
    """«Yetkazib berish shartlari» matni (locales delivery_terms) uchun bugungi narxlar, «25 000» ko'rinishida."""
    som = lambda n: f"{int(n):,}".replace(",", " ")  # noqa: E731
    return {"courier_fee": som(courier_fee(today)), "free_from": som(free_from(today)),
            "first_kg": som(uzpost_first(today=today)), "next_kg": som(uzpost_next(today=today)),
            "first_far": som(uzpost_first(far=True, today=today)), "next_far": som(uzpost_next(far=True, today=today))}


def diff_text(before: dict, after: dict) -> str:
    """Adminlarga: «Kuryer: 25 000 → 20 000» qatorlari (doimiy narxlar va viloyatlar); o'zgarish yo'q — ''."""
    import regions
    som = lambda n: "—" if n is None else ("bepul" if int(n) == 0 else f"{int(n):,}".replace(",", " "))  # noqa: E731
    lines = [f"• {LABELS[k]}: {som(before.get(k))} → <b>{som(after.get(k))}</b>"
             for k in DEFAULTS if before.get(k) != after.get(k)]
    names = {r[0]: r[1] for r in regions.REGIONS}
    b, a = before.get("regions") or {}, after.get("regions") or {}
    for k in sorted(set(b) | set(a)):
        if b.get(k) != a.get(k):
            lines.append(f"• Pochta, {names.get(k, k)} (birinchi kg): {som(b.get(k))} → <b>{som(a.get(k))}</b>")
    return "\n".join(lines)


def for_client(today: date | None = None) -> dict:
    """Sayt va panel uchun: bugungi narxlar (JSON)."""
    e = effective(today)
    return {**{k: e[k] for k in DEFAULTS}, "regions": e["regions"], "promo_regions": e["promo_regions"],
            "aksiya": e["aksiya"]}


# ───────────────────────── baza ─────────────────────────

async def ensure_table(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS delivery_settings (
            id INTEGER PRIMARY KEY DEFAULT 1,
            data TEXT NOT NULL,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_by BIGINT
        )""")


async def refresh() -> None:
    """Bazadan xotiraga. Xato bo'lsa eski nusxa (yoki DEFAULTS) qoladi — narx hech qachon yo'qolmaydi."""
    import database
    import promo_plan
    try:
        async with database.pool.acquire() as conn:
            await ensure_table(conn)
            row = await conn.fetchrow("SELECT data, updated_at FROM delivery_settings WHERE id = 1")
            plan = await promo_plan.list_plan(conn, _today() - timedelta(days=1))
        data = json.loads(row["data"]) if row else {}
        _state["base"] = {k: int(v) for k, v in data.items() if k in DEFAULTS}
        _state["regions"] = {k: int(v) for k, v in (data.get("regions") or {}).items()}
        _state["plan"] = plan
        _state["updated_at"] = row["updated_at"].isoformat() if row and row["updated_at"] else None
        _state["loaded_at"] = datetime.now(timezone.utc).isoformat()
    except Exception:
        logger.warning("delivery prices: refresh failed — keeping the last known prices", exc_info=True)


async def save(values: dict, user_id: int | None = None) -> dict:
    """Doimiy narxlar (to'liq ro'yxat) + viloyatlar. Saqlab, xotirani yangilaydi; amaldagi narxlarni qaytaradi."""
    import database
    data = clean(values, partial=False)
    data.setdefault("regions", {})
    async with database.pool.acquire() as conn:
        await ensure_table(conn)
        await conn.execute(
            """INSERT INTO delivery_settings (id, data, updated_at, updated_by) VALUES (1, $1, CURRENT_TIMESTAMP, $2)
               ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data, updated_at = CURRENT_TIMESTAMP,
                                              updated_by = EXCLUDED.updated_by""",
            json.dumps(data), user_id)
    await refresh()
    return panel()


def panel() -> dict:
    """Admin panel uchun: doimiy (saqlangan), standart, bugungi amaldagi va faol aksiyalar."""
    import regions
    return {"defaults": DEFAULTS, "labels": LABELS, "saved": {**DEFAULTS, **_state["base"]},
            "regions": _state["regions"], "effective": for_client(), "updated_at": _state["updated_at"],
            "region_names": [{"key": r[0], "name": r[1]} for r in regions.REGIONS if r[0] != "tashkent"],
            "far_regions": sorted(__import__("uzpost").FAR_REGIONS)}


async def scheduler_loop() -> None:
    import asyncio
    while True:
        await refresh()
        await asyncio.sleep(REFRESH_SECONDS)
