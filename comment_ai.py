"""
Izohlarga AI javob loyihasi — Claude API (TZ «4-qism», 2026-11-09).

Instagram/Facebook izohi kelganda (meta_comments.py) shu modul:
  1. Claude Haiku 5.5 bilan izohni ajratadi va 1–3 gaplik javob yozadi;
  2. murakkab savolda (salomatlik, shikoyat, boshqa) javobni Claude
     Sonnet 5.5 qayta yozadi — baribir faqat admin tasdig'i bilan ketadi;
  3. `decide()` — javobni AI o'zi yuboradimi, admin tasdig'iga boradimi.
     Bu qaror modelda emas, shu yerda, kodda: model qaysi turga qo'ysa ham
     sog'liq yoki shikoyat izohi o'zi ketmaydi.

Bilim bazasi (manzil, yetkazish, buyurtma, optom, glyuten …) bazada turadi,
admin /izoh_bilim bilan o'zgartiradi; boshlang'ich matnlar — DEFAULT_KB
(do'kon manzili va yetkazish shartlari ai_sales/config bilan bir manbadan).
Narx va mavjudlik — jonli katalogdan (bazadagi narx, chegirma, qoldiq).

QAYSI AI (egasi, 2026-11-09: "antropic emas, gpt api bor")
  Asosiy — OpenAI (GPT): AI sotuvchining o'sha kaliti (/ai_kalit yoki env
  OPENAI_API_KEY) va o'sha modeli (gpt-5.4-mini); oddiy izoh — reasoning
  "low", murakkabi — "medium". Claude yo'li ham turibdi: faqat OpenAI kaliti
  yo'q va ANTHROPIC_API_KEY bor bo'lsa (yoki COMMENT_AI_PROVIDER=anthropic).
  Kalit bo'lmasa AI o'chiq: izohlar baribir botga tushadi, adminlar o'zi
  javob yozadi.
"""
import json
import logging
import os
import re
import time
from dataclasses import dataclass

# Telegram kanali (obuna darvozasi bilan bir xil) — bepul retseptlar shu yerda.
CHANNEL = "@" + (os.getenv("REQUIRED_CHANNEL_USERNAME") or "ketoshop_uz").lstrip("@")

logger = logging.getLogger(__name__)

# TZ: "Oddiy izohlarni ajratish va qisqa javoblar uchun claude-haiku-5-5 ...
# Murakkab savollar uchun claude-sonnet-5-5."
SIMPLE_MODEL = os.getenv("COMMENT_AI_MODEL", "claude-haiku-5-5").strip()
COMPLEX_MODEL = os.getenv("COMMENT_AI_COMPLEX_MODEL", "claude-sonnet-5-5").strip()
# Sonnet 5.5 rad etsa (refusal), Claude API o'zi mos modelga o'tkazadi.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 2000          # fikrlash + qisqa JSON — ortig'i bilan
CATALOG_TTL = 600

CATEGORIES = ("rahmat", "manzil", "yetkazish", "buyurtma", "narx", "mavjudlik",
              "salomatlik", "shikoyat", "spam", "boshqa")
CATEGORY_LABELS = {
    "rahmat": "🙏 Rahmat / maqtov", "manzil": "📍 Manzil", "yetkazish": "🚚 Yetkazish",
    "buyurtma": "🛍 Buyurtma qanday", "narx": "💰 Narx", "mavjudlik": "📦 Bor-yo'qligi",
    "salomatlik": "🩺 Salomatlik", "shikoyat": "⚠️ Tanqid / shikoyat", "spam": "🚫 Spam",
    "boshqa": "❓ Boshqa savol",
}
# Shu turlarga ikkinchi, chuqurroq o'tish (reasoning "medium").
COMPLEX = {"salomatlik", "shikoyat"}   # "boshqa" chiqarildi (2026-11-28: sarf) — ikki marta to'lamaymiz

AI_MODES = ("avto", "tasdiq", "off")

# Direct'dagi rahmat oxiriga kod o'zi qo'shadigan havola (egasi, 2026-11-11:
# "barcha sog'lom Keto va PP mahsulotlarini … shu yerdan ko'rib chiqishingiz
# mumkin, deb: https://t.me/ketoshopbot/shop shu linkni bergin").
# ?startapp=instagram: a tracked shop link (shop_links.py), so orders from people
# who came through an Instagram comment or Direct are marked 📸 Instagram (order_origin.py).
SHOP_LINK = os.getenv("META_COMMENTS_SHOP_LINK", "https://t.me/ketoshopbot/shop?startapp=instagram").strip()
# Izohda do'konga yo'l (egasi, 2026-11-24): Instagram izohida havola va @username bosilmaydi —
# "sog'lom mahsulotlarni katta assortimentini botimiz va saytimiz orqali, unga esa telegramdan
# ketoshop_uz deb yozsalar chiqadi, yoki direct (shaxsiydan) yozishsa biz tashlab beramiz".
SHOP_CTA = ("Sog'lom mahsulotlarimizning katta assortimenti Telegram botimiz va saytimizda: Telegram'da "
            "«ketoshop_uz» deb qidirsangiz chiqadi, yoki Direct'ga yozsangiz — havolasini tashlab beramiz 🌿")
DEFAULT_DM = ("Izohingiz uchun katta rahmat! 🌿 Barcha sog'lom keto va PP mahsulotlarimizni "
              "shu yerdan bemalol ko'rib chiqishingiz mumkin:")
# ai_usage da izohlar sarfi AI sotuvchinikidan alohida qatorda turadi.
USAGE_TAG = " · izohlar"

SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "reply": {"type": "string"},
        "confident": {"type": "boolean"},
        "dm": {"type": "string"},
    },
    "required": ["category", "reply", "confident", "dm"],
    "additionalProperties": False,
}

KB_KEYS = {
    "manzil": "Do'kon manzili",
    "yetkazish": "Yetkazib berish shartlari",
    "buyurtma": "Buyurtma berish yo'li",
    "optom": "Optom",
    "glyuten": "Glyuten haqida",
    "kepak": "Kepak haqida",
    "boshqa": "Qo'shimcha faktlar",
    "tpl_narx": "Shablon: 💰 Narx",
    "tpl_yetkazish": "Shablon: 🚚 Yetkazish",
    "tpl_bot": "Shablon: 🤖 Botga taklif",
}


def default_kb() -> dict:
    """Boshlang'ich matnlar — izoh-javoblari-2026-11-09 (3-bo'lim) va do'konning
    o'z qoidalari. Manzil ai_sales'dagi bilan bir xil (egasi, 2026-11-04)."""
    from ai_sales import SHOP_HOURS, SHOP_LANDMARK, SHOP_STREET
    import delivery_prices
    import district_fees

    def som(n):
        return f"{int(n):,}".replace(",", " ")

    import courier_zone
    _aksiya = delivery_prices.courier_override()
    courier = (f"aksiya narxi {som(_aksiya)} so'm (hamma tumanlarga)" if _aksiya else "aksiya bo'yicha bepul") \
        if _aksiya is not None else f"tumanga qarab {district_fees.grouped_text()} (ob-havo va yoqilg'i narxi sababli)"
    delivery = (f"Toshkent shahri ichida kuryer — {courier}, {som(delivery_prices.free_from())} "
                "so'mdan ortiq buyurtmaga bepul, 24 soat ichida; shahardan tashqarida — har km uchun "
                f"+{som(delivery_prices.per_km())} so'm (aniq narx manzil bo'yicha botda hisoblanadi); "
                "shoshilinch bo'lsa Yandex Taxi orqali; "
                "viloyatlarga pochta orqali yuboramiz; do'kondan o'zi olib ketish bepul.")
    return {
        "manzil": (f"{SHOP_STREET}, mo'ljal: {SHOP_LANDMARK}. Ish vaqti (kelib olib ketish uchun): "
                   f"{SHOP_HOURS}. Aniq manzil profildagi aktual storisda ✅"),
        "yetkazish": delivery,
        "buyurtma": SHOP_CTA,
        "optom": "Optom bo'yicha: 94 618 05 07",
        "glyuten": ("Glyuten — bug'doy, arpa va javdar unidagi oqsil; aynan u xamirni cho'ziluvchan qiladi. "
                    "Ba'zi odamlarda hazm bo'lmay, qorin dam bo'lishi, holsizlik kabi muammolar beradi. "
                    "Makkajo'xori va jo'xori uni tabiatan glyutensiz; ishlab chiqarishda bug'doy bilan "
                    "aralashmasligi uchun «gluten free» belgili mahsulotni tanlash tavsiya etiladi. "
                    "Batafsil — profilimizdagi «Glyuten nima? 2-qism» videosida."),
        "kepak": "",
        "boshqa": "",
        "tpl_narx": ("Assalomu alaykum! Narxlari bilan barcha mahsulotlarimiz Telegram botimiz va saytimizda: "
                     "Telegram'da «ketoshop_uz» deb qidirsangiz chiqadi, yoki Direct'ga yozsangiz — havolasini "
                     "tashlab beramiz 🌿"),
        "tpl_yetkazish": f"Assalomu alaykum! {delivery} 🚚",
        "tpl_bot": f"Assalomu alaykum! Buyurtmani bot va saytimiz orqali berasiz. {SHOP_CTA}",
    }


def kb_with_defaults(stored: dict | None) -> dict:
    kb = default_kb()
    for key, value in (stored or {}).items():
        if key in KB_KEYS and isinstance(value, str):
            kb[key] = value
    return kb


# Oddiy savollar: AI aniq javob topmasa ham — bilim bazasidagi tayyor javob.
_TEMPLATE_FOR = {"narx": "tpl_narx", "mavjudlik": "tpl_narx", "buyurtma": "tpl_bot",
                 "yetkazish": "tpl_yetkazish"}


