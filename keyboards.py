"""
Inline keyboard builders
"""
from datetime import datetime, timezone, timedelta

from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo,
    ReplyKeyboardMarkup, KeyboardButton, BotCommand,
)
from locales import get_text, get_category_name, get_unit_name, get_month_name, CATEGORIES, UNITS
from config import WEBAPP_URL, SUPPORT_USERNAME
import promotions
import roles


# ===== The "/" menu (owner request 2026-09-01: "tayyor shortcutlar") =====
# Published by bot.py at startup, per scope: BUYER_COMMANDS for everyone,
# + ADMIN_COMMANDS in each admin's own chat, + BLOGGER_COMMAND in each partner
# blogger's chat (bloggers.py re-publishes that one the moment a blogger is
# registered, so they don't have to wait for a restart). They live here rather
# than in bot.py so bloggers.py can reach them without importing bot.py back.

BUYER_COMMANDS = [
    BotCommand(command="start", description="🏠 Botni ishga tushirish / Bosh menyu"),
    BotCommand(command="menu", description="🏠 Bosh menyu"),
    BotCommand(command="savat", description="🛒 Savatim"),
    BotCommand(command="buyurtmalarim", description="📦 Mening buyurtmalarim"),
    BotCommand(command="oylik_savat", description="📦 Oylik savat — har oy o'zi keladi"),
    BotCommand(command="kabinet", description="👤 Kabinetim (Keto balans, daraja)"),
    BotCommand(command="yordam", description="❓ Qo'llanma va yordam"),
    BotCommand(command="malumotlarim", description="🔐 Ma'lumotlarim — ko'rish va o'chirish"),
]

