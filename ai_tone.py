"""AI sotuvchi javobidagi qoliplar ketma-ket takrorlanmasin.

Egasi, 2026-11-08, steviya haqidagi suhbatdan ("necha pul" / "kompot uchun ham
mumkinmi" / "uzoq saqlanadimi"): "robotga o'xshab faqat tasdiqlayvermasin,
sezilib qolyapti va noqulay bo'lyapti". Model har javobni "Ha, ..." bilan
boshlagan va oxirida har safar "Savatga qo'shamizmi? 🛒" degan.

Bu promptda taqiqlangan (ai_sales._sales_rules), lekin kichik model ba'zan
baribir shunday yozadi. Bitta "Ha," yoki bitta taklif odamdek eshitiladi, robotni
TAKROR fosh qiladi. Shuning uchun kod faqat takrorni oladi: oldingi javobda
ham bo'lgan qolip shu javobdan olib tashlanadi:
- javob boshidagi tasdiq ("Ha, ...", "Ha, albatta ...", "Да, ...", "Конечно, ...");
- "Savatga qo'shamizmi? 🛒" savoli (va uning ruscha/kirillcha shakli);
- "Agar xohlasangiz, ... aytib beramiz" va'dasi.
Bitta istisno takrorni kutmaydi: "... farqini HAM aytib beramiz" kabi
qo'shimcha va'da birinchi martadan olinadi (egasi, 2026-11-16, kanal guruhi).
Javobning mazmuni o'zgarmaydi. Olib tashlangandan keyin hech narsa qolmasa,
asl javob qaytadi.
"""
import re

_APOS = "'‘’ʻʼ`"

# Javob boshidagi tasdiq so'zi: "Hamma", "Xamir", "Давайте" kabi so'zlar
# ushlanmasin, shuning uchun so'zdan keyin \b qo'yilgan.
_YES_WORD = r"(?:ha|xa|ҳа|ха|да|yes|albatta|албатта|конечно|sure|of\s+course)\b"
_YES_OPENER = re.compile(rf"^\s*{_YES_WORD}(?:[\s,!.:—–-]+{_YES_WORD})*[^\w«\"'(]*",
                         re.IGNORECASE)

_CART_ASK = re.compile(
    rf"(?:savatga\s+(?:\w+\s+)?(?:qo[{_APOS}]?sh|sol)\w*(?:\s+qo[{_APOS}]?y\w*)?"
    r"|саватга\s+(?:\w+\s+)?(?:қўш|қуш|сол)\w*(?:\s+қўй\w*)?"
    r"|(?:добав|полож)\w*\s+(?:\w+\s+)?в\s+корзин\w*"
    r"|в\s+корзину\s+(?:добав|полож)\w*"
    r"|add\s+(?:it\s+|them\s+|this\s+)?to\s+(?:your|the)\s+cart)"
    r"\s*\?",
    re.IGNORECASE)

_OFFER = re.compile(
    r"(?:agar\s+)?xohlasangiz\b[^.!?\n]*?\b(?:aytib|tushuntirib|taxmin\s+qilib)\s+beramiz"
    r"|(?:агар\s+)?хоҳласангиз\b[^.!?\n]*?\b(?:айтиб|тушунтириб|тахмин\s+қилиб)\s+берамиз"
    r"|если\s+хотите\b[^.!?\n]*?\b(?:подскаж|расскаж|объясн)\w*",
    re.IGNORECASE)