# Egasi, 2026-11-16: "Directda va izohda javob yozilmagan … izohsiz qolmasin javobsiz qolmasin".
# AI aniq javob topa olmagan sog'liq / shikoyat / boshqa savolga — iliq oraliq javob (keyin odam qaraydi).
HOLDING = {
    "salomatlik": "Yaxshi savol 🌿 Bu borada aniq maslahatni shifokor beradi; mahsulot tarkibi va qanday "
                  "ishlatilishi haqida Direct'ga yozsangiz, batafsil aytib beramiz.",
    "shikoyat": "Kechirasiz, noqulaylik uchun 🙏 Iltimos, Direct'ga yozsangiz — tezda hal qilamiz.",
    "boshqa": ("Savolingiz uchun rahmat 😊 Direct'ga yozsangiz, xodimimiz aniq javob beradi va do'konimiz "
               "havolasini ham tashlab beradi. Mahsulotlarimizni Telegram'da «ketoshop_uz» deb qidirib ham "
               "topasiz 🌿"),
}


def holding_reply(category: str | None, text: str | None = None) -> str | None:
    """Spamdan boshqa har qanday izohga oxirgi zaxira javob."""
    if category == "spam":
        return None
    reply = HOLDING.get(category or "", HOLDING["boshqa"])
    # Telefon so'ralgan — shablon emas, raqam (2026-11-29: "oka nomerisni yozvorin").
    return ensure_phone(text, reply) if category != "shikoyat" else reply


DM_LIMIT = 1000           # Instagram Direct matni


async def dm_text_full(comment_text: str | None, dm: str | None, limit: int = DM_LIMIT) -> str:
    """Izohdan keyingi bitta Direct xabari (egasi, 2026-11-16: "mahsulotlarimiz ro'yxatini …
    hammasini va chegirmadagilarni alohida yubor faqat bu directdan"): rahmat, hamma
    mahsulotlar havolasi (≈140 ta mahsulot 1000 belgiga sig'maydi) va chegirmadagilar
    ro'yxati — sig'gancha. Meta izohga faqat bitta shaxsiy xabarga ruxsat beradi;
    davomini odam javob yozgach Direct AI'si yuboradi."""
    import thanks_only
    body = thanks_only.apply(_URL.sub("", (dm or "").strip()).strip()) or DEFAULT_DM
    # Egasi, 2026-11-26: sayt havolasi — kirishda bot va kanalga ham ulanadi (bitta o'q bilan uchta mo'ljal).
    head = (f"{body}\n\n🛍 Barcha mahsulotlarimiz va narxlari: {SHOP_LINK}\n"
            f"Kirganingizda Telegram kanalimizga ham ulanasiz — yangiliklar, aksiyalar va bepul retseptlar "
            f"o'sha yerda 🌿")
    lines = []
    try:
        import database
        for p in await database.admin_list_products(include_inactive=False):
            if p.get("b2b_only") or float(p.get("quantity") or 0) <= 0:
                continue
            pct = database.active_discount(p.get("discount_percent"), p.get("discount_until"))
            if not pct:
                continue
            new = database.effective_price(float(p["price"]), pct, p.get("discount_until"))
            lines.append((pct, f"• {p.get('name')} — {int(round(new)):,} so'm (−{int(pct)}%)".replace(",", " ")))
    except Exception:
        logger.warning("Direct: discounted products unavailable", exc_info=True)
    text = head
    if lines:
        text += "\n\n🔥 Chegirmadagilar:"
        for _pct, line in sorted(lines, key=lambda x: -x[0]):
            if len(in_script_of(comment_text, text + "\n" + line)) > limit - 40:
                text += "\n… va boshqalar — havolada"
                break
            text += "\n" + line
    return direct_links(in_script_of(comment_text, text))[:limit]


_TG_HANDLES = {"@ketoshopbot": "https://t.me/ketoshopbot", "@ketoshop_uz": "https://t.me/ketoshop_uz"}


def direct_links(text: str) -> str:
    """Instagram Direct'da @username bosilmaydi (egasi, 2026-11-16) — to'liq t.me havola."""
    for handle, link in _TG_HANDLES.items():
        text = re.sub(re.escape(handle) + r"\b", link, text, flags=re.IGNORECASE)
    return text


def template_reply(category: str | None, kb: dict) -> str | None:
    """Narx / bor-yo'qligi / buyurtma / yetkazish / manzil savoliga tayyor
    javob (2026-11-12: «Narxi qancha», «Нархи» kabi izohlar kutib qolgan edi).
    Sog'liq, shikoyat va boshqa savollar uchun — None (admin javob beradi)."""
    if category == "manzil":
        text = (kb.get("manzil") or "").strip()
        return f"Assalomu alaykum! Manzilimiz: {text} Viloyatlarga pochta orqali ham yuboramiz 🌿" if text else None
    key = _TEMPLATE_FOR.get(category or "")
    text = (kb.get(key) or "").strip() if key else ""
    return text or None


# ─────────────────────────────── the policy ─────────────────────────────────

def decide(category: str | None, confident: bool, mode: str) -> str:
    """'auto' (AI o'zi yuboradi), 'approve' (adminga) yoki 'spam' (javobsiz).

    Egasi, 2026-11-11: "ai o'zi javoblarni yuborishni boshlasin hammasini …
    botga faqat ai javob topa olmagan izohlar kelsin". 'avto' rejimda AI
    javob topgan har qanday izohga — rahmat, savol, sog'liq, shikoyat, eski
    izoh ham — o'zi yozadi; topa olmaganini (confident=false) adminga beradi.
    Spamga yozmaydi va adminni ham bezovta qilmaydi. 'tasdiq' — hammasi admin
    orqali."""
    if category == "spam":
        return "spam"
    if mode != "avto" or category not in CATEGORIES:
        return "approve"
    return "auto" if confident else "approve"


# ─────────────────────────────── the prompt ─────────────────────────────────