ADMIN_COMMANDS = [
    BotCommand(command="admin", description="🛠 Admin panel"),
    BotCommand(command="callcentre", description="📞 Call Centre CRM"),
    BotCommand(command="mahsulot_savdosi", description="📦 Barcha mahsulotlar savdosi — 15/30 kun"),
    BotCommand(command="blogerlar", description="📢 Blogerlar (hamkorlar)"),
    BotCommand(command="referallar", description="📊 Referal statistikasi"),
    BotCommand(command="qayta_sotuv", description="🔁 Qayta sotuv statistikasi"),
    BotCommand(command="sharhlar", description="⭐ Sharhlar va baholar"),
    BotCommand(command="savat_eslatma", description="🛒 Tashlab ketilgan savat eslatmalari"),
    BotCommand(command="qaytarish", description="🔁 Qayta sotuv xabarlari (tugash, sovg'a, sog'indik)"),
    BotCommand(command="chegirma", description="🎁 Bot orqali buyurtmaga 10% chegirma — holat"),
    BotCommand(command="chegirma_korish", description="🎁 10% chegirma e'lonlari ko'rinishi"),
    BotCommand(command="chegirma_marja", description="📉 10% chegirma: tannarxdan arzon va tannarxi yo'q mahsulotlar"),
    BotCommand(command="sovga", description="🎁 Sovg'a kampaniyasi (Eritritol)"),
    BotCommand(command="sovga_elon", description="🎉 Sovg'a uzaytirish e'loni (3 tilda + kanal)"),
    BotCommand(command="ombor", description="📦 Tugagan va kam qolgan mahsulotlar"),
    BotCommand(command="chala", description="🧩 Chala buyurtmalar — nima yetishmaydi"),
    BotCommand(command="test_buyurtma", description="🧪 Kuryer paneli uchun test buyurtma (tushumga kirmaydi)"),
    BotCommand(command="bron", description="🛒 Savatlardagi bron: kim, nima, qachongacha"),
    BotCommand(command="tuman_narx", description="🏙 Kuryer narxi tumanlar bo'yicha — o'zgartirish"),
    BotCommand(command="xabarlar", description="💬 Botga yozilgan xabarlar"),
    BotCommand(command="reklama", description="📣 Reklama statistikasi"),
    BotCommand(command="reklama_manba", description="🔗 Reklama manbalari (kim keldi)"),
    BotCommand(command="reklama_havola", description="🔗 Reklama havolasi yasash"),
    BotCommand(command="sayt_havola", description="🔗 Sayt (do'kon) havolasi yasash — trafikni kuzatish"),
    BotCommand(command="sayt_havolalar", description="📊 Sayt havolalari: kim ochdi, kim sotib oldi"),
    BotCommand(command="buyurtma_manba", description="🧭 Buyurtmalar qayerdan: bot, sayt, ilova, AI, Instagram"),
    BotCommand(command="oyinlar", description="🎮 Saytdagi o'yinlar: kim o'ynadi, qancha Keto"),
    BotCommand(command="oyin_eslatma", description="🔥 O'yin seriyasi eslatmasi (07:30)"),
    BotCommand(command="reklama_token", description="🔑 Meta reklama tokeni"),
    BotCommand(command="reklama_bog", description="🔗 Reklama kampaniyasi ↔ bot havolasi"),
    BotCommand(command="izohlar", description="💬 Instagram/Facebook izohlari: javobsizlar, AI"),
    BotCommand(command="izoh_hisobot", description="📋 AI bugun qayerda javob berdi, qaysilariga bera olmadi"),
    BotCommand(command="ovozli_buyurtma", description="🎤 Qo'lda buyurtmani ovoz bilan kiritish"),
    BotCommand(command="ovoz_kalit", description="🔑 Ovoz uchun ElevenLabs kaliti: holat, qo'yish"),
    BotCommand(command="aksiya_xabar", description="🔥 Aksiya xabari: ko'rish, hammaga yuborish, holati"),
    BotCommand(command="mijoz_fikri", description="💬 «Peshqadam mijozlarimiz fikri»: keyingi izoh, kanalga ✅"),
    BotCommand(command="kanal_izohlar", description="💬 Kanal postlaridagi hamma izohlar, fayl qilib"),
    BotCommand(command="oylik_savat", description="📦 Oylik savat — har oy o'zi keladi"),
    BotCommand(command="progrev", description="📦 Oylik savat progrevi: holat, on/off, matnlar"),
    BotCommand(command="kanal_ovoz", description="🗣 Kanal postlari jonli va har xil uzunlikda: holat, sinov"),
    BotCommand(command="izoh_qayta", description="🔁 Bir oy oldingi izohlarga qayta yozish: holat, on/off"),
    BotCommand(command="ig_direct", description="📩 Instagram Direct AI javoblari: holat, on/off, test"),
    BotCommand(command="xabar_soni", description="📨 Userlarga kuniga nechta rejali xabar boryapti"),
    BotCommand(command="fikr_sorash", description="🗣 2 kunda bir AI xaridorlardan fikr so'raydi: holat, namuna"),
    BotCommand(command="izoh_solishtir", description="⚖️ GPT va Gemini javoblari yonma-yon (yuborilmaydi)"),
    BotCommand(command="leads", description="📋 Yangi leadlar"),
    BotCommand(command="ai_holat", description="🤖 AI sotuvchi: holat, yoqish/o'chirish, model"),
    BotCommand(command="ai_kalit", description="🔑 OpenAI (GPT) kaliti — serverga kirmasdan"),
    BotCommand(command="kunlik_prognoz", description="📈 Prognoz: bugun, 7 kun, 30 kun, 3 oy"),
    BotCommand(command="mahsulot_havola", description="🔗 Istalgan mahsulotga havola (sayt va bot)"),
    BotCommand(command="ai_balans", description="💳 AI qoldig'i va oylik budjet: OpenAI, ElevenLabs"),
    BotCommand(command="ovoz_solishtir", description="📊 Ovozli buyurtma: ikki modelni solishtirish"),
    BotCommand(command="ig_pauza", description="🛡 Instagram himoyasi: holat, to'xtatish, davom"),
    BotCommand(command="namunalar", description="🗣 AI namunalari: ko'rish va tasdiqlash"),
    BotCommand(command="namuna_sorov", description="🗣 AI kun davomida so'raydi: holat, on, off, hozir"),
    BotCommand(command="reklama_qayta", description="🔁 Reklama izohlariga qayta to'g'ri javob"),
    BotCommand(command="ai_tekshiruv", description="🧠 AI suhbatlarini tekshirish va darslar"),
    BotCommand(command="ai_sinov", description="🧪 AI sinovi: 1 oy oldingi va hozirgi versiya"),
    BotCommand(command="ig_hisobot", description="📸 Instagram izoh va Direct javoblari hisoboti"),
    BotCommand(command="ai_mavzu", description="💬 Mijoz suhbatlari shu guruh mavzusiga (topic ichida yozing)"),
    BotCommand(command="yurist_mavzu", description="⚖️ Yurist-agentni shu guruh mavzusiga ulash (topic ichida yozing)"),
    BotCommand(command="yurist_yangi", description="⚖️ Yurist bilan yangi suhbat"),
    BotCommand(command="yurist_holat", description="⚖️ Yurist-agent: joyi, model, bugungi sarf"),
    BotCommand(command="ai_hisobot", description="📊 AI: nechta mijoz, mavzular, sotuvlar"),
    BotCommand(command="ai", description="🤖 AI bilan yangi suhbat (o'zingiz sinash)"),
    BotCommand(command="ai_off", description="🤖 AI ni o'z chatingizda o'chirish"),
    BotCommand(command="ai_mijoz", description="🧠 AI mijoz haqida nimani eslaydi (ID bilan)"),
    BotCommand(command="ai_orgat", description="🧠 AI ga yangi narsa o'rgatish"),
    BotCommand(command="ai_bilim", description="🧠 AI bilimlari va javobsiz savollar"),
    BotCommand(command="tips_status", description="💡 Maslahatlar holati"),
    BotCommand(command="kun_status", description="📦 Kun mahsuloti (kunlik e'lon)"),
    BotCommand(command="kanal_status", description="📣 Kanal postlari (kunlik kontent)"),
    BotCommand(command="fakt_test", description="🔎 Keto fakt — kanalga keyingi post (har 2 kunda)"),
    BotCommand(command="imkoniyat_test", description="📱 «Saytda nima bor?» — kanalga keyingi post (har 3 kunda)"),
    BotCommand(command="keto_tushuntirish", description="🎁 Keto tushuntirish xabari (18.09 17:30)"),
    BotCommand(command="sayt", description="🌐 Boshqaruv paneli manzili"),
    BotCommand(command="keto_status", description="🎁 Keto dasturi holati"),
    BotCommand(command="sayt_keto", description="⏱ Saytda faol vaqt uchun Keto: holat"),
    BotCommand(command="backup_now", description="💾 Bazadan nusxa olish"),
]

BLOGGER_COMMAND = BotCommand(command="bloger", description="📢 Bloger kabinetim")
# Call Centre operatori (call_centre_bot.py) — admin emas, faqat shu bo'lim.
OPERATOR_COMMAND = BotCommand(command="callcentre", description="📞 Call Centre CRM — ish joyim")


def persistent_menu_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """The always-there keyboard under the text input.

    Every other keyboard in this bot is inline: it lives on one message and
    scrolls away with it, so a buyer who lost the thread had no way back
    except typing /start — which most people never discover (owner report,
    2026-08-31). The chat's menu button can't help either, it's taken by the
    Mini App. A reply keyboard is the one surface Telegram keeps pinned above
    the input box across every message, so that's where the way home goes.

    Sent once per user (see handlers/start.ensure_menu_keyboard) and persists
    from then on — is_persistent keeps it open even after someone collapses it."""
    return ReplyKeyboardMarkup(
        keyboard=[[
            KeyboardButton(text=get_text("btn_kb_menu", lang)),
            KeyboardButton(text=get_text("btn_kb_cart", lang)),
        ]],
        resize_keyboard=True,
        is_persistent=True,
    )


