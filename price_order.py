"""Chegirmadagi mahsulot: avval asl narx, keyin chegirmali (egasi, 2026-12-02: "chegirmadagi steviyani xar doim
avval asl narxini keyin chegirmadagi narxini ko'rsatgin, odamlar chegirmani his qilishlari uchun, barcha yerda!").

Kartochka, qidiruv, eslatma, sayt — shablonlar o'zi shunday yozadi. AI javoblari (bot, sayt, guruh, Instagram
izohi va Direct, kanal posti) uchun bu yerda kod kafolati: gapda chegirmadagi mahsulot nomi va uning yangi narxi bor-u,
asl narxi yo'q yoki undan keyin kelsa — "300 000 → 150 000" qilib to'g'rilanadi.

Chegirmalar ro'yxati keshda (REFRESH soniyada yangilanadi, loop); kesh bo'sh bo'lsa matnga tegilmaydi.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

logger = logging.getLogger(__name__)

REFRESH = 300
RULE = ("NARX TARTIBI (egasi, 2026-12-02): chegirmadagi mahsulot narxini HAR DOIM avval asl narx, keyin chegirmali "
        "narx bilan yoz, mijoz chegirmani his qilsin: «Steviya 2 kg: 300 000 → 150 000 so'm (−50%)». Yangi narxni "
        "yolg'iz yoki asl narxdan oldin yozma.")

_cache: dict = {"at": 0.0, "pairs": []}
_SENT = re.compile(r"[^.!?\n]+[.!?]*\n?|\n")
_OLD_TAIL = (r"[\s,;(—–-]*(?:asl narxi|asl|avvalgi narxi|eski narxi|avval|oldin|о'рнига|асл нархи|аввалги нархи|эски нархи|"
             r"аввал|олдин|было|вместо|старая цена)?\s*(?:{old})\s*(?:so'm|so‘m|сўм|сум|UZS)?\s*(?:edi|эди|emas|эмас|"
             r"было)?\s*\)?")


def _fmt(n: float) -> str:
    return f"{int(round(float(n))):,}".replace(",", " ")


def _num(n: float) -> str:
    """150 000 / 150000 / 150.000 / 150,000 — bitta raqam qolipi."""
    digits = str(int(round(float(n))))
    head, tail = digits[:-3], digits[-3:]
    if not head:
        return rf"(?<!\d){digits}(?!\d)"
    return rf"(?<!\d)(?<!\d\s)(?<!\d[.,]){head}[\s .,]?{tail}(?!\d)"


def _names(name: str) -> list[str]:
    import comment_ai
    from translit import lat_to_cyr
    fam = comment_ai.family(name)
    words = {fam, lat_to_cyr(fam).lower()}
    words |= {w.replace("iya", "ia") for w in list(words)} | {w.replace("ия", "иа") for w in list(words)}
    return sorted((w for w in words if len(w) >= 4), key=len, reverse=True)


def build_pairs(products: list[dict]) -> list[dict]:
    """Faol chegirmadagi mahsulotlar: nomlari (lotin/kirill), asl va yangi narx."""
    import database
    out = []
    for p in products:
        if p.get("b2b_only"):
            continue
        pct = database.active_discount(p.get("discount_percent"), p.get("discount_until"))
        if not pct:
            continue
        new = database.effective_price(float(p["price"]), pct, p.get("discount_until"))
        if round(new) >= round(float(p["price"])):
            continue
        names = _names(p.get("name") or "")
        if names:
            out.append({"names": names, "old": float(p["price"]), "new": new})
    return out


async def refresh() -> None:
    import database
    try:
        _cache.update(pairs=build_pairs(await database.admin_list_products(include_inactive=False)), at=time.time())
    except Exception:
        logger.warning("price order: discounts not loaded", exc_info=True)


async def loop() -> None:
    while True:
        await refresh()
        await asyncio.sleep(REFRESH)


def _fix_sentence(s: str, pair: dict) -> str:
    # 2026-12-03: «Steviya 1000g - 150 000 → 105 000» dagi 150 000 — 1 kg ning asl narxi (2 kg ning yangisiga
    # teng), u yerga «300 000 →» qo'shilib ketgan edi. Strelka yonidagi raqam — boshqa juftlik, tegilmaydi.
    new = next((m for m in re.finditer(_num(pair["new"]), s)
                if not re.match(r"\s*(?:so'm|so‘m|сўм|сум|UZS)?\s*(?:→|->|=>)", s[m.end():], re.IGNORECASE)
                and not re.search(r"(?:→|->|=>)\s*(?:<[^>]+>)?\s*$", s[:m.start()])), None)
    if not new:
        return s
    old_re = _num(pair["old"])
    old = re.search(old_re, s)
    if old and old.start() < new.start():
        return s                                             # allaqachon to'g'ri tartib
    if old:
        tail = re.compile(_OLD_TAIL.replace("{old}", old_re), re.IGNORECASE)
        m = next((t for t in tail.finditer(s, new.end()) if re.search(old_re, t.group(0))), None)
        if m:
            s = s[:m.start()] + s[m.end():]
        new = next((m for m in re.finditer(_num(pair["new"]), s)
                    if not re.match(r"\s*(?:so'm|so‘m|сўм|сум|UZS)?\s*(?:→|->|=>)", s[m.end():], re.IGNORECASE)), None)
        if not new:
            return s
    return f"{s[:new.start()]}{_fmt(pair['old'])} → {s[new.start():]}"


def fix(text: str | None, pairs: list[dict] | None = None) -> str:
    """Matndagi har gapda chegirmali narxdan oldin asl narx turishini ta'minlaydi."""
    pairs = _cache["pairs"] if pairs is None else pairs
    if not text or not pairs:
        return text or ""
    out = []
    low = text.lower()
    pairs = [p for p in pairs if any(n in low for n in p["names"])]     # mahsulot javobda tilga olingan
    if not pairs:
        return text
    for s in _SENT.findall(text):
        for pair in pairs:
            s = _fix_sentence(s, pair)
        out.append(s)
    fixed = "".join(out)
    return re.sub(r"[ \t]{2,}", " ", fixed) if fixed != text else text