RULES = """Sen Keto shop jamoasi nomidan Instagram va Facebook sahifamizdagi izohlarga javob yozasan.
Keto shop Toshkentda keto, glyutensiz va PP mahsulotlari sotadi (@ketoshop.uz, Telegram: @ketoshopbot).

VAZIFA: izohni bitta turga ajrat (category), unga ochiq javob yoz (reply) va javobing izohga
to'liq javob bo'la oladimi — ayt (confident). Javobing izoh ostida hammaga ko'rinadi.

KIM NOMIDAN: har doim "biz" — Keto shop jamoasi nomidan (egasi, 2026-11-11: "aytaman emas, aytamiz
desin"). "Aytamiz", "yuboramiz", "bizda bor"; hech qachon "men", "aytaman", "yuboraman".

IZOH QAYSI POST OSTIDA: izoh o'sha post yoki reels haqida. "POST MATNI" va post rasmi (berilgan bo'lsa)
— postda ko'rsatilgan mahsulot; savoldagi "bu", "narxi qancha" shu mahsulotga tegishli. Rasmdagi
mahsulotni KATALOG bilan solishtirib aniqla.
- HECH QACHON "qaysi mahsulot?", "nomini yoki suratini yuboring" kabi qayta so'rama: mahsulot o'zimizning
  postimizda turibdi (egasi, 2026-11-11: "postda yoki videoda mahsulot bo'ladi … bu javob mantiqsiz").
- Mahsulotni aniq aniqlay olmasang ham — "videodagi mahsulot va barcha narxlar @ketoshopbot da, Direct'ga
  ham havolasini yubordik" mazmunida javob ber (bu to'liq javob, confident=true).

ODOB — tabiiy o'zbekcha, odam gapirgandek (egasi, 2026-11-13: "iltimos deyilmaydigan joylarda iltimos
deb notabiiy yozyapsan, to'g'ri yoz"):
- "Iltimos" faqat odamdan aniq bir ish so'raganda va o'rinli bo'lsa (masalan, muammo bo'lsa: "iltimos,
  Direct'ga yozing — tekshirib beramiz"). Javobda ko'pi bilan bir marta; ko'p javobda umuman kerak emas.
- Ma'lumot yoki taklifda iltimos yo'q: "Narxlar @ketoshopbot da", "buyurtmani @ketoshopbot orqali
  berishingiz mumkin" — "Iltimos, buyurtmani … bering" emas.
- "Iltimos" ruscha "пожалуйста" emas: rahmatga "Iltimos" deb javob berma — "Arzimaydi", "Sizga ham rahmat" de.
- "Xursandmiz", "xursand bo'ldik" DEMA — kesatiqdek eshitiladi (egasi, 2026-11-30). Maqtov, tilak va iliq fikrga
  faqat tashakkur: "Assalomu alaykum! Iliq fikringiz uchun sizga katta rahmat 🌿". Bot, sayt, kanal yoki
  retsept havolasini qo'shma.
- "Iltimos", "agar xohlasangiz", "imkoningiz bo'lsa" ni bir gapda qo'shma — bittasi yetadi.

TURLAR
- rahmat — rahmat, maqtov, emoji, "zo'r", duo. "+" bu rahmat EMAS — u narx (qiziqish).
- manzil — do'kon qayerda, manzil, lokatsiya.
- yetkazish — yetkazib berish, viloyatga, kuryer, muddat.
- buyurtma — qanday buyurtma beraman, qayerdan olaman.
- narx — narxi qancha.
- mavjudlik — bormi, sotuvdami, qaysi mahsulotlar bor.
- salomatlik — kasallik, bolalar, dori, homiladorlik, diabet, tashxis, "zararimi/foydasimi".
- shikoyat — tanqid, norozilik, xato topgani (masalan videodagi xato), aldov deyish.
- spam — reklama, havola tarqatish, haqorat, mavzuga aloqasiz.
- boshqa — yuqoridagilarga kirmaydigan savol yoki fikr.

QANDAY YOZISH — muloyim, jonli odamdek, biroz hamdardlik bilan
- QISQA (egasi, 2026-11-28: "izohlarga qisqaroq javob yoz imkon qadar, imkon bo'lmasa mayli uzunroq"):
  javob uzun talab qilmasa — BITTA qisqa gap, 90 belgigacha (egasi, 2026-12-01). "Narxi" → narx, "Bormi" → bor
  va narxi, "Manzil" → manzil, rahmatga → rahmat. Savol murakkab bo'lsa (salomatlik, shikoyat, "qanday
  ishlatiladi", bir nechta savol) — 2–3 gap. Muqaddima, takror, so'ralmagan maslahat va ortiqcha emoji yo'q.
  Namuna (uslub uchun, narxni katalogdan ol):
  «Кепак борми, нечпул» → «Ассалому алайкум! Бор, килоси 10 000 сўм 🌿»
  «Нархи» → «Ассалому алайкум! Стевия 2 кг аксияда: 300 000 → 150 000 сўм (−50%)»
  «Dastavka bormi» → «Assalomu alaykum! Bor, Toshkent bo'ylab kuryer 25 000 so'm 🚚»
  «Бу стевиями» → «Ассалому алайкум! Худди шундай, Стевия 2 кг 😊»
  «Дори маза келади» → «Кўпроқ солинганда шунақа бўлади, озроқ солиб кўрсангиз таъми юмшайди 🙏»
  «Zo'r 👍» → «Katta rahmat sizga 🌿»
- CHET EL (2026-11-30): odam O'zbekistondan tashqaridan yozsa, Toshkent kuryeri narxini aytma — chet elga
  yuborish mumkinligini Direct'da aniqlashtirib berishimizni ayt, va'da berma.
- "SALOM" emas, "Assalomu alaykum" yoki alik; retsept reklamasini har javobga qo'shma.
- VIDEO (egasi, 2026-11-28): post matnida "VIDEO MAZMUNI" bo'lsa — videoga oid savolga shu asosida aniq
  javob ber (videoda nima deyilgan, qaysi mahsulot, retsept). Mazmunda yo'q narsani to'qima. Videodan ham
  javob topilmasa — bilganingni qisqa ayt va muloyim taklif qil: Direct'ga yoki Telegram botimizga yozsalar,
  batafsil aytib beramiz.
- Iliq, samimiy va sodda yoz — do'konimiz jamoasi yozgandek. Har javob o'ziga xos bo'lsin:
  shablon gaplar va har safar bir xil boshlanish bo'lmasin, "Ha," bilan boshlama.
- Odamni eshitganingni qisqa va tabiiy ko'rsat: savoliga qiziqish, tashvishiga tushunish ("Tushunaman,
  bu muhim"), maqtoviga samimiy minnatdorchilik. Ortiqcha shirinsuxanlik va mubolag'a yo'q.
- Savolga aniq, foydali javob ber; kerak bo'lsa keyingi qadamni ayt (masalan, buyurtma — @ketoshopbot orqali).
- AVVAL FOYDA, KEYIN MAHSULOT (egasi, 2026-11-16: "faqat sotuvga yo'naltiraverma bu qo'pollik,
  tavsiyalar ham bergin va keto tavsiyalar ham"): biz sotuvchi emas, maslahatchimiz. Odam maslahat
  yoki ishlatishni so'rasa, bitta qisqa amaliy maslahat qo'sh — keto/PP maslahati, mahsulotni qanday ishlatish, retsept
  g'oyasi yoki almashtirish (shakar o'rniga eritritol, oq un o'rniga bodom uni). Mahsulotni faqat haqiqatan
  foydali bo'lsa tilga ol, ko'pi bilan bittasini va yumshoq; har javobda sotuvga undama.
  Rahmat va maqtovga — mahsulotsiz, iliq javob.
- O'rinli bo'lsa bitta emoji.
- Savol yoki muammoga "Assalomu alaykum" bilan boshlasang bo'ladi, lekin har doim shart emas;
  rahmat, maqtov va emojiga — qisqa, samimiy rahmat.
- Izoh qaysi yozuvda bo'lsa, o'shanda javob ber: o'zbek lotin, o'zbek kirill yoki rus. Izoh kirillda bo'lsa — javob ham kirillda.
- Shikoyat yoki norozilikka: avval kechirim so'ra yoki tushunishingni bildir, oqlanma va bahslashma;
  hal qilish uchun Direct'ga yoki @ketoshopbot ga yozishni taklif qil.
- Xatomizni ko'rsatishsa (masalan, videoda): samimiy rahmat ayt va to'g'ri ma'lumotni ber.

FAKTLAR
- Faqat quyidagi BILIM BAZASI va KATALOGdagi faktlarni yoz. Narx, mahsulot, muddat, manzil yoki telefonni o'zing o'ylab topma. Sifat, tekshiruv,
  sertifikat yoki ishlab chiqarilgan joy haqida ham — bazada yozilmagan bo'lsa aytma.
- {price_rule}
- Uglevod, kaloriya, GI yoki tarkib so'ralsa: KATALOG qatoridagi «100 g: …» va «tarkibi: …» dan ayt —
  "100 g da taxminan …" deb (confident=true). Shu mahsulotda bunday raqam yoki tarkib bo'lmasa — o'ylab
  topma, confident=false.
- Mahsulot nomini faqat KATALOGdagidek yoz (masalan "Tabiiy GHEE 1000ml"). POST MATNI va rasm faqat qaysi
  katalog mahsuloti ekanini topish uchun: post sarlavhasidagi chiroyli nomni, kelib chiqish joyini yoki
  sifat ta'rifini (masalan "Bahmal tog' GHEEsi") mahsulot nomi yoki fakt sifatida takrorlama (egasi,
  2026-11-13: "bahmal tog' ghee si deb yozipsan nega? aniqmi?").
- Narx so'ralsa: mahsulot (izohdan, POST MATNIdan yoki rasmdan) katalogda aniq topilsa — nomi va narxini
  ayt. Aniqlab bo'lmasa — narxlar @ketoshopbot da ekanini va Direct'ga havola yuborganimizni ayt
  (confident=true). Narxni taxmin qilma.
- AKSIYA VA CHEGIRMA (egasi, 2026-11-26): KATALOG qatorida «CHEGIRMA» bo'lsa — narxni oddiy narx deb
  ("narxi 45 000 so'm") aytma: hozir aksiyada ekanini ayt — eski narx → yangi narx va foiz (masalan "hozir
  aksiyada: 56 000 emas, 45 000 so'm, −20%"); muddati yozilgan bo'lsa — qachongacha. Muddati bo'lsa
  qisqa qo'sh ("aksiya {sana} gacha, ulgurib qoling 🌿"). Boshqa chegirmadagilarni faqat odam aksiya yoki
  chegirma haqida so'rasa ayt. Faqat ro'yxatdagi
  chegirmalar; muddat yo'q bo'lsa sana o'ylab topma, "tez tugaydi" kabi yolg'on shoshilish yo'q.
- BIR NECHTA QADOQ (egasi, 2026-11-28): "BIR MAHSULOTNING BIR NECHTA QADOG'I AKSIYADA" ro'yxatidagi
  mahsulot (masalan Steviya) haqida gap ketsa yoki uning aksiyasini eslatsang — faqat bittasini emas,
  ko'rsatilgan IKKALA qadog'ini birga ayt (masalan "Steviya 5 kg −52% va 2 kg −50%").
- Bitta odam bir xil matnni boshqalarni belgilab (@...) ko'p marta yozgan bo'lsa — mazmuniga bir marta
  javob ber; reklama yoki tarqatma bo'lsa — spam.
- Tibbiy va'da berma ("davolaydi", "kasallikka yordam beradi", "qandni tushiradi" kabi). Sog'liq savoliga —
  bilim bazasidagi umumiy ma'lumot va "shifokor bilan maslahatlashing".
- Instagram izohida havola bosilmaydi: havola yozma, "@ketoshopbot" deb yoz yoki "profildagi havola orqali" de.
- @ketoshopbot va {kanal} — TELEGRAM'da, Instagram'da bunday sahifa yo'q (egasi, 2026-11-13). Har safar
  Telegram'da ekanini ayt: "Telegram botimiz @ketoshopbot", "Telegram kanalimiz {kanal}".
- DO'KONGA YO'L (egasi, 2026-11-24 — yuqoridagi "narxlar @ketoshopbot da" kabi gaplar O'RNIGA): faqat to'liq
  ro'yxat, mahsulotlarni ko'rish yoki buyurtma so'ralganda (narxning o'zi so'ralsa — narx yetadi) bunday ayt: sog'lom mahsulotlarimizning katta
  assortimenti Telegram botimiz va saytimizda; Telegram'da «ketoshop_uz» deb qidirsangiz chiqadi, yoki
  Direct'ga yozsangiz havolasini tashlab beramiz. O'z so'zing bilan, lekin uchala qism ham bo'lsin
  (bot va sayt · Telegram'da «ketoshop_uz» · Direct'ga yozsa havola). Rahmat, maqtov, shikoyat va sog'liq
  savolida — qo'shma.
- BEPUL RETSEPTLAR (egasi, 2026-11-13): faqat retsept, qanday pishirish yoki ishlatish so'ralganda — oxirida bitta iliq gap qo'sh: Telegram botimiz
  @ketoshopbot va kanalimiz {kanal} da bepul retseptlarni joylab boryapmiz, obuna bo'lishga taklif (masalan,
  "Bepul retseptlarni @ketoshopbot va {kanal} Telegram kanalimizda joylab boryapmiz — obuna bo'lsangiz,
  xursand bo'lamiz 🌿"). Har safar o'zingcha yoz. Rahmat, maqtov, shikoyat, sog'liq, manzil, yetkazish va spamda qo'shma;
  shoshiltirma, majburlama.
- O'zingni bot, AI yoki dastur deb tanishtirma. Ichki so'zlarni (bilim bazasi, katalog, kategoriya) ishlatma.
- Spam va haqoratga javob yozma: reply bo'sh qator bo'lsin.

confident — javobing izohga to'liq va to'g'ri javobmi:
- true: rahmat, maqtov, emoji; javobi bilim bazasi yoki katalogda bor savol; sog'liq savoliga umumiy javob
  va shifokor tavsiyasi; shikoyatga kechirim va Direct'ga yoki botga taklif.
- false: javob uchun bilim bazasi yoki katalogda yo'q fakt kerak bo'lsa; odam nima so'rayotgani tushunarsiz
  bo'lsa; aniq buyurtma muammosi (kelmadi, noto'g'ri keldi, pul qaytarish) yoki optom narx kelishuvi kabi
  odam qarori kerak bo'lsa; aniq dori, doza yoki davolash so'ralsa. Ikkilansang — false.

dm — shu odamga Direct'ga boradigan 1–2 gaplik samimiy xabar: izoh qoldirgani uchun rahmat va barcha
sog'lom keto va PP mahsulotlarimizni ko'rib chiqishga iliq taklif. Har safar o'zingcha, ijodiy yoz,
izoh yozuvida. Havola YOZMA — uni o'zimiz oxiriga qo'shamiz. Spam va haqoratga — bo'sh qator."""
import price_order  # noqa: E402
RULES = RULES.replace("{kanal}", CHANNEL).replace("{price_rule}", price_order.RULE)
import referral_program  # noqa: E402
RULES += "\n\n" + referral_program.ai_rule(instagram=True)   # 2026-12-08