def _current_month_label(lang: str) -> str:
    now_local = datetime.now(timezone.utc) + timedelta(hours=5)  # Asia/Tashkent
    return "📅 " + get_month_name(now_local.month, lang)


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 O'zbek (Lotin)", callback_data="lang:uz"),
            InlineKeyboardButton(text="🇺🇿 Ўзбек (Кирилл)", callback_data="lang:uz_cyr"),
        ],
        [
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru"),
        ],
    ])


def main_menu_keyboard(lang: str, is_admin: bool = False) -> InlineKeyboardMarkup:
    # Egasi, 2026-12-17: faqat kuryer roli bor xodim botda ham faqat kuryer qismini ko'radi.
    if roles.current.get() == frozenset({"courier"}):
        from handlers.courier import get_courier_keyboard
        rows = list(get_courier_keyboard(lang).inline_keyboard)
        rows.append([InlineKeyboardButton(text=get_text("btn_help", lang), callback_data="help")])
        return InlineKeyboardMarkup(inline_keyboard=rows)
    buttons = []
    if WEBAPP_URL:
        buttons.append([InlineKeyboardButton(
            text=get_text("btn_store", lang),
            web_app=WebAppInfo(url=WEBAPP_URL)
        )])
    # Aksiya entry, 2nd from the top — only while a campaign is actually
    # running, and labelled with its name so the menu itself advertises it.
    # cached_active() is a plain dict read (no await, no query), which is what
    # lets this stay synchronous across all 25 main_menu_keyboard call sites.
    promo = promotions.cached_active()
    if promo:
        buttons.append([InlineKeyboardButton(
            text=f"🎁 {promotions.promo_name(promo, lang)}",
            callback_data="promo",
        )])

    buttons += [
        [InlineKeyboardButton(text=get_text("btn_catalog", lang), callback_data="catalog")],
        # Chegirmalar removed for now (owner request 2026-07-27) — Qidirish
        # gets the full row to itself until it's back.
        [InlineKeyboardButton(text=get_text("btn_search", lang), callback_data="search")],
        [
            InlineKeyboardButton(text=get_text("btn_cart", lang), callback_data="cart"),
            # "Mening buyurtmalarim" now lives inside Kabinetim alongside the
            # Keto balance/level — one place for everything personal.
            InlineKeyboardButton(text=get_text("btn_kabinetim", lang), callback_data="kabinetim"),
        ],
        # Mijozdan mijozga referal (referral_program.py)
        [InlineKeyboardButton(text=get_text("btn_free_buy", lang), callback_data="free_buy")],
        [InlineKeyboardButton(text=get_text("btn_delivery", lang), callback_data="delivery_zones")],
        # Language switch now lives inside the Qo'llanma (Help) screen, so the
        # main menu shows a single full-width Help entry here.
        [InlineKeyboardButton(text=get_text("btn_help", lang), callback_data="help")],
    ]
    # Cheklangan xodim (roles.py): faqat o'z rollarining tugmalari.
    staff = roles.current.get()
    if staff:
        buttons += roles.main_menu_rows(staff)
    elif is_admin:
        # Admins only: one voice message → a manual order (voice_order.py).
        buttons.append([InlineKeyboardButton(text=get_text("btn_voice_order", lang), callback_data="voice_order:start")])
        # Single unified panel — replaces the old separate Seller / Admin entries
        buttons.append([InlineKeyboardButton(text=get_text("btn_admin", lang), callback_data="admin_panel")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def cart_shortcut_row(lang: str, cart_count: int,
                      cart_total: float = 0) -> list[InlineKeyboardButton]:
    """Single-button row linking straight to the cart — appended to browsing
    keyboards (categories, product lists, product detail, search) so buyers
    who've already added something don't have to go back to the main menu.
    Empty list when the cart has nothing in it (nothing to jump to).

    With cart_total the label carries a live badge ("🛒 Savat · 3 ta ·
    245 000 so'm") — buyers were adding products and then losing track of
    whether anything was actually waiting (owner report, 2026-09-17)."""
    if cart_count <= 0:
        return []
    if cart_total and cart_total > 0:
        label = get_text("btn_view_cart_badge", lang,
                         n=cart_count,
                         total=f"{int(cart_total):,}".replace(",", " "))
    else:
        label = get_text("btn_view_cart", lang)
    return [InlineKeyboardButton(text=label, callback_data="cart")]


def categories_keyboard(lang: str, cart_count: int = 0,
                       cart_total: float = 0) -> InlineKeyboardMarkup:
    buttons = []
    for i in range(0, len(CATEGORIES), 2):
        row = []
        for cat in CATEGORIES[i:i+2]:
            row.append(InlineKeyboardButton(
                text=get_category_name(cat, lang),
                callback_data=f"cat:{cat}"
            ))
        buttons.append(row)

    buttons.append([InlineKeyboardButton(
        text=get_text("btn_sets", lang),
        callback_data="cat:sets"
    )])

    cart_row = cart_shortcut_row(lang, cart_count, cart_total)
    if cart_row:
        buttons.append(cart_row)
    buttons.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def product_keyboard(lang: str, product_id: int, page: int, category: str, total_pages: int) -> InlineKeyboardMarkup:
    buttons = []

    # Add to cart + reviews
    buttons.append([
        InlineKeyboardButton(
            text=get_text("btn_add_to_cart", lang),
            callback_data=f"add_cart:{product_id}"
        ),
        InlineKeyboardButton(
            text=get_text("btn_reviews", lang),
            callback_data=f"reviews:{product_id}"
        ),
    ])

    # Navigation
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(
            text=get_text("btn_prev", lang),
            callback_data=f"page:{category}:{page - 1}"
        ))
    nav_row.append(InlineKeyboardButton(
        text=get_text("page_info", lang, current=page + 1, total=total_pages),
        callback_data="noop"
    ))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(
            text=get_text("btn_next", lang),
            callback_data=f"page:{category}:{page + 1}"
        ))
    if nav_row:
        buttons.append(nav_row)

    # Back
    buttons.append([
        InlineKeyboardButton(text=get_text("btn_back", lang), callback_data="catalog")
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def quantity_keyboard(lang: str, product_id: int, unit: str = "", available: float | None = None) -> InlineKeyboardMarkup:
    # Every retail product is a pack — whole counts only. A "0.5" button for
    # dona/litr/banka goods put half a pack in the cart at half the price
    # (owner, 2026-11-06: "yarim kgni yarmini hisoblayapti").
    options = [1, 2, 3, 5, 10, 20]

    # Drop options that exceed available stock
    if available is not None:
        options = [q for q in options if q <= available]

    rows = []
    for i in range(0, len(options), 3):
        row = []
        for q in options[i:i+3]:
            label = str(int(q)) if q == int(q) else str(q)
            row.append(InlineKeyboardButton(text=label, callback_data=f"qty:{product_id}:{q}"))
        rows.append(row)

    rows.append([
        InlineKeyboardButton(text=get_text("btn_custom_qty", lang), callback_data=f"custom_qty:{product_id}"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cart_keyboard(lang: str, cart_items: list,
                  quick_order: bool = False) -> InlineKeyboardMarkup:
    buttons = []

    # Per-item row: ➖ | name ×qty | ➕ | ❌
    for item in cart_items:
        qty = item["cart_quantity"]
        qty_label = str(int(qty)) if float(qty).is_integer() else f"{qty:.1f}"
        name = item["name"]
        short = (name[:16] + "…") if len(name) > 17 else name
        cid = item["cart_id"]
        buttons.append([
            InlineKeyboardButton(text="➖", callback_data=f"cart_dec:{cid}"),
            InlineKeyboardButton(text=f"{short} ×{qty_label}", callback_data="noop"),
            InlineKeyboardButton(text="➕", callback_data=f"cart_inc:{cid}"),
            InlineKeyboardButton(text="❌", callback_data=f"remove_cart:{cid}"),
        ])

    # Add more items without leaving the cart — opens search.
    buttons.append([
        InlineKeyboardButton(text=get_text("cart_add_more_btn", lang), callback_data="search"),
    ])
    buttons.append([
        InlineKeyboardButton(text=get_text("btn_clear_cart", lang), callback_data="clear_cart"),
    ])
    # ⚡ Tezkor buyurtma sits ABOVE the normal checkout for buyers who've
    # ordered before: it replays their saved phone/address and last order's
    # delivery+payment choices straight to the confirm screen, turning a
    # seven-step wizard into two taps. Everyone else only sees the normal one.
    if quick_order:
        buttons.append([
            InlineKeyboardButton(text=get_text("btn_quick_order", lang), callback_data="quick_order"),
        ])
    buttons.append([
        InlineKeyboardButton(text=get_text("btn_checkout", lang), callback_data="checkout"),
    ])
    buttons.append([
        InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def skip_step_keyboard(lang: str, callback_data: str) -> InlineKeyboardMarkup:
    """"⏭ O'tkazib yuborish" for the optional checkout steps (address note,
    backup phone). They used to be answerable only by TYPING "/skip", which
    buyers never discovered — they stalled there instead of finishing the
    order (owner report, 2026-09-17). Typing still works."""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=get_text("btn_skip_step", lang), callback_data=callback_data),
    ]])


def phone_request_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """One-tap phone sharing. Telegram hands us the buyer's own number on a
    single tap, which is both faster and more accurate than asking them to
    type "+998..." into a chat — the step where most checkouts were dying."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=get_text("btn_share_phone", lang), request_contact=True)],
            # The way home rides along: a reply keyboard replaces the
            # persistent 🏠/🛒 one, so a buyer who changes their mind here
            # would otherwise be left with a single contact button and no
            # visible exit (see persistent_menu_keyboard for why that matters).
            [KeyboardButton(text=get_text("btn_kb_menu", lang))],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def payment_method_keyboard(lang: str, online_only: bool = False) -> InlineKeyboardMarkup:
    buttons = []
    if not online_only:
        buttons.append([InlineKeyboardButton(text=get_text("btn_pay_cash", lang), callback_data="pay:cash")])
    buttons.append([InlineKeyboardButton(text=get_text("btn_pay_online", lang), callback_data="pay:online")])
    buttons.append([InlineKeyboardButton(text=get_text("btn_cancel", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def delivery_method_keyboard(lang: str, in_tashkent: bool,
                             uzpost_fee: int | None = None,
                             courier_fee: int | None = None, courier_km: int = 0) -> InlineKeyboardMarkup:
    """In Tashkent: Ketoshop's own courier (cash/online, flat fee) or Yandex Taxi
    (online only). Outside: UzPost «Bir Qadam» first — the one with a price
    we can name up front, shown on the button (uzpost.py, 2026-10-24) — then
    BTS (EMU dropped 2026-12-03).

    Yandex Market was dropped from the offer on 2026-09-18. Its label stays in
    locales so the orders already placed with it still read correctly in the
    panel and in the buyer's history — only the choice is gone."""
    # The post is offered everywhere (owner, 2026-12-02: "nega pochta imkoniyati
    # chiqmayapti, tezda barcha joyda fix qil" — a buyer in Chirchiq, inside the
    # courier zone, saw only the courier and Yandex); the courier and Yandex only
    # where the courier goes.
    # EMU is no longer offered (owner, 2026-12-03); old 'emu' orders still read as EMU.
    post = [("uzpost", "btn_delivery_uzpost"), ("bts", "btn_delivery_bts")]
    options = ([("self", "btn_delivery_self"), ("yandex_taxi", "btn_delivery_yandex_taxi")] if in_tashkent else []) + post
    buttons = []
    for code, label_key in options:
        label = get_text(label_key, lang)
        if code == "uzpost" and uzpost_fee:
            label = get_text("btn_delivery_uzpost_fee", lang,
                             fee=f"{int(uzpost_fee):,}".replace(",", " "))
        # Egasi, 2026-12-17: Toshkentdan tashqarida kuryer — avvalgi hisob (asosiy + har km) bilan narxi
        # tugmada; naqd mumkin. Pochta (BTS/UzPost) — faqat karta.
        if code == "self" and courier_km and courier_fee is not None:
            label = get_text("btn_delivery_self_fee", lang, km=courier_km,
                             fee=f"{int(courier_fee):,}".replace(",", " "))
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"delivery:{code}")])
    buttons.append([InlineKeyboardButton(text=get_text("btn_cancel", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def back_to_menu_keyboard(lang: str, cart_count: int = 0,
                          cart_total: float = 0) -> InlineKeyboardMarkup:
    buttons = []
    cart_row = cart_shortcut_row(lang, cart_count, cart_total)
    if cart_row:
        buttons.append(cart_row)
    buttons.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ===== SELLER KEYBOARDS =====

def seller_panel_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Backwards-compat alias — the seller panel was merged into the admin
    panel (admins are sellers in this marketplace). All existing "back to
    panel" navigations land on the unified view."""
    return admin_panel_keyboard(lang)


def post_edit_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Shown after a product field is edited. Drops the user back at the
    product list (where they came from) instead of the admin panel."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("btn_my_products", lang), callback_data="seller:my_products")],
        [InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")],
    ])


def category_select_keyboard(lang: str, prefix: str = "selcat", allow_new: bool = False) -> InlineKeyboardMarkup:
    buttons = []
    for i in range(0, len(CATEGORIES), 2):
        row = []
        for cat in CATEGORIES[i:i+2]:
            row.append(InlineKeyboardButton(
                text=get_category_name(cat, lang),
                callback_data=f"{prefix}:{cat}"
            ))
        buttons.append(row)
    if allow_new:
        new_label = "➕ Yangi kategoriya" if lang != "ru" else "➕ Новая категория"
        buttons.append([InlineKeyboardButton(text=new_label, callback_data=f"{prefix}:__new__")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def unit_select_keyboard(lang: str, prefix: str = "unit") -> InlineKeyboardMarkup:
    """`prefix` lets the edit flow route the pick back to itself (editunit:<id>)
    instead of into the add-product flow, the same trick
    category_select_keyboard already uses."""
    buttons = []
    for i in range(0, len(UNITS), 3):
        row = []
        for unit in UNITS[i:i+3]:
            row.append(InlineKeyboardButton(
                text=get_unit_name(unit, lang),
                callback_data=f"{prefix}:{unit}"
            ))
        buttons.append(row)
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def sale_type_select_keyboard(lang: str, prefix: str = "saletype") -> InlineKeyboardMarkup:
    """Keyboard to choose whether a product is retail (in store) or B2B-only."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("sale_type_all", lang), callback_data=f"{prefix}:all")],
        [InlineKeyboardButton(text=get_text("sale_type_b2b", lang), callback_data=f"{prefix}:b2b")],
    ])


def seller_product_keyboard(lang: str, product_id: int, page: int = 0) -> InlineKeyboardMarkup:
    """The page param is threaded through edit/delete callbacks so the
    seller is returned to the same My Products page after they finish."""
    back_cb = f"seller_prods_page:{page}" if page else "seller:my_products"
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=get_text("btn_edit_product", lang), callback_data=f"edit_prod:{product_id}:{page}"),
            InlineKeyboardButton(text=get_text("btn_delete_product", lang), callback_data=f"del_prod:{product_id}:{page}"),
        ],
        [InlineKeyboardButton(text=get_text("btn_back", lang), callback_data=back_cb)],
    ])


def confirm_delete_keyboard(lang: str, product_id: int, page: int = 0) -> InlineKeyboardMarkup:
    cancel_cb = f"seller_prods_page:{page}" if page else "seller:my_products"
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=get_text("btn_yes", lang), callback_data=f"confirm_del:{product_id}:{page}"),
            InlineKeyboardButton(text=get_text("btn_no", lang), callback_data=cancel_cb),
        ]
    ])


def order_list_ret(status_filter: str, page: int) -> str:
    """Return context for an order card opened from the admin order list.

    Appended to every callback the card makes (seller_order, order_act,
    oedit, msgclient, order_delete, oe:notify), so ⬅️, a status change, a
    saved edit or a cancel all land back on that same filter+page instead of
    the start of «Buyurtmalar» (owner request 2026-11-01)."""
    return f":list:{status_filter}:{page}"


def parse_order_ret(parts: list[str], at: int) -> str:
    """The ":list:FILTER:PAGE" suffix found at parts[at:], or "" if absent."""
    tail = parts[at:at + 3]
    if len(tail) == 3 and tail[0] == "list" and tail[1] and tail[2].isdigit():
        return order_list_ret(tail[1], int(tail[2]))
    return ""


def order_ret_back(ret: str) -> str:
    """Where the card's ⬅️ goes: the admin list it came from, else the seller page."""
    if ret:
        _, _, status_filter, page = ret.split(":")
        return f"admin:orders:{status_filter}:{page}"
    return "seller:orders"


def seller_order_keyboard(lang: str, order_id: int, status: str,
                           buyer_username: str | None = None,
                           is_admin: bool = False, ret: str = "",
                           notify: bool = False, source: str | None = None) -> InlineKeyboardMarkup:
    """Order card buttons. `ret` is the order_list_ret() suffix (or "");
    `notify` adds the order editor's «📨 Mijozga xabar berish» on top, right
    after a saved edit."""
    buttons = []
    if notify:
        buttons.append([
            InlineKeyboardButton(text=get_text("oe_btn_notify", lang), callback_data=f"oe:notify:{order_id}{ret}"),
        ])
    if buyer_username:
        buttons.append([
            InlineKeyboardButton(
                text=get_text("btn_contact_buyer", lang),
                url=f"https://t.me/{buyer_username}",
            ),
        ])
    if status == "pending":
        buttons.append([
            InlineKeyboardButton(text=get_text("btn_accept_order", lang), callback_data=f"order_act:confirm:{order_id}{ret}"),
            InlineKeyboardButton(text=get_text("btn_reject_order", lang), callback_data=f"order_act:cancel:{order_id}{ret}"),
        ])
    elif status in ("confirmed", "preparing", "ready"):
        # «Tayyor» before it goes out (owner, 2026-12-01); a quiet day may skip it.
        step = [InlineKeyboardButton(text=get_text("btn_mark_shipped", lang), callback_data=f"order_act:ship:{order_id}{ret}")]
        if status != "ready":
            step.insert(0, InlineKeyboardButton(text=get_text("btn_mark_ready", lang), callback_data=f"order_act:ready:{order_id}{ret}"))
        buttons.append(step)
    elif status == "shipped":
        buttons.append([
            InlineKeyboardButton(text=get_text("btn_mark_delivered", lang), callback_data=f"order_act:delivered:{order_id}{ret}"),
        ])
    elif status == "cancelled" and is_admin:
        # ♻️ Xato bilan bekor qilingan buyurtma avvalgi holatiga qaytadi (handlers/admin.py).
        buttons.append([
            InlineKeyboardButton(text=get_text("btn_reactivate_order", lang), callback_data=f"order_react:{order_id}{ret}"),
        ])
    # Send a message to the buyer *through the bot* (shows as coming from the
    # shop, unlike the @username deep-link above which opens a personal DM).
    buttons.append([
        InlineKeyboardButton(text=get_text("btn_message_client", lang), callback_data=f"msgclient:{order_id}{ret}"),
    ])
    # Admin-only line editor (handlers/order_edit.py) — until the box ships;
    # a manual order (`source`) until it is cancelled, B2B never.
    from database import order_editable
    if is_admin and order_editable(status, source):
        buttons.append([
            InlineKeyboardButton(text=get_text("btn_edit_order", lang), callback_data=f"oedit:{order_id}{ret}"),
        ])
    # Admin-only hard delete — for cleaning up orders created by mistake.
    # Regular sellers shouldn't see this; cancellation is the normal flow.
    if is_admin:
        buttons.append([
            InlineKeyboardButton(text=get_text("btn_delete_order", lang),
                                  callback_data=f"order_delete:{order_id}{ret}"),
        ])
    buttons.append([
        InlineKeyboardButton(text=get_text("btn_back", lang), callback_data=order_ret_back(ret)),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ===== REVIEW KEYBOARDS =====

def rating_keyboard(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⭐ 1", callback_data=f"rate:{product_id}:1"),
            InlineKeyboardButton(text="⭐ 2", callback_data=f"rate:{product_id}:2"),
            InlineKeyboardButton(text="⭐ 3", callback_data=f"rate:{product_id}:3"),
            InlineKeyboardButton(text="⭐ 4", callback_data=f"rate:{product_id}:4"),
            InlineKeyboardButton(text="⭐ 5", callback_data=f"rate:{product_id}:5"),
        ]
    ])


def review_back_keyboard(lang: str, product_id: int, cart_count: int = 0,
                         cart_total: float = 0) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text=get_text("btn_write_review", lang), callback_data=f"write_review:{product_id}")],
    ]
    cart_row = cart_shortcut_row(lang, cart_count, cart_total)
    if cart_row:
        buttons.append(cart_row)
    buttons.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def order_cancelled_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=get_text("btn_contact_admin", lang),
            url=f"https://t.me/{SUPPORT_USERNAME}",
        )],
        [InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")],
    ])