# "... farqini HAM aytib beramiz" — javobga qo'shimcha va'da. Bu doim bo'sh: aytsa
# bo'ladigan narsa shu javobda aytilishi kerak edi (egasi, 2026-11-16 — guruhda
# "farqini ham aytib beramiz" deyilgan, keyin "farqini ayting" javobsiz qolgan).
# Shuning uchun birinchi martadan olinadi. "Narxini aytib beramiz" (ham siz) —
# mijozdan nimadir so'rashi mumkin, u faqat takrorlansa olinadi (_OFFER).
_EXTRA_OFFER = re.compile(
    r"(?:agar|xohlasangiz|istasangiz|qiziqsangiz)\b[^.!?\n]*?\bham\b[^.!?\n]*?"
    r"\b(?:(?:aytib|tushuntirib|taxmin\s+qilib|solishtirib)\s+beramiz|aytamiz|tushuntiramiz)\b"
    r"|(?:агар|хоҳласангиз|истасангиз|қизиқсангиз)\b[^.!?\n]*?\bҳам\b[^.!?\n]*?"
    r"\b(?:(?:айтиб|тушунтириб|солиштириб)\s+берамиз|айтамиз|тушунтирамиз)"
    r"|(?:если|хотите)\b[^.!?\n]*?\b(?:также|ещё|еще|тоже|и)\s+(?:\w+\s+)?(?:подскаж|расскаж|объясн|сравн)\w*"
    r"|(?:если|хотите)\b[^.!?\n]*?\b(?:подскаж|расскаж|объясн|сравн)\w*[^.!?\n]*?\b(?:также|ещё|еще|тоже)\b",
    re.IGNORECASE)

_SENTENCE_END = re.compile(r"[.!?…](?=\s)")
_END_MARK = re.compile(r"[.!?…]")


def starts_with_yes(text: str | None) -> bool:
    return bool(_YES_OPENER.match(text or ""))


def _drop_yes(text: str) -> str:
    rest = text[_YES_OPENER.match(text).end():]
    first_line = rest.split("\n", 1)[0]
    if len(re.findall(r"\w+", first_line)) < 2:
        return text            # "Ha 😊" — tasdiqdan boshqa gap yo'q
    return rest[:1].upper() + rest[1:]


def _cut(text: str, pattern: re.Pattern) -> str:
    """Pattern turgan gapni (jumlani) qatordan oladi. Qatorda boshqa gap
    bo'lsa, o'shalar qoladi. Qator bo'shab qolsa, qator ham olib tashlanadi."""
    lines = []
    for line in text.split("\n"):
        match = pattern.search(line)
        if not match:
            lines.append(line)
            continue
        while match:
            ends = [m.end() for m in _SENTENCE_END.finditer(line, 0, match.start())]
            start = ends[-1] if ends else 0
            end = match.end()
            if line[end - 1:end] not in "?.!…":
                mark = _END_MARK.search(line, end)
                end = mark.end() if mark else len(line)
            while end < len(line) and not line[end].isalnum() and line[end] not in "«\"'(":
                end += 1           # gap oxiridagi emoji (🛒) va bo'shliq
            if re.search(r"\w", line[start:match.start()]):
                # Gap o'rtasida ("Pishiriqqa alluloza mos, agar xohlasangiz ...") —
                # gapning boshi qoladi, faqat qolip bo'lagi olinadi.
                head = line[:match.start()].rstrip(" ,;:-—–")
                if head and head[-1] not in ".!?…":
                    head += "."
                line = (head + " " + line[end:]).strip()
            else:
                line = (line[:start].rstrip() + " " + line[end:]).strip()
            match = pattern.search(line)
        if line:
            lines.append(line)
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# Maqtov bilan boshlash (egasi, 2026-11-27: "faqat zo'r deb ikki marotaba bitta mijoz bilan
# xabar yozishni boshlapsan bu notabiiy, bir xillikdan qoch") — ketma-ket ikkinchisida olinadi.
_PRAISE_OPENER = re.compile(
    r"^\s*(?:zo['ʻ’`]?r|зўр|зор|ajoyib|ажойиб|super|супер|juda\s+yaxshi|жуда\s+яхши|a['ʻ’`]?lo|аъло|"
    r"barakalla|баракалла|qoyil|қойил|zo['ʻ’`]?r\s+savol|yaxshi\s+savol|яхши\s+савол|ajoyib\s+savol|"
    r"отлично|замечательно|прекрасно|класс|хороший\s+вопрос|great|awesome|nice)\b[^\w«\"'(]*",
    re.IGNORECASE)


