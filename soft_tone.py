"""AI javobining ohangi — kod kafolati.

1) Buyruq ohangi yo'q (egasi, 2026-11-27: "yozing emas, yozsangiz bo'ladi deb muloyimroq ayt, har doim buyruq
   ohangida emas"; 2026-11-30: kod bilan). Promptdagi qoidaga qaramay saytda «тугмасини босинг»,
   «расмийлаштиринг» chiqardi. Faqat xarid va aloqa fe'llari o'zgaradi; retsept qadamlari (iviting,
   pishiring, qo'shing) — ko'rsatma, ular qoladi.
2) Saytimizdagi o'yinlar — o'zimizning mavzu: "o'yin o'ynashga bermayapsiz" degan odamga "bu mavzuda yordam
   bera olmaymiz" ketmaydi (sinov to'plami, 2026-11-30).
"""
import re

_AP = "['ʻʼ’‘`]"
_HELP = r"(?:(?:yozib|yuborib|aytib|jo'natib|qoldirib|bosib)\s+)"
_HELP_CYR = r"(?:(?:ёзиб|юбориб|айтиб|жўнатиб|қолдириб|босиб)\s+)"
# (buyruq shakli, shart shakli)
_VERBS = {
    "yozing": "yozsangiz", "bosing": "bossangiz", "yuboring": "yuborsangiz", "jo'nating": "jo'natsangiz",
    "ayting": "aytsangiz", "kiring": "kirsangiz", "oching": "ochsangiz", "tanlang": "tanlasangiz",
    "kiriting": "kiritsangiz", "rasmiylashtiring": "rasmiylashtirsangiz", "tasdiqlang": "tasdiqlasangiz",
    "so'rang": "so'rasangiz", "bog'laning": "bog'lansangiz", "qoldiring": "qoldirsangiz",
    "o'tkazing": "o'tkazsangiz", "ko'rsating": "ko'rsatsangiz", "belgilang": "belgilasangiz",
    "ёзинг": "ёзсангиз", "босинг": "боссангиз", "юборинг": "юборсангиз", "жўнатинг": "жўнатсангиз",
    "айтинг": "айтсангиз", "киринг": "кирсангиз", "очинг": "очсангиз", "танланг": "танласангиз",
    "киритинг": "киритсангиз", "расмийлаштиринг": "расмийлаштирсангиз", "тасдиқланг": "тасдиқласангиз",
    "сўранг": "сўрасангиз", "боғланинг": "боғлансангиз", "қолдиринг": "қолдирсангиз",
    "ўтказинг": "ўтказсангиз", "кўрсатинг": "кўрсатсангиз", "белгиланг": "белгиласангиз",
}
# Ikki so'zli: birinchi so'z bilan birga kelgandagina (yolg'iz "bering", "qiling" — retseptda ham bo'ladi).
_PAIRS = (
    (rf"(?P<head>(?:qo'ng'iroq|murojaat|buyurtma|zakaz|tasdiq)\s+)(?P<verb>qiling)\b", "qilsangiz"),
    (rf"(?P<head>buyurtma\s+|javob\s+|{_HELP})(?P<verb>bering)\b", "bersangiz"),
    (rf"(?P<head>{_HELP})(?P<verb>qo'ying)\b", "qo'ysangiz"),
    (r"(?P<head>(?:savat|саватга)\w*\s+)(?P<verb>soling)\b", "solsangiz"),
    (r"(?P<head>savat\w*\s+)(?P<verb>qo'shing)\b", "qo'shsangiz"),
    (r"(?P<head>(?:қўнғироқ|мурожаат|буюртма|заказ|тасдиқ)\s+)(?P<verb>қилинг)\b", "қилсангиз"),
    (rf"(?P<head>буюртма\s+|жавоб\s+|{_HELP_CYR})(?P<verb>беринг)\b", "берсангиз"),
    (rf"(?P<head>{_HELP_CYR})(?P<verb>қўйинг)\b", "қўйсангиз"),
    (r"(?P<head>сават\w*\s+)(?P<verb>солинг)\b", "солсангиз"),
    (r"(?P<head>сават\w*\s+)(?P<verb>қўшинг)\b", "қўшсангиз"),
)
_SINGLE = re.compile(rf"(?P<head>\b)(?P<verb>{'|'.join(map(re.escape, _VERBS))})(?![\w'’])", re.IGNORECASE)
_PAIR_RES = tuple((re.compile(p, re.IGNORECASE), soft) for p, soft in _PAIRS)
_PLEASE_AFTER = re.compile(r"\s*,?\s*(?:iltimos|илтимос)\b", re.IGNORECASE)
# Shart gap davom etadi ("Rasmini yuborsangiz, narxini aytamiz" / "yozsangiz yoki …") — "bo'ladi" kerak emas.
_GOES_ON = re.compile(r"\s*(?:,|-|—|\byoki\b|\bёки\b|\bva\b|\bва\b)", re.IGNORECASE)
_SENTENCE_START = re.compile(r"[.!?…\n]")
_PLEASE = re.compile(r"\b(?:iltimos|илтимос)\b", re.IGNORECASE)
_QUOTED = re.compile(r"«[^»]*»|\"[^\"]*\"|https?://\S+")


