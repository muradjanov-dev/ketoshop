"""Mahsulot so'ralganda — narx bilan taklif, retsept emas (egasi, 2026-12-08: mijoz "Selnozernovoy muka" deb
yozdi, AI non retseptini berdi, "bu holatda nega mahsulotni taklif qilmading?").

Kod kafolati: mijoz retsept / tayyorlash so'ramagan, AI javobida katalogdagi mahsulot tilga olingan, lekin bitta ham
narx yo'q — javob mijozga ketmaydi, AI ga bir marta qayta yozdiriladi (ai_sales._respond tuzatish sikli)."""
from __future__ import annotations

import re

RECIPE_ASK = re.compile(
    r"retsep|resep|рецеп|qanday\s+(?:qil|tayyor|pishir|ishlat)|қандай\s+(?:қил|тайёр|пишир|ишлат)|"
    r"как\s+(?:приготов|сделать|испечь|использ)|pishir|пишир|tayyorla|тайёрла|приготов|ishlatil|ишлатил",
    re.IGNORECASE)
PRICE = re.compile(r"\d[\d\s .,]{2,}\s*(?:so['ʻ’`]?m|сўм|сум|som)\b", re.IGNORECASE)
# Egasi, 2026-12-17 (kunlik tekshiruv 6/10): bu kafolat mijoz BOSHQA narsa so'raganda ham narxli
# ro'yxat yozdirar edi — "Гр канчадан нонларни" (gramm) → narx, "?" → ro'yxat, "заказда пселиум" →
# taklif, "savat qashib 1000gr" → boshqa mahsulotlar. Endi bu savollarda ishlamaydi: gramm/og'irlik,
# buyurtma, savat amali, tarkib/foyda, juda qisqa yoki tushunarsiz xabar.
NOT_OFFER = re.compile(
    r"\bgr\b|\bгр\b|gramm|грам|necha\s*g|og'?ir|вес|сколько\s+гр|"
    r"buyurtm|zakaz|заказ|буюртм|"
    r"savat|корзин|qo'?sh|добав|olib\s*tash|удал|"
    r"tarkib|состав|таркиб|kaloriy|калор|foyda|польз|зарар|zarar|"
    r"yetkaz|доставк|етказ|kuryer|курьер|pochta|почт|to'?lov|оплат|chek|чек",
    re.IGNORECASE)
MIN_LETTERS = 4         # "?", "ha", "ok" — mavzu oldingi xabarda, ro'yxat emas


def is_offer_ask(customer_text: str) -> bool:
    """Mijoz xabari mahsulot so'rovimi (narxli taklif o'rinlimi)."""
    text = (customer_text or "").translate(_APOS)
    if len(re.findall(r"[^\W\d_]", text)) < MIN_LETTERS:
        return False
    return not NOT_OFFER.search(text)


SHORT = 80              # mahsulot so'rovi qisqa bo'ladi; uzun xabar — boshqa mavzu bo'lishi mumkin
_APOS = str.maketrans({"ʻ": "'", "’": "'", "`": "'", "ʼ": "'", "‘": "'"})

FIX = ("Mijoz mahsulot so'radi, retsept so'ramadi. Avval mijozning savoliga aynan javob ber. Keyin javobingda "
       "tilga olgan mahsulotlarni ({names}) katalogdagi narxi bilan qisqa ro'yxat qilib ayt va savatga qo'shishni "
       "muloyim taklif qil ('Savatga qo'shib qo'yaymi?'). Mijoz tayyor mahsulot so'ragan bo'lsa — tayyor mahsulotni, "
       "xomashyo (un, shakar o'rnini bosuvchi) emas. Retsept va uzun maslahat berma — faqat mijoz o'zi so'rasa. Qayta yoz.")


def _norm(text: str) -> str:
    return " ".join((text or "").translate(_APOS).lower().split())


def _key(name: str) -> str:
    """Mahsulot nomining birinchi ikki so'zi ('Kepakli bug'doy uni 500g «…»' → "kepakli bug'doy")."""
    words = re.findall(r"[^\W\d_][\w']*", _norm(name))
    return " ".join(words[:2])


def unpriced(reply: str, customer_text: str, products: list[dict]) -> list[str]:
    """Narxsiz tilga olingan katalog mahsulotlari (bo'sh — hammasi joyida yoki retsept so'ralgan)."""
    if (not reply or len((customer_text or "").strip()) > SHORT or RECIPE_ASK.search(customer_text or "")
            or PRICE.search(reply) or not is_offer_ask(customer_text)):
        return []
    low = _norm(reply)
    names: list[str] = []
    for p in products:
        key = _key(p.get("name") or "")
        if len(key) >= 6 and key in low and p["name"] not in names:
            names.append(p["name"])
    return names[:4]


def fix_text(names: list[str]) -> str:
    return FIX.format(names=", ".join(names))


RULE = ("MAHSULOT SO'RALSA — TAKLIF (egasi, 2026-12-08): mijoz faqat mahsulot nomi yoki turini yozsa (masalan "
        "'selnozernovoy muka', 'kokos uni bormi', 'eritritol') — bu xarid so'rovi: katalogdan mosini (lotincha "
        "yozilgan ruscha nom ham bo'lishi mumkin: 'selnozernovoy' = цельнозерновая = kepakli/butun donli un) narxi "
        "bilan ayt va savatga qo'shishni taklif qil. Retsept faqat mijoz so'rasa.")