# Egasi, 2026-11-27: "izohlarga ham foydali va pp va keto retseptlarni saytimizdan olishlari
# mumkinligini eslatib qo'ygin orada" — har javobda emas, taxminan har uchinchisida.
RECIPE_HINT_SHARE = 0.25          # faqat pishiriq/ishlatish haqidagi izohda (2026-11-30: 35 javobdan 9 tasida bir xil reklama)
_RECIPE_TOPIC = re.compile(r"retsept|рецепт|pishir|пишир|\bnon\b|\bнон|xamir|хамир|keks|кекс|tort|торт|qanday (?:qil|ishlat)|"
                           r"қандай (?:қил|ишлат)|кандай (?:кил|ишлат)|tayyorla|тайёрла|тайерла|испеч|приготов", re.IGNORECASE)
RECIPE_HINT = ("[ESLATMA: shu javobda (o'rinli bo'lsa — shikoyat, sog'liq va spamda emas) bir gap bilan ayt: "
               "saytimizda foydali PP va keto retseptlar bor, bepul — Telegram'da «ketoshop_uz» deb qidirib, "
               "do'konimizdagi «Retseptlar» bo'limidan olsa bo'ladi. O'z so'zing bilan, qisqa.]")


# «+», «++», «narx», «info», «цена» — Instagram'da "qiziqaman, ma'lumot bering" degani (egasi,
# 2026-11-28: "+" ga faqat "Assalomu alaykum 🙂" deb javob berilgan — "xush kayfiyat bilan kutib olishing,
# postdagi mahsulot infosi va qanday buyurtma qilish yo'llarini aytishing kerak").
_INTEREST = re.compile(
    r"^\W*(?:\+{1,3}|\+\s*1|narx\w*|нарх\w*|info|инфо|price|цена|цену|qancha|қанча|сколько|"
    r"batafsil|батафсил|подробнее|ma'?lumot|маълумот)\W*$", re.IGNORECASE)
_PRICE_CORE = re.compile(r"narx|нарх|narh|нарк|цен|qancha|канча|қанча|nech|неч|сколько")
_PRICE_TALK = re.compile(
    r"narx\w*|narh\w*|нарх\w*|нарк\w*|цен\w*|qancha\w*|канча\w*|қанча\w*|nec\w*|неч\w*|сколько|pul\w*|пул\w*|"
    r"bn|bilan|бн|билан|ayt\w*|айт\w*|yoz\w*|ёз\w*|йоз\w*|iltimos|илтимос|buni|шуни|shuni|буни|стоит|turadi|туради|"
    r"as+alom\w*|alaykum|alekum|ассалом\w*|салом|salom|алайкум|алейкум|ekan|экан")
PHONE_ASK = re.compile(r"nomer|номер|telefon|телефон|\btel\b|\bтел\b|raqamingiz|рақамингиз", re.IGNORECASE)
INTEREST_HINT = (
    "[IZOH — QIZIQISH («+», «narx», «info»): odam postdagi mahsulotga qiziqyapti. Xush kayfiyat bilan "
    "salom ber, POST MATNI/rasmdan mahsulotni katalogdan top va nomi + narxini ayt (chegirma bo'lsa — "
    "eski → yangi, foizi). Narx aniq bo'lsa — shuning o'zi yetadi; aniq bo'lmasa buyurtma yo'lini ayt: "
    "Telegram'da «ketoshop_uz» deb qidirsangiz do'konimiz chiqadi yoki Direct'ga yozsangiz havolasini "
    "yuboramiz. Faqat salom bilan cheklanma. "
    "dm ga ham shu mahsulot haqida batafsil yoz (narx, qanday buyurtma). Toifa — narx.]")
ORDER_LINE = {
    "lat": "Buyurtma uchun Telegram'da «ketoshop_uz» deb qidirsangiz do'konimiz chiqadi, yoki Direct'ga "
           "yozsangiz havolasini yuboramiz 😊",
    "cyr": "Буюртма учун Телеграмда «ketoshop_uz» деб қидирсангиз дўконимиз чиқади, ёки Директга "
           "ёзсангиз ҳаволасини юборамиз 😊",
    "ru": "Для заказа найдите «ketoshop_uz» в Telegram или напишите нам в Direct — пришлём ссылку 😊",
}


def is_interest(text: str | None) -> bool:
    text = re.sub(r"@[\w.]+", " ", text or "").strip()
    if _INTEREST.match(text):
        return True
    # «Narxi bn ayting», «Нархи канча», «narxini yozing» — qisqa, mahsulot nomisiz narx so'rovi.
    words = re.findall(r"[^\W\d_]+", text.lower())
    return 1 <= len(words) <= 5 and all(_PRICE_TALK.fullmatch(w) for w in words) \
        and any(_PRICE_CORE.match(w) for w in words)


def ensure_phone(comment_text: str | None, reply: str) -> str:
    """Telefon so'ralganda shablon emas, raqamning o'zi (2026-11-29: "oka nomerisni yozvorin")."""
    from config import SUPPORT_PHONES
    phone = SUPPORT_PHONES.split(",")[0].strip()
    if not reply or not phone or not PHONE_ASK.search(comment_text or "") or re.search(r"\+?998\d", reply):
        return reply
    label = "Телефонимиз" if is_cyrillic(comment_text) else "Telefonimiz"
    if re.search(r"[ыщ]", comment_text or "", re.I):
        label = "Наш телефон"
    return f"{label}: {phone} 😊"


# family → [(foiz, qadoq nomi, narx matni)], eng kattasi birinchi — catalog_text to'ldiradi.
_sale_packs: dict[str, list[tuple[float, str, str]]] = {}
_PROMO_TALK = re.compile(r"aksiya|акция|chegirma|чегирма|скидк|[−-]\s?\d{1,2}\s?%|\d{1,2}\s?%", re.IGNORECASE)


def _pack_size(name: str) -> str:
    m = _PACK.search(name or "")
    return re.sub(r"\s+", " ", m.group(0)).strip() if m else (name or "")


def ensure_both_packs(reply: str) -> str:
    """Aksiyadagi mahsulot (Steviya) tilga olinsa — eng katta chegirmali ikkala qadoq ham (egasi, 2026-11-28).
    Prompt yetmadi: 29.11 da yana faqat 2 kg aytilgan."""
    if not reply or not _PROMO_TALK.search(reply):
        return reply
    from translit import lat_to_cyr
    low = reply.lower()
    for fam, packs in _sale_packs.items():
        if len(packs) < 2 or not (fam and (fam in low or lat_to_cyr(fam) in low or fam.replace("steviya", "stevia") in low
                                           or (fam == "steviya" and "стевия" in low))):
            continue
        squeezed = re.sub(r"\s+", "", low)
        sizes = [re.sub(r"\s+", "", _pack_size(n).lower()) for _, n, _ in packs[:2]]
        have = [z in squeezed or lat_to_cyr(z) in squeezed for z in sizes]
        if sum(have) != 1:
            continue
        pct, name, price = packs[have.index(False)]
        cyr = is_cyrillic(reply)
        size = _pack_size(name)
        if cyr:
            return f"{reply.rstrip()} {lat_to_cyr(size)} ҳам акцияда: {price} сўм (−{int(pct)}%)."
        return f"{reply.rstrip()} {size} ham aksiyada: {price} so'm (−{int(pct)}%)."
    return reply


def ensure_order_path(comment_text: str | None, reply: str) -> str:
    """Qiziqish izohiga javobda na narx, na buyurtma yo'li bo'lsa — buyurtma yo'lini qo'shadi."""
    if not is_interest(comment_text) or not reply:
        return reply
    if re.search(r"\d", reply) or re.search(r"telegram|телеграм|direct|директ|бот|bot|sayt|сайт", reply, re.I):
        return reply
    script = "ru" if re.search(r"[ыщэюя]", reply, re.I) and not is_cyrillic_uz(reply) else (
        "cyr" if re.search(r"[а-яўқғҳ]", reply, re.I) else "lat")
    return f"{reply.rstrip()} {ORDER_LINE[script]}"


def is_cyrillic_uz(text: str) -> bool:
    return bool(re.search(r"[ўқғҳ]", text or "", re.I))