def delivered_feedback_keyboard(lang: str, order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("btn_leave_review", lang), callback_data=f"review_order:{order_id}")],
        [InlineKeyboardButton(text=get_text("btn_report_issue", lang), callback_data=f"complaint:{order_id}")],
        [InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")],
    ])


def review_pick_product_keyboard(lang: str, items: list) -> InlineKeyboardMarkup:
    buttons = []
    for it in items:
        pid = it.get("product_id")
        name = it.get("name", "—")
        if pid is None:
            continue
        buttons.append([
            InlineKeyboardButton(text=f"⭐ {name}", callback_data=f"write_review:{pid}"),
        ])
    buttons.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ===== DELIVERY KEYBOARDS =====

def delivery_zones_keyboard(lang: str, zones: list) -> InlineKeyboardMarkup:
    buttons = []
    for i in range(0, len(zones), 2):
        row = []
        for zone in zones[i:i+2]:
            city = zone["city_name_uz"] if lang == "uz" else zone["city_name_ru"]
            row.append(InlineKeyboardButton(
                text=f"📍 {city}",
                callback_data=f"zone_info:{zone['id']}"
            ))
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ===== ADMIN KEYBOARDS =====

def stats_keyboard(lang: str, current: str = "today",
                   callback_prefix: str = "admin:stats",
                   back_callback: str = "admin_panel") -> InlineKeyboardMarkup:
    def label(period: str) -> str:
        text = get_text(f"stats_period_{period}", lang)
        return f"• {text} •" if period == current else text

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=label("today"), callback_data=f"{callback_prefix}:today"),
            InlineKeyboardButton(text=label("7d"), callback_data=f"{callback_prefix}:7d"),
        ],
        [
            InlineKeyboardButton(text=label("30d"), callback_data=f"{callback_prefix}:30d"),
            InlineKeyboardButton(text=label("all"), callback_data=f"{callback_prefix}:all"),
        ],
        [InlineKeyboardButton(text=get_text("btn_back", lang), callback_data=back_callback)],
    ])