def _soft(text: str, pattern: re.Pattern, soft_of) -> str:
    out, at = [], 0
    quoted = [m.span() for m in _QUOTED.finditer(text)]
    for m in pattern.finditer(text):
        if any(a <= m.start("verb") < b for a, b in quoted):     # tugma nomi — o'zgarmaydi
            continue
        word = m.group("verb")
        soft = soft_of(word)
        if word[0].isupper():
            soft = soft[0].upper() + soft[1:]
        out.append(text[at:m.start("verb")])
        end = m.end()
        please = _PLEASE_AFTER.match(text, end)
        if please:
            end = please.end()
        before = text[:m.start("verb")]
        sentence = before[max((s.end() for s in _SENTENCE_START.finditer(before)), default=0):]
        if not (_GOES_ON.match(text, end) or (_PLEASE.search(sentence) and not please)
                or re.match(r"\s*bo'ladi|\s*бўлади", text[end:])):
            soft += " бўлади" if re.search("[а-яўқғҳ]", soft) else " bo'ladi"
        out.append(soft)
        at = end
    return "".join(out) + text[at:] if out else text


def soften(reply: str) -> str:
    """Xarid va aloqadagi buyruq fe'llari → "…sangiz bo'ladi"."""
    if not reply:
        return reply
    text = re.sub(rf"(?<=[A-Za-z]){_AP}(?=[A-Za-z])", "'", reply)
    if text == reply and not (_SINGLE.search(text) or any(p.search(text) for p, _ in _PAIR_RES)):
        return reply
    changed = _soft(text, _SINGLE, lambda w: _VERBS[w.lower()])
    for pattern, soft in _PAIR_RES:
        changed = _soft(changed, pattern, lambda _w, s=soft: s)
    return changed if changed != text else reply


def commands(reply: str) -> list[str]:
    """Javobda qolgan buyruq fe'llari (sinov to'plami uchun)."""
    text = _QUOTED.sub(" ", reply or "")
    return [m.group("verb").lower() for p in (_SINGLE, *(p for p, _ in _PAIR_RES)) for m in p.finditer(text)]


# ─────────────────────────── saytdagi o'yinlar ───────────────────────────

_GAME = re.compile(rf"\bo{_AP}?yin(?!choq)(?:lar\w*|ni\w*|ga\w*|da\w*|i\w*|dan\w*)?\b|\bo{_AP}?yna\w*|"
                   r"\bўйин(?!чоқ)(?:лар\w*|ни\w*|га\w*|да\w*|и\w*|дан\w*)?\b|\bўйна\w*|\bойин\w*|\bигр(?:а|ы|у|е|ой|ать)\b",
                   re.IGNORECASE)
_REFUSAL = re.compile(r"yordam\s+ber\w*\s+olma|yo'nalishimiz\s+emas|o'yin\s+(?:masalasi|haqida|bo'yicha)[^.!?]*olma|"
                      r"ёрдам\s+бер\w*\s+олма|йўналишимиз\s+эмас|не\s+(?:сможем|можем|поможем)|не\s+по\s+нашей\s+части",
                      re.IGNORECASE)
