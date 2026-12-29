"""🌿 Toza steviya — katta hajm so'ralganda (egasi, 2026-12-29).

"Toza steviani avval aytganimdek eng katta qadoq bizda 70gr bo'lsa, shularni qo'shib mijoz 1kg so'ragan bo'lsa
70gr ni 1kg chiqquncha ko'paytirish kerak va narxini aytish kerak, hozircha o'rtacha toza stevia narxi 130-150$
atrofida chiqishi mumkin aniq narxini telefon orqali chiqarib beramiz".

Instagram Direct'da AI «1 kg qadog'i yo'q» deb oddiy «Steviya 1000g» ni taklif qilgan — bu boshqa mahsulot
(shirinlashtiruvchi aralashma). Endi: toza steviya + og'irlik (100 g dan ko'p) so'ralsa, AI ga aniq hisob beriladi:
eng katta toza steviya qadog'i × kerakli son = gramm va jami narx, ulgurji 1 kg taxminiy narxi va telefonlar.
Hisob katalogdan (narx — chegirma bilan); qoidaning o'zi — botdagi, saytdagi AI va Instagram Direct uchun bitta.
"""
from __future__ import annotations

import math
import re

import database
import pack_math
from config import SUPPORT_PHONES

BULK_USD = "130–150 $"          # 1 kg toza steviya, ulgurji — taxminan (aniq narx telefonda)
MIN_GRAMS = 100

_PURE = re.compile(r"(?:toza|тоза|чист\w*|pure)\s*(?:stevi|стеви)", re.IGNORECASE)
_WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|кг|kilo\w*|кило\w*|gr|g|гр|г|gramm|грамм)(?![a-zа-я])", re.IGNORECASE)


def wanted_grams(text: str | None) -> float | None:
    """Toza steviya va og'irlik so'ralgan bo'lsa — grammda, aks holda None."""
    text = text or ""
    if not _PURE.search(text):
        return None
    best = None
    for m in _WEIGHT.finditer(text):
        try:
            n = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        mark = m.group(2).lower()
        grams = n * 1000 if mark.startswith(("k", "к")) else n
        best = max(best or 0, grams)
    return best if best and best >= MIN_GRAMS else None


def is_pure(p: dict) -> bool:
    return bool(_PURE.search(f"{p.get('name') or ''} {p.get('name_ru') or ''}"))


def _som(v: float) -> str:
    return f"{int(round(v)):,}".replace(",", " ")


def plan(products: list[dict], grams: float) -> dict | None:
    """Eng katta toza steviya qadog'idan nechta kerak va jami narx."""
    sized = []
    for p in products:
        if not is_pure(p) or p.get("b2b_only"):
            continue
        size = pack_math.pack_size(p.get("name"), p.get("unit"))
        price = float(database.effective_price(float(p.get("price") or 0), p.get("discount_percent"),
                                               p.get("discount_until")) or 0)
        if size and size[1] == "g" and price > 0:
            sized.append((size[0], price, p))
    if not sized:
        return None
    size, price, p = max(sized, key=lambda x: x[0])
    n = math.ceil(grams / size)
    return {"product": p, "size": size, "price": price, "count": n, "grams": n * size, "total": n * price,
            "stock": int(float(p.get("quantity") or 0))}