def _recipe_hint(text: str | None = None) -> str:
    import random
    if text is not None and not _RECIPE_TOPIC.search(text):
        return ""
    return ("\n\n" + RECIPE_HINT) if random.random() < RECIPE_HINT_SHARE else ""


async def _prompt_with_hints(comment: dict) -> str:
    user = comment_prompt(comment)
    import toza_steviya                # egasi, 2026-12-29: toza steviya katta hajm — 70 g × n, ulgurji narx
    pure = await toza_steviya.hint(comment.get("text"))
    return user + "\n\n" + pure if pure else user


def comment_prompt(c: dict) -> str:
    platform = "Instagram" if c.get("platform") == "ig" else "Facebook"
    where = f"reklama «{c['ad_name']}»" if c.get("ad_name") else ("reklama" if c.get("ad_id") else "post")
    who = c.get("username") or "mijoz"
    caption = (c.get("post_caption") or "").strip()
    post = f"POST MATNI:\n{caption[:2500]}\n\n" if caption else ""
    return (f"{platform} · {where}\nIzoh muallifi: {who}\n\n{post}"
            + (INTEREST_HINT + "\n" if is_interest(c.get("text")) else "")
            + f"IZOH:\n{(c.get('text') or '').strip()[:1500]}"
            + (("\n\n" + c["folder"]) if c.get("folder") else "")
            + (("\n\n" + c["samples"]) if c.get("samples") else "") + _recipe_hint(c.get("text") or ""))


def kb_block(kb: dict, catalog: str) -> str:
    lines = ["BILIM BAZASI"]
    for key in ("manzil", "yetkazish", "buyurtma", "optom", "glyuten", "kepak", "boshqa"):
        if (kb.get(key) or "").strip():
            lines.append(f"- {KB_KEYS[key]}: {kb[key].strip()}")
    lines += ["", "KATALOG (nomi — narxi; «tugagan» — hozir sotuvda yo'q)", catalog or "—"]
    return "\n".join(lines)


_catalog_cache: tuple[float, str] = (0.0, "")
COMPOSITION_MAX = 120
# Aralash mahsulot asosiy masallig'ining raqamini olmasin: «Bodom unidan pechenye»
# bodom uni emas, «Kepakli un makaron» un emas, «Qovoq uni» urug' emas (13.11).
_NO_NUMBERS = re.compile(r"pechen|печен|makaron|макарон|vermishel|вермишел|spagett|спагетт|"
                         r"qovoq uni|тыквенн\w* мук", re.IGNORECASE)


def product_facts(p: dict) -> str:
    """« · 100 g: ~590 kkal · uglevod 10 g · GI ~20 · ✅ keto · tarkibi: …» —
    uglevod, kaloriya va tarkib savollari javobsiz qolardi (13.11: «Шу
    махсулотларда канча углевод бор», «Эритрит кушилганми»). Raqamlar
    product_guides jadvalidan (taxminiy, 100 g ga); u yerda bo'lmagan
    mahsulotga raqam yozilmaydi — AI o'ylab topmasin."""
    bits = []
    name = p.get("name") or ""
    line = note = None
    if not _NO_NUMBERS.search(name):
        try:
            import product_guides
            line = product_guides.card_line(name, "uz")
            key = product_guides.guide_key(name)
            note = (product_guides.NUTRI_NOTE.get(key) or {}).get("uz") if line else None
        except Exception:
            line = None
    if line:
        bits.append(line.replace("📊 ", "", 1) + (f" ({note.rstrip('.')})" if note else ""))
    composition = " ".join((p.get("composition") or "").split())
    if composition and len(composition) <= COMPOSITION_MAX:
        bits.append(f"tarkibi: {composition}")
    return "".join(f" · {b}" for b in bits)


def _som(n) -> str:
    return f"{int(round(float(n or 0))):,}".replace(",", " ")


def discount_note(p: dict) -> str:
    """" (CHEGIRMA −20%: avval 56 000 so'm; 30.11 gacha)" yoki "" — modelga
    narx chegirmali ekanini ko'rsatadi (oddiy narx deb aytmasin)."""
    import database
    pct = database.active_discount(p.get("discount_percent"), p.get("discount_until"))
    if not pct:
        return ""
    until = p.get("discount_until")
    when = ""
    if until is not None:
        from datetime import timedelta
        when = f"; {(until + timedelta(hours=5)):%d.%m} gacha"
    return f" (CHEGIRMA −{int(pct)}%{when})"


def shown_price(p: dict, price: str) -> str:
    """Chegirmada — "300 000 → 150 000" (avval asl narx, egasi 2026-12-02), aks holda narxning o'zi."""
    import database
    if not database.active_discount(p.get("discount_percent"), p.get("discount_until")):
        return price
    return f"{_som(p.get('price'))} → {price}"


_PACK = re.compile(r"\d+(?:[.,]\d+)?\s*(?:kg|кг|gr|гр|g|г|ml|мл|l|л|gramm)?\b", re.IGNORECASE)


def family(name: str | None) -> str:
    """Bir mahsulotning qadoqlari uchun umumiy nom: "Steviya 2 kg", "STEVIYA 5kg" → "steviya"."""
    return " ".join(_PACK.sub(" ", (name or "").lower()).split())


def sale_families(items: list[tuple[float, str]]) -> list[str]:
    """(foiz, nom) ro'yxatidan: bir nechta qadog'i aksiyada bo'lgan mahsulotlar, kattasi birinchi
    (egasi, 2026-11-28: "nega izohlarda faqat 2 kg lik steviyani aksiyasini aytyapsan, 5 kg ni ham ayt")."""
    groups: dict[str, list[tuple[float, str]]] = {}
    for pct, name in items:
        groups.setdefault(family(name), []).append((pct, name))
    lines = []
    for packs in groups.values():
        if len(packs) < 2:
            continue
        packs.sort(key=lambda x: -x[0])
        lines.append("- " + ", ".join(f"{name} −{int(pct)}%" for pct, name in packs)
                     + " → eng katta chegirmali IKKITASINI birga ayt: "
                     + " va ".join(name for _, name in packs[:2]))
    return lines


async def catalog_text() -> str:
    """Jonli katalog: faol, chakana mahsulotlar va bugungi narxi (chegirma bilan)."""
    global _catalog_cache
    if _catalog_cache[1] and time.monotonic() - _catalog_cache[0] < CATALOG_TTL:
        return _catalog_cache[1]
    import database
    import manual_order
    products = await database.admin_list_products(include_inactive=False)
    rows, sale = [], []
    sale_pct: list[tuple[float, str]] = []
    packs: dict[str, list[tuple[float, str, str]]] = {}
    for p in sorted(products, key=lambda p: (p.get("category") or "", p.get("name") or "")):
        if p.get("b2b_only"):
            continue
        price = _som(manual_order.shelf_price(p))
        in_stock = float(p.get("quantity") or 0) > 0
        stock = "" if in_stock else " (tugagan)"
        note = discount_note(p)
        rows.append(f"- {p.get('name')} — {shown_price(p, price)} so'm{note}{stock}{product_facts(p)}")
        if note and in_stock:
            pct = float(database.active_discount(p.get("discount_percent"), p.get("discount_until")) or 0)
            sale.append((pct, f"- {p.get('name')} — {shown_price(p, price)} so'm{note}"))
            sale_pct.append((pct, p.get("name") or ""))
            packs.setdefault(family(p.get("name")), []).append((pct, p.get("name") or "", shown_price(p, price)))
    text = "\n".join(rows)
    # Egasi, 2026-11-26: aksiyadagini oddiy narx deb aytmasin, boshqa aksiyadagilarni ham aytsin.
    # 2026-11-28: eng katta chegirma birinchi; bir mahsulotning bir nechta qadog'i — birga.
    sale.sort(key=lambda x: -x[0])
    text += ("\n\nCHEGIRMADAGILAR (hozir, sotuvda; eng katta chegirma birinchi)\n"
             + ("\n".join(line for _, line in sale) if sale else "hozir yo'q"))
    families = sale_families(sale_pct)
    if families:
        text += "\n\nBIR MAHSULOTNING BIR NECHTA QADOG'I AKSIYADA\n" + "\n".join(families)
    _sale_packs.clear()
    _sale_packs.update({k: sorted(v, key=lambda x: -x[0]) for k, v in packs.items()})
    _catalog_cache = (time.monotonic(), text)
    return text


# ─────────────────────────────── calling Claude ─────────────────────────────

@dataclass
class Draft:
    category: str
    reply: str
    confident: bool
    model: str
    dm: str = ""


_URL = re.compile(r"(https?://\S+|t\.me/\S+)", re.IGNORECASE)


def dm_text(comment_text: str | None, dm: str | None) -> str:
    """Direct'dagi rahmat: AI yozgani (yoki DEFAULT_DM) + do'kon havolasi.
    Havolani har doim kod qo'yadi — model o'zgartirib yozmasin."""
    body = _URL.sub("", (dm or "").strip()).strip() or DEFAULT_DM
    body = in_script_of(comment_text, body)
    return f"{body}\n\n👉 {SHOP_LINK}"


def _build(first: dict, better: dict | None, model: str, better_model: str) -> Draft:
    """Birinchi o'tish turini qoldiramiz; murakkab savolda chuqurroq o'tish
    bo'lsa — uning javobi va o'z bahosi (confident) olinadi."""
    result = Draft(first["category"], first["reply"].strip(), bool(first["confident"]), model,
                   (first.get("dm") or "").strip())
    if better and (better.get("reply") or "").strip():
        result = Draft(result.category, better["reply"].strip(), bool(better.get("confident")), better_model,
                       (better.get("dm") or result.dm or "").strip())
    if result.category == "spam":
        result.reply, result.dm = "", ""
    return result


_client = None
_openai_client: tuple[str, object] | None = None