def admin_stats_keyboard(lang: str, current: str = "today") -> InlineKeyboardMarkup:
    return stats_keyboard(lang, current, "admin:stats", "admin_panel")


def admin_cancel_keyboard(lang: str) -> InlineKeyboardMarkup:
    """A generic cancel button returning to the admin panel."""
    label = "❌ Bekor qilish" if lang != "ru" else "❌ Отмена"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data="admin_panel")]
    ])

def admin_panel_keyboard(lang: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="📊 Statistika va Hisobot", callback_data="admin_menu:stats"),
            InlineKeyboardButton(text="📦 Mahsulot va Buyurtma", callback_data="admin_menu:products")
        ],
        [
            InlineKeyboardButton(text="👥 Foydalanuvchilar", callback_data="admin_menu:users"),
            InlineKeyboardButton(text="🚀 Marketing va Aksiya", callback_data="admin_menu:marketing")
        ],
        [InlineKeyboardButton(text="📣 Reklama va havolalar", callback_data="admin_menu:ads")],
    ]
    # The browser panel (Kanban board, products, stats) — one tap from the
    # main admin menu instead of two levels down under Statistika. Skipped
    # when WEBAPP_URL is unset: Telegram rejects a url button with an empty
    # URL and the whole keyboard would fail to render.
    if WEBAPP_URL:
        rows.append([InlineKeyboardButton(text=get_text("btn_admin_website", lang),
                                          url=f"{WEBAPP_URL}/admin")])
    rows.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang),
                                      callback_data="main_menu")])
    return roles.trim(InlineKeyboardMarkup(inline_keyboard=rows))