def hint_for(products: list[dict], text: str | None) -> str:
    grams = wanted_grams(text)
    if not grams:
        return ""
    pl = plan(products, grams)
    want = f"{grams / 1000:g} kg" if grams >= 1000 else f"{grams:g} g"
    lines = [f"[TOZA STEVIYA — mijoz {want} so'rayapti (egasi qoidasi):"]
    if pl:
        size = f"{pl['size']:g}"
        lines.append(f"• Bunday qadoq yo'q, eng katta toza steviya qadog'imiz — {pl['product'].get('name')} ({size} g). "
                     f"«Yo'q» deb to'xtama: {size} g × {pl['count']} ta = {pl['grams']:g} g, "
                     f"{pl['count']} × {_som(pl['price'])} = {_som(pl['total'])} so'm — shu hisobni aniq ayt.")
        if pl["stock"] < pl["count"]:
            lines.append(f"• Omborda hozir {pl['stock']} ta bor — qolganini buyurtma bilan olib kelamiz, telefonda kelishiladi.")
    lines.append(f"• Katta hajmda (ulgurji) 1 kg toza steviya taxminan {BULK_USD} atrofida chiqadi — aniq narxni telefon "
                 f"orqali aytib beramiz: {SUPPORT_PHONES}.")
    lines.append("• Oddiy «Steviya 500g/1000g/2 kg/5 kg» — BOSHQA mahsulot (shirinlashtiruvchi aralashma), toza steviya "
                 "o'rniga taklif qilma; so'ralsa farqini ayt.]")
    return "\n".join(lines)


async def hint(text: str | None) -> str:
    if not wanted_grams(text):
        return ""
    return hint_for(await all_products(), text)


# ───────────── tayyor javob (2026-12-29, ikkinchi tuzatish) ─────────────
# Egasi skrinshot yubordi: "500gr toza stevia nechpul" — AI hisobni olgan, lekin «yo'q, eng katta 40 g»
# deb to'xtagan. Shuning uchun javobni endi AI emas, shu kod yozadi (raqamlar xato bo'lmaydi).
# Eng katta qadoq — faol bo'lmagan yoki tugagan bo'lsa ham (egasi: "eng katta qadoq bizda 70gr").

def _fmt_w(g: float) -> str:
    return f"{g / 1000:g} kg" if g >= 1000 else f"{g:g} g"


def answer_for(products: list[dict], text: str | None, lang: str = "uz") -> str:
    grams = wanted_grams(text)
    if not grams:
        return ""
    pl = plan(products, grams)
    phones = SUPPORT_PHONES
    if lang == "ru":
        lines = []
        if pl:
            lines.append(f"Чистой стевии в упаковке {_fmt_w(grams)} нет — самая большая у нас "
                         f"{_fmt_w(pl['size'])}.")
            lines.append(f"Чтобы набрать {_fmt_w(grams)}: {pl['size']:g} г × {pl['count']} шт = {pl['grams']:g} г — "
                         f"всего {_som(pl['total'])} сум.")
            if pl["stock"] < pl["count"]:
                lines.append(f"Сейчас в наличии {pl['stock']} шт — остальное привезём под заказ.")
        lines.append(f"Оптом 1 кг чистой стевии выходит примерно {BULK_USD} — точную цену скажем по телефону: {phones} 📞")
        return "\n".join(lines)
    lines = []
    if pl:
        lines.append(f"Toza steviyaning {_fmt_w(grams)}lik qadog'i yo'q — eng katta qadog'imiz {_fmt_w(pl['size'])}.")
        lines.append(f"{_fmt_w(grams)} chiqishi uchun: {pl['size']:g} g × {pl['count']} ta = {pl['grams']:g} g — "
                     f"jami {_som(pl['total'])} so'm.")
        if pl["stock"] < pl["count"]:
            lines.append(f"Omborda hozir {pl['stock']} ta bor — qolganini buyurtma bilan olib kelamiz.")
    lines.append(f"Katta hajmda (ulgurji) 1 kg toza steviya taxminan {BULK_USD} atrofida chiqadi — aniq narxni "
                 f"telefon orqali aytib beramiz: {phones} 📞")
    out = "\n".join(lines)
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        out = lat_to_cyr(out)
    return out


async def all_products() -> list[dict]:
    try:
        return await database.admin_list_products(include_inactive=True)
    except Exception:
        return []


async def answer(text: str | None, lang: str = "uz") -> str:
    if not wanted_grams(text):
        return ""
    return answer_for(await all_products(), text, lang)