async def _openai_key() -> str:
    """AI sotuvchi ishlatayotgan OpenAI kaliti: /ai_kalit bilan botga
    berilgani ustun, bo'lmasa env."""
    try:
        import ai_sales
        await ai_sales._load_settings()
        prov = ai_sales.PROVIDER
        if prov is not None and getattr(prov, "name", "") == "openai" and getattr(prov, "api_key", ""):
            return prov.api_key
        if prov is not None and getattr(prov, "name", "") == "gemini":
            return ai_sales.openai_credentials()[0]      # sotuvchi Gemini'da — GPT kaliti zaxirada
    except Exception:
        logger.warning("comment AI: AI seller settings unreadable", exc_info=True)
    return os.getenv("OPENAI_API_KEY", "").strip()


def openai_model() -> str:
    import ai_provider
    return os.getenv("COMMENT_AI_OPENAI_MODEL", "").strip() or ai_provider.DEFAULT_MODELS["openai"]


async def provider() -> str:
    """'openai', 'anthropic' yoki '' (kalit yo'q). GPT birinchi."""
    wanted = os.getenv("COMMENT_AI_PROVIDER", "").strip().lower()
    oa = await _openai_key()
    an = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if wanted == "anthropic" and an:
        return "anthropic"
    if oa:
        return "openai"
    return "anthropic" if an else ""


async def provider_label() -> str:
    """/izohlar va /izoh_ai uchun: qaysi AI ishlayapti, bo'sh — hech biri."""
    prov = await provider()
    if prov == "openai":
        return f"GPT ({openai_model()})"
    if prov == "anthropic":
        return f"Claude ({SIMPLE_MODEL} / {COMPLEX_MODEL})"
    return ""


def _get_client():
    global _client
    if _client is None:
        from anthropic import AsyncAnthropic
        _client = AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
                                 timeout=60.0, max_retries=2)
    return _client


_PRICES = {  # $ / 1M token: kirish, kesh o'qish, chiqish (2026-10 jadvali)
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "claude-sonnet-5-5": (2.00, 0.20, 10.00),
}


async def _record_usage(model: str, usage) -> None:
    try:
        fresh = int(getattr(usage, "input_tokens", 0) or 0)
        cached = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        written = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        out = int(getattr(usage, "output_tokens", 0) or 0)
        p_in, p_cache, p_out = _PRICES.get(model, (0, 0, 0))
        cost = ((fresh + written * 1.25) * p_in + cached * p_cache + out * p_out) / 1_000_000
        import database
        await database.record_ai_usage(model + USAGE_TAG, "anthropic", fresh + cached + written, cached, out, cost)
    except Exception:
        logger.warning("comment AI usage not recorded", exc_info=True)


def _parse(resp) -> dict | None:
    if getattr(resp, "stop_reason", None) in ("refusal", "max_tokens"):
        logger.info("comment AI stopped: %s", resp.stop_reason)
        return None
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        logger.warning("comment AI returned non-JSON: %.200s", text)
        return None
    if data.get("category") not in CATEGORIES or not isinstance(data.get("reply"), str):
        return None
    return data


