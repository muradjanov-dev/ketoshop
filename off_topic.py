"""Mavzudan tashqari savol — odamdek, samimiy va yumshoq yo'naltirish.

Egasi, 2026-12-01 (Direct: «Ispaniya poytaxti qayer?» → «Madrid», «Messi necha yoshda?» → «39 yoshda»): ochiqdan-ochiq
javob robotlikni bildiradi, samimiy bo'lib mahsulotga olib kel. 2026-12-02: "javobni ham aytaver"; keyin «Voy,
geografiyadan imtihon bo'lyaptimi» haqida: "bu ham juda notabiiy, o'zbeklar voy dan boshlansa shubha qilishadi,
faqatgina smaylik yubor samimiy" — ajablanish gapi yo'q, boshida bitta smaylik, qisqa javob va mahsulot.

Qoida bitta joyda (bot, sayt, guruh, Direct); "Voy…" ochilishini kod ham oladi (drop_wow). O'zini odam deb atash yo'q.
"""
import re

RULE = """MAVZUDAN TASHQARI SAVOL (egasi, 2026-12-02): umumiy bilim (poytaxt, kim necha yoshda), sport, kiyim, hisob
kabi oddiy savolga 1–2 qisqa gap: boshida bitta samimiy smaylik (😄 yoki 😊), keyin javobi bir necha so'z bilan, keyin
KATALOGda bor bitta mahsulotni yumshoq eslatish. Sana, ro'yxat, tushuntirish yo'q: ensiklopediya emas.
- "Voy", "Ey", "Iya", "Obbo" bilan boshlama va savolni muhokama qilma ("imtihon bo'lyaptimi", "muxlis ekansiz-da",
  "qiziq savol ekan", "kutilmagan savol") — notabiiy va kesatiqdek. Ajablanishni smaylik bildiradi.
- "Yordam bera olmaymiz", "bu bizning mavzu emas" deb quruq rad etma. Havola, ro'yxat, telefon va "agar xohlasangiz,
  yozib beramiz" kabi dum yo'q. Har safar boshqacha yoz; yana so'rasa odobni saqla, o'sha taklifni takrorlama.
- Javobni aniq bilmasang (bugungi ob-havo, kurs, yangilik, o'zgarib turadigan raqam) — to'qima: "aniq aytolmaymiz" de.
- Uzun ish (insho, uy vazifasi, kod, tarjima), siyosat, din, dori va tashxis — bajarma va fikr bildirma: smaylik bilan
  muloyim o'z mavzuyingga qayt.
- "Qornim ochdi", "charchadim", "nima pishirsam" — mavzudan tashqari EMAS: samimiy javob va bitta amaliy taklif.
Namuna (uslub uchun, mahsulotni katalogdan ol):
«Ispaniya poytaxti qayer?» → «😄 Madrid. Choyga shakarsiz shirinlik kerak bo'lsa, steviyamiz bor»
«Messi necha yoshda?» → «39 da 😄 O'yin ko'rganda qarsillatib yeyishga kokos chipsimiz bor»
«Qishda nima kiysa yaxshi?» → «😊 Qalin sviter bilan issiq paypoq. Ichdan isitishga shakarsiz issiq choy ham zo'r»
«2+2 nechi?» → «😄 To'rt. Nima pishirmoqchi edingiz?»"""

_CLEAR = re.compile(
    r"poytaxt|пойтахт|столиц|necha yosh|nechi yosh|nev?chi yosh|nevhi yosh|неча ёш|сколько лет|prezident|президент|ob-?havo|об-?ҳаво|"
    r"погод|futbol|футбол|\bmessi\b|\bmessi\w*|месси|ronaldo|роналдо|kiyim|кийим|одежд|valyuta|валюта|dollar kurs|доллар курс|"
    r"курс доллар|tarix(?:i|da)\b|тарих|\d+\s*[+*x×:÷]\s*\d+\s*(?:=|nech|неч|\?)|kino(?:lar)?\b|кино|фильм|qo'shiq|қўшиқ|песн",
    re.IGNORECASE)
_OURS = re.compile(
    r"mahsulot|narx|buyurtma|zakaz|dostavka|yetkaz|keto|stev|erit|allul|\bun(?:i|ga|dan|lar)?\b|yog'|kepak|non\b|retsept|"
    r"do'kon|manzil|aksiya|маҳсулот|махсулот|нарх|буюртма|заказ|доставк|етказ|кето|стев|эрит|аллюл|\bун(?:и|га|дан|лар)?\b|"
    r"ёғ|кепак|\bнон\b|рецепт|дўкон|дукон|манзил|акция|товар|цен", re.IGNORECASE)
HINT = ("[MAVZUDAN TASHQARI savol: bitta smaylik, javobi bir necha so'z bilan (bilmasang to'qima), keyin katalogdagi "
        "bitta mahsulotni yumshoq eslat. 1–2 qisqa gap. \"Voy\" va savolni muhokama qilish yo'q.]")
# "Voy, geografiyadan imtihon bo'lyaptimi 😄 Madrid-ku!" — ajablanish gapi olinadi, smaylik qoladi.
_WOW = re.compile(r"^(?:voy|vuy|obbo|ey|iya|ie|вой|вуй|оббо|эй|ия|ого|ух\s+ты)\b(?:[\s-]*(?:bo['‘’ʻ]?y?|voy|бў?й?|вой)\b)?[\s,!.-]*",
                  re.IGNORECASE)
_FIRST = re.compile("^[^.!?…\\n\U0001F300-\U0001FAFF\u2600-\u27BF]*(?:[.!?…]+|[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+)+\\s*")


def drop_wow(reply: str) -> str:
    """"Voy…" bilan boshlangan javob: ajablanish gapi (birinchi gap) o'rniga bitta smaylik."""
    import thanks_only
    text = (reply or "").lstrip()
    hello = thanks_only._HELLO.match(text)
    start = hello.group(0) if hello else ""
    text = text[len(start):]
    m = _WOW.match(text)
    if not m:
        return reply
    smile = next((c for c in text if c in "😄😊🙂😁😅"), "😄")
    first = _FIRST.match(text)
    rest = text[first.end():] if first else ""
    if not re.search(r"\w", rest):                         # bitta gap — faqat "Voy" so'zi olinadi
        rest = text[m.end():]
    rest = rest.lstrip(" ,.!-😄😊🙂😁😅️")
    rest = rest[:1].upper() + rest[1:]
    out = smile if not re.search(r"\w", rest) else rest if smile in rest else f"{smile} {rest}"
    return start + out


def is_clear(text: str | None) -> bool:
    """Aniq umumiy bilim savoli (shubhali bo'lsa — False, model o'zi qoida bo'yicha hal qiladi)."""
    text = (text or "").replace("‘", "'").replace("’", "'").replace("ʻ", "'")
    return bool(_CLEAR.search(text) and not _OURS.search(text))


def hint(text: str | None) -> str:
    return HINT if is_clear(text) else ""