def starts_with_praise(text: str | None) -> bool:
    return bool(_PRAISE_OPENER.match(text or ""))


def _drop_praise(text: str) -> str:
    rest = text[_PRAISE_OPENER.match(text).end():]
    if len(re.findall(r"\w+", rest.split("\n", 1)[0])) < 2:
        return text
    return rest[:1].upper() + rest[1:]


def vary(reply: str, previous: str | None) -> str:
    """"... ham aytib beramiz" va'dasini doim, oldingi javobda ham bo'lgan
    qolipni esa takror bo'lganda shu javobdan oladi."""
    if not reply:
        return reply
    out = reply
    if _EXTRA_OFFER.search(out):
        out = _cut(out, _EXTRA_OFFER)
    if previous:
        if starts_with_yes(previous) and starts_with_yes(out):
            out = _drop_yes(out)
        if starts_with_praise(previous) and starts_with_praise(out):
            out = _drop_praise(out)
        for pattern in (_CART_ASK, _OFFER):
            if pattern.search(previous) and pattern.search(out):
                out = _cut(out, pattern)
    return out if re.search(r"\w", out) else reply


# Mijoz salom bersa — javobda salom albatta bo'lsin (egasi, 2026-11-22: "20% ga
# odobliroq qil"; jonli sinovda ruscha "Здравствуйте, где мой заказ?" ga javob
# salomsiz boshlangan). Prompt so'raydi, kod kafolatlaydi.
_CUSTOMER_GREETING = re.compile(
    r"^\W*(?:(?P<ru>здравствуй\w*|привет\w*|добр(?:ый|ое|ого)\s+(?:день|утро|вечер)|доброго\s+времени)"
    r"|(?P<cyr>ассалому?\s*алайкум|ассалом|салом)"
    r"|(?P<lat>as+alomu?\s*alaykum|as+alom|salom|assalamu\s*alaykum)"
    r"|(?P<en>hello|hi|good\s+(?:morning|afternoon|evening)))\b",
    re.IGNORECASE)
_REPLY_GREETING = re.compile(
    r"^\W*(?:va\s*alaykum|vaalaykum|as+alomu?|salom|ва\s*алайкум|ваалайкум|ассалом|салом|"
    r"здравствуй|добр(?:ый|ое|ого)|привет|hello|hi\b|good\s+(?:morning|afternoon|evening))",
    re.IGNORECASE)
_GREETING_BACK = {"ru": "Здравствуйте!", "cyr": "Ва алайкум ассалом!", "lat": "Va alaykum assalom!",
                  "en": "Hello!"}


def greet_back(reply: str, customer_text: str | None) -> str:
    """Mijoz salom bilan boshlagan, javob esa salomsiz bo'lsa — salomni qo'shadi."""
    match = _CUSTOMER_GREETING.match(customer_text or "")
    if not reply or not match or _REPLY_GREETING.match(reply):
        return reply
    kind = next(k for k, v in match.groupdict().items() if v)
    return f"{_GREETING_BACK[kind]}\n\n{reply}"


# Suhbat o'rtasida yangidan salomlashish (egasi, 2026-11-26: "gaplashayotgan mijozi bilan
# suhbat o'rtasida assalomu alaykum demagin, axir mijoz portreti bor-ku").
_OPENING = re.compile(
    r"^\s*(?:as+alomu?\s*alaykum|assalamu\s*alaykum|ассалому?\s*алайкум|здравствуйте|здравствуй|"
    r"добр(?:ый|ое)\s+(?:день|утро|вечер)|salom|салом|hello)\b[^\n.!?]*[!.]?[ \t]*"
    r"(?:[^\n]*?(?:xush kelibsiz|хуш келибсиз|добро пожаловать)[^\n]*)?\s*",
    re.IGNORECASE)