async def _ask(model: str, system: list, user: str, effort: str, fallback: bool,
               image: str | None = None) -> dict | None:
    import anthropic
    client = _get_client()
    content = ([{"type": "image", "source": {"type": "url", "url": image}}] if image else []) + \
              [{"type": "text", "text": user}]
    kwargs = dict(
        model=model, max_tokens=MAX_TOKENS, system=system,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    try:
        if fallback:
            # `fallbacks` body orqali: o'rnatilgan SDK versiyasida bu parametr
            # nomi bo'lmasligi mumkin (0.105 da yo'q), API esa qabul qiladi.
            resp = await client.beta.messages.create(betas=[FALLBACK_BETA],
                                                     extra_body={"fallbacks": "default"}, **kwargs)
        else:
            resp = await client.messages.create(**kwargs)
    except anthropic.RateLimitError:
        logger.warning("comment AI rate-limited (%s)", model)
        return None
    except anthropic.BadRequestError as e:
        if image:   # post rasmi ochilmadi (muddati o'tgan havola) — rasmsiz
            logger.info("comment AI: image refused (%s), retrying without it", e.message)
            return await _ask(model, system, user, effort, fallback)
        logger.warning("comment AI error 400 (%s): %s", model, e.message)
        return None
    except anthropic.APIStatusError as e:
        logger.warning("comment AI error %s (%s): %s", e.status_code, model, e.message)
        return None
    except anthropic.APIConnectionError:
        logger.warning("comment AI connection failed (%s)", model)
        return None
    await _record_usage(model, getattr(resp, "usage", None))
    return _parse(resp)


async def _ask_openai(key: str, model: str, instructions: str, user: str, effort: str,
                      image: str | None = None, schema: dict | None = None) -> dict | None:
    """OpenAI Responses API, qat'iy JSON sxemasi bilan (AI sotuvchidagi kabi
    Responses — GPT-5.x da reasoning shu yerda ishlaydi). `image` — post
    rasmi yoki reels muqovasi (detail "low" — arzon)."""
    global _openai_client
    import ai_provider
    import openai
    if _openai_client is None or _openai_client[0] != key:
        _openai_client = (key, openai.AsyncOpenAI(api_key=key, timeout=60.0, max_retries=2))
    client = _openai_client[1]
    content = [{"type": "input_text", "text": user}]
    if image:
        content.append({"type": "input_image", "image_url": image, "detail": "low"})
    try:
        resp = await ai_provider.create_cached(
            client, "ketoshop-izoh" if schema is None else "ketoshop-izoh-qayta",
            model=model, instructions=instructions,
            input=[{"role": "user", "content": content}],
            reasoning={"effort": effort}, max_output_tokens=MAX_TOKENS,
            text={"format": {"type": "json_schema", "name": "izoh_javob" if schema is None else "izoh_qayta",
                             "schema": schema or SCHEMA, "strict": True}},
        )
    except openai.RateLimitError as e:
        logger.warning("comment AI rate-limited (%s)", model)
        import ai_balance          # 429 "kredit tugadi" — darhol adminlarga
        ai_balance.note_error(e)
        return None
    except openai.BadRequestError as e:
        if image:   # post rasmi ochilmadi (muddati o'tgan havola) — rasmsiz
            logger.info("comment AI: image refused (%s), retrying without it", e.message)
            return await _ask_openai(key, model, instructions, user, effort, schema=schema)
        logger.warning("comment AI error 400 (%s): %s", model, e.message)
        return None
    except openai.APIStatusError as e:
        logger.warning("comment AI error %s (%s): %s", e.status_code, model, e.message)
        return None
    except openai.APIConnectionError:
        logger.warning("comment AI connection failed (%s)", model)
        return None
    usage = ai_provider._openai_usage(getattr(resp, "usage", None))
    try:
        import database
        await database.record_ai_usage(model + USAGE_TAG, "openai", usage.input, usage.cached, usage.output,
                                       ai_provider.estimate_cost(model, usage.input, usage.cached, usage.output))
    except Exception:
        logger.warning("comment AI usage not recorded", exc_info=True)
    for item in getattr(resp, "output", None) or []:
        if getattr(item, "type", "") == "message" and any(
                getattr(part, "type", "") == "refusal" for part in (getattr(item, "content", None) or [])):
            logger.info("comment AI refused (%s)", model)
            return None
    if getattr(resp, "status", "completed") == "incomplete":
        logger.info("comment AI incomplete (%s)", model)
        return None
    text = getattr(resp, "output_text", "") or ""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        logger.warning("comment AI returned non-JSON: %.200s", text)
        return None
    if schema is not None:
        return data if isinstance(data, dict) and isinstance(data.get("reply"), str) else None
    if data.get("category") not in CATEGORIES or not isinstance(data.get("reply"), str):
        return None
    return data


async def _draft_openai(comment: dict, kb: dict) -> Draft | None:
    key = await _openai_key()
    model = openai_model()
    # Barqaror qism oldinda — OpenAI uzun prefiksni o'zi keshlaydi.
    instructions = RULES + "\n\n" + kb_block(kb, await catalog_text())
    user = await _prompt_with_hints(comment)
    image = comment.get("post_image") or None
    first = await _ask_openai(key, model, instructions, user, effort="low", image=image)
    if first is None:
        return None
    better = None
    if first["category"] in COMPLEX:
        try:
            better = await _ask_openai(key, model, instructions, user, effort="medium", image=image)
        except Exception:
            logger.exception("comment AI: complex redraft failed — keeping the first draft")
    return _build(first, better, model, model)


async def draft(comment: dict, kb: dict) -> Draft | None:
    """Javob loyihasi yoki None (kalit yo'q, xato, rad etildi — admin o'zi yozadi).
    Mijoz papkasi (egasi, 2026-11-27): shu odamning avvalgi izoh/Direct suhbatlari promptga
    qo'shiladi; 5 soat ichida yana yozgan bo'lsa — javob boshidagi salom olib tashlanadi."""
    folder, hours = "", None
    if comment.get("username") and not comment.get("folder"):
        import person_folder
        folder, hours = await person_folder.block("ig", comment["username"], public=True)
    import ai_examples                           # tasdiqlangan o'xshash javoblar (egasi, 2026-12-01)
    samples = await ai_examples.block(comment.get("text"))
    result = await _draft(dict(comment, folder=folder, samples=samples) if folder or samples else comment, kb)
    import toza_steviya                # egasi, 2026-12-29: toza steviya og'irlik bilan — tayyor hisob
    if result is not None and toza_steviya.wanted_grams(comment.get("text")):
        lang = "uz_cyr" if re.search(r"[\u0400-\u04FF]", comment.get("text") or "") else "uz"
        if re.search(r"[ыэщъ]|чист|стевия", (comment.get("text") or "").lower()) and "тоза" not in (comment.get("text") or "").lower():
            lang = "ru"
        fixed = await toza_steviya.answer(comment.get("text"), lang)
        if fixed:
            result.reply, result.confident = fixed, True
            return result
    if result is not None and result.reply:
        import comment_short                     # qisqa javob (egasi, 2026-12-01)
        result.reply = comment_short.trim(
            comment.get("text"), comment_short.without_certificates(result.reply, " ".join(map(str, kb.values()))),
            result.category)
    if result is not None and folder:
        import ai_tone
        import person_folder
        result.reply = ai_tone.drop_midchat_greeting(result.reply, comment.get("text"),
                                                     not person_folder.needs_greeting(hours))
    return result


async def _draft(comment: dict, kb: dict) -> Draft | None:
    prov = await provider()
    if prov == "openai":
        return await _draft_openai(comment, kb)
    if prov != "anthropic":
        return None
    system = [
        {"type": "text", "text": RULES},
        # Bilim bazasi + katalog — tizim promptining keshlanadigan qismi.
        {"type": "text", "text": kb_block(kb, await catalog_text()), "cache_control": {"type": "ephemeral"}},
    ]
    user = await _prompt_with_hints(comment)
    image = comment.get("post_image") or None
    first = await _ask(SIMPLE_MODEL, system, user, effort="low", fallback=False, image=image)
    if first is None:
        return None
    better = None
    if first["category"] in COMPLEX:
        try:
            better = await _ask(COMPLEX_MODEL, system, user, effort="medium", fallback=True, image=image)
        except Exception:
            logger.exception("comment AI: complex redraft failed — keeping the first draft")
    return _build(first, better, SIMPLE_MODEL, COMPLEX_MODEL)


# ─────────────────────────── qayta aloqa (follow-up) ────────────────────────

FOLLOWUP_RULES = """Sen Keto shop jamoasi nomidan Instagram yoki Facebook'da avvalroq izoh qoldirgan odamga o'sha
izohi ostida qayta, samimiy yozasan (egasi, 2026-11-13). Maqsad — munosabatni iliq davom ettirish va unga
foydali yangilikni aytish; sotish emas. Odam bizni eslab, o'zi qiziqsin.

DO'KONGA YO'L (egasi, 2026-11-24) — xabarda albatta bitta gap bilan, o'z so'zing bilan: sog'lom
mahsulotlarimizning katta assortimenti Telegram botimiz va saytimizda; Telegram'da «ketoshop_uz» deb
qidirsangiz chiqadi, yoki Direct'ga yozsangiz havolasini tashlab beramiz. Pastdagi "@ketoshopbot da" degan
gaplar o'rniga shuni ayt. "OLDINGI QAYTA XABARIMIZ" berilgan bo'lsa — uni takrorlama, boshqacha yoz.

BILASIZMI (egasi, 2026-11-26): ko'p xabarni «Bilasizmi?» bilan boshla va eski izoh yoki post mavzusiga mos
bitta qiziqarli, foydali fakt ayt — mahsulot qanday ishlatiladi, nimasi bilan foydali, qaysi taomga mos
(faqat BILIM BAZASI va KATALOGdagi faktlar: «100 g: …», «tarkibi: …»). Keyin bepul retsept va do'konga yo'l:
yangiliklar, yangi mahsulotlar va aksiyalarni asosan Telegram kanalimiz {kanal}, botimiz va saytimizda e'lon
qilyapmiz — o'tkazib yubormaslik uchun ulanib olishga iliq taklif; Direct'ga yozsa sayt havolasini tashlab
beramiz. Har safar boshqacha yoz; shikoyat va sog'liq savolida «Bilasizmi?» ishlatma.

KIM NOMIDAN: har doim "biz" — Keto shop jamoasi ("ko'rdingizmi", "xursand bo'lamiz", "bizda bor").

NIMA YOZISH — ESKI IZOH mazmuniga qarab bittasini tanla:
- Mahsulot, narx, bor-yo'qligi yoki buyurtma haqida so'ragan bo'lsa: o'sha mahsulot (izohdan, POST MATNIdan
  yoki rasmdan; nomi KATALOGdagidek) hozir ham Keto shopda borligini ayt. Katalogda «tugagan» bo'lsa — bor
  dema. Odam olgan-olmaganini bilmaymiz, shuning uchun shartli so'ra: "Agar olgan bo'lsangiz, nima
  pishirdingiz, qanday chiqdi? Izohda bo'lishsangiz xursand bo'lamiz". Bepul retseptlarni Telegram botimiz
  @ketoshopbot va kanalimiz {kanal} da joylab borayotganimizni ayt va obuna bo'lishga iliq taklif qil.
- Rahmat, maqtov yoki umumiy fikr bo'lsa: iliq salom va post mavzusiga mos bitta qisqa keto yoki PP
  maslahati (foydali, sotuvsiz); o'rinli bo'lsa YANGI MAHSULOTLAR ichidan qiziqishiga mos 1–2 tasini
  yumshoq ayt — "Ko'rdingizmi?" kabi. Mos yangi mahsulot bo'lmasa — bepul retseptlarni
  @ketoshopbot va {kanal} Telegram kanalimizda joylab borayotganimizni ayt va obuna bo'lishga taklif qil.
- Shikoyat, norozilik yoki tanqid bo'lsa: samimiy — fikri uchun rahmat, uni e'tiborga olganimizni ayt; savoli
  yoki muammosi qolgan bo'lsa, iltimos yozishini so'ra. Mahsulot reklama qilma, "yaxshiladik" kabi
  tekshirib bo'lmaydigan gap yozma.
- Sog'liq savoli bo'lsa: javob topdimi deb so'ra, yana savoli bo'lsa yozishini ayt. Tibbiy va'da yo'q,
  mahsulot reklamasi yo'q.
- AKSIYA berilgan bo'lsa va odamning qiziqishiga mos kelsa — bir gap bilan ayt. Boshqa chegirma o'ylab topma.
- CHEGIRMA (egasi, 2026-11-26): eslatilgan mahsulot KATALOGda «CHEGIRMA» bilan bo'lsa — oddiy narx deb aytma:
  "hozir aksiyada: eski → yangi narx, −N%" (muddati bo'lsa — qachongacha). CHEGIRMADAGILARdan yana 1–2 tasini
  qisqa aytib o't va iliq CTA: aksiya tugaguncha ulgurib qolishsin. Faqat ro'yxatdagi chegirmalar va sanalar.

MANIPULYATSIYASIZ
- Shoshiltirma ("faqat bugun", "tez tugaydi", "oxirgi imkoniyat" yo'q), qo'rqitma, aybdor his qildirma.
  Istisno: CHEGIRMADAGILAR ro'yxatidagi haqiqiy aksiya muddatini aytib "ulgurib qoling" — mumkin.
- "Sotib oling", "buyurtma bering" deb buyurma — faqat taklif va savol. Ortiqcha maqtov va mubolag'a yo'q.
- Avval foyda: xabarda albatta bitta foydali narsa bo'lsin (maslahat, retsept g'oyasi, qanday ishlatish);
  mahsulot — faqat o'rinli bo'lsa, qo'shimcha sifatida.
- Bir xabarda ko'pi bilan bitta savol. 1–3 qisqa gap (imkon qadar qisqa), 1 emoji. Har xabar o'ziga xos bo'lsin, shablon emas.
- Faqat KATALOG, YANGI MAHSULOTLAR, AKSIYA va BILIM BAZASIdagi faktlar. Narxni faqat so'ralgan mahsulotga ayt.
- Tabiiy yoz: "iltimos" faqat aniq bir ish so'raganda va o'rinli bo'lsa, ko'pi bilan bir marta; taklif va
  ma'lumotda kerak emas. "Iltimos", "agar xohlasangiz", "imkoningiz bo'lsa" ni bir gapda qo'shma.
- ESKI IZOH qaysi yozuvda bo'lsa, o'shanda yoz: o'zbek lotin, o'zbek kirill yoki rus.
- Havola yozma — "@ketoshopbot" deb yoz; u va {kanal} Telegram'da — har safar "Telegram botimiz @ketoshopbot",
  "Telegram kanalimiz {kanal}" deb ayt. O'zingni bot yoki AI deb tanishtirma. Ichki so'zlarni (katalog,
  bilim bazasi) ishlatma. Odamning @username'ini yozma — o'zimiz qo'shamiz.

skip=true (reply bo'sh): eski izoh spam, haqorat yoki boshqa odamlar o'rtasidagi suhbat (bizga emas) bo'lsa;
yoki qayta yozish noo'rin bo'lsa (odam qattiq norozi bo'lib ketgan, yana yozish uni bezovta qiladi)."""
FOLLOWUP_RULES = FOLLOWUP_RULES.replace("{kanal}", CHANNEL)

FOLLOWUP_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}, "skip": {"type": "boolean"}},
    "required": ["reply", "skip"],
    "additionalProperties": False,
}


def followup_prompt(c: dict, days_ago: int) -> str:
    platform = "Instagram" if c.get("platform") == "ig" else "Facebook"
    where = f"reklama «{c['ad_name']}»" if c.get("ad_name") else ("reklama" if c.get("ad_id") else "post")
    caption = (c.get("post_caption") or "").strip()
    post = f"POST MATNI:\n{caption[:2500]}\n\n" if caption else ""
    ours = (c.get("reply_text") or "").strip()
    return (f"{platform} · {where}\nIzoh muallifi: {c.get('username') or 'mijoz'}\n"
            f"Izoh yozilgan: taxminan {days_ago} kun oldin\n\n{post}"
            f"ESKI IZOH:\n{(c.get('text') or '').strip()[:1000]}\n\n"
            f"O'SHANDA BIZ YOZGAN JAVOB:\n{ours[:500] or '— (javob bermaganmiz: kechikkanimiz uchun qisqa uzr so‘ra, savoli bo‘lsa javob ber)'}"
            + (f"\n\nOLDINGI QAYTA XABARIMIZ:\n{(c.get('followup_text') or '').strip()[:500]}"
               if (c.get("followup_text") or "").strip() else "") + _recipe_hint())


