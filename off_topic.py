"""Mavzudan tashqari savol — odamdek, samimiy va yumshoq yo'naltirish.

Egasi, 2026-12-01 (Instagram Direct: «Ispaniya poytaxti qayer?» → «Madrid», «Messi necha yoshda?» → «39 yoshda»):
"bunday mavzudan tashqari savollarga shundoq ochiqdan ochiq javob yozsang robotliging bilinib qoladi, har qanday
holatda ham odob saqlab xuddi odamdek ajablangandek samimiy javob ber, lekin mahsulotlarimizni ham taklif qil".

2026-12-02, egasi: «Voy, geografiyadan imtihon bo'lyaptimi 😄 …» — "javobni ham aytaver": ajablanish, qisqa javob va
mahsulotga ko'prik birga.

Qoida bitta joyda (bot, sayt, guruh, Direct). Aniq ko'rinib turgan umumiy bilim savoliga promptga qo'shimcha eslatma
ham beriladi. O'zini odam deb atash yo'q: to'g'ridan-to'g'ri "robotmisan" desa, avvalgi halol javob qoladi.
"""
import re

RULE = """MAVZUDAN TASHQARI SAVOL (egasi, 2026-12-02: ajablanib, "javobni ham aytaver", keyin mahsulotga olib kel).
Umumiy bilim (poytaxt, kim necha yoshda), sport, kiyim, ob-havo, hisob kabi oddiy savolga 1–3 qisqa gap:
1) kulib, samimiy ajablan (kinoya va mensimaslik yo'q); 2) javobini gap orasida bir necha so'z bilan ayt, ensiklopediya
kabi emas: sana, ro'yxat, tushuntirish yo'q; 3) savolning o'zidan tabiiy ko'prik topib, KATALOGda bor bitta mahsulotni
yumshoq taklif qil. "Yordam bera olmaymiz", "bu bizning mavzu emas" deb quruq rad etma. Havola, ro'yxat, telefon va
"agar xohlasangiz, yozib beramiz" kabi dum yo'q. Har safar boshqacha yoz; yana so'rasa ham odobni saqla, taklifni takrorlama.
- Javobni aniq bilmasang (bugungi ob-havo, kurs, yangilik, o'zgarib turadigan raqam) — to'qima: "aniq aytolmaymiz-u" de.
- Uzun ish (insho, uy vazifasi, kod, tarjima), siyosat, din, dori va tashxis — bajarma va fikr bildirma: samimiy
  ajablanib, o'z mavzuyingga qayt.
- "Qornim ochdi", "charchadim", "nima pishirsam" — mavzudan tashqari EMAS: samimiy javob va bitta amaliy taklif.
Namuna (uslub uchun, mahsulotni katalogdan ol):
«Ispaniya poytaxti qayer?» → «Voy, geografiyadan imtihon bo'lyaptimi 😄 Madrid-ku! Choyga shakarsiz shirinlik kerak bo'lsa, steviyamiz bor.»
«Messi necha yoshda?» → «Futbol muxlisi ekansiz-da 😄 39 ga kirgan bo'lsa kerak. O'yin ko'rib o'tirganda qarsillatib yeyishga kokos chipsi juda ketadi.»
«Qishda nima kiysa yaxshi?» → «Voy, kiyimdan ham so'rab qoldingiz 😊 Qalin sviter bilan issiq paypoq zo'r. Ichdan isitishga esa shakarsiz issiq choy: steviya qo'shsangiz bo'ladi.»
«2+2 nechi?» → «Matematika ham bor ekan-da 😄 To'rt! Biz ko'proq un bilan shakarni o'lchaymiz, nima pishirmoqchi edingiz?»"""

_CLEAR = re.compile(
    r"poytaxt|пойтахт|столиц|necha yosh|nechi yosh|nev?chi yosh|nevhi yosh|неча ёш|сколько лет|prezident|президент|ob-?havo|об-?ҳаво|"
    r"погод|futbol|футбол|\bmessi\b|\bmessi\w*|месси|ronaldo|роналдо|kiyim|кийим|одежд|valyuta|валюта|dollar kurs|доллар курс|"
    r"курс доллар|tarix(?:i|da)\b|тарих|\d+\s*[+*x×:÷]\s*\d+\s*(?:=|nech|неч|\?)|kino(?:lar)?\b|кино|фильм|qo'shiq|қўшиқ|песн",
    re.IGNORECASE)
_OURS = re.compile(
    r"mahsulot|narx|buyurtma|zakaz|dostavka|yetkaz|keto|stev|erit|allul|\bun(?:i|ga|dan|lar)?\b|yog'|kepak|non\b|retsept|"
    r"do'kon|manzil|aksiya|маҳсулот|махсулот|нарх|буюртма|заказ|доставк|етказ|кето|стев|эрит|аллюл|\bун(?:и|га|дан|лар)?\b|"
    r"ёғ|кепак|\bнон\b|рецепт|дўкон|дукон|манзил|акция|товар|цен", re.IGNORECASE)
HINT = ("[MAVZUDAN TASHQARI savol: samimiy ajablan, javobini gap orasida bir necha so'z bilan ayt (bilmasang to'qima) va "
        "savoldan ko'prik topib, katalogdagi bitta mahsulotni yumshoq taklif qil. 1–3 qisqa gap.]")


def is_clear(text: str | None) -> bool:
    """Aniq umumiy bilim savoli (shubhali bo'lsa — False, model o'zi qoida bo'yicha hal qiladi)."""
    text = (text or "").replace("‘", "'").replace("’", "'").replace("ʻ", "'")
    return bool(_CLEAR.search(text) and not _OURS.search(text))


def hint(text: str | None) -> str:
    return HINT if is_clear(text) else ""
