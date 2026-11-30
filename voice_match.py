"""Ovozli buyurtma: aytilgan mahsulot — AI tanlagani shumi? (pure functions)

Egasi, 2026-11-30: "Toza steviya degandim oddiy steviani oldi, bu xato" —
«besh kilo Toza Steviya» → STEVIYA 5kg. AI tanlaydi, KOD tekshiradi; shubha
bo'lsa admindan so'raladi:

  * aytilgan so'z («toza») do'konda bor, lekin tanlangan mahsulot nomida yo'q;
  * aytilganiga xuddi shunday (yoki yaqinroq) mos boshqa mahsulot bor
    («grechka uni» — oddiymi, yashilmi);
  * aytilgan o'lcham qadoqqa to'g'ri kelmaydi yoki o'lcham aytilmagan-u, bir
    nechta o'lchami bor.

Kilogrammdan qadoq sonini ham kod hisoblaydi (quantity), AI emas.
Admin tanlagani eslab qolinadi (learned) va keyingi safar birinchi turadi.
"""
from __future__ import annotations

import math

import pack_math
from search_text import _osa, fold

MAX_CANDIDATES = 8

# Numbers, sizes and words every product could carry: they tell no product apart.
_STOP = {fold(w) for w in (
    "bir ikki uch to'rt besh olti yetti sakkiz to'qqiz o'n yigirma o'ttiz qirq ellik oltmish yetmish sakson to'qson yuz ming "
    "yarim chorak bitta ikkita uchta to'rtta beshta oltita yettita sakkizta to'qqizta o'nta yarimta "
    "kilo kilolik kg kgli kilogramm kilogrammlik gr gramm grammlik g gramli litr litrli litrlik ml millilitr l "
    "dona donadan ta tadan paket pachka qadoq qadoqli quti banka va ham yana keyin xo'p uchun "
    "shakarsiz tabiiy keto parhez sifatli кг гр г мл л").split()}


def words(text) -> list[str]:
    out: list[str] = []
    for w in fold(text).split():
        if len(w) >= 2 and not any(c.isdigit() for c in w) and w not in _STOP and w not in out:
            out.append(w)
    return out


def same(a: str, b: str) -> bool:
    """«kepak» = «kepakli», «un» = «uni», «eritrtitol» = «eritritol»."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    if long.startswith(short) and (len(short) >= 4 or (len(short) >= 2 and len(long) - len(short) <= 1)):
        return True
    return len(short) >= 6 and abs(len(a) - len(b)) <= 1 and _osa(a, b) <= 1


def _has(word: str, keys) -> bool:
    return any(same(word, k) for k in keys)


def _keys(p: dict) -> list[str]:
    return words(p.get("name")) + words(p.get("name_ru"))


def family(p: dict) -> tuple:
    """The product without its pack size."""
    return tuple(sorted(words(p.get("name"))))


def _extras(p: dict, said: list[str]) -> set[str]:
    return {w for w in words(p.get("name")) if not _has(w, said)}


def _telling(said: list[str], catalog: list[dict]) -> list[str]:
    """Said words that stand in some product's name."""
    keys = [_keys(p) for p in catalog]
    return [w for w in said if any(_has(w, k) for k in keys)]


def quantity(product: dict, qty, pack_g=0, total_g=0) -> tuple[float, bool]:
    """(number of packs, does it come out exactly as said)."""
    qty, pack_g, total_g = float(qty or 0), float(pack_g or 0), float(total_g or 0)
    size = pack_math.pack_size(product.get("name"), product.get("unit"))
    if total_g > 0:
        if not size:
            return (qty or 1.0), False
        n = total_g / size[0]
        if n > 0.99 and abs(n - round(n)) < 0.01:
            return float(round(n)), True
        return float(max(1, math.ceil(n - 1e-9))), False
    if pack_g > 0 and size and abs(size[0] - pack_g) > pack_g * 0.01:
        n = pack_g / size[0]
        if qty in (0, 1) and n > 1 and abs(n - round(n)) < 0.01:       # "besh kilolik" of a 1 kg pack
            return float(round(n)), True
        return (qty or 1.0), False
    return (qty or 1.0), True


def rank(said: str, catalog: list[dict], pack_g=0, total_g=0, learned: dict | None = None,
         limit: int = MAX_CANDIDATES) -> list[int]:
    """Product ids that fit the said words, the closest first."""
    spoken = words(said)
    telling = _telling(spoken, catalog)
    if not telling:
        return []
    rows = []
    known = (learned or {}).get(key(said)) or {}
    for i, p in enumerate(catalog):
        hit = sum(_has(w, _keys(p)) for w in telling)
        if not hit:
            continue
        fits = quantity(p, 1, pack_g, total_g)[1]
        rows.append((-known.get(int(p["id"]), 0), -hit, len(_extras(p, spoken)), bool(p.get("b2b_only")),
                     not fits, i, int(p["id"])))
    rows.sort()
    best = -min((r[1] for r in rows), default=0)
    return [r[-1] for r in rows if r[0] < 0 or -r[1] == best][:limit]


def doubt(said: str, product: dict, catalog: list[dict], pack_g=0, total_g=0, learned: dict | None = None) -> str:
    """Why the admin must be asked about this pick; "" — it is clear."""
    if product.get("b2b_only"):
        return "ulgurji mahsulot"
    spoken = words(said)
    if not _trusted(said, product, catalog, learned):
        missing = [w for w in _telling(spoken, catalog) if not _has(w, _keys(product))]
        if missing:
            return f"«{missing[0]}» aytilgan, bu boshqa mahsulotda"
        mine = _extras(product, spoken)
        if mine:
            covered = _telling(spoken, [product])
            for q in catalog:
                if q.get("b2b_only") or family(q) == family(product):
                    continue
                theirs = _extras(q, spoken)
                if theirs != mine and len(theirs) <= len(mine) and all(_has(w, _keys(q)) for w in covered) \
                        and quantity(q, 1, pack_g, total_g)[1]:
                    return "o'xshash mahsulot bor"
    if not quantity(product, 1, pack_g, total_g)[1]:
        return "aytilgan o'lcham qadoqqa to'g'ri kelmadi"
    if not pack_g and not total_g:
        sizes = {pack_math.pack_size(q.get("name"), q.get("unit")) for q in catalog
                 if not q.get("b2b_only") and family(q) == family(product)}
        if len(sizes) > 1:
            return "o'lchami aytilmagan"
    return ""


# ───────────────────────── admin tanlovidan o'rganish ─────────────────────────

def key(said: str) -> str:
    return " ".join(sorted(words(said)))[:120]


def _trusted(said: str, product: dict, catalog: list[dict], learned: dict | None) -> bool:
    """The admin has picked this product (any size) for these words twice, and never another."""
    known = (learned or {}).get(key(said)) or {}
    by_id = {int(p["id"]): p for p in catalog}
    families = {family(by_id[i]) for i in known if i in by_id}
    return families == {family(product)} and sum(known.values()) >= 2
