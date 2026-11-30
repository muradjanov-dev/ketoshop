"""Mijoz minnatdorchilik bildirsa — samimiy tashakkur.

Egasi, 2026-11-24: "botdan kelgan minnatdorchilik izohlariga samimiy tashakkur
va bu bizni va jamoamizni ko'proq insonlarga sog'lom va 100% tabiiy
mahsulotlarni yetkazib berishga va insonlarni sog'lomroq bo'lishlariga
qo'limizdan kelgancha harakat qilamiz degandek javob ber", "samimiy chiqsin",
"Assalomu alaykum dan boshla, agar salom berilgan bo'lsa avval alik ol".

Qayerda: AI chatda faqat "rahmat" (avval javobsiz qolardi), 4-5 yulduzli
sharh izohi va 8-10 balli NPS izohi. 2026-11-30: shiorli uzun matn notabiiy
chiqdi (egasi rozi) — endi qisqa, salom faqat salomga. Bir kunda ikkinchi "rahmat" ga — qisqa iliq javob, nutq emas.
"""
import random
import re
import time

from translit import lat_to_cyr

FULL = [
    ("Arzimaydi, xursand bo'ldik 💚 Sog' bo'ling!", "Не за что, нам очень приятно 💚 Будьте здоровы!"),
    ("Sizga katta rahmat, kuningiz xayrli o'tsin 🌿", "Вам большое спасибо, хорошего дня 🌿"),
    ("Sizga ham rahmat! Yordam berganimizdan xursandmiz 😊", "И вам спасибо! Рады, что смогли помочь 😊"),
]
SHORT = [
    ("Sizga ham katta rahmat! 😊 Sog'lig'ingiz mustahkam bo'lsin 💚",
     "И вам большое спасибо! 😊 Крепкого здоровья 💚"),
    ("Arzimaydi, doim xizmatingizdamiz 🌿",
     "Всегда рады помочь 🌿"),
    ("Sizga rahmat! Biror savol bo'lsa, bemalol yozib yuborsangiz bo'ladi 😊",
     "Спасибо вам! Если появятся вопросы, пишите, пожалуйста 😊"),
]
FULL_EVERY = 24 * 3600          # to'liq javob bir odamga kuniga bir marta

_GREETING = re.compile(
    r"^\W*(?:as+alomu?\s*alaykum|as+alom|salom|ассалому?\s*алайкум|ассалом|салом|"
    r"здравствуй\w*|привет\w*|добр(?:ый|ое|ого)\s+(?:день|утро|вечер))\b",
    re.IGNORECASE)
_THANKS = re.compile(
    r"^\W*(?:(?:as+alomu?\s*alaykum|as+alom|salom|ассалому?\s*алайкум|ассалом|салом|"
    r"здравствуй\w*|добр(?:ый|ое|ого)\s+(?:день|утро|вечер))\W*)?"
    r"(?:(?:katta|kattakon|juda|chin\s+dildan|катта|жуда|большое|огромное)\s+)?"
    r"(?:rahmat|raxmat|rahmet|tashakkur|minnatdorman|спасибо|спс|благодарю|рахмат|раҳмат|ташаккур)"
    r"(?:\s+(?:katta|kattakon|sizga|sizlarga|сизга|катта|большое|вам|juda\s+ham))*\W*$",
    re.IGNORECASE)
_RUSSIAN = re.compile(r"спасибо|спс|благодар|здравствуй|привет|добр", re.IGNORECASE)
_CYRILLIC = re.compile(r"[а-яёўқғҳ]", re.IGNORECASE)

_last_full: dict[int, float] = {}


def is_thanks(text: str | None) -> bool:
    """Faqat minnatdorchilik (salom bilan bo'lishi mumkin): "rahmat",
    "Assalomu alaykum, katta rahmat", "спасибо большое"."""
    return bool(_THANKS.match(text or ""))


def language(text: str | None, fallback: str) -> str:
    """Mijoz qaysi tilda yozgan bo'lsa — o'sha tilda javob."""
    text = text or ""
    if _RUSSIAN.search(text):
        return "ru"
    if _CYRILLIC.search(text):
        return "uz_cyr"
    if re.search(r"[a-z]", text, re.IGNORECASE):
        return "uz"
    return fallback


def _say(pair: tuple[str, str], lang: str) -> str:
    uz, ru = pair
    if lang == "ru":
        return ru
    return lat_to_cyr(uz) if lang == "uz_cyr" else uz


def greeting(customer_text: str | None, lang: str) -> str:
    """Mijoz salom bergan bo'lsa — alik; bermagan bo'lsa — hech narsa."""
    greeted = bool(_GREETING.match(customer_text or ""))
    if not greeted:
        return ""                     # salom bermaganga salom ham, alik ham yo'q (egasi, 2026-11-30)
    return "Здравствуйте!" if lang == "ru" else _say(("Va alaykum assalom!", ""), lang)


def reply(lang: str, customer_text: str | None = None, user_id: int | None = None) -> str:
    """Salom (yoki alik) + samimiy tashakkur. Shu odamga bugun to'liq javob
    berilgan bo'lsa — qisqa iliq javob, salomsiz."""
    now = time.time()
    if user_id is not None and now - _last_full.get(user_id, 0) < FULL_EVERY:
        return _say(random.choice(SHORT), lang)
    if user_id is not None:
        _last_full[user_id] = now
    return f"{greeting(customer_text, lang)} {_say(random.choice(FULL), lang)}".strip()
