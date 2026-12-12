"""AI uchun tizim bilimi: bot va sayt qanday ishlaydi (egasi, 2026-12-08: "ai tizim bo'yicha masalan boyagi bepul
harid qilish nima degan savol berganda sen tizimda bor hamma narsani bilgan holda javob berishing kerak").

AI vositasi `tizim_haqida` shu yerdan o'qiydi. Har bo'lim KODDAGI haqiqiy qiymatlardan yig'iladi (Keto darajalari,
referal foizi, bron soatlari, o'yin chegarasi, yetkazish shartlari matni) — qoida o'zgarsa, AI ning bilimi ham
o'sha zahoti o'zgaradi, eskirgan narsa aytilmaydi. Promptga hammasi qo'shilmaydi (har so'rovga ~2–3 ming token
bo'lardi) — faqat savol kelganda vosita orqali.
"""
from __future__ import annotations

import html
import re

TOPICS = ("menyu", "buyurtma", "yetkazish", "keto", "referal", "bron", "kabinet", "sayt", "yangi_mijoz", "til",
          "aloqa")


def _plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _fmt(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def _menu() -> str:
    from locales import get_text
    labels = [get_text(k, "uz") for k in ("btn_store", "btn_catalog", "btn_search", "btn_cart", "btn_kabinetim",
                                          "btn_free_buy", "btn_delivery", "btn_help")]
    return ("BOT MENYUSI (asosiy menyudagi tugmalar): " + " · ".join(labels) + ". "
            f"«{labels[0]}» — sayt (Telegram Mini App): katalog, savat, o'yinlar, Yordamchi. "
            f"«{labels[5]}» — referal dastur (pastda 'referal'). «{labels[6]}» — narx va muddatlar. "
            f"«{labels[7]}» — botdan foydalanish qo'llanmasi. Pastdagi doimiy tugmalar: 🏠 bosh menyu, 🛒 savat.")


def _order() -> str:
    return ("BUYURTMA BERISH: mahsulotni savatga qo'shish → savatda «Buyurtma berish» → telefon (bir bosishda "
            "yuborish mumkin) → lokatsiya yoki manzil → yetkazish usuli → to'lov. Oldin buyurtma bergan mijozda "
            "«⚡ Tezkor buyurtma» — avvalgi manzil va raqam bilan bir bosishda. To'lov: Toshkent kuryeri va do'kondan "
            "olib ketishda — naqd yoki karta; Yandex, UzPost, BTS — faqat karta orqali oldindan, keyin chek rasmi "
            "yuboriladi. Buyurtma holati: Kutilmoqda → Tasdiqlangan → Yo'lda → Yetkazildi (Kabinetim → Buyurtmalarim). "
            "AI bilan gaplashib ham buyurtma berish mumkin — AI kartani ochadi, mijoz «✅ Tasdiqlash» ni bosadi.")


def _delivery() -> str:
    from locales import get_text
    return "YETKAZIB BERISH (botdagi «🚚 Yetkazib berish shartlari» matni):\n" + _plain(
        get_text("delivery_terms", "uz", support_username=__import__("config").SUPPORT_USERNAME,
                 courier_fees=__import__("district_fees").terms_text("uz")))


def _keto() -> str:
    import gamification as g
    import referral_program as rp
    levels = sorted(g.LEVELS, key=lambda lvl: lvl["threshold"])
    ladder = "; ".join(
        f"{lvl['emoji']} {lvl['label']['uz']} — jami {_fmt(lvl['threshold'])} Keto dan, har 100 000 so'mga "
        f"{_fmt(100_000 * g.EARN_RATES[lvl['code']])} Keto" for lvl in levels)
    try:
        import games
        game_cap = f" Saytdagi o'yinlardan kuniga {games.DAILY_CAP} Ketogacha."
    except Exception:
        game_cap = ""
    return ("KETO TANGA (Keto tangacha): 1 Keto = 1 so'm. Har yetkazilgan buyurtma uchun hisobga Keto tushadi, foizi "
            f"darajaga qarab: {ladder}. Daraja shu paytgacha jami yig'ilgan Keto bo'yicha oshadi. Ishlatish: "
            "buyurtma berayotganda «🎁 Ketochalarni ishlatish» tugmasi — tangalar pul o'rniga o'tadi, mijoz kamroq "
            f"to'laydi. Yangi a'zoga {rp.WELCOME_KETO} Keto sovg'a.{game_cap} Saytda vaqt o'tkazgani uchun ham Keto "
            "beriladi. Balans — Kabinetimda va chatga qadalgan kartada.")


def _referral() -> str:
    import referral_program as rp
    return rp.ai_rule()


def _hold() -> str:
    import database
    hours = database.RESERVE_HOURS
    return (f"SAVAT BRONI: savatga qo'shilgan mahsulot {hours} soat shu mijoz uchun band turadi (boshqa xaridor "
            "ololmaydi). Bron davomida eslatma keladi; bron tugasa mahsulot sotuvga qaytadi va mijozga xabar "
            "boradi — kerak bo'lsa qayta qo'shsa bo'ladi. Buyurtma berish boshlanganda bron yana "
            f"{hours} soatga yangilanadi. Mahsulot «⏳ band» ko'rinsa — oxirgi donalari boshqa mijoz savatida, "
            "«🔔 Bo'shasa xabar bering» bossa, bo'shashi bilan bot yozadi.")


def _cabinet() -> str:
    return ("KABINETIM (👤): ism, telefon, «Buyurtmalarim» (har birining holati), Keto balansi va darajasi. "
            "Buyurtmalar tarixi va statistikasini AI ham aytib bera oladi (buyurtmalar_tarixi).")


def _site() -> str:
    return ("SAYT (Telegram Mini App, botdagi «🌿 Do'kon» tugmasi): katalog (bo'limlar, qidiruv), savat va buyurtma, "
            "«Yordamchi» — AI bilan chat, «Bilim o'yinlari» (kunlik jumboq, seriya, topshiriqlar, haftalik reyting; "
            "natijaga Keto), retseptlar. Narx va mahsulot bot bilan bir xil.")


def _new_member() -> str:
    try:
        import welcome_promo as wp
        promo = (f"Yangi a'zo til tanlagandan keyin {wp.HOURS} soat ichida birinchi buyurtmasiga {wp.PERCENT}% "
                 f"chegirma ({wp.CODE}) oladi — vaqt ko'rsatib turiladi. ")
    except Exception:
        promo = ""
    return ("YANGI MIJOZ: botga kirgach til tanlanadi, qisqa tanishtiruv videosi va Keto sovg'asi keladi. " + promo
            + "Kanalimiz @ketoshop_uz ga a'zo bo'lish so'raladi.")


def _language() -> str:
    return ("TIL: o'zbekcha (lotin yoki kirill) va ruscha — bot sozlamasida almashtiriladi. AI mijoz qaysi tilda "
            "yozsa, o'sha tilda javob beradi.")


def _contacts() -> str:
    from ai_sales import SHOP_ADDRESS_URL, SUPPORT_PHONES
    return (f"ALOQA: telefon {SUPPORT_PHONES}; do'kon manzili: {SHOP_ADDRESS_URL}. Buyurtmalar 08:00–22:00 "
            "qabul qilinadi; botdagi AI istalgan vaqtda javob beradi.")


_BUILDERS = {"menyu": _menu, "buyurtma": _order, "yetkazish": _delivery, "keto": _keto, "referal": _referral,
             "bron": _hold, "kabinet": _cabinet, "sayt": _site, "yangi_mijoz": _new_member, "til": _language,
             "aloqa": _contacts}


def section(topic: str) -> str:
    try:
        return _BUILDERS[topic]()
    except Exception:
        return ""


def answer(topic: str | None) -> str:
    """Vosita natijasi: so'ralgan bo'lim (yoki hammasi) + qanday ishlatish."""
    topics = [topic] if topic in _BUILDERS else list(_BUILDERS)
    body = "\n\n".join(t for t in (section(t) for t in topics) if t)
    return (body + "\n\nShu ma'lumot tizimdagi haqiqiy qoida. Mijozga faqat so'raganiga oid qismini oddiy so'z bilan, "
                   "qisqa ayt; bu yerda yo'q narsani to'qima — bilmasang, raqamimizni ber.")


RULE = ("TIZIM HAQIDA (egasi, 2026-12-08): mijoz bot yoki sayt qanday ishlashi, menyudagi tugma nima ekani, Keto "
        "tanga, «Bepul xarid qilish», savat broni, kabinet, o'yinlar, yetkazish shartlari, yangi a'zo chegirmasi "
        "haqida so'rasa — tizim_haqida vositasini chaqir va javobni faqat undan ol. Taxmin qilma, aksiya bilan "
        "adashtirma.")

TOOL_SPEC = {
    "name": "tizim_haqida",
    "description": "Ketoshop boti va sayti qanday ishlaydi — haqiqiy qoidalar: menyu tugmalari, buyurtma berish, "
                   "yetkazish shartlari, Keto tanga va darajalar, «Bepul xarid qilish» (referal), savat broni, "
                   "Kabinetim, sayt va o'yinlar, yangi mijoz chegirmasi, til, aloqa. Tizim haqidagi savolda chaqir.",
    "input_schema": {
        "type": "object",
        "properties": {"mavzu": {"type": "string", "enum": list(TOPICS),
                                 "description": "Savolga mos bo'lim; aniq bo'lmasa — eng yaqini"}},
        "required": ["mavzu"],
        "additionalProperties": False,
    },
}