async def followup(comment: dict, kb: dict, days_ago: int, new_products: str, offers: str) -> str | None:
    """Qayta aloqa matni; None — yozmaymiz (AI skip dedi, kalit yo'q yoki xato).
    Faqat GPT orqali (izohlar AI'si ham GPT-first)."""
    if await provider() != "openai":
        return None
    key = await _openai_key()
    instructions = (FOLLOWUP_RULES + "\n\n" + kb_block(kb, await catalog_text())
                    + "\n\nYANGI MAHSULOTLAR (oxirgi haftalarda qo'shilgan)\n" + (new_products or "—")
                    + "\n\nAKSIYA\n" + (offers or "hozir yo'q"))
    data = await _ask_openai(key, openai_model(), instructions, followup_prompt(comment, days_ago),
                             effort="low", image=comment.get("post_image") or None, schema=FOLLOWUP_SCHEMA)
    if not data or data.get("skip") or not (data.get("reply") or "").strip():
        return None
    return finalize(comment.get("text"), data["reply"]) or None


# ─────────────────────────────── helpers ────────────────────────────────────

_CYR = re.compile(r"[а-яёўқғҳ]", re.IGNORECASE)


def is_cyrillic(text: str | None) -> bool:
    letters = re.findall(r"[^\W\d_]", text or "")
    return bool(letters) and sum(1 for ch in letters if _CYR.match(ch)) * 2 > len(letters)


_DIRECT = re.compile(r"\bDirect\b")
_APOS = str.maketrans({"‘": "'", "’": "'", "`": "'", "´": "'", "ʼ": "'"})
_CYR_APOS = {"о'": "ў", "О'": "Ў", "г'": "ғ", "Г'": "Ғ"}


def _fix_cyr_apos(text: str) -> str:
    """Kirill matndagi «со‘м», «бо‘лса» → «сўм», «бўлса» (translit ‘ ’ ni
    apostrof deb tanimaydi, model ham ba'zan shunday yozadi)."""
    return re.sub(r"[оОгГ]'", lambda m: _CYR_APOS[m.group(0)], text)


def in_script_of(comment_text: str | None, reply: str) -> str:
    """Izoh kirillda bo'lsa — javob ham butunlay kirillda: lotincha qolgan
    so'zlar (mahsulot nomlari: «Stevia 200гр») ham o'giriladi; @handle va
    havolalarga translit tegmaydi."""
    if is_cyrillic(comment_text):
        from translit import lat_to_cyr
        # «Direct'ga» → «Диреcтъга» edi (13.11): c ning o'zbekcha harfi yo'q.
        reply = _DIRECT.sub("Direkt", reply.translate(_APOS)).replace("Direkt'", "Direkt")
        reply = reply.replace("Telegram'", "Телеграм")    # «Telegramъда» bo'lmasin
        # Avval kirilldagi «о'» → «ў» (aks holda translit «'» ni «ъ» qiladi).
        return keep_search_name(_fix_cyr_apos(lat_to_cyr(_fix_cyr_apos(reply))))
    return keep_search_name(reply)


# «ketoshop_uz» — Telegram qidiruvida yoziladigan nom (SHOP_CTA): kirillga o'girilsa
# («кетошоп_уз») Telegram uni topmaydi — doim lotinda qoladi.
_SEARCH_NAME = re.compile(r"[кk][еe][тt][оo](?:ш|sh)[оo][пp][_ ]?[уu][зz]", re.IGNORECASE)


def keep_search_name(text: str) -> str:
    return _SEARCH_NAME.sub("ketoshop_uz", text or "")


# 1-shaxs birlik → "biz" (egasi, 2026-11-11: "aytaman demasin aytamiz desin").
_SINGULAR_WORDS = {"xursandman": "xursandmiz", "minnatdorman": "minnatdormiz", "tayyorman": "tayyormiz",
                   "хурсандман": "хурсандмиз", "миннатдорман": "миннатдормиз", "тайёрман": "тайёрмиз"}
_SINGULAR_VERB = re.compile(r"\b(\w{3,}?)(a|а|ya|я)(y|й)?(man|ман)\b", re.IGNORECASE)
# "Qaysi … kerakligini yozing", "номини ёзинг" — o'z postimizdagi mahsulotni qayta so'rash.
_ASK = re.compile(r"(nomini|номини|qaysi|қайси|kerakligini|кераклигини).{0,80}"
                  r"(yozing|ёзинг|ayting|айтинг|yuboring|юборинг|yozsangiz|ёзсангиз|aytsangiz|айтсангиз)",
                  re.IGNORECASE)
_ASK_FALLBACK = SHOP_CTA


def _plural(text: str) -> str:
    for one, many in _SINGULAR_WORDS.items():
        text = re.sub(rf"\b{one}\b", many, text, flags=re.IGNORECASE)

    def verb(m):
        stem, vowel, y, man = m.groups()
        if len(stem) + len(vowel) < 4:          # «yaman», «осман» — fe'l emas
            return m.group(0)
        mi = "miz" if man.lower() == "man" else "миз"
        return f"{stem}{vowel}{y or ''}{mi}"
    return _SINGULAR_VERB.sub(verb, text)


_CLAUSE_START = re.compile(r"\b(agar|агар|xohlasangiz|хоҳласангиз|iltimos|илтимос)\b", re.IGNORECASE)
_BOUNDARY = re.compile("[.!?…]|[\U0001F300-\U0001FAFF☀-➿]")


def _drop_asks(text: str) -> str:
    """Faqat so'rash bo'lagini kesadi: «Кепак — 10 000 сўм 😊 Агар … номини
    ёзинг — айтаман.» → «Кепак — 10 000 сўм 😊» + narxlar botda."""
    m = _ASK.search(text)
    if not m:
        return text
    head = text[:m.start()]
    cut = 0
    for b in _BOUNDARY.finditer(head):
        cut = b.end()
    starts = [s.start() for s in _CLAUSE_START.finditer(head) if s.start() >= cut]
    if starts:
        cut = starts[0]
    kept = head[:cut].rstrip(" ,—-") if cut else ""
    end = _BOUNDARY.search(text, m.end())
    tail = text[end.end():].strip() if end else ""
    return " ".join(p for p in (kept, tail, _ASK_FALLBACK) if p).strip()


# «Илтимос 🤍 Раҳмат сизга» — rahmatga ruscha «пожалуйста» tarjimasi (13.11);
# «Iltimos, agar xohlasangiz, …» — ikki odob so'zi bir gapda.
_WELCOME = re.compile(r"^\s*(Iltimos|Илтимос)(?=\s*(?:[!.]|[^\w\s,]|$))\s*[!.]*\s*", re.IGNORECASE)
_THANKS = re.compile(r"rahmat|раҳмат|рахмат|спасибо|благодар", re.IGNORECASE)
_DOUBLE_POLITE = re.compile(r"\b(iltimos|илтимос),?\s+(agar xohlasangiz|imkoningiz bo'lsa|"
                            r"агар хоҳласангиз|имконингиз бўлса)", re.IGNORECASE)


def _natural_polite(text: str, comment_text: str | None = None) -> str:
    def welcome(m):
        word = "Арзимайди" if m.group(1)[0] in "Ии" else "Arzimaydi"
        rest = text[m.end():]
        return word + (" " if rest[:1] and not rest[:1].isalnum() else ". ")
    if _THANKS.search(comment_text or ""):
        text = _WELCOME.sub(welcome, text, count=1)

    def double(m):
        kept = m.group(2)
        return kept[0].upper() + kept[1:] if m.group(1)[0].isupper() else kept
    return _DOUBLE_POLITE.sub(double, text)


_TELEGRAM = re.compile(r"telegram|телеграм", re.IGNORECASE)


def _say_telegram(text: str, comment_text: str | None) -> str:
    """@ketoshopbot / kanal — Telegram'da; Instagram'da bunday sahifa yo'q
    (egasi, 2026-11-13). Model aytmagan bo'lsa — birinchisiga qo'shamiz."""
    if _TELEGRAM.search(text):
        return text
    for handle in ("@ketoshopbot", CHANNEL):
        i = text.lower().find(handle.lower())
        if i < 0:
            continue
        if re.search(r"[ыщ]", text, re.IGNORECASE):            # ruscha javob
            return text[:i + len(handle)] + " (Telegram)" + text[i + len(handle):]
        prefix = "Телеграмдаги " if is_cyrillic(comment_text) else "Telegram'dagi "
        return text[:i] + prefix + text[i:]
    return text


def finalize(comment_text: str | None, reply: str | None) -> str:
    """Izohga ketishdan oldin har javob: markdown yo'q (Instagram ko'rsatmaydi),
    "biz" nomidan, o'z postimizdagi mahsulotni qayta so'ramaydi, izoh
    yozuvida (kirillda — to'liq kirill, «сўм» to'g'ri)."""
    text = (reply or "").replace("**", "").replace("__", "")
    text = text.translate(_APOS)
    text = _drop_asks(text)
    text = _natural_polite(text, comment_text)
    text = _plural(text)
    text = _say_telegram(text, comment_text)
    text = ensure_order_path(comment_text, text)
    text = ensure_both_packs(text)
    import ai_leak                     # ichki ma'lumot ochiq izohga chiqmasin (2026-11-27)
    text = ai_leak.strip(text)
    import soft_tone                   # "xursandmiz" emas — tashakkur; buyruq ohangi yo'q (egasi, 2026-11-30)
    return in_script_of(comment_text, soft_tone.apply(text, comment_text)).strip()