def drop_midchat_greeting(reply: str, customer_text: str | None, mid_conversation: bool) -> str:
    """Suhbat davom etayotgan bo'lsa (yaqinda gaplashgan) va mijoz o'zi salom bermagan
    bo'lsa — javob boshidagi "Assalomu alaykum! … xush kelibsiz" olib tashlanadi."""
    if not reply or not mid_conversation or _CUSTOMER_GREETING.match(customer_text or ""):
        return reply
    rest = _OPENING.sub("", reply, count=1).lstrip()
    if not rest or rest == reply.lstrip():
        return reply
    return rest[0].upper() + rest[1:]


# 5 soatdan keyin — salom bilan (egasi, 2026-11-27: "5 soatdan keyin gaplashsang salom ber").
_OPENING_GREETING = {"uz": "Assalomu alaykum!", "uz_cyr": "Ассалому алайкум!", "ru": "Здравствуйте!"}


def greet_first(reply: str, lang: str, needed: bool) -> str:
    """Uzoq tanaffusdan keyin (yoki birinchi marta) javob salomsiz bo'lsa — qisqa salom qo'shadi."""
    if not reply or not needed or _REPLY_GREETING.match(reply):
        return reply
    # Salom javobning yozuvida (2026-11-30: "Assalomu alaykum! Почта орқали..." chiqqan edi).
    text = re.sub(r"https?://[^ ]+|@[A-Za-z0-9_]+", " ", reply)
    cyr, lat = len(re.findall("[а-яёўқғҳ]", text, re.I)), len(re.findall("[a-z]", text, re.I))
    if cyr > lat:
        russian = not re.search("[ўқғҳ]", text, re.I) and (lang == "ru" or re.search("[ыщ]", text, re.I))
        lang = "ru" if russian else "uz_cyr"
    elif lat > cyr:
        lang = "uz"
    return f"{_OPENING_GREETING.get(lang, _OPENING_GREETING['uz'])} {reply[0].upper()}{reply[1:]}"


# ─────────── 2026-11-30: notabiiy javoblar tahlilidan keyingi kafolatlar ───────────
_STRESS = re.compile("\u0301")
_ODD = str.maketrans({"ә": "а", "Ә": "А", "ə": "а", "Ə": "А"})
_CURLY = re.compile(r"(?<=[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳ])[‘’ʻʼ`´](?=[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳ])")
_CYR_O = re.compile(r"о'(?=[а-яёўқғҳ])|О'(?=[а-яёўқғҳА-ЯЁЎҚҒҲ])")
_CYR_G = re.compile(r"(?<=[а-яёўқғҳ])г'|\bг'")


def clean_letters(text: str) -> str:
    """Buzuq harflar: urg'u belgisi (пиши́риқ), begona ə, jingalak apostrof (yo‘q), kirill ichida
    apostrof qolgani (со'м → сўм, ёг' → ёғ, ё'қ → йўқ)."""
    text = _CURLY.sub("'", _STRESS.sub("", text or "").translate(_ODD))
    text = re.sub(r"ё'(?=[а-яқғҳ])", "йў", text)
    text = re.sub(r"Ё'(?=[а-яқғҳ])", "Йў", text)
    text = _CYR_O.sub(lambda m: "ў" if m.group(0)[0] == "о" else "Ў", text)
    return re.sub(r"(?<=[а-яёўқғҳ])'(?=[а-яёўқғҳ])", "ъ", _CYR_G.sub("ғ", text))


_ANY_GREETING = re.compile(r"as+alom|\bsalom|салом|алайкум|алейкум|здравств|привет|добр(?:ый|ое)\s|\bhello\b",
                           re.IGNORECASE)
_ALIK = re.compile(r"^\W*(?:va\s*alaykum\s*(?:as+alom|salom)|ва\s*алайкум\s*(?:ас+алом|салом))[!.,]*\s*",
                   re.IGNORECASE)
_FIX_TALK = re.compile(r"^\W*(?:kechirasiz|кечирасиз|извините)[,!]?\s*[^.!?\n]{0,40}?(?:narx|нарх|цен)[^.!?\n]*?"
                       r"(?:yozib|yozamiz|ёзиб|ёзамиз|уточн|исправ)[^.!?\n]*[.!]\s*", re.IGNORECASE)
