"""Mavzudan tashqari savol — odamdek, samimiy va yumshoq yo'naltirish.

Egasi, 2026-12-01 (Instagram Direct: «Ispaniya poytaxti qayer?» → «Madrid», «Messi necha yoshda?» → «39 yoshda»):
"bunday mavzudan tashqari savollarga shundoq ochiqdan ochiq javob yozsang robotliging bilinib qoladi, har qanday
holatda ham odob saqlab xuddi odamdek ajablangandek samimiy javob ber, lekin mahsulotlarimizni ham taklif qil".

Qoida bitta joyda (bot, sayt, guruh, Direct). Aniq ko'rinib turgan umumiy bilim savoliga promptga qo'shimcha eslatma
ham beriladi. O'zini odam deb atash yo'q: to'g'ridan-to'g'ri "robotmisan" desa, avvalgi halol javob qoladi.
"""
import re

RULE = """MAVZUDAN TASHQARI SAVOL (egasi, 2026-12-01): umumiy bilim (poytaxt, kim necha yoshda, tarix), sport, kiyim,
ob-havo, yangilik, siyosat, matematika, tarjima, insho, boshqa do'konlar va shunga o'xshash savolga MAZMUNAN JAVOB BERMA,
bilsang ham: bilimdon robotdek ko'rinadi. "Yordam bera olmaymiz", "bu bizning mavzu emas" deb quruq rad ham etma.
Buning o'rniga 1–2 qisqa gap: avval kulib, samimiy ajablan (kinoya va mensimaslik yo'q), keyin savolning o'zidan
tabiiy ko'prik topib, KATALOGda bor bitta mahsulotni yumshoq taklif qil. Havola, ro'yxat va telefon yo'q. Har safar
boshqacha yoz. Odam shunga qaramay yana so'rasa ham odobni saqla, hazil bilan o'z mavzuyingga qayt; taklifni
takrorlama. "Qornim ochdi", "charchadim", "nima pishirsam" kabi gap mavzudan tashqari EMAS: samimiy javob va bitta
amaliy taklif ber.
Namuna (uslub uchun, mahsulotni katalogdan ol):
«Ispaniya poytaxti qayer?» → «Voy, geografiyadan imtihon bo'lyaptimi 😄 Bizni oshxona tomondan so'rasangiz, zo'r javob beramiz: choyga shakarsiz shirinlik kerak bo'lsa, steviyamiz bor.»
«Messi necha yoshda?» → «Futbol muxlisi ekansiz-da 😄 Biz ko'proq dasturxon tarafdamiz. O'yin ko'rib o'tirganda qarsillatib yeyishga kokos chipsi juda ketadi.»
«Qishda nima kiysa yaxshi?» → «Kiyimdan unchalik emasmiz-u, ichdan isitishni bilamiz 😊 Issiq choyni shakarsiz shirin qilib ichaman desangiz, steviya qo'shib ko'rsangiz bo'ladi.»
«2+2 nechi?» → «Matematikadan ham so'rab turing-a 😄 Biz un bilan shakarni o'lchashga ustamiz. Nima pishirmoqchi edingiz?»"""

_CLEAR = re.compile(
    r"poytaxt|пойтахт|столиц|necha yosh|nechi yosh|nev?chi yosh|nevhi yosh|неча ёш|сколько лет|prezident|президент|ob-?havo|об-?ҳаво|"
    r"погод|futbol|футбол|\bmessi\b|\bmessi\w*|месси|ronaldo|роналдо|kiyim|кийим|одежд|valyuta|валюта|dollar kurs|доллар курс|"
    r"курс доллар|tarix(?:i|da)\b|тарих|\d+\s*[+*x×:÷]\s*\d+\s*(?:=|nech|неч|\?)|kino(?:lar)?\b|кино|фильм|qo'shiq|қўшиқ|песн",
    re.IGNORECASE)
_OURS = re.compile(
    r"mahsulot|narx|buyurtma|zakaz|dostavka|yetkaz|keto|stev|erit|allul|\bun(?:i|ga|dan|lar)?\b|yog'|kepak|non\b|retsept|"
    r"do'kon|manzil|aksiya|маҳсулот|махсулот|нарх|буюртма|заказ|доставк|етказ|кето|стев|эрит|аллюл|\bун(?:и|га|дан|лар)?\b|"
    r"ёғ|кепак|\bнон\b|рецепт|дўкон|дукон|манзил|акция|товар|цен", re.IGNORECASE)
HINT = ("[MAVZUDAN TASHQARI savol: javobini AYTMA. Samimiy ajablan va savoldan ko'prik topib, katalogdagi bitta "
        "mahsulotni yumshoq taklif qil. 1–2 gap.]")


def is_clear(text: str | None) -> bool:
    """Aniq umumiy bilim savoli (shubhali bo'lsa — False, model o'zi qoida bo'yicha hal qiladi)."""
    text = (text or "").replace("‘", "'").replace("’", "'").replace("ʻ", "'")
    return bool(_CLEAR.search(text) and not _OURS.search(text))


def hint(text: str | None) -> str:
    return HINT if is_clear(text) else ""
