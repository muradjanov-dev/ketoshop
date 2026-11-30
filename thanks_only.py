"""AI javobida "xursandmiz" o'rniga tashakkur.

Egasi, 2026-11-30 (Instagram'da «Assalomu alaykum, xursandmiz 🌿» javobi): "xursandmiz so'zi kesatiqdek
eshitilgan, bunday dema, faqat tashakkur ayt bo'ldi". Promptlar shunday so'raydi, kod kafolatlaydi —
izoh, Direct, bot va sayt javobida.

"Obuna bo'lsangiz, xursand bo'lamiz" (taklif) va mijozning yaqinlarini xursand qilish haqidagi gaplar
boshqa ma'noda — tegilmaydi.
"""
import re

_AP = "['ʻʼ’‘`]?"
_GLAD = re.compile(
    rf"xursand(?:miz|man)\b|xursand\s+bo{_AP}ldik|bizni(?:\s+(?:ham|juda))*\s+xursand\s+qil(?:di|adi)|"
    r"хурсанд(?:миз|ман)\b|хурсанд\s+бўлдик|бизни(?:\s+(?:ҳам|хам|жуда))*\s+хурсанд\s+қил(?:ди|ади)",
    re.IGNORECASE)
_AND_GLAD = re.compile(r"\s+(?:va|ва)\s+(?:(?:juda|жуда)\s+)?(?:xursandmiz|хурсандмиз|xursand\s+bo.?ldik|хурсанд\s+бўлдик)",
                       re.IGNORECASE)
_THANKED = re.compile(r"rahmat|раҳмат|рахмат|tashakkur|ташаккур|minnatdor|миннатдор|arzimaydi|арзимайди", re.IGNORECASE)
# "Yana ko'rganimizdan xursandmiz" — o'rniga rahmat kerak emas, gap shunchaki olinadi.
_COME_BACK = re.compile(rf"\b(?:yana|яна)\b|ko{_AP}rganimiz|кўрганимиз", re.IGNORECASE)
_HELLO = re.compile(r"^\s*(?:va\s*alaykum\s*(?:as+alom|salom)|as+alomu?\s*alaykum|as+alom|"
                    r"ва\s*алайкум\s*(?:ас+алом|салом)|ассалому?\s*алайкум|ассалом)[\s,!.]*", re.IGNORECASE)
_END = re.compile("((?:[.!?…\n\U0001F300-\U0001FAFF☀-➿️‍]+\\s*)+)")


def _up(text: str) -> str:
    return text[:1].upper() + text[1:]


def apply(reply: str | None) -> str:
    """"Xursandmiz" bo'lagi olinadi; gapning qolgan qismi (salom, rahmat, mazmun) qoladi. Javobda
    tashakkur bo'lmasa — o'rniga "Sizga katta rahmat"."""
    if not reply or not _GLAD.search(reply):
        return reply or ""
    cyr = len(re.findall("[а-яўқғҳ]", reply, re.IGNORECASE)) > len(re.findall("[a-z]", reply, re.IGNORECASE))
    thanks = "Сизга катта раҳмат" if cyr else "Sizga katta rahmat"
    need = not _THANKED.search(reply)
    pieces = _END.split(reply)                  # matn, tugash, matn, tugash, …, matn
    out = ""
    for i in range(0, len(pieces), 2):
        body, end = pieces[i], pieces[i + 1] if i + 1 < len(pieces) else ""
        if not _GLAD.search(body):
            out += body + end
            continue
        hello = _HELLO.match(body)
        rest = _AND_GLAD.sub("", body[hello.end():] if hello else body)
        left = _up(", ".join(c.strip() for c in rest.split(",") if c.strip() and not _GLAD.search(c)))
        if need and not _COME_BACK.search(body):
            left = f"{thanks}! {left}" if left else thanks
            need = False
        if hello:
            left = f"{hello.group(0).strip(' ,!.')}! {left}".rstrip() if left else hello.group(0).strip(" ,!.") + "!"
        if left:
            out += left + (" " if end and not end[0].isspace() and end[0] not in ".!?…\n" else "") + end
        else:                                   # gap butunlay olindi — faqat qator uzilishi qoladi
            out = out.rstrip(" ") + ("\n\n" if "\n\n" in end else "\n" if "\n" in end else " " if out else "")
    out = re.sub(r"!\s*!", "!", re.sub(r"[ \t]{2,}", " ", out)).strip()
    return out if re.search(r"\w", out) else f"{thanks} 🌿"