_OFFER_TAIL = re.compile(
    r"(?:^|(?<=[.!?\n😊🌿🙂👍]))\s*(?:agar\s+)?(?:xohlasangiz|istasangiz|агар\s+хоҳласангиз|хоҳласангиз|"
    r"агар\s+истасангиз|если\s+хотите)[^.!?\n]*?(?:ayt|yoz|ber|айт|ёз|бер|подскаж|расскаж|напиш)[^.!?\n]*"
    r"[.!?]?\W*$", re.IGNORECASE)
_NEEDED_OFFER = re.compile(
    r"@|savat|rasmiylash|buyurtma|yetkaz|jo'nat|qo'sh(?:ib|amiz)|operator|shifokor|\+998|"
    r"сават|расмийлаш|буюртма|етказ|жўнат|қўш(?:иб|амиз)|шифокор|корзин|заказ|достав|врач", re.IGNORECASE)
_LAST_Q = re.compile(r"(?:^|(?<=[.!?\n😊🌿🙂👍]))\s*([^.!?\n]*\?)\W*$")
_NEEDED_Q = re.compile(
    r"manzil|raqam|lokatsiya|yetkaz|qanday ola|savat|tasdiq|viloyat|tuman|qadoq|hajm|nechta|qaysi (?:mahsulot|biri)|"
    r"манзил|рақам|локация|етказ|қандай ола|сават|тасдиқ|вилоят|туман|қадоқ|ҳажм|нечта|қайси (?:маҳсулот|бири)|"
    r"usul|yana nima|to'lov|karta|olib ket|усул|яна нима|тўлов|карта|олиб кет|способ|оплат|"
    r"адрес|номер|корзин|достав|какой объ|сколько", re.IGNORECASE)
_PROMISE = re.compile(
    r"belgilab qo'y|kuryerga (?:shu|ayt|yetkaz|uzat)|kuzatib bor|qilib qo'yamiz|uzatamiz|"
    r"белгилаб қўй|курь?ерга (?:шу|айт|етказ|узат)|кузатиб бор|қилиб қўямиз|узатамиз", re.IGNORECASE)
MIN_BODY = 40


def is_promise(reply: str | None) -> bool:
    """AI o'zi bajara olmaydigan va'da (yetkazish vaqti, kuryerga aytish)."""
    return bool(_PROMISE.search((reply or "").replace("ʻ", "'").replace("’", "'")))


def _ends_with_question(text: str | None) -> bool:
    return bool(_LAST_Q.search((text or "").strip()))


def tidy(reply: str, customer_text: str | None, previous: str | None) -> str:
    """Salomsizga alik, ichki "narxni aniqroq yozamiz" gapi, "agar xohlasangiz ... aytib beramiz" dumi va
    ketma-ket ikkinchi keraksiz savol olib tashlanadi. Mazmun qisqa qolsa yoki savol buyurtma uchun
    kerak bo'lsa — tegilmaydi."""
    if not reply:
        return reply
    out = reply
    if not _ANY_GREETING.search(customer_text or ""):
        rest = _ALIK.sub("", out, count=1).lstrip()
        if rest and rest != out:
            out = rest[0].upper() + rest[1:]
    rest = _FIX_TALK.sub("", out, count=1).lstrip()
    if rest and rest != out:
        out = rest[0].upper() + rest[1:]
    m = _OFFER_TAIL.search(out)
    if m and not _NEEDED_OFFER.search(m.group(0)):      # savat/buyurtma taklifi qoladi
        body = out[:m.start()].rstrip()
        if len(body) >= MIN_BODY:
            out = body
    m = _LAST_Q.search(out.strip())
    if m and _ends_with_question(previous) and not _NEEDED_Q.search(m.group(1)):
        body = out.strip()[:m.start()].rstrip()
        if len(body) >= MIN_BODY:
            out = body
    import soft_tone                       # tashakkur, muloyim ohang, o'yin (egasi, 2026-11-30)
    return soft_tone.apply(out, customer_text, script=True)