def admin_stats_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    return roles.trim(InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("btn_admin_website", lang), url=f"{WEBAPP_URL}/admin")],
        # Meta kampaniyalari + botning o'z START hisobi (meta_ads / ad_campaigns).
        # Not «(bugun)»: Meta's day runs 13:00–13:00 Tashkent; the report says which.
        [InlineKeyboardButton(text="📣 Reklama natijalari", callback_data="ads:today")],
        [InlineKeyboardButton(text="📦 Mahsulot savdosi — 15/30 kun", callback_data="admin:product_sales")],
        [
            InlineKeyboardButton(text=get_text("btn_admin_stats", lang), callback_data="admin:stats"),
            InlineKeyboardButton(text=_current_month_label(lang), callback_data="admin:monthly_stats")
        ],
        [
            InlineKeyboardButton(text=get_text("btn_admin_targets", lang), callback_data="admin:targets"),
            InlineKeyboardButton(text="🔁 Qayta sotuv", callback_data="admin:retention"),
        ],
        [
            InlineKeyboardButton(text=get_text("btn_admin_excel", lang), callback_data="admin:excel"),
            InlineKeyboardButton(text=get_text("btn_admin_list_quote", lang), callback_data="admin:list_quote")
        ],
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_panel")],
    ]))

def admin_ads_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Every ad and tracked-link command as a button (owner, 2026-11-08:
    "/reklama bunday yozishni bilmaydiganlar uchun admin panelda tushunarli
    qilib tugmalar ham qo'sh"). Handlers: meta_ads (ads:*), shop_links
    (shoplnk:*), ad_sources (adsrc:*), admin_ads_menu (adm_ads:*)."""
    return roles.trim(InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Bugun", callback_data="ads:today"),
         InlineKeyboardButton(text="📊 Kecha", callback_data="ads:yesterday"),
         InlineKeyboardButton(text="📊 7 kun", callback_data="ads:last_7d")],
        [InlineKeyboardButton(text="🔍 Reklamalar holati (to'xtadimi, muammo bormi)", callback_data="adm_ads:holat")],
        [InlineKeyboardButton(text="🔗 Kampaniya ↔ bot havolasi", callback_data="adm_ads:bog")],
        [InlineKeyboardButton(text="🌐 Havolalar natijasi (kim keldi, kim oldi)", callback_data="shoplnk:30")],
        [InlineKeyboardButton(text="➕ Yangi havola yasash", callback_data="adm_ads:newlink")],
        [InlineKeyboardButton(text="🔗 Mahsulot havolasi (istalgan mahsulotga)", callback_data="plink:ask")],
        [InlineKeyboardButton(text="📣 Facebook/Instagram manbalari (fb_…)", callback_data="adsrc:30")],
        [InlineKeyboardButton(text="📋 Leadlar (forma to'ldirganlar)", callback_data="adm_ads:leads")],
        [InlineKeyboardButton(text="💬 Instagram/Facebook izohlari", callback_data="mcs:show")],
        [InlineKeyboardButton(text="🔑 Meta tokeni", callback_data="adm_ads:token")],
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_panel")],
    ]))


def admin_products_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text=get_text("btn_admin_orders", lang), callback_data="admin:orders"),
            InlineKeyboardButton(text=get_text("btn_admin_manual_order", lang), callback_data="admin:manual_order")
        ],
        [
            InlineKeyboardButton(text="🏢 B2B Savdo", callback_data="admin:b2b_menu"),
        ],
        [
            InlineKeyboardButton(text=get_text("btn_add_product", lang), callback_data="seller:add_product"),
            InlineKeyboardButton(text="🎁 To'plam qo'shish", callback_data="seller:add_set"),
        ],
        [
            InlineKeyboardButton(text=get_text("btn_my_products", lang), callback_data="seller:my_products"),
        ],
        [InlineKeyboardButton(text="🔗 Mahsulot havolasi", callback_data="plink:ask")],
        # Kuryer narxi tumanlar bo'yicha (district_fees.py) — faqat to'liq adminlar (roles.trim).
        [InlineKeyboardButton(text="🏙 Tuman narxlari (kuryer)", callback_data="tnarx:menu")],
    ]
    # Descriptions, photos and bulk edits live on the site, not in the bot,
    # so the way there belongs in the menu people open to work on products.
    # Skipped without WEBAPP_URL: Telegram rejects a url button with an empty
    # URL and the whole keyboard would fail to render.
    if WEBAPP_URL:
        rows.append([InlineKeyboardButton(text=get_text("btn_admin_website_products", lang),
                                          url=f"{WEBAPP_URL}/admin")])
    rows.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_panel")])
    return roles.trim(InlineKeyboardMarkup(inline_keyboard=rows))

def admin_users_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    if roles.current.get():
        return roles.trim(_admin_users_rows(lang))
    kb = _admin_users_rows(lang)
    # 📞 Call Centre CRM (call_centre.py) — Telegram WebApp, faqat WEBAPP_URL bilan.
    if WEBAPP_URL:
        kb.inline_keyboard.insert(2, [InlineKeyboardButton(
            text="📞 Call Centre CRM", web_app=WebAppInfo(url=f"{WEBAPP_URL}/callcentre"))])
    return kb


def _admin_users_rows(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=get_text("btn_admin_users", lang), callback_data="admin:users"),
            InlineKeyboardButton(text=get_text("btn_admin_add_admin", lang), callback_data="admin:add_admin"),
        ],
        [
            InlineKeyboardButton(text=get_text("btn_admin_admin_list", lang), callback_data="admin:admins"),
        ],
        [
            InlineKeyboardButton(text=get_text("btn_admin_broadcast", lang), callback_data="admin:broadcast")
        ],
        [
            InlineKeyboardButton(text="💬 Xabarlar (kim javob bergan)", callback_data="admin:msgs"),
        ],
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_panel")],
    ])

def admin_marketing_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    return roles.trim(InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=get_text("btn_admin_bulk_discount", lang), callback_data="admin:bulk_discount"),
            InlineKeyboardButton(text=get_text("btn_admin_keto", lang), callback_data="admin:keto")
        ],
        [
            InlineKeyboardButton(text=get_text("btn_admin_promo", lang), callback_data="admin:promo"),
        ],
        [
            InlineKeyboardButton(text="📢 Blogerlar", callback_data="admin:bloger"),
            InlineKeyboardButton(text="📊 Referallar", callback_data="admin:referrals"),
        ],
        # How-to-order videos for new and existing buyers (onboarding_video.py).
        [InlineKeyboardButton(text="🎬 Video qo'llanma", callback_data="admin:video")],
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_panel")],
    ]))



def courier_panel_url() -> str | None:
    """The courier Kanban as its own Telegram window (admin_web.kuryer_page)."""
    return WEBAPP_URL.rstrip("/") + "/kuryer" if WEBAPP_URL else None


def courier_panel_button(lang: str = "uz") -> InlineKeyboardButton | None:
    url = courier_panel_url()
    if not url:
        return None
    text = "🚚 Kuryer paneli" if lang != "ru" else "🚚 Панель курьера"
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))


def picking_page_button(lang: str = "uz") -> InlineKeyboardButton | None:
    """🧺 Terish paneli (/terish, picking.py) — buyurtmalar mahsulot bo'yicha."""
    if not WEBAPP_URL:
        return None
    text = "🧺 Панель сборки" if lang == "ru" else "🧺 Terish paneli"
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=WEBAPP_URL.rstrip("/") + "/terish"))


