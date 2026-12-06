"""❄️ Qishki kun mahsuloti (egasi, 2026-12-06: "endi kunlik mahsulotlarni sovuq
havoga moslarini va qishga moslarini chiqargin eng foydalilarini").

Qish oylarida (WINTER_MONTHS) kun mahsuloti avval shu ro'yxatdan tanlanadi —
yuqoridagisi foydaliroq. Har mahsulotga bir qatorlik «❄️ Qishda: …» izohi
kartochkaga qo'shiladi (kanal va xaridorlarga). Faqat sodda, umumiy ma'lum
faktlar — davolash va'dasi yo'q. Mahsulot nom bo'yicha topiladi (katalog
o'zgarsa ham ishlaydi); RECENT_DAYS ichida chiqqani qaytarilmaydi.
"""
from __future__ import annotations

WINTER_MONTHS = (12, 1, 2)
RECENT_DAYS = 30

# (nomdagi so'zlar, uz, ru) — foydaliroq birinchi.
ITEMS: list[tuple[tuple[str, ...], str, str]] = [
    (("lasos", "losos", "лосос", "ласос"),
     "Qishda quyosh kam — losos D vitamini va omega-3 manbai.",
     "Зимой мало солнца — лосось источник витамина D и омега-3."),
    (("ghee", "гхи", "saryog'", "сариёғ"),
     "Sovuq kunlarda issiq taomlarga — energiya beradi, A va E vitaminlari bor.",
     "Для горячих блюд в холода — даёт энергию, есть витамины A и E."),
    (("dolchin", "koritsa", "корица", "долчин"),
     "Issiq choy va bo'tqaga — isituvchi ziravor.",
     "В горячий чай и кашу — согревающая пряность."),
    (("zig'ir", "зиғир", "льнян", " льна"),       # " льна": not «миндальная», «натуральная»
     "Omega-3 va tola manbai — qishki menyu uchun.",
     "Источник омега-3 и клетчатки — для зимнего меню."),
    (("chia", "чиа"),
     "Omega-3, tola va kaltsiy bor — qishda ham yengil to'yimli.",
     "Есть омега-3, клетчатка и кальций — сытно и легко зимой."),
    (("qovoq urug'", "қовоқ уруғ", "тыкв"),
     "Rux va magniy manbai — qishda kerakli minerallar.",
     "Источник цинка и магния — нужные зимой минералы."),
    (("kunjut", "кунжут"),
     "Kaltsiy va temirga boy.",
     "Богат кальцием и железом."),
    (("yashil grechka", "яшил гречка", "зелёная гречка", "зеленая гречка"),
     "Temir va magniyga boy — issiq bo'tqa uchun.",
     "Богата железом и магнием — для горячей каши."),
    (("kakao", "какао", "qora shokolad", "қора шоколад", "победа"),
     "Magniy manbai — qishki kayfiyat uchun.",
     "Источник магния — для зимнего настроения."),
    (("pasta",),
     "To'yimli yog'lar va oqsil — sovuqda energiya beradi.",
     "Полезные жиры и белок — дают энергию в холода."),
    (("kokos yog'", "кокос ёғ", "кокосовое масло"),
     "Issiq taom va ichimliklarga — tez energiya.",
     "Для горячих блюд и напитков — быстрая энергия."),
    (("sikoriy", "цикор"),
     "Kofeinsiz issiq ichimlik — sovuq kechalar uchun.",
     "Горячий напиток без кофеина — для холодных вечеров."),
    (("javdar", "жавдар", "zakvaska", "закваска", "hamirturush", "ҳамиртуруш"),
     "Uyda issiq, xushbo'y non pishirish uchun.",
     "Для тёплого ароматного хлеба дома."),
    (("asal", "асал"),
     "Iliq choyga oz miqdorda — sovuq kunlarda yoqimli.",
     "Немного в тёплый чай — приятно в холодные дни."),
]

_APOS = str.maketrans({c: "'" for c in "ʻʼ‘’`´"})


def is_winter(day) -> bool:
    return day.month in WINTER_MONTHS


def _norm(text: str | None) -> str:
    return str(text or "").lower().translate(_APOS)


def place(product: dict) -> int | None:
    """Ro'yxatdagi o'rni (0 — eng foydali) yoki None."""
    hay = f" {_norm(product.get('name'))} {_norm(product.get('name_ru'))}"
    for i, (words, _uz, _ru) in enumerate(ITEMS):
        if any(w in hay for w in words):
            return i
    return None


def line(product: dict, lang: str) -> str | None:
    """«❄️ Qishda: …» — mijoz tilida; ro'yxatda bo'lmasa None."""
    i = place(product)
    if i is None:
        return None
    _words, uz, ru = ITEMS[i]
    # «Qishda: Qishda quyosh kam…» edi (egasi 06.12 ko'rdi) — so'z ikki marta chiqmasin.
    if lang == "ru":
        return f"❄️ {ru}" if ru.startswith("Зимой") else f"❄️ Зимой: {ru}"
    text = f"❄️ {uz}" if uz.startswith("Qishda") else f"❄️ Qishda: {uz}"
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


def pick(candidates: list[dict], recent: set[int], score) -> dict | None:
    """Qishga mos, yaqinda chiqmagan, eng foydali (teng bo'lsa — score)."""
    winter = [p for p in candidates if place(p) is not None and p["id"] not in recent]
    if not winter:
        return None
    return min(winter, key=lambda p: (place(p), -score(p)))
