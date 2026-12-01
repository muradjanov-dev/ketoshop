"""Instagram/Facebook izohiga qisqa javob — kod kafolati.

Egasi, 2026-12-01: "instagramga ham qisqaroq javoblar yoz izohlarga agar javob uzun bo'lmasa". 26–30.11 da
javoblarning o'rtachasi 187 belgi edi: "Нархи" degan odamga narx, maslahat, retsept reklamasi va do'kon yo'li
birga ketardi. Endi oddiy savolga — javobning o'zi; maslahat va reklama faqat shuni so'raganga.

Murakkab izoh (sog'liq, shikoyat, "qanday ishlatiladi") qisqartirilmaydi.
"""
import re

SIMPLE = {"narx", "mavjudlik", "manzil", "yetkazish", "buyurtma", "rahmat", "boshqa"}
SHORT_ENOUGH = 90
BOSHQA_SENTENCES = 2

_HELLO = re.compile(r"^\s*(?:va\s*alaykum\s*(?:as+alom|salom)|as+alomu?\s*alaykum|salom|ва\s*алайкум\s*(?:ас+алом|салом)|"
                    r"ассалому?\s*алай?кум|салом|здравствуйте)\b[\s,!.🌿😊🙂]*", re.IGNORECASE)
_YES = re.compile(r"^(?:ha|xa|ҳа|ха|да)\s*[,!]\s*", re.IGNORECASE)
_EMOJI = "\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D"
# "Кепак. — 10 000" dagi nuqta gap oxiri emas (nom ichida), shuning uchun tire oldida bo'linmaydi.
_END = re.compile(rf"((?:[.!?…]+(?=\s*$|\s+(?![—–-]))|\n|[{_EMOJI}])+\s*(?:[{_EMOJI}]+\s*)*)")
_PROMO = re.compile(r"ketoshop|retsept|рецепт|ретсепт|assortiment|ассортимент|\bdirect|директ|\bbotimiz|ботимиз|"
                    r"saytimiz|сайтимиз|telegram|телеграм|kanalimiz|каналимиз|havola|ҳавола", re.IGNORECASE)
_RECIPE = re.compile(r"retsept|рецепт|ретсепт", re.IGNORECASE)
_EXTRA = re.compile(r"xohlasangiz|хоҳласангиз|istasangiz|истасангиз|если\s+хотите", re.IGNORECASE)
_ADVICE = re.compile(r"qanday|qanaqasiga|nimaga|nima\s+(?:qil|uchun|bu)|foyda|ishlat|pishir|retsept|tarkib|farq|maslahat|"
                     r"mumkinmi|bo'ladimi|boladimi|buladimi|zarar|қандай|кандай|нимага|нима\s+(?:қил|кил|учун|бу)|"
                     r"фойда|ишлат|пишир|рецепт|ретсепт|таркиб|фарқ|фарк|маслаҳат|маслахат|мумкинми|бўладими|буладими|"
                     r"зарар|как\s|зачем|польз|состав|рецепт|можно", re.IGNORECASE)
_ACK = re.compile(r"^\W*(?:ok|okey|ок|окей|xo'?p|xop|хоп|хўп|tushunarli|тушунарли|понятно|ясно|yaxshi|яхши)\W*$", re.IGNORECASE)
_CERT = re.compile(r"[^.!?…\n]*(?:sertifikat|сертификат)[^.!?…\n]*[.!?…]?\s*", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    parts = _END.split(text)
    return [p for p in ("".join(parts[i:i + 2]) for i in range(0, len(parts), 2)) if p]


def _up(text: str) -> str:
    return text[:1].upper() + text[1:]


def without_certificates(reply: str, known: str) -> str:
    """"Sertifikatli partiyalardan" — bilim bazasida yo'q bo'lsa, o'ylab topilgan gap."""
    if not _CERT.search(reply or "") or re.search(r"sertifikat|сертификат", known or "", re.IGNORECASE):
        return reply
    rest = _CERT.sub("", reply).strip()
    return rest if len(re.findall(r"\w+", rest)) >= 3 else reply


def trim(comment_text: str | None, reply: str, category: str | None) -> str:
    """Oddiy izohga ortiqcha maslahat va reklamani oladi; narx, raqam va javobning o'zi qoladi."""
    text = (reply or "").strip()
    if not text or category not in SIMPLE:
        return reply
    if _ACK.match(comment_text or ""):
        return "😊🌿"
    hello_m = _HELLO.match(text)
    hello = hello_m.group(0).strip(" ,!.🌿😊🙂") if hello_m else ""
    body = text[hello_m.end():] if hello_m else text
    yes = _YES.match(body)
    if yes and len(re.findall(r"\w+", body[yes.end():])) >= 2:
        body = body[yes.end():]
    parts = _sentences(body)
    if len(text) > SHORT_ENOUGH and len(parts) > 1 and not _ADVICE.search(comment_text or ""):
        has_price = any(re.search(r"\d{2}", p) for p in parts)
        wants_path = category == "buyurtma" or (category in ("narx", "mavjudlik", "boshqa") and not has_price)
        kept, promos, content = [], 0, 0
        for p in parts:
            if not re.search(r"\w", p):
                kept.append(p)
            elif _PROMO.search(p):
                if wants_path and not _RECIPE.search(p) and promos < (2 if category == "buyurtma" else 1):
                    promos += 1
                    kept.append(p)
            elif content == 0 or (re.search(r"\d{2}", p) and not _EXTRA.search(p)):
                kept.append(p)
                content += 1
            elif category == "boshqa" and content < BOSHQA_SENTENCES and not _EXTRA.search(p):
                kept.append(p)
                content += 1
        if any(re.search(r"\w", p) for p in kept):
            body = "".join(kept).strip()
    out = f"{hello}! {_up(body)}" if hello and body else hello or _up(body)
    return out.strip() or reply