def admin_order_filter_keyboard(lang: str, counts: dict | None = None) -> InlineKeyboardMarkup:
    """Order filter menu. If `counts` (a {status: int} dict, including
    "all") is provided, append the count to each label so the admin sees
    workload at a glance: e.g. "Yetkazildi · 24"."""
    counts = counts or {}

    def _label(status: str, base: str) -> str:
        n = counts.get(status)
        return f"{base} · {n}" if n is not None else base

    all_label = _label("all", "📋 Hammasi" if lang == "uz" else "📋 Все")
    # Courier board in its own window — the way in from "Buyurtmalar" (2026-10-01).
    courier_row = [[b] for b in [courier_panel_button(lang), picking_page_button(lang)] if b]
    # 🔎 Raqam bo'yicha qidirish (egasi, 2026-12-07) — handlers/order_search.py.
    search_label = "🔎 Поиск по номеру" if lang == "ru" else "🔎 Raqam bo'yicha qidirish"
    return InlineKeyboardMarkup(inline_keyboard=courier_row + [
        [InlineKeyboardButton(text=search_label, callback_data="osearch:admin")],
        [InlineKeyboardButton(text=all_label, callback_data="admin:orders:all")],
        [
            InlineKeyboardButton(text=_label("pending", get_text("order_status_pending", lang)), callback_data="admin:orders:pending"),
            InlineKeyboardButton(text=_label("confirmed", get_text("order_status_confirmed", lang)), callback_data="admin:orders:confirmed"),
        ],
        [
            # 'ready' arrived with the courier Kanban board (2026-09-18); without
            # its own filter those orders were only reachable via "Hammasi".
            # 'preparing' has no filter because its column was dropped — the few
            # orders stamped with it before that still show under "Hammasi".
            InlineKeyboardButton(text=_label("ready", get_text("order_status_ready", lang)), callback_data="admin:orders:ready"),
        ],
        [
            InlineKeyboardButton(text=_label("shipped", get_text("order_status_shipped", lang)), callback_data="admin:orders:shipped"),
            InlineKeyboardButton(text=_label("delivered", get_text("order_status_delivered", lang)), callback_data="admin:orders:delivered"),
        ],
        [InlineKeyboardButton(text=_label("cancelled", get_text("order_status_cancelled", lang)), callback_data="admin:orders:cancelled")],
        [InlineKeyboardButton(text=get_text("btn_back", lang), callback_data="admin_panel")],
    ])


def admin_delivery_zone_keyboard(lang: str, zones: list) -> InlineKeyboardMarkup:
    buttons = []
    for zone in zones:
        city = zone["city_name_uz"] if lang == "uz" else zone["city_name_ru"]
        buttons.append([InlineKeyboardButton(
            text=f"📍 {city} — {int(zone['price']):,} so'm".replace(",", " "),
            callback_data=f"admin:edit_zone:{zone['id']}"
        )])
    buttons.append([InlineKeyboardButton(text=get_text("btn_back", lang), callback_data="admin_panel")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_user_action_keyboard(lang: str, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=get_text("btn_admin_ban", lang), callback_data=f"admin:ban:{user_id}"),
            InlineKeyboardButton(text=get_text("btn_admin_unban", lang), callback_data=f"admin:unban:{user_id}"),
        ],
        [InlineKeyboardButton(text=get_text("btn_back", lang), callback_data="admin:users")],
    ])