_GAME_HELP = {
    "uz": ("O'yinlarimiz saytdagi «Bilim o'yinlari» bo'limida 😊 Ochilmayotgan bo'lsa, saytni yopib, qaytadan "
           "ochib ko'rsangiz bo'ladi. Baribir ochilmasa, +998993641343 ga yozsangiz, xodimimiz ko'rib beradi."),
    "cyr": ("Ўйинларимиз сайтдаги «Билим ўйинлари» бўлимида 😊 Очилмаётган бўлса, сайтни ёпиб, қайтадан очиб "
            "кўрсангиз бўлади. Барибир очилмаса, +998993641343 га ёзсангиз, ходимимиз кўриб беради."),
    "ru": ("Наши игры на сайте, в разделе «Игры знаний» 😊 Если не открываются, попробуйте, пожалуйста, закрыть "
           "сайт и открыть заново. Если не поможет, напишите на +998993641343, сотрудник посмотрит."),
}


def game_help(reply: str, customer_text: str | None) -> str:
    """O'yin haqidagi gapga rad javobi chiqsa — o'rniga yordam (salom bo'lsa, u qoladi)."""
    if not reply or not _GAME.search(customer_text or "") or not _REFUSAL.search(reply):
        return reply
    text = customer_text or ""
    lang = ("uz" if not re.search("[а-яё]", text, re.IGNORECASE)
            else "ru" if re.search(r"\bигр(?:а|ы|у|е|ой|ать)\b|[ыщ]", text, re.IGNORECASE) else "cyr")
    hello = re.match(r"^\s*(?:va\s*alaykum\s*as+alom|as+alomu?\s*alaykum|ва\s*алайкум\s*ассалом|"
                     r"ассалому?\s*алайкум|здравствуйте)[!.,]*\s*", reply, re.IGNORECASE)
    return (hello.group(0).strip(" ,.!") + "! " if hello else "") + _GAME_HELP[lang]


def drop_fences(reply: str) -> str:
    """Javob oxirida yolg'iz «```» qolgan (2026-12-03, saytdagi suhbat) — markdown belgisi mijozga chiqmasin."""
    if not reply or "```" not in reply:
        return reply
    out = re.sub(r"(?m)^[ \t]*```[\w-]*[ \t]*\n?", "", reply).replace("```", "")
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def same_script(reply: str, customer_text: str | None) -> str:
    """Mijoz kirillda yozdi («200 мл», «Олма сиркаси» — tili aniqlanmaydigan qisqa gap), javob esa o'zbekcha
    lotin bo'lsa — kirillga (2026-12-03: kirill suhbat o'rtasida «Savatga qo'shdik» chiqqan). Ruscha emas."""
    text = re.sub(r"\[[^\]]*\]|https?://\S+|@[\w.]+", " ", customer_text or "")
    cyr, lat = len(re.findall("[а-яёўқғҳ]", text, re.I)), len(re.findall("[a-z]", text, re.I))
    if cyr < 2 or lat or not reply:
        return reply
    body = re.sub(r"https?://\S+|@[\w.]+|<[^>]+>", " ", reply)
    r_lat, r_cyr = len(re.findall("[a-z]", body, re.I)), len(re.findall("[а-яёўқғҳ]", body, re.I))
    if r_lat <= r_cyr * 2 or re.search("[ыщэ]", body, re.I):
        return reply
    try:
        from ai_sales import customer_language
        if customer_language(customer_text or "") == "ru":
            return reply
    except Exception:
        pass
    from translit import lat_to_cyr
    return lat_to_cyr(reply)


def apply(reply: str, customer_text: str | None = None, script: bool = False) -> str:
    import ai_examples
    import thanks_only
    import off_topic
    import price_order
    reply = price_order.fix(reply)                       # chegirma: avval asl narx (egasi, 2026-12-02)
    reply = drop_fences(reply)
    if script:                                           # bot, sayt, guruh (izoh va Direct o'z yozuvini o'zi qiladi)
        reply = same_script(reply, customer_text)
    reply = off_topic.drop_wow(ai_examples.without_placeholders(reply))
    return soften(game_help(thanks_only.apply(reply), customer_text))
