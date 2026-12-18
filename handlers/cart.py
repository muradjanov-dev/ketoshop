"""
Shopping cart, checkout flow, and order handlers
"""
import json
import html
import re
from aiogram import Router, F, Bot
from aiogram.types import (
    CallbackQuery, Message, LabeledPrice, PreCheckoutQuery,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from database import (
    get_user_language, get_product, add_to_cart, get_cart,
    clear_cart, remove_from_cart, get_cart_total, get_cart_badge,
    get_cart_item, set_cart_quantity, get_last_order_prefs,
    get_pickup_settings,
    set_order_cheque,
    create_order, get_user_orders, get_order, get_user,
    update_user_info, effective_price, active_discount,
    format_local_dt,
    InsufficientStockError, InsufficientKetoError,
)
from locales import get_text, get_unit_name, get_display_unit, get_order_status, get_delivery_method_name
from keyboards import (
    quantity_keyboard, cart_keyboard, back_to_menu_keyboard,
    main_menu_keyboard, payment_method_keyboard, delivery_method_keyboard,
    persistent_menu_keyboard, skip_step_keyboard, phone_request_keyboard,
)
from config import (PAYMENT_PROVIDER_TOKEN, ADMIN_IDS, PAYMENT_CARD_NUMBER,
                    PAYMENT_RECIPIENT_NAME, FREE_DELIVERY_FROM, ORDER_WATCHER_IDS)
import mystery_gift
import gift_campaign
import regions
import uzpost
import cheque_confirm

router = Router()


class CartStates(StatesGroup):
    waiting_custom_qty = State()


class CheckoutStates(StatesGroup):
    waiting_fulfillment = State()
    waiting_phone = State()
    waiting_location = State()
    confirming_location = State()
    waiting_address_note = State()
    waiting_delivery_method = State()
    waiting_secondary_phone = State()
    waiting_payment_method = State()
    waiting_cheque = State()
    confirming = State()
    waiting_keto_amount = State()


# Tashkent bounding box (approximate, with a ~5 km buffer around the city
# proper so addresses just outside the boundary — Yunusobod / Sergeli
# fringes, the airport area, near-suburbs — still count as "in Tashkent"
# for the self-delivery + cash flow. 1° lat ≈ 111 km; 1° lng @ 41.3° ≈ 83.5 km,
# so 0.05° lat ≈ 5.5 km and 0.06° lng ≈ 5 km.
TASHKENT_BOUNDS = {
    "lat_min": 41.10, "lat_max": 41.50,
    "lng_min": 69.04, "lng_max": 69.51,
}

# Ketoshop's own courier ("self") until 2026-12-12 — a flat 25 000. Since then
# the fee depends on the Tashkent district (district_fees.py: 30 000 / 35 000,
# admins change it); this stays as the lowest fee an old order could carry.
# Yandex Taxi and the out-of-city courier services (Yandex Market/BTS/EMU)
# aren't charged here — their delivery cost is between the buyer and courier.
SELF_DELIVERY_FEE = 25_000
# FREE_DELIVERY_FROM (800 000 so'm, owner 2026-09-17) now lives in config.py
# next to MYSTERY_GIFT_FROM — the product cards and the Mini App advertise
# both, and none of them should have to import a handler to read a number.


async def order_history_block(user_id: int | None, order_id: int, lang: str) -> str:
    """"🔁 3-buyurtmasi (oldingi 2 tasi yetkazilgan)" for the admins' order
    card — '' if the history can't be read (the card must still go out)."""
    if not user_id:
        return ""
    try:
        from database import get_order_history_position
        pos = await get_order_history_position(int(user_id), int(order_id))
    except Exception:
        return ""
    cancelled = get_text("order_history_cancelled", lang, n=pos["cancelled"]) if pos["cancelled"] else ""
    if pos["nth"] <= 1:
        return get_text("order_history_first", lang, cancelled=cancelled)
    return get_text("order_history_repeat", lang, nth=pos["nth"], delivered=pos["delivered"],
                    cancelled=cancelled)


def goods_subtotal(items: list[dict]) -> float:
    """Products total of an order/cart line list (gift lines are 0 so'm)."""
    return sum(float(it.get("price") or 0) * float(it.get("quantity") or 0) for it in items)


def delivery_fee_for(method: str | None, subtotal: float,
                     items: list[dict] | None = None, far: bool = False,
                     lat=None, lng=None, address: str | None = None, region: str | None = None) -> int:
    """What the buyer pays for delivery through the bot. Ketoshop's own
    courier and UzPost «Bir Qadam» are charged by us — UzPost by the parcel's
    weight (`items`) and region (`far`, `region` — a regions.py key), with no
    free threshold (uzpost.py); the other services are paid to the courier.
    Prices: delivery_prices.py (admins set them; an active aksiya overrides)."""
    if method == uzpost.METHOD:
        return uzpost.buyer_fee(items or [], far, region)
    if method != "self":
        return 0
    # Asosiy narx tumanga qarab (district_fees.py, egasi 2026-12-12) yoki faol aksiya narxi (delivery_prices.py);
    # shahar chegarasidan tashqarida + har km (courier_zone.py). Bepul chegarasidan — faqat asosiy narx bepul.
    import courier_zone
    import delivery_prices
    base = 0 if subtotal >= delivery_prices.free_from() else delivery_prices.courier_base(lat, lng, address)
    return base + courier_zone.extra_fee(lat, lng)


def charged_delivery_fee(total, keto_redeemed, items: list[dict]) -> int:
    """The delivery fee an order actually paid, read back from its total
    (products + fee − Keto) — for UzPost, whose fee depends on the parcel."""
    try:
        fee = float(total or 0) + float(keto_redeemed or 0) - goods_subtotal(items)
    except (TypeError, ValueError):
        return 0
    return max(0, int(round(fee)))


def uzpost_far_note(lang: str) -> str:
    """Why the three air regions pay more (owner, 2026-12-05)."""
    import delivery_prices
    return get_text("uzpost_far_note", lang, first=f"{delivery_prices.uzpost_first(far=True):,}".replace(",", " "),
                    next=f"{delivery_prices.uzpost_next(far=True):,}".replace(",", " "))


def uzpost_far_for(lat, lng, address: str | None) -> bool:
    """Karakalpakstan / Khorezm / Surkhandarya from the buyer's pin or text,
    for the price shown before an office is picked."""
    return uzpost.is_far(regions.region_from_pin(lat, lng) or regions.region_from_text(address))


def uzpost_office_text(office: dict | None, kg: float | None, lang: str) -> str:
    """The office block shown to the buyer once UzPost is chosen."""
    import html as _html
    if not office:
        return get_text("uzpost_office_unknown", lang)
    office = uzpost.localize(office, lang)
    return get_text("uzpost_office_block", lang,
                    index=_html.escape(office["index"]),
                    name=_html.escape(office["name"]),
                    address=_html.escape(office.get("address") or "—"),
                    hours=_html.escape(office.get("hours") or "—"),
                    map_url=_html.escape(uzpost.map_url(office), quote=True),
                    kg=uzpost.fmt_kg(kg or 0))


def delivery_fee_text(method: str | None, fee: int, lang: str,
                      lat=None, lng=None, address: str | None = None) -> str:
    """The fee line for summaries and order cards — or, for a Ketoshop
    courier order that crossed the threshold, the "bepul" line. A paid
    courier fee carries its district and the reason (district_fees.py)."""
    if fee:
        line = get_text("delivery_fee_line", lang, fee=f"{fee:,}".replace(",", " "))
        if method == "self":
            import district_fees
            line += __import__("delivery_prices").courier_note(lat, lng, address, lang) + "\n"
        return line
    if method == "self":
        import delivery_prices
        return get_text("delivery_free_line", lang,
                        amount=f"{delivery_prices.free_from():,}".replace(",", " "))
    return ""


def order_thanks_text(order_id: int, delivery_method: str | None, lang: str) -> str:
    """Thank-you note sent to the buyer the moment an order is placed (owner
    request 2026-09-30). Ketoshop's courier only serves Tashkent, so "self"
    carries the 24-hour promise; Yandex orders get the admin's contacts,
    since the delivery time depends on Yandex, not on us."""
    text = get_text("order_thanks", lang, order_id=order_id)
    if delivery_method == "self":
        text += "\n\n" + get_text("order_thanks_self", lang)
    elif delivery_method in ("yandex_taxi", "yandex_market"):
        from config import SUPPORT_USERNAME, SUPPORT_PHONES
        text += "\n\n" + get_text("order_thanks_yandex", lang,
                                  support_username=SUPPORT_USERNAME,
                                  support_phone=SUPPORT_PHONES)
    elif delivery_method == uzpost.METHOD:
        text += "\n\n" + get_text("order_thanks_uzpost", lang)
    return text


async def send_order_thanks(bot: Bot, user_id: int, order_id: int,
                            delivery_method: str | None) -> None:
    """Best-effort: the order already exists, a blocked chat must not fail it."""
    try:
        lang = await get_user_language(user_id)
        import web_push   # 🔔 bir bosishda telefonga bildirishnoma (hali yoqilmagan bo'lsa)
        await bot.send_message(user_id, order_thanks_text(order_id, delivery_method, lang),
                               parse_mode="HTML", reply_markup=await web_push.offer_keyboard(user_id, lang))
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Order #%s thank-you to buyer %s failed: %s", order_id, user_id, exc)


async def stock_gone_text(exc: "InsufficientStockError", lang: str) -> str:
    """Checkout hit empty stock: name the product and what is left (owner
    request 2026-09-30). Generic line when the product can't be read, e.g.
    a set component."""
    import html
    import logging
    from locales import localize_product_text
    try:
        p = await get_product(exc.product_id)
    except Exception:
        p = None
    logging.getLogger(__name__).warning(
        "Checkout stock_gone: product=%s (%s) requested=%s available=%s",
        exc.product_id, p and p.get("name"), exc.requested, exc.available)
    if not p:
        return get_text("checkout_stock_gone", lang)
    name = html.escape(localize_product_text(p.get("name"), p.get("name_ru"), lang) or p["name"])
    fmt = lambda v: str(int(v)) if float(v).is_integer() else f"{float(v):.1f}"
    available = float(exc.available or 0)
    if available <= 0:
        return get_text("checkout_stock_gone_out", lang, name=name)
    return get_text("checkout_stock_gone_low", lang, name=name,
                    available=fmt(available), requested=fmt(exc.requested))


def free_delivery_hint(subtotal: float, lang: str) -> str:
    """'Yana 120 000 so'm — Toshkent bo'ylab bepul yetkazib berish' when the
    cart is within reach of the threshold; '' otherwise."""
    import delivery_prices
    free_from = delivery_prices.free_from()
    left = free_from - subtotal
    if subtotal >= free_from:
        return get_text("free_delivery_reached", lang,
                        amount=f"{free_from:,}".replace(",", " "))
    if left <= 300_000:
        return get_text("free_delivery_hint", lang, left=f"{int(left):,}".replace(",", " "))
    return ""

# Uzbekistan bounding box (approximate — covers mainland UZ)
UZBEKISTAN_BOUNDS = {
    "lat_min": 37.0, "lat_max": 46.0,
    "lng_min": 55.9, "lng_max": 73.2,
}


# Naqd faqat shu ikkisida — Ketoshop kuryeriga yoki do'konda qo'lma-qo'l (ai_sales.CASH_OK bilan
# bir xil). Pochta (UzPost, BTS) va Yandex Taxi — faqat karta oldindan. Egasi, 2026-12-17 (#1471,
# Olmaliq → BTS, "Naqd — yetkazib berishda to'lanadi"): "pochta orqali qanday qilib yetkazib berishda
# to'lanadi?" — Olmaliq kuryer zonasida (40 km) bo'lgani uchun naqd tugmasi chiqib qolgan edi.
CASH_DELIVERY = ("self", "pickup")


def cash_allowed(delivery_method: str | None) -> bool:
    return (delivery_method or "self") in CASH_DELIVERY


def _is_tashkent(lat: float, lng: float) -> bool:
    """Ketoshop kuryeri boradigan hudud: Toshkent shahri va chegaradan
    courier_zone.MAX_KM_OUTSIDE km gacha (2026-11-26; ilgari taxminiy to'rtburchak)."""
    import courier_zone
    return courier_zone.courier_ok(lat, lng)


def _is_in_uzbekistan(lat: float, lng: float) -> bool:
    """Fast bounding-box check — too loose; use _verify_uzbekistan for authoritative answer."""
    return (UZBEKISTAN_BOUNDS["lat_min"] <= lat <= UZBEKISTAN_BOUNDS["lat_max"]
            and UZBEKISTAN_BOUNDS["lng_min"] <= lng <= UZBEKISTAN_BOUNDS["lng_max"])


# Cache full Nominatim responses keyed by ~110m grid (round(lat/lng, 3))
_geo_cache: dict[tuple[float, float], dict | None] = {}
_GEO_CACHE_MAX = 1000


async def _reverse_geocode(lat: float, lng: float) -> dict | None:
    """Fetch street-level reverse-geocode from Nominatim (cached).
    Returns the full JSON dict (with `address` and `display_name`), or None
    on any network/HTTP error. Used for both country verification and
    pulling out human-readable street/district names."""
    key = (round(lat, 3), round(lng, 3))
    if key in _geo_cache:
        return _geo_cache[key]

    import aiohttp
    url = (
        "https://nominatim.openstreetmap.org/reverse"
        f"?lat={lat}&lon={lng}&format=json&zoom=18&addressdetails=1"
    )
    headers = {
        "User-Agent": "KetoshopBot/1.0 (https://t.me/ketoshopbot)",
        # Prefer Uzbek then Russian then English when Nominatim has translations.
        "Accept-Language": "uz,ru,en",
    }
    data: dict | None = None
    try:
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout) as sess:
            async with sess.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
    except Exception:
        data = None

    if len(_geo_cache) >= _GEO_CACHE_MAX:
        _geo_cache.clear()
    _geo_cache[key] = data
    return data


def _format_readable_address(geo: dict | None) -> str | None:
    """Build a short, accountant-friendly address string from Nominatim's
    structured data. Falls back to display_name when fields are sparse,
    truncated to ~120 chars."""
    if not geo:
        return None
    addr = geo.get("address") or {}

    parts: list[str] = []
    house = addr.get("house_number")
    road = addr.get("road") or addr.get("pedestrian") or addr.get("residential")
    if road:
        parts.append(f"{road} {house}".strip() if house else road)

    locality = (addr.get("suburb") or addr.get("neighbourhood")
                or addr.get("village") or addr.get("hamlet"))
    if locality:
        parts.append(locality)

    district = addr.get("city_district") or addr.get("county") or addr.get("district")
    if district and district not in parts:
        parts.append(district)

    city = addr.get("city") or addr.get("town") or addr.get("state")
    if city and city not in parts:
        parts.append(city)

    short = ", ".join(parts) if parts else (geo.get("display_name") or "")
    short = short.strip()
    if not short:
        return None
    return short[:120]


async def verify_uzbekistan(lat: float, lng: float) -> bool:
    """Authoritative check: bounding box first, then Nominatim country_code == 'uz'.
    Falls back to the bounding box result if Nominatim is unreachable."""
    if not _is_in_uzbekistan(lat, lng):
        return False

    geo = await _reverse_geocode(lat, lng)
    if geo is None:
        # Network failure — be permissive (bbox already passed)
        return True
    cc = ((geo.get("address") or {}).get("country_code") or "").lower()
    return cc == "uz"


async def get_location_address_text(lat: float, lng: float) -> str | None:
    """Public helper: return a human-readable address (district + street +
    house) for given coords, or None if Nominatim has nothing useful."""
    geo = await _reverse_geocode(lat, lng)
    return _format_readable_address(geo)
    return ok


def _escape_html(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _escape_html_attr(s: str) -> str:
    """Escape values inserted into quoted HTML attributes such as href."""
    return html.escape(s or "", quote=True)


def payment_status_block(payment_method: str | None, status: str | None, lang: str,
                         address_note: str | None = None,
                         cheque_file_id: str | None = None) -> str:
    """One-line payment summary for an order card. Online orders only reach
    the seller after the cheque is uploaded, so online ⇒ paid. Cash is paid on
    delivery, so it shows 'paid' once delivered, else 'pay on delivery'. An AI
    card order waiting for its money says so loudly instead."""
    from payment_state import card_payment_state
    card = card_payment_state(payment_method, address_note, cheque_file_id)
    if card == "unpaid":
        return get_text("pay_card_unpaid", lang)
    if card == "cheque":
        return get_text("pay_card_cheque", lang)
    if payment_method == "online":
        return get_text("pay_card_paid", lang)
    if status == "delivered":
        return get_text("pay_cash_paid", lang)
    return get_text("pay_cash_pending", lang)


def buyer_contact_link(user_id: int | None, username: str | None, name: str | None) -> str:
    """Return an HTML-formatted link the admin can tap to DM the buyer in Telegram.
    Prefers @username; falls back to a tg://user?id=... deep link."""
    if username:
        return f'<a href="https://t.me/{username}">@{username}</a>'
    if user_id:
        return f'<a href="tg://user?id={user_id}">{_escape_html(name) or "Telegram"}</a>'
    return _escape_html(name) or "—"


# ===== ADD TO CART =====

async def _after_add(user_id: int, lang: str) -> tuple[InlineKeyboardMarkup, str]:
    """(keyboard, toast) for "added to cart".

    The keyboard leads with ✅ Buyurtma berish: buyers who already knew what
    they wanted were going cart → checkout as two separate taps, and many
    simply never found the second one (owner report, 2026-09-17). The toast
    carries the running count and total, so the badge is visible even when
    the confirmation bubble scrolls away."""
    count, total = await get_cart_badge(user_id)
    # Two buttons only (owner, 2026-09-17): finish the order, or keep shopping.
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("btn_checkout", lang), callback_data="added:checkout")],
        [InlineKeyboardButton(text=get_text("cart_add_more_btn", lang), callback_data="added:more")],
    ])
    toast = get_text("added_to_cart_toast", lang,
                     n=count, total=f"{int(total):,}".replace(",", " "))
    return keyboard, toast


# user_id -> message_id of the latest "savatingizga qo'shildi" bubble. Only one
# is kept in the chat: adding ten products replaces the bubble ten times
# instead of stacking ten messages. In-memory on purpose — after a restart the
# old bubble simply stays, nothing breaks.
_LAST_ADDED_MSG: dict[int, int] = {}


def hold_note(lang: str) -> str:
    """"🔒 Savatdagi mahsulotlar 6 soat siz uchun saqlanadi…" — the hold length is told the moment something is
    added, not only when it runs out (owner, 2026-12-04)."""
    from database import RESERVE_HOURS
    return (get_text("cart_hold_note", lang, hours=RESERVE_HOURS)
            + "\n\n" + get_text("cart_not_order", lang))


async def send_added_to_cart(bot: Bot, user_id: int, name: str, lang: str | None = None) -> None:
    """"✅ X savatingizga qo'shildi" + live cart total + one-tap checkout/cart
    buttons, as its own chat message (owner, 2026-09-17: every product added
    must say so and carry the cart link). Used by the catalog card, sets and
    the Mini App; best-effort — a failure here never undoes the add."""
    try:
        lang = lang or await get_user_language(user_id)
        count, total = await get_cart_badge(user_id)
        if lang == "ru":
            text = (f"✅ <b>{_escape_html(name)}</b> — добавлен в вашу корзину!\n\n"
                    f"🛒 В корзине: <b>{count} шт</b> · <b>{int(total):,} сум</b>").replace(",", " ")
        else:
            text = (f"✅ <b>{_escape_html(name)}</b> savatingizga qo'shildi!\n\n"
                    f"🛒 Savatda: <b>{count} ta</b> · <b>{int(total):,} so'm</b>").replace(",", " ")
            if lang == "uz_cyr":
                from translit import lat_to_cyr
                text = lat_to_cyr(text)
        text += "\n" + hold_note(lang)
        hint = await gift_campaign.cart_hint(user_id, total, lang)
        if hint:
            text += "\n\n" + hint
        # The cart just grew: if the surprise is one small step away, this is
        # the moment to say so.
        mystery = mystery_gift.cart_hint(total, lang)
        if mystery:
            text += "\n\n" + mystery
        keyboard, _toast = await _after_add(user_id, lang)

        old = _LAST_ADDED_MSG.pop(user_id, None)
        if old:
            try:
                await bot.delete_message(user_id, old)
            except Exception:
                pass
        sent = await bot.send_message(user_id, text, reply_markup=keyboard, parse_mode="HTML")
        _LAST_ADDED_MSG[user_id] = sent.message_id
    except Exception:
        import logging
        logging.getLogger(__name__).exception("added-to-cart message failed for %s", user_id)


def _untrack_added_bubble(callback: CallbackQuery) -> None:
    """A tap on the bubble turns it into the checkout or catalog screen — from
    then on it must never be deleted as a stale "qo'shildi" message, or the
    buyer's next add would wipe the very screen they're using."""
    if _LAST_ADDED_MSG.get(callback.from_user.id) == callback.message.message_id:
        _LAST_ADDED_MSG.pop(callback.from_user.id, None)


@router.callback_query(F.data == "added:checkout")
async def added_checkout(callback: CallbackQuery, state: FSMContext):
    _untrack_added_bubble(callback)
    await start_checkout(callback, state)


@router.callback_query(F.data == "added:more")
async def added_more(callback: CallbackQuery):
    _untrack_added_bubble(callback)
    from handlers.catalog import show_catalog
    await show_catalog(callback)


def _fmt_qty(value) -> str:
    """2.0 → "2", 1.5 → "1.5" — a quantity as a buyer reads it."""
    v = float(value or 0)
    return str(int(v)) if v.is_integer() else f"{v:g}"


@router.callback_query(F.data.startswith("add_cart:"))
async def add_one_to_cart(callback: CallbackQuery):
    """Add 1 of the product to the cart straight away — no quantity prompt.
    The buyer bumps the count with the +/- steppers in the cart. (The qty:/
    custom_qty: handlers below stay for any other entry points.)"""
    product_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)

    product = await get_product(product_id)
    if not product:
        await callback.answer("❌")
        return

    # Savat broni: add_to_cart only puts in what nobody else holds.
    from database import get_cart_line_for_product
    _line, before = await get_cart_line_for_product(callback.from_user.id, product_id)
    if await add_to_cart(callback.from_user.id, product_id, 1) <= before:
        import cart_reservations
        await callback.answer(await cart_reservations.limit_text(callback.from_user.id, lang, product_id),
                              show_alert=True)
        return

    _kb, toast = await _after_add(callback.from_user.id, lang)
    await send_added_to_cart(callback.bot, callback.from_user.id, product["name"], lang)
    await callback.answer(toast)


@router.callback_query(F.data.startswith("qty:"))
async def add_item_to_cart(callback: CallbackQuery):
    """Add item with selected quantity to cart"""
    _, product_id, quantity = callback.data.split(":")
    product_id = int(product_id)
    quantity = float(quantity)
    lang = await get_user_language(callback.from_user.id)
    if not quantity.is_integer():
        # A "0.5" button on a message sent before 2026-11-06 — whole packs only now.
        await callback.answer(get_text("qty_whole_packs", lang), show_alert=True)
        return

    product = await get_product(product_id)
    if not product:
        await callback.answer("❌")
        return

    # Savat broni: only what nobody else holds goes in — say so if it's less.
    from database import get_cart_line_for_product
    _line, before = await get_cart_line_for_product(callback.from_user.id, product_id)
    added = await add_to_cart(callback.from_user.id, product_id, quantity) - before
    if added <= 0:
        import cart_reservations
        await callback.answer(await cart_reservations.limit_text(callback.from_user.id, lang, product_id),
                              show_alert=True)
        return

    keyboard, toast = await _after_add(callback.from_user.id, lang)
    if added < quantity:
        toast = get_text("cart_added_partly", lang, n=_fmt_qty(added))

    await callback.message.edit_text(
        get_text("added_to_cart", lang,
            name=product["name"],
            quantity=_fmt_qty(added),
            unit=get_display_unit(product["unit"], lang)
        ) + "\n\n" + hold_note(lang),
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer(toast)


# ===== CUSTOM QUANTITY =====

@router.callback_query(F.data.startswith("custom_qty:"))
async def ask_custom_quantity(callback: CallbackQuery, state: FSMContext):
    """Ask user to type a custom quantity"""
    product_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)
    await state.set_state(CartStates.waiting_custom_qty)
    await state.update_data(product_id=product_id, lang=lang)
    await callback.message.edit_text(get_text("enter_custom_qty", lang))
    await callback.answer()


@router.message(CartStates.waiting_custom_qty)
async def process_custom_quantity(message: Message, state: FSMContext):
    """Process custom quantity text input"""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    product_id = data["product_id"]

    product = await get_product(product_id)
    unit = product["unit"] if product else ""
    available = product["quantity"] if product else 1000
    if product:
        # Savat broni: what this buyer can still add — the shelf minus other
        # buyers' holds, minus what is already in their own cart.
        from database import get_cart_line_for_product, stock_view
        _line, before = await get_cart_line_for_product(message.from_user.id, product_id)
        view = (await stock_view([product_id], message.from_user.id)).get(product_id)
        if view:
            available = max(0.0, view["free"] - float(before))

    raw = (message.text or "").strip().replace(",", ".")
    try:
        quantity = float(raw)
    except (ValueError, TypeError):
        await message.answer(get_text("invalid_qty", lang))
        return

    if quantity <= 0:
        await message.answer(get_text("invalid_qty", lang))
        return

    if quantity > available:
        avail_display = int(available) if float(available).is_integer() else available
        await message.answer(
            get_text("qty_exceeds_stock", lang,
                available=avail_display,
                unit=get_display_unit(unit, lang),
            ),
            parse_mode="HTML",
        )
        return

    if not quantity.is_integer():               # every retail product is a whole pack
        await message.answer(get_text("qty_whole_only", lang))
        return

    await state.clear()

    if not product:
        await message.answer("❌")
        return

    _line, before = await get_cart_line_for_product(message.from_user.id, product_id)
    added = await add_to_cart(message.from_user.id, product_id, quantity) - before
    if added <= 0:
        # Someone else took the last pieces between the check above and now.
        import cart_reservations
        await message.answer(await cart_reservations.limit_text(message.from_user.id, lang, product_id))
        return

    keyboard, _toast = await _after_add(message.from_user.id, lang)

    await message.answer(
        get_text("added_to_cart", lang,
            name=product["name"],
            quantity=_fmt_qty(added),
            unit=get_display_unit(product["unit"], lang)
        ) + "\n\n" + hold_note(lang),
        reply_markup=keyboard,
        parse_mode="HTML"
    )


# ===== VIEW CART =====

async def _quick_order_prefs(user_id: int) -> dict | None:
    """Everything ⚡ Tezkor buyurtma needs, or None when this buyer can't use it.

    Requires a saved phone + a saved address with parseable coordinates inside
    Uzbekistan, and a previous bot order to take the delivery/payment choices
    from. Anything missing and the buyer simply gets the normal wizard — the
    shortcut never guesses at a delivery address."""
    user = await get_user(user_id)
    if not user or not user.get("phone") or not user.get("address"):
        return None

    m = re.match(r"📍\s*([-\d.]+),\s*([-\d.]+)", user["address"])
    if not m:
        return None
    lat, lng = float(m.group(1)), float(m.group(2))
    # Bounding box only — this runs on every cart render (every +/- tap
    # included), and the authoritative verify_uzbekistan() hits Nominatim over
    # the network. The quick_order handler runs that once, on the actual tap.
    if not _is_in_uzbekistan(lat, lng):
        return None

    last = await get_last_order_prefs(user_id)
    if not last or not last.get("delivery_method") or not last.get("payment_method"):
        return None
    # Pickup is deliberately not replayed by the saved-location shortcut: its
    # availability/instructions can change, and the buyer's home pin remains
    # the only saved location. Fall back to the normal fulfillment chooser.
    if last["delivery_method"] == "pickup":
        return None

    online_only = not _is_tashkent(lat, lng) or not cash_allowed(last["delivery_method"])
    payment_method = "online" if online_only else last["payment_method"]
    return {
        "lang": None,  # filled in by the caller
        "phone": user["phone"],
        "address": user["address"],
        "latitude": lat,
        "longitude": lng,
        "online_only": online_only,
        "in_tashkent": _is_tashkent(lat, lng),
        "delivery_method": last["delivery_method"],
        "payment_method": payment_method,
        "address_note": last.get("address_note"),
        "secondary_phone": last.get("secondary_phone"),
    }


async def _quick_order_ready(user_id: int) -> bool:
    return await _quick_order_prefs(user_id) is not None


@router.callback_query(F.data == "quick_order")
async def quick_order(callback: CallbackQuery, state: FSMContext):
    """One tap from cart to the confirm screen for a repeat buyer: phone,
    address, delivery method and payment are all replayed from what they
    chose last time. They still see and confirm the full summary — nothing
    is ordered behind their back, they just skip re-answering six prompts."""
    lang = await get_user_language(callback.from_user.id)

    cart_items = await get_cart(callback.from_user.id)
    if not cart_items:
        await callback.message.edit_text(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML",
        )
        await callback.answer()
        return

    prefs = await _quick_order_prefs(callback.from_user.id)
    if not prefs:
        # Their saved details went stale between rendering the button and this
        # tap — fall back to the normal wizard rather than dead-ending. The
        # notice goes as a message, not an alert: start_checkout answers the
        # callback query itself and Telegram rejects a second answer.
        await callback.message.answer(get_text("quick_order_unavailable", lang), parse_mode="HTML")
        await start_checkout(callback, state)
        return

    # Authoritative country check, once, here — _quick_order_prefs only did
    # the cheap bounding box so cart rendering stays network-free.
    if not await verify_uzbekistan(prefs["latitude"], prefs["longitude"]):
        await callback.message.answer(get_text("quick_order_unavailable", lang), parse_mode="HTML")
        await start_checkout(callback, state)
        return

    prefs["lang"] = lang
    await state.set_data(prefs)
    await state.set_state(CheckoutStates.confirming)
    await _show_order_confirmation(callback, state, lang)
    await callback.answer()


@router.callback_query(F.data == "cart")
async def show_cart(callback: CallbackQuery):
    """Show user's cart"""
    lang = await get_user_language(callback.from_user.id)
    await _render_cart(callback, lang)
    await callback.answer()


async def build_cart_view(user_id: int, lang: str):
    """(text, keyboard) for the cart, or (None, None) when it's empty.

    Shared by the inline cart bubble, the 🛒 reply-keyboard button, and the
    Mini App's bot-side fallbacks so all three show the same aksiya banner and
    the same bonus lines."""
    import promotions

    cart_items = await get_cart(user_id)
    if not cart_items:
        return None, None

    import gamification
    from locales import localize_product_text
    keto_rate = await gamification.buyer_rate(user_id)

    text = await promotions.banner(lang) + get_text("cart_title", lang)
    total = 0
    saved_total = 0
    for i, item in enumerate(cart_items, 1):
        discount = active_discount(item.get("discount_percent"), item.get("discount_until"))
        unit_price = effective_price(item["price"], discount, item.get("discount_until"))
        item_total = unit_price * item["cart_quantity"]
        total += item_total
        name = localize_product_text(item["name"], item.get("name_ru"), lang)
        if discount > 0:
            saved_total += (item["price"] - unit_price) * item["cart_quantity"]
            line = get_text("cart_item_discount", lang,
                i=i,
                name=name,
                quantity=_fmt_qty(item["cart_quantity"]),
                unit=get_display_unit(item["unit"], lang),
                old=f"{int(item['price']):,}".replace(",", " "),
                price=f"{int(unit_price):,}".replace(",", " "),
                percent=discount,
                total=f"{int(item_total):,}".replace(",", " "),
            )
        else:
            line = get_text("cart_item", lang,
                i=i,
                name=name,
                quantity=_fmt_qty(item["cart_quantity"]),
                unit=get_display_unit(item["unit"], lang),
                price=f"{int(unit_price):,}".replace(",", " "),
                total=f"{int(item_total):,}".replace(",", " "),
            )
        # "🎁+250" — the Keto this line brings back, like a bonus tag.
        badge = gamification.reward_badge(gamification.keto_for(item_total, keto_rate)) if keto_rate else ""
        text += (line.rstrip("\n") + f"  {badge}\n") if badge else line

    # 10% bot-order discount (bot_discount.py): the list above stays at shelf
    # price, the saving and the sum to pay come under the total. Gift and
    # surprise thresholds read the paid sum — the same basis checkout uses —
    # free delivery reads the sum before the discount (owner, 2026-10-08).
    import bot_discount
    bot_pct = await bot_discount.percent_for(user_id)
    bot_saved = await bot_discount.cart_saving(cart_items, bot_pct)
    pay_total = total - bot_saved

    # Free aksiya bonuses earned by what's in the cart right now. Recomputed
    # on every render (not stored on the cart row) so a stepper tap, a
    # campaign edit, or a campaign ending is reflected immediately.
    bonus_input = [
        {"product_id": it.get("product_id"), "quantity": it["cart_quantity"], "is_set": it.get("is_set", False)}
        for it in cart_items
    ]
    promo = await promotions.get_active()
    # The 111 000 so'm gift (gift_campaign.py) sits in the same 🎁 block as
    # aksiya bonuses the moment the cart qualifies — the buyer sees it land
    # in their basket, exactly as the owner asked, before they ever check out.
    gifts = await gift_campaign.gift_lines(user_id, [{"price": pay_total, "quantity": 1}])
    text += promotions.bonus_lines_text(promotions.compute_bonuses(promo, bonus_input) + gifts, lang)

    text += get_text("cart_total", lang, total=f"{int(total):,}".replace(",", " "))
    if bot_saved > 0:
        text += ("\n" + bot_discount.saving_line(lang, bot_pct, bot_saved)
                 + "\n" + bot_discount.cart_pay_line(lang, pay_total))
        # YANGI5 — how long the new member's 5% still lasts (welcome_promo.py).
        import welcome_promo
        welcome_left = await welcome_promo.timer_line(user_id, lang)
        if welcome_left:
            text += "\n" + welcome_left
    elif preview_pct := await bot_discount.preview_percent_for(user_id):
        # An admin sees the cart exactly as a customer does; only their own
        # order, at checkout, stays full price.
        preview = await bot_discount.cart_saving(cart_items, preview_pct)
        if preview > 0:
            text += ("\n" + bot_discount.saving_line(lang, preview_pct, preview)
                     + "\n" + bot_discount.cart_pay_line(lang, total - preview)
                     + "\n" + bot_discount.admin_cart_note(lang))
    if saved_total > 0:
        text += get_text("cart_saved", lang, amount=f"{int(saved_total):,}".replace(",", " "))
    if keto_rate:
        reward = gamification.order_reward_line(gamification.keto_for(pay_total, keto_rate), lang)
        if reward:
            text += "\n" + reward

    # "Yana 1 ta qo'shsangiz — sovg'a sizniki": only for products already in
    # the cart, so it reads as a heads-up rather than an ad. Placed after the
    # total so it can never push the price out of view.
    text += promotions.near_miss_text(promotions.compute_near_misses(promo, bonus_input), lang)
    # Below the threshold: "yana 15 000 so'm — sovg'a". Above it the gift is
    # already listed in the 🎁 block, so no second line.
    if not gifts:
        hint = await gift_campaign.cart_hint(user_id, pay_total, lang)
        if hint:
            text += "\n" + hint + "\n"
    # The two standing promises, in the order a growing cart meets them:
    # the surprise at 400 000, free Tashkent delivery at 800 000.
    mystery = mystery_gift.cart_hint(pay_total, lang)
    if mystery:
        text += "\n" + mystery + "\n"
    delivery_hint = free_delivery_hint(total, lang)
    if delivery_hint:
        text += "\n" + delivery_hint + "\n"
    text += "\n" + hold_note(lang)
    return text, cart_keyboard(lang, cart_items, quick_order=await _quick_order_ready(user_id))


async def render_cart_message(message: Message, lang: str):
    """Cart as a fresh message — the entry point for the 🛒 Savat button on
    the persistent reply keyboard, which arrives as a plain text message and
    so has no bubble to edit in place."""
    text, keyboard = await build_cart_view(message.from_user.id, lang)
    if text is None:
        await message.answer(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML",
        )
        return
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


async def _render_cart(callback: CallbackQuery, lang: str):
    """Render (in place) the cart message — shared by show_cart and the
    +/- quantity steppers so they refresh the same bubble."""
    text, keyboard = await build_cart_view(callback.from_user.id, lang)

    if text is None:
        if callback.message.photo:
            try:
                await callback.message.delete()
            except Exception:
                pass
            await callback.message.answer(
                get_text("cart_empty", lang),
                reply_markup=main_menu_keyboard(lang),
                parse_mode="HTML"
            )
        else:
            try:
                await callback.message.edit_text(
                    get_text("cart_empty", lang),
                    reply_markup=main_menu_keyboard(lang),
                    parse_mode="HTML"
                )
            except Exception:
                pass
        return

    if callback.message.photo:
        # Coming from a photo bubble (e.g. the product-detail card's "go to
        # cart" button) — edit_text can't turn a photo message into a text
        # one, so resend instead of silently failing.
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            text,
            reply_markup=keyboard,
            parse_mode="HTML"
        )
    else:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=keyboard,
                parse_mode="HTML"
            )
        except Exception:
            # "message is not modified" when a stepper hit a stock/min bound — ignore.
            pass


@router.callback_query(F.data.startswith("cart_inc:"))
async def cart_increment(callback: CallbackQuery):
    """+1 on a cart line (capped at available stock)."""
    lang = await get_user_language(callback.from_user.id)
    cart_id = int(callback.data.split(":")[1])
    item = await get_cart_item(cart_id)
    if not item or item["user_id"] != callback.from_user.id:
        await callback.answer("❌", show_alert=True)
        return
    new_qty = item["cart_quantity"] + 1
    # Savat broni: capped at what nobody else holds.
    got = await set_cart_quantity(cart_id, new_qty)
    if got < new_qty:
        import cart_reservations
        if got != item["cart_quantity"]:
            await _render_cart(callback, lang)      # the shelf shrank under them
        await callback.answer(await cart_reservations.limit_text(
            callback.from_user.id, lang, item.get("product_id"), item.get("set_id")), show_alert=True)
        return
    await _render_cart(callback, lang)
    await callback.answer()


@router.callback_query(F.data.startswith("cart_dec:"))
async def cart_decrement(callback: CallbackQuery):
    """-1 on a cart line; removing it when it would drop below 1."""
    lang = await get_user_language(callback.from_user.id)
    cart_id = int(callback.data.split(":")[1])
    item = await get_cart_item(cart_id)
    if not item or item["user_id"] != callback.from_user.id:
        await callback.answer("❌", show_alert=True)
        return
    new_qty = item["cart_quantity"] - 1
    if new_qty < 1:
        await remove_from_cart(cart_id)
    else:
        await set_cart_quantity(cart_id, new_qty)
    await _render_cart(callback, lang)
    await callback.answer()


@router.callback_query(F.data == "clear_cart")
async def clear_user_cart(callback: CallbackQuery):
    """Clear the entire cart"""
    lang = await get_user_language(callback.from_user.id)
    await clear_cart(callback.from_user.id)
    await callback.message.edit_text(
        get_text("cart_cleared", lang),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("remove_cart:"))
async def remove_cart_item(callback: CallbackQuery):
    """Remove an item from cart"""
    cart_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)
    await remove_from_cart(cart_id)
    await callback.answer(get_text("item_removed", lang))
    # Refresh cart view
    await show_cart(callback)


# ===== CHECKOUT FLOW =====

# The wizard's longest path: phone → location → note → delivery → backup
# phone → payment. Numbering is fixed rather than per-path, so a buyer with
# saved details starting at "Qadam 3/6" can see how much is already done.
CHECKOUT_STEPS = 6


def _step(lang: str, n: int) -> str:
    """"Qadam n/6" prefix. Without it buyers had no idea the flow was finite
    and abandoned it midway (owner report, 2026-09-17)."""
    from database import RESERVE_HOURS
    return get_text("checkout_step", lang, n=n, total=CHECKOUT_STEPS, hours=RESERVE_HOURS)


async def checkout_hold_line(user_id: int, lang: str) -> str:
    """"😊 Savatingiz bugun 18:40 gacha siz uchun band" — the real end of this buyer's hold (owner, 2026-12-05).
    Empty when nothing is held (sold-out lines, or the hold could not be read)."""
    try:
        from database import cart_hold_until
        import cart_reservations
        until = await cart_hold_until(user_id)
        if not until:
            return ""
        return get_text("checkout_hold_until", lang, until=cart_reservations.hold_end_text(until, lang))
    except Exception:
        import logging
        logging.getLogger(__name__).warning("checkout hold line failed for %s", user_id, exc_info=True)
        return ""


async def _ask_phone(target, lang: str) -> None:
    """Prompt for the phone with Telegram's one-tap contact-share keyboard.
    Always a fresh message: a reply keyboard can't be attached to an edit."""
    answer = target.answer if hasattr(target, "answer") else target.message.answer
    await answer(
        _step(lang, 1) + get_text("enter_phone", lang),
        reply_markup=phone_request_keyboard(lang),
        parse_mode="HTML",
    )

# Flow: checkout → saved info? → phone → location → address note →
#       delivery method → backup phone → payment → confirm → create order.
# Saved info skips phone+location; ⚡ quick_order skips everything up to
# confirm. The two optional steps (note, backup phone) each carry a ⏭ button.

@router.callback_query(F.data == "checkout")
async def start_checkout(callback: CallbackQuery, state: FSMContext):
    """Start checkout — offer saved info or ask phone"""
    lang = await get_user_language(callback.from_user.id)
    cart_items = await get_cart(callback.from_user.id)

    if not cart_items:
        await callback.message.edit_text(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML"
        )
        await callback.answer()
        return

    await state.set_data({"lang": lang})
    # The hold restarts when checkout starts, so "6 soat siz uchun band" on every step is true.
    from database import extend_cart_hold
    await extend_cart_hold(callback.from_user.id)

    import pickup
    pickup_cfg = pickup.public_config(await get_pickup_settings())
    if pickup_cfg["enabled"]:
        await state.set_state(CheckoutStates.waiting_fulfillment)
        await callback.message.edit_text(
            get_text("choose_fulfillment", lang),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text("fulfillment_delivery", lang), callback_data="fulfillment:delivery")],
                [InlineKeyboardButton(text=get_text("fulfillment_pickup", lang), callback_data="fulfillment:pickup")],
            ]), parse_mode="HTML")
        await callback.answer()
        return
    await _start_delivery_checkout(callback.message, state, lang, callback.from_user.id)
    await callback.answer()


async def _start_delivery_checkout(message, state: FSMContext, lang: str, user_id: int):
    """Existing address-based checkout entry, shared after fulfillment choice."""
    # Check if user has saved phone & address
    user = await get_user(user_id)
    if user and user.get("phone") and user.get("address"):
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=get_text("btn_use_saved_info", lang),
                callback_data="use_saved_info",
            )],
            [InlineKeyboardButton(
                text=get_text("btn_enter_new_info", lang),
                callback_data="enter_new_info",
            )],
        ])
        await state.set_state(CheckoutStates.waiting_phone)
        await message.edit_text(
            get_text("saved_info_prompt", lang,
                phone=user["phone"],
                address=user["address"],
            ),
            reply_markup=keyboard,
            parse_mode="HTML"
        )
    else:
        await state.set_state(CheckoutStates.waiting_phone)
        await _ask_phone(message, lang)


@router.callback_query(F.data.startswith("fulfillment:"))
async def choose_fulfillment(callback: CallbackQuery, state: FSMContext):
    current_state = await state.get_state()
    if current_state != CheckoutStates.waiting_fulfillment.state:
        stale_data = await state.get_data()
        await callback.answer(get_text("checkout_step_expired", stale_data.get("lang", "uz")),
                              show_alert=True)
        return
    lang = (await state.get_data()).get("lang", "uz")
    choice = callback.data.split(":", 1)[1]
    if choice == "delivery":
        await _start_delivery_checkout(callback.message, state, lang, callback.from_user.id)
    elif choice == "pickup":
        import pickup
        config = pickup.public_config(await get_pickup_settings())
        if not config["enabled"]:
            await callback.answer(get_text("pickup_unavailable", lang), show_alert=True)
            await state.clear()
            return
        # Freeze shop instructions into FSM immediately. Never put the shop
        # address into the buyer's saved profile.
        await state.update_data(pickup=True, delivery_method="pickup",
            address=config["address"], latitude=None, longitude=None,
            pickup_map_url=config["map_url"],
            address_note=None, secondary_phone=None, online_only=False, in_tashkent=False)
        await state.set_state(CheckoutStates.waiting_phone)
        await callback.message.edit_text(get_text("pickup_enter_phone", lang), parse_mode="HTML")
    else:
        await callback.answer()
        return
    await callback.answer()


@router.callback_query(F.data == "use_saved_info", CheckoutStates.waiting_phone)
async def use_saved_info(callback: CallbackQuery, state: FSMContext):
    """Use saved phone & address — skip to payment method selection"""
    data = await state.get_data()
    lang = data.get("lang", "uz")

    user = await get_user(callback.from_user.id)
    if not user or not user.get("phone") or not user.get("address"):
        await state.set_state(CheckoutStates.waiting_phone)
        await _ask_phone(callback.message, lang)
        await callback.answer()
        return

    # Parse lat/lng from saved address if it matches coordinate format
    m = re.match(r"📍\s*([-\d.]+),\s*([-\d.]+)", user["address"])
    if m:
        lat, lng = float(m.group(1)), float(m.group(2))
        # If the saved location is outside Uzbekistan, force them to re-share
        if not await verify_uzbekistan(lat, lng):
            await state.set_state(CheckoutStates.waiting_location)
            location_kb = ReplyKeyboardMarkup(
                keyboard=[[KeyboardButton(text=get_text("btn_share_location", lang), request_location=True)]],
                resize_keyboard=True,
                one_time_keyboard=True,
            )
            await state.update_data(phone=user["phone"])
            await callback.message.answer(
                get_text("location_outside_uzbekistan", lang),
                reply_markup=location_kb,
                parse_mode="HTML",
            )
            await callback.answer()
            return
        await state.update_data(phone=user["phone"], address=user["address"], latitude=lat, longitude=lng)
        online_only = not _is_tashkent(lat, lng)
    else:
        await state.update_data(phone=user["phone"], address=user["address"])
        online_only = True  # No coordinates — assume outside Tashkent

    in_tashkent = not online_only
    await state.update_data(online_only=online_only, in_tashkent=in_tashkent)

    # Ask for an optional address note first — even with saved info, the
    # courier may need fresh details for *this* delivery.
    await state.set_state(CheckoutStates.waiting_address_note)
    await callback.message.edit_text(
        _step(lang, 3) + get_text("enter_address_note", lang),
        reply_markup=skip_step_keyboard(lang, "skip_step:note"),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "enter_new_info", CheckoutStates.waiting_phone)
async def enter_new_info(callback: CallbackQuery, state: FSMContext):
    """User wants to enter new info — proceed with normal flow"""
    data = await state.get_data()
    lang = data.get("lang", "uz")

    await state.set_state(CheckoutStates.waiting_phone)
    await _ask_phone(callback.message, lang)
    await callback.answer()


@router.message(CheckoutStates.waiting_phone, F.contact)
async def process_shared_contact(message: Message, state: FSMContext):
    """Phone arriving from the 📱 share-contact button — one tap, no typing,
    and no format to get wrong. Registered ahead of the text handler below,
    which would otherwise swallow a contact message and crash on its empty
    .text. Someone else's contact card is rejected: the courier has to be
    able to reach the person who placed the order."""
    data = await state.get_data()
    lang = data.get("lang", "uz")

    if message.contact.user_id != message.from_user.id:
        await message.answer(get_text("invalid_phone", lang))
        return

    import customer_orders
    await customer_orders.remember(message)
    phone = message.contact.phone_number.strip()
    if not phone.startswith("+"):
        phone = "+" + phone
    await _phone_accepted(message, state, lang, phone)


async def _phone_accepted(message: Message, state: FSMContext, lang: str, phone: str) -> None:
    """Save the number and move on to the location step — shared by the typed
    and the shared-contact entry points."""
    await state.update_data(phone=phone)
    await update_user_info(message.from_user.id, phone=phone)
    data = await state.get_data()
    if data.get("pickup"):
        import pickup
        cfg = pickup.public_config(await get_pickup_settings())
        if not cfg["enabled"]:
            await state.clear()
            await message.answer(get_text("pickup_unavailable", lang))
            return
        await state.update_data(delivery_method="pickup", address=cfg["address"],
            latitude=None, longitude=None, pickup_map_url=cfg["map_url"], address_note=None,
            secondary_phone=None, online_only=False, in_tashkent=False)
        await state.set_state(CheckoutStates.waiting_payment_method)
        info = get_text("pickup_instructions", lang, address=_escape_html(cfg["address"]),
                        map_url=_escape_html_attr(cfg["map_url"]))
        await message.answer(info + "\n\n" + get_text("choose_payment", lang),
            reply_markup=payment_method_keyboard(lang, online_only=False), parse_mode="HTML")
        return
    await state.set_state(CheckoutStates.waiting_location)

    location_kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=get_text("btn_share_location", lang), request_location=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await message.answer(_step(lang, 2) + get_text("enter_location", lang),
                         reply_markup=location_kb, parse_mode="HTML")


@router.message(CheckoutStates.waiting_phone)
async def process_phone(message: Message, state: FSMContext):
    """Process phone number"""
    data = await state.get_data()
    lang = data.get("lang", "uz")

    phone = (message.text or "").strip()
    # Simple Uzbek phone validation
    if not re.match(r'^\+?998\d{9}$', phone.replace(" ", "").replace("-", "")):
        await message.answer(get_text("invalid_phone", lang))
        return

    await _phone_accepted(message, state, lang, phone)


@router.message(CheckoutStates.waiting_location, F.location)
async def process_location(message: Message, state: FSMContext):
    """Process delivery location — then ask payment method"""
    data = await state.get_data()
    lang = data.get("lang", "uz")

    lat = message.location.latitude
    lng = message.location.longitude

    # Reject locations outside Uzbekistan — we only deliver within the country
    if not await verify_uzbekistan(lat, lng):
        await message.answer(
            get_text("location_outside_uzbekistan", lang),
            parse_mode="HTML",
        )
        return  # keep FSM state; the share-location keyboard is still visible

    # Reverse-geocode to a readable street/district line — accountants and
    # couriers find "Yunusobod, Mustaqillik 12" much more useful than coords.
    # Cached, so the previous verify_uzbekistan call already populated it.
    readable = await get_location_address_text(lat, lng)
    address = f"📍 {lat:.6f}, {lng:.6f}"
    if readable:
        address += f" — {readable}"
    await state.update_data(address=address, latitude=lat, longitude=lng)

    # Swap the one-shot location keyboard back for the persistent 🏠/🛒 one.
    # A bare ReplyKeyboardRemove here used to leave the buyer with nothing
    # under the input box for the rest of the session — exactly the "I don't
    # know how to get back" problem the persistent keyboard exists to fix.
    await message.answer("✅", reply_markup=persistent_menu_keyboard(lang))

    # If we got a human-readable address, show it back and ask the buyer to
    # confirm — keeps them in control when GPS jitters or the wrong building
    # got tagged. No readable text → skip confirmation, save and continue.
    if readable:
        await state.set_state(CheckoutStates.confirming_location)
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=get_text("btn_loc_confirm_yes", lang),
                                 callback_data="loc_confirm:yes"),
            InlineKeyboardButton(text=get_text("btn_loc_confirm_no", lang),
                                 callback_data="loc_confirm:no"),
        ]])
        await message.answer(
            get_text("confirm_location_prompt", lang, address=readable),
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    # No readable text — proceed straight to the next step.
    await update_user_info(message.from_user.id, phone=data.get("phone"), address=address)
    await _advance_after_location(message, state, lat, lng, lang)


async def _advance_after_location(target, state: FSMContext, lat: float, lng: float, lang: str) -> None:
    """Shared transition: location is final → set in_tashkent flag, optionally
    show online-only notice, then ask for the address note."""
    online_only = not _is_tashkent(lat, lng)
    await state.update_data(online_only=online_only, in_tashkent=not online_only)

    if online_only:
        if hasattr(target, "answer") and not hasattr(target, "edit_text"):
            await target.answer(get_text("outside_tashkent_online_only", lang), parse_mode="HTML")
        else:
            await target.answer(get_text("outside_tashkent_online_only", lang), parse_mode="HTML")

    await state.set_state(CheckoutStates.waiting_address_note)
    if hasattr(target, "answer"):
        await target.answer(_step(lang, 3) + get_text("enter_address_note", lang),
                            reply_markup=skip_step_keyboard(lang, "skip_step:note"),
                            parse_mode="HTML")


@router.callback_query(F.data == "loc_confirm:yes", CheckoutStates.confirming_location)
async def confirm_location_yes(callback: CallbackQuery, state: FSMContext):
    """Buyer confirms the detected address — save and advance."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    lat = data.get("latitude")
    lng = data.get("longitude")
    address = data.get("address")

    await update_user_info(callback.from_user.id,
                           phone=data.get("phone"), address=address)
    # Replace the prompt with a tick so the chat stays clean
    try:
        await callback.message.edit_text(
            "✅ " + (data.get("address") or ""),
            parse_mode="HTML",
        )
    except Exception:
        pass
    await callback.answer()
    if lat is not None and lng is not None:
        await _advance_after_location(callback.message, state, lat, lng, lang)


@router.callback_query(F.data == "loc_confirm:no", CheckoutStates.confirming_location)
async def confirm_location_no(callback: CallbackQuery, state: FSMContext):
    """Buyer rejects the detected address — ask to share location again."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    await state.set_state(CheckoutStates.waiting_location)
    location_kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=get_text("btn_share_location", lang),
                                  request_location=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    try:
        await callback.message.edit_text(get_text("loc_resend", lang),
                                         parse_mode="HTML")
    except Exception:
        pass
    await callback.message.answer(get_text("enter_location", lang),
                                  reply_markup=location_kb, parse_mode="HTML")
    await callback.answer()


@router.message(CheckoutStates.waiting_address_note, F.text)
async def process_address_note(message: Message, state: FSMContext):
    """Save the optional address comment, then advance to delivery method."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    raw = (message.text or "").strip()

    if raw.lower() in ("/skip", "skip", "-"):
        note = None
    elif len(raw) > 500:
        await message.answer(get_text("address_note_too_long", lang))
        return
    else:
        note = raw

    await _address_note_accepted(message, state, lang, note)


async def _address_note_accepted(message: Message, state: FSMContext,
                                 lang: str, note: str | None) -> None:
    """Save the note (or the lack of one) and ask for the delivery method —
    shared by the typed answer and the ⏭ skip button."""
    data = await state.get_data()
    await state.update_data(address_note=note)
    in_tashkent = data.get("in_tashkent", False)
    uzpost_fee = await _uzpost_quote(message.chat.id, data)      # the post is on offer everywhere (2026-12-02)
    courier_fee, courier_km = await _courier_quote(message.chat.id, data) if in_tashkent else (None, 0)

    await state.set_state(CheckoutStates.waiting_delivery_method)
    await message.answer(
        _step(lang, 4) + get_text("choose_delivery", lang),
        reply_markup=delivery_method_keyboard(lang, in_tashkent=in_tashkent, uzpost_fee=uzpost_fee,
                                              courier_fee=courier_fee, courier_km=courier_km),
        parse_mode="HTML",
    )


async def _courier_quote(user_id: int, data: dict) -> tuple[int | None, int]:
    """Shahar chegarasidan tashqarida (kuryer zonasida) — kuryer narxi avvalgi hisob bilan
    (delivery_fee_for: tuman asosiy narxi yoki bepul + har km) va km; shahar ichida (None, 0)."""
    try:
        import courier_zone
        lat, lng = data.get("latitude"), data.get("longitude")
        km = courier_zone.billable_km(lat, lng) if lat is not None and lng is not None else 0
        if not km:
            return None, 0
        subtotal = goods_subtotal([
            {"price": effective_price(it.get("price") or 0,
                                      active_discount(it.get("discount_percent"), it.get("discount_until")),
                                      it.get("discount_until")),
             "quantity": it.get("cart_quantity")}
            for it in await get_cart(user_id)])
        return delivery_fee_for("self", subtotal, lat=lat, lng=lng, address=data.get("address")), km
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Courier quote failed for %s", user_id)
        return None, 0


async def _uzpost_quote(user_id: int, data: dict) -> int | None:
    """≈ what UzPost costs for the cart as it stands — for the button. The
    confirmation screen prices the final lines (gift included) again."""
    try:
        lines = [{"name": it.get("name"), "quantity": it.get("cart_quantity"),
                  "unit": it.get("unit"), "is_set": it.get("is_set")}
                 for it in await get_cart(user_id)]
        far = uzpost_far_for(data.get("latitude"), data.get("longitude"), data.get("address"))
        region = uzpost.region_key(None, data.get("latitude"), data.get("longitude"), data.get("address"))
        return uzpost.buyer_fee(lines, far, region) if lines else None
    except Exception:
        import logging
        logging.getLogger(__name__).exception("UzPost quote failed for %s", user_id)
        return None


@router.callback_query(F.data == "skip_step:note", CheckoutStates.waiting_address_note)
async def skip_address_note(callback: CallbackQuery, state: FSMContext):
    """⏭ on the optional address comment."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await _address_note_accepted(callback.message, state, lang, None)
    await callback.answer()


@router.callback_query(F.data.startswith("delivery:"), CheckoutStates.waiting_delivery_method)
async def process_delivery_method(callback: CallbackQuery, state: FSMContext):
    """Delivery method selected — ask for an optional secondary phone next,
    then payment selection. The backup number lets the courier reach the
    buyer when their main phone is offline."""
    method = callback.data.split(":", 1)[1]
    data = await state.get_data()
    lang = data.get("lang", "uz")

    await state.update_data(delivery_method=method)
    office_block = ""
    if method == uzpost.METHOD:
        # The nearest «Bir Qadam» office to the buyer's pin — it goes on the
        # order, so whoever packs the box writes this index on it.
        await callback.answer()
        office = await uzpost.office_for(data.get("latitude"), data.get("longitude"), data.get("address"))
        far = uzpost.is_far(office["region"]) if office else \
            uzpost_far_for(data.get("latitude"), data.get("longitude"), data.get("address"))
        region = uzpost.region_key(office["region"] if office else None,
                                   data.get("latitude"), data.get("longitude"), data.get("address"))
        await state.update_data(post_office=office, post_office_line=uzpost.office_line(office) or None,
                                uzpost_far=far, uzpost_region=region)
        lines = [{"name": it.get("name"), "quantity": it.get("cart_quantity"),
                  "unit": it.get("unit"), "is_set": it.get("is_set")}
                 for it in await get_cart(callback.from_user.id)]
        office_block = uzpost_office_text(office, uzpost.parcel_kg(lines), lang) + "\n\n"
        if far:
            office_block += uzpost_far_note(lang) + "\n\n"
    else:
        await state.update_data(post_office=None, post_office_line=None, uzpost_far=False, uzpost_region=None)
    await state.set_state(CheckoutStates.waiting_secondary_phone)
    await callback.message.edit_text(
        office_block + _step(lang, 5) + get_text("enter_secondary_phone", lang),
        reply_markup=skip_step_keyboard(lang, "skip_step:phone2"),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )
    if method != uzpost.METHOD:
        await callback.answer()


@router.message(CheckoutStates.waiting_secondary_phone, F.text)
async def process_secondary_phone(message: Message, state: FSMContext):
    """Validate or skip the courier-backup number, then go to payment."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    raw = (message.text or "").strip()

    if raw.lower() in ("/skip", "skip", "-"):
        secondary = None
    else:
        cleaned = raw.replace(" ", "").replace("-", "")
        if not re.match(r'^\+?998\d{9}$', cleaned):
            await message.answer(get_text("invalid_phone", lang))
            return
        secondary = cleaned

    await _secondary_phone_accepted(message, state, lang, secondary)


async def _secondary_phone_accepted(message: Message, state: FSMContext,
                                    lang: str, secondary: str | None) -> None:
    """Save the backup number (or the lack of one) and ask for payment —
    shared by the typed answer and the ⏭ skip button."""
    data = await state.get_data()
    await state.update_data(secondary_phone=secondary)
    delivery_method = data.get("delivery_method")
    # Yandex Taxi drivers aren't our staff — they can't take cash, so force
    # online when that delivery method is chosen even inside Tashkent.
    online_only = data.get("online_only", False) or not cash_allowed(delivery_method)
    await state.set_state(CheckoutStates.waiting_payment_method)
    if not cash_allowed(delivery_method) and not data.get("online_only", False):
        await message.answer(
            get_text("yandex_taxi_online_only" if delivery_method == "yandex_taxi" else "post_online_only", lang),
            parse_mode="HTML",
        )
    await message.answer(
        _step(lang, 6) + get_text("choose_payment", lang),
        reply_markup=payment_method_keyboard(lang, online_only=online_only),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "skip_step:phone2", CheckoutStates.waiting_secondary_phone)
async def skip_secondary_phone(callback: CallbackQuery, state: FSMContext):
    """⏭ on the optional courier-backup number."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await _secondary_phone_accepted(callback.message, state, lang, None)
    await callback.answer()


@router.callback_query(F.data.startswith("pay:"), CheckoutStates.waiting_payment_method)
async def process_payment_method(callback: CallbackQuery, state: FSMContext):
    """Payment method selected — show the review/confirm screen (buyer can
    still add more products or cancel from there) before anything is created."""
    payment_method = callback.data.split(":")[1]
    data = await state.get_data()
    lang = data.get("lang", "uz")
    if payment_method == "cash" and not cash_allowed(data.get("delivery_method")):
        payment_method = "online"      # eski tugma yoki qayta yuborilgan xabar — pochtada naqd yo'q

    await state.update_data(payment_method=payment_method)
    await update_user_info(callback.from_user.id, payment_method=payment_method)

    await state.set_state(CheckoutStates.confirming)
    await _show_order_confirmation(callback, state, lang)
    await callback.answer()


@router.callback_query(F.data == "cancel_order")
async def cancel_order(callback: CallbackQuery, state: FSMContext):
    """Cancel checkout"""
    lang = await get_user_language(callback.from_user.id)
    data = await state.get_data()
    await state.clear()
    await _tell_ai(callback.bot, callback.from_user, data, "cancelled")
    # Checkout swaps the persistent 🏠/🛒 keyboard for one-shot phone/location
    # ones; bailing out mid-flow must put it back, or the buyer is left with a
    # stale prompt keyboard and no way home.
    try:
        await callback.message.answer("🏠", reply_markup=persistent_menu_keyboard(lang))
    except Exception:
        pass
    await callback.message.edit_text(
        get_text("order_cancelled", lang),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML"
    )
    await callback.answer()


# ===== TELEGRAM PAYMENTS =====

@router.pre_checkout_query()
async def process_pre_checkout(pre_checkout: PreCheckoutQuery, bot: Bot):
    """Approve pre-checkout query"""
    await bot.answer_pre_checkout_query(pre_checkout.id, ok=True)


@router.message(F.successful_payment)
async def process_payment(message: Message):
    """Handle successful payment"""
    payload = message.successful_payment.invoice_payload
    order_id = int(payload.replace("order_", ""))
    lang = await get_user_language(message.from_user.id)

    from database import update_order_status
    before = await get_order(order_id)
    await update_order_status(order_id, "confirmed")

    import order_admin_feed
    order_admin_feed.status_changed(message.bot, order_id, (before or {}).get("status"),
                                    "confirmed", "Mijoz — Telegram orqali to'lov")

    await message.answer(
        get_text("payment_success", lang, order_id=order_id),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML"
    )


# ===== MY ORDERS =====

@router.callback_query(F.data == "my_orders")
async def show_my_orders(callback: CallbackQuery):
    """Show buyer's order history as plain text — no per-order action buttons.
    Only navigation back to the main menu."""
    lang = await get_user_language(callback.from_user.id)
    text, keyboard = await build_my_orders_view(callback.from_user.id, lang)
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


# ===== Slash-command shortcuts =====
# Every main-menu destination also answers to a typed command, so the "/"
# menu in Telegram is a real table of contents (owner request 2026-09-01).
# They render a NEW message rather than editing one — a command has no bubble
# of its own to edit.

@router.message(Command("savat"))
async def cmd_cart(message: Message):
    lang = await get_user_language(message.from_user.id)
    text, keyboard = await build_cart_view(message.from_user.id, lang)
    if text is None:
        await message.answer(get_text("cart_empty", lang),
                             reply_markup=main_menu_keyboard(lang), parse_mode="HTML")
        return
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


async def build_my_orders_view(user_id: int, lang: str):
    """(text, keyboard) for the buyer's order history — shared by the inline
    "Mening buyurtmalarim" button and the /buyurtmalarim command."""
    orders = await get_user_orders(user_id)
    if not orders:
        return get_text("no_orders", lang), main_menu_keyboard(lang)
    text = get_text("my_orders_title", lang)
    for order in orders[:10]:
        text += get_text("order_item", lang,
            id=order["id"],
            date=format_local_dt(order["created_at"], "%d.%m.%Y"),
            status=(get_text("order_status_pickup_collected", lang)
                    if order.get("delivery_method") == "pickup" and order.get("status") == "delivered"
                    else get_order_status(order["status"], lang)),
            total=f"{int(order['total']):,}".replace(",", " "),
        )
        if order.get("delivery_method") == "pickup":
            text += "   " + get_delivery_method_name("pickup", lang) + "\n"
    # 🔁 one tap puts a past order back into the cart (retention.py).
    import retention
    rows = await retention.repeat_order_rows(user_id, lang)
    if not rows:
        return text, back_to_menu_keyboard(lang)
    rows += back_to_menu_keyboard(lang).inline_keyboard
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("buyurtmalarim"))
async def cmd_my_orders(message: Message):
    lang = await get_user_language(message.from_user.id)
    text, keyboard = await build_my_orders_view(message.from_user.id, lang)
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data.startswith("reorder:"))
async def reorder(callback: CallbackQuery):
    """Re-add items from a previous order to cart"""
    order_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)

    order = await get_order(order_id)
    # Reject if order doesn't exist OR doesn't belong to this user — without
    # the ownership check, a crafted callback like reorder:OTHER_ID would
    # leak another buyer's items into the requester's cart.
    if not order or order["user_id"] != callback.from_user.id:
        await callback.answer("❌")
        return

    items = json.loads(order["items"]) if isinstance(order["items"], str) else order["items"]

    added = 0
    for item in items:
        product = await get_product(item["product_id"])
        if product and product["is_active"] == 1 and product["quantity"] > 0:
            await add_to_cart(callback.from_user.id, item["product_id"], item["quantity"])
            added += 1

    if added > 0:
        await callback.message.edit_text(
            get_text("reorder_success", lang, count=added),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text("btn_view_cart", lang), callback_data="cart")],
                [InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")],
            ]),
            parse_mode="HTML"
        )
    else:
        await callback.message.edit_text(
            get_text("reorder_empty", lang),
            reply_markup=back_to_menu_keyboard(lang),
            parse_mode="HTML"
        )
    await callback.answer()


# ===== BUYER SELF-CANCEL =====

@router.callback_query(F.data.startswith("buyer_cancel:"))
async def buyer_cancel_prompt(callback: CallbackQuery):
    """Step 1 — confirm the buyer really wants to cancel."""
    order_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)

    order = await get_order(order_id)
    # Ownership + cancellable-state check
    if not order or order["user_id"] != callback.from_user.id:
        await callback.answer("❌", show_alert=True)
        return
    if order["status"] not in ("pending", "confirmed"):
        await callback.answer(get_text("buyer_cancel_too_late", lang), show_alert=True)
        return

    await callback.message.edit_text(
        get_text("buyer_cancel_confirm", lang, order_id=order_id),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=get_text("btn_yes", lang), callback_data=f"buyer_cancel_do:{order_id}"),
                InlineKeyboardButton(text=get_text("btn_no", lang), callback_data="my_orders"),
            ],
        ]),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("buyer_cancel_do:"))
async def buyer_cancel_do(callback: CallbackQuery, bot: Bot):
    """Step 2 — atomically cancel + restore stock + notify admins + show support."""
    from database import cancel_order as db_cancel_order
    from keyboards import order_cancelled_keyboard

    order_id = int(callback.data.split(":")[1])
    lang = await get_user_language(callback.from_user.id)

    # Re-fetch + validate ownership/state at confirm time (prevents stale UI bypass)
    order = await get_order(order_id)
    if not order or order["user_id"] != callback.from_user.id:
        await callback.answer("❌", show_alert=True)
        return
    if order["status"] not in ("pending", "confirmed"):
        await callback.answer(get_text("buyer_cancel_too_late", lang), show_alert=True)
        return

    await db_cancel_order(order_id)

    await callback.message.edit_text(
        get_text("buyer_cancel_done", lang, order_id=order_id),
        reply_markup=order_cancelled_keyboard(lang),
        parse_mode="HTML",
    )
    await callback.answer()

    # Notify admins so they don't prep an order that's already cancelled —
    # the shared order card (items, customer, who) replaces the old one-liner.
    import order_admin_feed
    order_admin_feed.status_changed(bot, order_id, order["status"], "cancelled",
                                    f"Mijozning o'zi (bot) — {order_admin_feed.actor(callback.from_user)}")


# ===== HELPERS =====

async def _show_payment_selection(callback: CallbackQuery, state: FSMContext, lang: str, online_only: bool):
    """Show payment method keyboard.

    Previously this would auto-skip the choice for buyers who had a saved
    payment_method, but that backfired: a buyer who once paid online for a
    region delivery would later be silently forced into online when picking
    self-delivery in Tashkent. We now always show the selector, so the
    payment matches the *current* delivery context."""
    await state.set_state(CheckoutStates.waiting_payment_method)
    await callback.message.edit_text(
        get_text("choose_payment", lang),
        reply_markup=payment_method_keyboard(lang, online_only=online_only),
        parse_mode="HTML",
    )


async def _build_order_summary(user_id: int, data: dict, lang: str):
    """Compute the live cart total + build the order-summary text.

    Reads the cart fresh from the DB every time it's called (not a frozen
    snapshot) — this is what lets the confirm-screen "add more products"
    flow work with no extra merging logic: whatever's in the cart when the
    buyer finally confirms is exactly what gets ordered.

    Returns (text, total, items_data, keto_redeem) — keto_redeem is the
    buyer's requested Keto-as-discount amount from FSM data, re-clamped
    against their *current* balance and the order total every time this
    runs (so it self-corrects if either changed since they picked it).
    Or (None, 0, [], 0) if the cart is empty."""
    cart_items = await get_cart(user_id)
    if not cart_items:
        return None, 0, [], 0

    items_data = []
    for item in cart_items:
        discount = active_discount(item.get("discount_percent"), item.get("discount_until"))
        unit_price = effective_price(item["price"], discount, item.get("discount_until"))
        items_data.append({
            "product_id": item.get("product_id"),
            "set_id": item.get("set_id"),
            "is_set": item.get("is_set", False),
            "name": item["name"],
            "quantity": item["cart_quantity"],
            "price": unit_price,
            "original_price": item["price"],
            "discount_percent": discount,
            "unit": item["unit"],
            "seller_id": item.get("seller_id"),
        })

    # 10% off every line when the buyer orders by themselves (not an admin) —
    # bot_discount.py. Written into the lines, so orders.total, profit and
    # the admin card follow by themselves.
    import bot_discount
    bot_pct = await bot_discount.percent_for(user_id)
    bot_saved = await bot_discount.apply(items_data, bot_pct)

    # Free aksiya bonuses ride along inside items_data as 0-so'm lines, so
    # create_order freezes them into orders.items and _notify_sellers shows
    # them to whoever packs the box — no extra plumbing at either call site.
    # They add nothing to the totals below (price is 0) and are skipped when
    # the priced item list is rendered.
    import promotions
    bonuses = await promotions.bonuses_for_items(items_data)
    # 111 000 so'm gift — appended after the aksiya bonuses so the threshold is
    # measured on the paid goods only. Rides in items_data like any bonus, so
    # create_order freezes it and the seller sees it while packing.
    bonuses += await gift_campaign.gift_lines(user_id, items_data)
    items_data.extend(bonuses)

    items_subtotal = sum(item["price"] * item["quantity"] for item in items_data)
    total = items_subtotal

    delivery_method = data.get("delivery_method")
    # Free across Tashkent from FREE_DELIVERY_FROM of products — measured on
    # the goods before any Keto is applied below, and before the 10% bot
    # discount (owner, 2026-10-08: the discount must not cost free delivery).
    delivery_fee = delivery_fee_for(delivery_method, items_subtotal + bot_saved,
                                    items_data, bool(data.get("uzpost_far")),
                                    data.get("latitude"), data.get("longitude"),
                                    data.get("address"), region=data.get("uzpost_region"))
    import joint_delivery    # shu manzilga hali yo'lga chiqmagan buyurtma bor — yetkazish bitta
    joined_with = await joint_delivery.waive(delivery_method, user_id, data.get("latitude"),
                                             data.get("longitude"), data.get("address"))
    if joined_with:
        delivery_fee = 0
    total += delivery_fee

    # Keto-as-discount (opt-in, off by default — see gamification.is_redemption_enabled).
    # Re-clamped against the *current* balance and total every render, so it
    # self-corrects if the cart or balance changed since the buyer picked it.
    keto_redeem = int(data.get("keto_redeem") or 0)
    if keto_redeem > 0:
        buyer = await get_user(user_id)
        balance = int(buyer["keto_balance"]) if buyer else 0
        keto_redeem = max(0, min(keto_redeem, balance, int(total)))
        if keto_redeem > 0:
            total -= keto_redeem

    items_text = ""
    import gamification
    from locales import localize_product_text
    keto_rate = await gamification.buyer_rate(user_id)
    for i, item in enumerate([it for it in items_data if not it.get("is_bonus")], 1):
        item_total = item["price"] * item["quantity"]
        if item.get("bot_discount"):
            badge = f" 🎁-{item['discount_percent']}%"
        else:
            badge = f" 🔥-{item['discount_percent']}%" if item.get("discount_percent") else ""
        name = localize_product_text(item["name"], item.get("name_ru"), lang)
        keto_tag = gamification.reward_badge(gamification.keto_for(item_total, keto_rate)) if keto_rate else ""
        items_text += f"{i}. {name} — {_fmt_qty(item['quantity'])} {get_display_unit(item['unit'], lang)} × {int(item['price']):,}{badge} = {int(item_total):,}".replace(",", " ")
        items_text += (f"  {keto_tag}\n" if keto_tag else "\n")
    if bot_saved:
        items_text += bot_discount.saving_line(lang, bot_pct, bot_saved) + "\n"
        import welcome_promo
        welcome_left = await welcome_promo.timer_line(user_id, lang)
        if welcome_left:
            items_text += welcome_left + "\n"
    elif preview_pct := await bot_discount.preview_percent_for(user_id):
        # The end of an admin's checkout: the cart showed −10%, the order doesn't get it.
        items_text += bot_discount.admin_checkout_note(lang, preview_pct) + "\n"
    if keto_rate:
        reward = gamification.order_reward_line(gamification.keto_for(items_subtotal, keto_rate), lang)
        if reward:
            items_text += reward + "\n"
    items_text += promotions.bonus_lines_text(bonuses, lang)
    items_text += promotions.near_miss_text(
        promotions.compute_near_misses(await promotions.get_active(), items_data), lang
    )
    # Last chance before placing the order: "yana 8 000 so'm — sovg'a". The
    # confirm screen has an "add more products" button right under it.
    if not any(b.get("is_gift") for b in bonuses):
        hint = await gift_campaign.cart_hint(user_id, items_subtotal, lang)
        if hint:
            items_text += "\n" + hint + "\n"
    # Earned, or one step away — either way it belongs on the last screen
    # before the order is placed, where "add more products" is one tap away.
    mystery = mystery_gift.cart_hint(items_subtotal, lang)
    if mystery:
        items_text += "\n" + mystery + "\n"

    payment_method = data["payment_method"]
    payment_label = get_text("btn_pay_cash", lang) if payment_method == "cash" else get_text("btn_pay_online", lang)
    delivery_label = get_delivery_method_name(delivery_method, lang)
    delivery_fee_block = delivery_fee_text(delivery_method, delivery_fee, lang,
                                           data.get("latitude"), data.get("longitude"),
                                           data.get("address"))
    if joined_with:
        delivery_fee_block += "\n" + joint_delivery.note(joined_with, lang)
    elif delivery_method == "self":
        import courier_zone      # shahardan tashqarida — mijoz hisobni oldindan ko'radi
        extra = courier_zone.extra_fee(data.get("latitude"), data.get("longitude"))
        line = courier_zone.breakdown_text(delivery_fee - extra, data.get("latitude"),
                                           data.get("longitude"), lang)
        if line:
            delivery_fee_block += "\n" + line
    if delivery_method == uzpost.METHOD:
        delivery_fee_block += get_text(
            "uzpost_summary_line", lang, kg=uzpost.fmt_kg(uzpost.parcel_kg(items_data)),
            office=_escape_html(data.get("post_office_line") or get_text("uzpost_office_admin_picks", lang)))
    keto_block = get_text("keto_redeemed_line", lang, amount=f"{keto_redeem:,}".replace(",", " ")) if keto_redeem else ""
    address_note = data.get("address_note")
    note_block = f"\n📝 {_escape_html(address_note)}" if address_note else ""
    secondary_phone = data.get("secondary_phone")
    secondary_block = f"\n📞 {_escape_html(secondary_phone)}" if secondary_phone else ""

    # The buyer's own address is echoed back to them inside an HTML template:
    # an unescaped "&" broke the checkout screen for the person ordering.
    pickup_block = ""
    if delivery_method == "pickup":
        pickup_block = "\n" + get_text("pickup_instructions", lang,
            address=_escape_html(data.get("address") or ""),
            map_url=_escape_html_attr(data.get("pickup_map_url") or ""))
    text = get_text("order_summary", lang,
        phone=_escape_html(data["phone"]),
        secondary_block=secondary_block,
        address=_escape_html(data["address"]),
        pickup_block=pickup_block,
        note_block=note_block,
        payment=payment_label,
        delivery=delivery_label,
        items=items_text,
        delivery_fee_block=delivery_fee_block,
        keto_block=keto_block,
        total=f"{int(total):,}".replace(",", " "),
    )
    return text, total, items_data, keto_redeem


async def _render_confirmation(user_id: int, state: FSMContext, lang: str):
    """Shared by the callback and message entry points into the confirm
    screen. Returns (text, keyboard) or (None, None) if the cart emptied out
    from under the buyer."""
    data = await state.get_data()
    text, total, items_data, keto_redeem = await _build_order_summary(user_id, data, lang)
    if text is None:
        return None, None

    rows = [[InlineKeyboardButton(text=get_text("btn_confirm_order", lang), callback_data="order_confirm:yes")]]

    # AI ochgan karta (ai_sales.buyurtma_kartasi): to'lov alohida savol emas —
    # bitta tugma naqd <-> karta almashtiradi (egasi, 2026-10-16: "maksimal sodda").
    if data.get("ai_checkout") and not data.get("online_only"):
        to_card = data.get("payment_method") != "online"
        rows.insert(0, [InlineKeyboardButton(
            text=get_text("btn_ai_pay_card" if to_card else "btn_ai_pay_cash", lang),
            callback_data="ai_pay:online" if to_card else "ai_pay:cash")])

    # Keto-as-discount row — only rendered when the owner has switched
    # redemption on (off by default) and this buyer actually has a balance.
    # No DB reads happen here otherwise, so a disabled feature costs nothing.
    import gamification
    if await gamification.is_redemption_enabled(user_id):
        buyer = await get_user(user_id)
        keto_balance = int(buyer["keto_balance"]) if buyer else 0
        if keto_redeem > 0:
            rows.insert(0, [InlineKeyboardButton(
                text=get_text("btn_keto_redeem_clear", lang, amount=f"{keto_redeem:,}".replace(",", " ")),
                callback_data="keto_redeem:clear")])
        elif keto_balance > 0:
            rows.insert(0, [InlineKeyboardButton(
                text=get_text("btn_keto_redeem_start", lang, balance=f"{keto_balance:,}".replace(",", " ")),
                callback_data="keto_redeem:start",
            )])

    rows.append([InlineKeyboardButton(text=get_text("btn_add_more_before_order", lang), callback_data="order_confirm:add_more")])
    rows.append([InlineKeyboardButton(text=get_text("btn_cancel", lang), callback_data="cancel_order")])
    hold = await checkout_hold_line(user_id, lang)
    if hold:
        text = text.rstrip("\n") + "\n\n" + hold
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def _show_order_confirmation(callback: CallbackQuery, state: FSMContext, lang: str):
    """Review screen shown right before the order is placed — lets the
    buyer confirm, cancel, or go add more products first (cart stays live
    in the DB while they browse; re-entering this screen recomputes the
    total from whatever's in the cart at that moment)."""
    text, keyboard = await _render_confirmation(callback.from_user.id, state, lang)
    if text is None:
        await state.clear()
        await callback.message.edit_text(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML"
        )
        return
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "keto_redeem:start", CheckoutStates.confirming)
async def keto_redeem_start(callback: CallbackQuery, state: FSMContext):
    """One tap = use the Keto (owner, 2026-09-18: "bitta switch tugmasi
    bo'lsin va avtomatik o'zi narxni qayta hisoblasin"). As much of the
    balance as the order can take is applied and the total is redrawn; the
    same button then turns it back off."""
    import gamification

    lang = await get_user_language(callback.from_user.id)
    if not await gamification.is_redemption_enabled(callback.from_user.id):
        # Switched off by the admin between rendering the button and this tap.
        await callback.answer()
        await _show_order_confirmation(callback, state, lang)
        return

    buyer = await get_user(callback.from_user.id)
    balance = int(buyer["keto_balance"]) if buyer else 0
    data = await state.get_data()
    _, total, _, _ = await _build_order_summary(callback.from_user.id, {**data, "keto_redeem": 0}, lang)
    applied = max(0, min(balance, int(total)))
    if applied <= 0:
        await callback.answer(get_text("keto_redeem_none", lang), show_alert=True)
        return

    await state.update_data(keto_redeem=applied)
    await _show_order_confirmation(callback, state, lang)
    await callback.answer(get_text("keto_redeem_applied", lang,
                                   amount=f"{applied:,}".replace(",", " ")))
    await callback.answer()


@router.message(CheckoutStates.waiting_keto_amount, F.text)
async def keto_redeem_amount_entered(message: Message, state: FSMContext):
    """Left over from the old "type how many Keto" step (replaced by the
    one-tap switch, 2026-09-18): put anyone still in that state back on the
    confirm screen instead of leaving them typing into nothing."""
    lang = await get_user_language(message.from_user.id)
    await state.set_state(CheckoutStates.confirming)
    text, keyboard = await _render_confirmation(message.from_user.id, state, lang)
    if text is None:
        await state.clear()
        await message.answer(get_text("cart_empty", lang), reply_markup=main_menu_keyboard(lang), parse_mode="HTML")
        return
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "keto_redeem:cancel_input", CheckoutStates.waiting_keto_amount)
async def keto_redeem_cancel_input(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    await state.set_state(CheckoutStates.confirming)
    await _show_order_confirmation(callback, state, lang)
    await callback.answer()


@router.callback_query(F.data == "keto_redeem:clear", CheckoutStates.confirming)
async def keto_redeem_clear(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    await state.update_data(keto_redeem=0)
    await _show_order_confirmation(callback, state, lang)
    await callback.answer()


@router.callback_query(F.data.startswith("ai_pay:"), CheckoutStates.confirming)
async def ai_card_payment_switch(callback: CallbackQuery, state: FSMContext):
    """AI kartasidagi to'lov tugmasi: naqd <-> karta, karta qayta chiziladi."""
    data = await state.get_data()
    choice = callback.data.split(":", 1)[1]
    if data.get("ai_checkout") and not data.get("online_only") and choice in ("cash", "online"):
        await state.update_data(payment_method=choice)
    await _show_order_confirmation(callback, state, data.get("lang") or await get_user_language(callback.from_user.id))
    await callback.answer()


async def _tell_ai(bot, user, data: dict, event: str, **info) -> None:
    """AI sotuvchi ochgan kartaning taqdiri (ai_sales.checkout_event): AI
    savdosi hisobga tushadi va keyingi javobida mijoz nima qilganini biladi.
    Oddiy tugmali checkout da (ai_checkout yo'q) hech narsa qilmaydi."""
    if not data.get("ai_checkout"):
        return
    try:
        import ai_sales
        await ai_sales.checkout_event(bot, user, event, **info)
    except Exception:
        logging.getLogger(__name__).exception("AI checkout hook failed (%s)", event)


@router.callback_query(F.data == "order_confirm:yes", CheckoutStates.confirming)
async def order_confirm_yes(callback: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    # AI kartasida olib ketish sozlamasi o'chiq bo'lsa ham bo'ladi: manzili egasi
    # bergan mo'ljal va havola (ai_sales._pickup_place).
    if data.get("delivery_method") == "pickup" and not data.get("ai_checkout"):
        import pickup
        if not pickup.public_config(await get_pickup_settings())["enabled"]:
            await state.clear()
            await callback.message.edit_text(get_text("pickup_unavailable", data.get("lang", "uz")))
            await callback.answer(get_text("pickup_unavailable", data.get("lang", "uz")), show_alert=True)
            return
    await _create_and_process_order(callback, state, bot)


@router.callback_query(F.data == "order_confirm:add_more", CheckoutStates.confirming)
async def order_confirm_add_more(callback: CallbackQuery, state: FSMContext):
    """Let the buyer browse/add products without disturbing the in-flight
    checkout — state stays `confirming` so phone/address/delivery/payment
    already collected survive the trip. A follow-up message with a single
    "finish order" button is the buyer's way back, since it works no matter
    how deep they wander into categories/search/product detail."""
    from handlers.catalog import show_catalog

    lang = await get_user_language(callback.from_user.id)
    await show_catalog(callback)
    await callback.message.answer(
        get_text("add_more_before_order_hint", lang),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text("btn_finish_adding", lang), callback_data="order_confirm:review")],
        ]),
    )


@router.callback_query(F.data == "order_confirm:review", CheckoutStates.confirming)
async def order_confirm_review(callback: CallbackQuery, state: FSMContext):
    lang = await get_user_language(callback.from_user.id)
    await _show_order_confirmation(callback, state, lang)
    await callback.answer()


async def _create_and_process_order(callback: CallbackQuery, state: FSMContext, bot: Bot):
    """Create the order (cash) or defer creation until the cheque arrives
    (online). Called only from the confirm screen (order_confirm:yes).

    Why deferral matters for online: previously we created the DB row up
    front and asked for the cheque after. If the buyer never sent the
    cheque, the row sat in the DB as a half-real order. Now the row is only
    inserted once we actually have proof of payment — the FSM holds all the
    order details in the meantime, and stock is only reserved at cheque-
    arrival time (so two buyers competing for the last unit can't both
    "succeed" — whoever uploads the cheque first wins)."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    payment_method = data["payment_method"]
    if payment_method == "cash" and not cash_allowed(data.get("delivery_method")):
        # Oxirgi to'siq: pochta/Yandex buyurtmasi hech qachon «naqd» bo'lib tuzilmaydi.
        payment_method = "online"
        await state.update_data(payment_method="online")
        data["payment_method"] = "online"
    address = data["address"]

    text, total, items_data, keto_redeem = await _build_order_summary(callback.from_user.id, data, lang)
    if text is None:
        await state.clear()
        await callback.message.edit_text(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML"
        )
        return

    customer_name = callback.from_user.full_name or "—"
    delivery_method = data.get("delivery_method")
    address_note = data.get("address_note")
    secondary_phone = data.get("secondary_phone")

    if payment_method == "cash":
        # Cash → create the order now (atomic stock + Keto-balance reservation), notify sellers.
        try:
            order_id, low_stock = await create_order(
                user_id=callback.from_user.id,
                customer_name=customer_name,
                phone=data["phone"],
                address=address,
                items=items_data,
                total=total,
                payment_method=payment_method,
                latitude=data.get("latitude"),
                longitude=data.get("longitude"),
                delivery_method=delivery_method,
                address_note=address_note,
                secondary_phone=secondary_phone,
                keto_redeem=keto_redeem,
                pickup_map_url=data.get("pickup_map_url"),
                post_office=data.get("post_office_line"),
            )
        except InsufficientStockError as exc:
            await state.clear()
            await callback.message.edit_text(
                await stock_gone_text(exc, lang),
                reply_markup=main_menu_keyboard(lang),
                parse_mode="HTML",
            )
            await callback.answer()
            return
        except InsufficientKetoError:
            # Balance shifted between the confirm screen render and this tap
            # (e.g. two tabs). Drop the redemption and let them re-confirm
            # rather than silently charging the wrong total.
            await state.update_data(keto_redeem=0)
            await _show_order_confirmation(callback, state, lang)
            await callback.answer(get_text("keto_redeem_race", lang), show_alert=True)
            return

        if low_stock:
            await notify_low_stock(bot, low_stock)

        await state.clear()
        mystery_line = mystery_gift.order_line(goods_subtotal(items_data), lang)
        await callback.message.edit_text(
            text + "\n\n" + get_text("order_created", lang, order_id=order_id)
            + (("\n\n" + mystery_line) if mystery_line else ""),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML"
        )

        await _notify_sellers(bot, order_id, items_data, {
            "customer_name": customer_name,
            "phone": data["phone"],
            "secondary_phone": secondary_phone,
            "address": address,
            "address_note": address_note,
            "total": total,
            "latitude": data.get("latitude"),
            "longitude": data.get("longitude"),
            "user_id": callback.from_user.id,
            "username": callback.from_user.username,
            "delivery_method": delivery_method,
            "payment_method": "cash",
            "pickup_map_url": data.get("pickup_map_url"),
        }, lang)
        await send_order_thanks(bot, callback.from_user.id, order_id, delivery_method)
        await _tell_ai(bot, callback.from_user, data, "placed", order_id=order_id,
                       items=items_data, total=total, payment_method="cash")

    elif payment_method == "online":
        # Online → DON'T create the order yet. Stash everything we'll need in
        # FSM state and ask for the cheque. The row is inserted in
        # process_cheque_photo / process_cheque_document once we have proof.
        # The cart stays held while they pay (Savat broni) — a fresh hold, so
        # the products can't go back on sale between the transfer and the cheque.
        from database import extend_cart_hold
        await extend_cart_hold(callback.from_user.id)
        await state.set_state(CheckoutStates.waiting_cheque)
        await state.update_data(
            pending_items=items_data,
            pending_total=total,
            pending_customer_name=customer_name,
            pending_phone=data["phone"],
            pending_address=address,
            pending_address_note=address_note,
            pending_secondary_phone=secondary_phone,
            pending_delivery_method=delivery_method,
            pending_latitude=data.get("latitude"),
            pending_longitude=data.get("longitude"),
            pending_summary_text=text,
            pending_keto_redeem=keto_redeem,
            pending_pickup_map_url=data.get("pickup_map_url"),
            pending_post_office=data.get("post_office_line"),
        )
        # FSM dan tashqari nusxa: chek keyin oddiy chatga kelsa yoki holat yo'qolsa ham,
        # admin shundan buyurtma yaratadi; shu payt savat bo'shatilmaydi (2026-11-26).
        try:
            from database import save_pending_checkout
            snapshot = {k: v for k, v in (await state.get_data()).items() if k.startswith("pending_")}
            snapshot["lang"] = lang
            await save_pending_checkout(callback.from_user.id, snapshot)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("pending checkout not saved", exc_info=True)

        cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text("btn_cancel_checkout", lang),
                                   callback_data="checkout_cancel")],
        ])
        await callback.message.edit_text(
            text + "\n\n" + get_text(
                "send_payment_cheque", lang,
                total=f"{int(total):,}".replace(",", " "),
                card=PAYMENT_CARD_NUMBER,
                recipient=PAYMENT_RECIPIENT_NAME,
            ),
            reply_markup=cancel_kb,
            parse_mode="HTML",
        )

    await callback.answer()


async def _finalize_legacy_order(message: Message, state: FSMContext, bot: Bot,
                                  order_id: int, cheque_file_id: str,
                                  cheque_kind: str, lang: str) -> None:
    """Compat path for online orders inserted before the cheque-deferral
    change (FSM has only `order_id`, the row already exists with stock
    reserved). Just attach the cheque, notify, clear state."""
    order = await get_order(order_id)
    if not order:
        await state.clear()
        await message.answer(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML",
        )
        return

    await state.clear()
    await set_order_cheque(order_id, cheque_file_id, cheque_kind)
    await message.answer(
        get_text("cheque_received", lang, order_id=order_id),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML",
    )

    items = json.loads(order["items"]) if isinstance(order["items"], str) else order["items"]
    customer_name = order.get("customer_name") or message.from_user.full_name or "—"

    await _forward_cheque_to_admins(bot, order_id, customer_name, cheque_kind, cheque_file_id)
    await _notify_sellers(bot, order_id, items, {
        "customer_name": customer_name,
        "phone": order.get("phone", ""),
        "secondary_phone": order.get("secondary_phone"),
        "address": order.get("address", ""),
        "address_note": order.get("address_note"),
        "total": order["total"],
        "latitude": order.get("latitude"),
        "longitude": order.get("longitude"),
        "user_id": message.from_user.id,
        "username": message.from_user.username,
        "delivery_method": order.get("delivery_method"),
        "payment_method": "online",
    }, lang)


async def _finalize_online_order(message: Message, state: FSMContext, bot: Bot,
                                  cheque_file_id: str, cheque_kind: str) -> None:
    """Shared finalizer for online checkout: create the order row now (with
    stock reservation), attach the cheque, notify sellers, forward to admins.

    Returns silently on success. On stock-exhausted we tell the buyer the
    order can't be placed; on missing FSM data we drop back to the main menu.
    """
    data = await state.get_data()
    lang = data.get("lang", "uz")

    items_data = data.get("pending_items")
    if not items_data:
        # Backwards-compat: an in-flight order from before the deferral
        # change (or from a stale Mini App checkout) put only `order_id` in
        # the FSM and inserted the row up front. Attach the cheque to that
        # existing row instead of dropping the buyer's payment on the floor.
        legacy_order_id = data.get("order_id")
        if legacy_order_id:
            await _finalize_legacy_order(message, state, bot, int(legacy_order_id),
                                          cheque_file_id, cheque_kind, lang)
            return
        # No pending items, no legacy order — nothing we can do safely.
        await state.clear()
        await message.answer(
            get_text("cart_empty", lang),
            reply_markup=main_menu_keyboard(lang),
            parse_mode="HTML",
        )
        return

    customer_name = data.get("pending_customer_name") or message.from_user.full_name or "—"

    # Re-clamp the pledged Keto redemption against the *current* balance —
    # time may have passed between confirming and the cheque actually
    # arriving. Any shortfall is added back to the charged total rather than
    # silently handed out as an extra discount.
    total = data["pending_total"]
    keto_redeem = int(data.get("pending_keto_redeem") or 0)
    if keto_redeem > 0:
        buyer = await get_user(message.from_user.id)
        balance = int(buyer["keto_balance"]) if buyer else 0
        actual_redeem = min(keto_redeem, balance)
        if actual_redeem < keto_redeem:
            total += (keto_redeem - actual_redeem)
        keto_redeem = actual_redeem

    try:
        order_id, low_stock = await create_order(
            user_id=message.from_user.id,
            customer_name=customer_name,
            phone=data["pending_phone"],
            address=data["pending_address"],
            items=items_data,
            total=total,
            payment_method="online",
            latitude=data.get("pending_latitude"),
            longitude=data.get("pending_longitude"),
            delivery_method=data.get("pending_delivery_method"),
            address_note=data.get("pending_address_note"),
            secondary_phone=data.get("pending_secondary_phone"),
            keto_redeem=keto_redeem,
            pickup_map_url=data.get("pending_pickup_map_url"),
            post_office=data.get("pending_post_office"),
        )
    except InsufficientStockError as exc:
        await _paid_but_short(bot, message, state, data, exc, cheque_file_id, cheque_kind, total, lang)
        return
    except InsufficientKetoError:
        # Balance dropped again in the instant between the re-clamp above and
        # the transaction (vanishingly rare) — retry once with no redemption
        # at all rather than leave the buyer's paid-for order un-created.
        # (total/keto_redeem invariant: total already has keto_redeem
        # subtracted out, so adding it back yields the zero-redemption total.)
        total += keto_redeem
        keto_redeem = 0
        try:
            order_id, low_stock = await create_order(
                user_id=message.from_user.id,
                customer_name=customer_name,
                phone=data["pending_phone"],
                address=data["pending_address"],
                items=items_data,
                total=total,
                payment_method="online",
                latitude=data.get("pending_latitude"),
                longitude=data.get("pending_longitude"),
                delivery_method=data.get("pending_delivery_method"),
                address_note=data.get("pending_address_note"),
                secondary_phone=data.get("pending_secondary_phone"),
                keto_redeem=0,
                pickup_map_url=data.get("pending_pickup_map_url"),
                post_office=data.get("pending_post_office"),
            )
        except InsufficientStockError as exc:
            await _paid_but_short(bot, message, state, data, exc, cheque_file_id, cheque_kind, total, lang)
            return

    await state.clear()
    await set_order_cheque(order_id, cheque_file_id, cheque_kind)
    await _drop_pending_checkout(message.from_user.id)

    if low_stock:
        await notify_low_stock(bot, low_stock)

    await message.answer(
        get_text("cheque_received", lang, order_id=order_id),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML",
    )

    await _forward_cheque_to_admins(bot, order_id, customer_name, cheque_kind, cheque_file_id)

    await _notify_sellers(bot, order_id, items_data, {
        "customer_name": customer_name,
        "phone": data["pending_phone"],
        "secondary_phone": data.get("pending_secondary_phone"),
        "address": data["pending_address"],
        "address_note": data.get("pending_address_note"),
        "total": total,
        "latitude": data.get("pending_latitude"),
        "longitude": data.get("pending_longitude"),
        "user_id": message.from_user.id,
        "username": message.from_user.username,
        "delivery_method": data.get("pending_delivery_method"),
        "payment_method": "online",
        "pickup_map_url": data.get("pending_pickup_map_url"),
    }, lang)
    await send_order_thanks(bot, message.from_user.id, order_id,
                            data.get("pending_delivery_method"))
    await _tell_ai(bot, message.from_user, data, "placed", order_id=order_id,
                   items=items_data, total=total, payment_method="online")


async def _drop_pending_checkout(user_id: int) -> None:
    try:
        from database import clear_pending_checkout
        await clear_pending_checkout(user_id)
    except Exception:
        import logging
        logging.getLogger(__name__).warning("pending checkout not cleared for %s", user_id, exc_info=True)


async def create_order_from_pending(bot: Bot, user_id: int, cheque_file_id: str, cheque_kind: str) -> int | None:
    """Admin «📦 To'lov qadamidagi savatdan buyurtma yaratish» ni bosdi: chek
    chatga alohida kelgan (yoki checkout holati yo'qolgan), lekin to'lov
    qadamidagi nusxa bor — o'sha mahsulot, summa va manzil bilan karta buyurtmasi
    yaratiladi, chek biriktiriladi, adminlarga va sotuvchilarga odatdagidek
    boradi. None — nusxa yo'q. Ombor yetmasa InsufficientStockError ko'tariladi."""
    from database import get_pending_checkout
    pending = await get_pending_checkout(user_id)
    if not pending:
        return None
    data = pending["data"]
    items_data = data.get("pending_items") or []
    if not items_data:
        return None
    customer_name = data.get("pending_customer_name") or "—"
    total = data["pending_total"]
    order_id, low_stock = await create_order(
        user_id=user_id,
        customer_name=customer_name,
        phone=data.get("pending_phone") or "-",
        address=data.get("pending_address") or "-",
        items=items_data,
        total=total,
        payment_method="online",
        latitude=data.get("pending_latitude"),
        longitude=data.get("pending_longitude"),
        delivery_method=data.get("pending_delivery_method"),
        address_note=data.get("pending_address_note"),
        secondary_phone=data.get("pending_secondary_phone"),
        keto_redeem=0,
        pickup_map_url=data.get("pending_pickup_map_url"),
        post_office=data.get("pending_post_office"),
    )
    await set_order_cheque(order_id, cheque_file_id, cheque_kind)
    await _drop_pending_checkout(user_id)
    if low_stock:
        await notify_low_stock(bot, low_stock)
    await _forward_cheque_to_admins(bot, order_id, customer_name, cheque_kind, cheque_file_id)
    lang = data.get("lang") or "uz"
    await _notify_sellers(bot, order_id, items_data, {
        "customer_name": customer_name,
        "phone": data.get("pending_phone"),
        "secondary_phone": data.get("pending_secondary_phone"),
        "address": data.get("pending_address"),
        "address_note": data.get("pending_address_note"),
        "total": total,
        "latitude": data.get("pending_latitude"),
        "longitude": data.get("pending_longitude"),
        "user_id": user_id,
        "username": None,
        "delivery_method": data.get("pending_delivery_method"),
        "payment_method": "online",
        "pickup_map_url": data.get("pending_pickup_map_url"),
    }, lang)
    return order_id


@router.message(CheckoutStates.waiting_cheque, F.photo)
async def process_cheque_photo(message: Message, state: FSMContext):
    """A photo is not a cheque by itself (owner, 2026-11-06: "har qanday rasmni
    tolov rasmi deb qabul qilmasin") — ask first; the order is created only
    after «✅ Ha, to'lov cheki» (confirm_cheque)."""
    lang = (await state.get_data()).get("lang", "uz")
    await cheque_confirm.ask(message, state, "co", lang)


@router.message(CheckoutStates.waiting_cheque, F.document)
async def process_cheque_document(message: Message, state: FSMContext):
    """A file (PDF/screenshot) — asked about exactly like a photo."""
    lang = (await state.get_data()).get("lang", "uz")
    await cheque_confirm.ask(message, state, "co", lang)


@router.message(CheckoutStates.waiting_cheque)
async def process_cheque_invalid(message: Message, state: FSMContext):
    """Anything other than a photo or document while we're waiting on the
    cheque — remind the buyer what format we accept, and offer a cancel.
    Without this, a stray text message would silently fall through and the
    buyer would think the bot is stuck."""
    lang = (await state.get_data()).get("lang", "uz")
    await message.answer(
        get_text("cheque_must_be_photo_or_doc", lang),
        reply_markup=_cancel_checkout_kb(lang),
        parse_mode="HTML",
    )


def _cancel_checkout_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("btn_cancel_checkout", lang),
                               callback_data="checkout_cancel")],
    ])


@router.callback_query(F.data.startswith("chek:co:"), CheckoutStates.waiting_cheque)
async def confirm_cheque(callback: CallbackQuery, state: FSMContext, bot: Bot):
    """«✅ Ha, to'lov cheki» → the old flow: the order is created and the cheque
    attached. «❌ Yo'q» → the picture goes to the operators as an ordinary
    message and the order keeps waiting for its cheque."""
    parsed = cheque_confirm.parse(callback.data)
    lang = (await state.get_data()).get("lang", "uz")
    user = callback.from_user
    if parsed is None:
        await callback.answer()
        return
    if not cheque_confirm.begin(user.id):
        await callback.answer(get_text("cheque_confirm_busy", lang))
        return
    try:
        found = await cheque_confirm.take(state, parsed[2])
        if found is None:
            await callback.answer(get_text("cheque_confirm_expired", lang), show_alert=True)
            await cheque_confirm.close_question(callback)
            return
        await callback.answer()
        if parsed[1] == "ha":
            await cheque_confirm.close_question(callback, get_text("cheque_confirm_yes_done", lang))
            await _finalize_online_order(cheque_confirm.Buyer(bot, user), state, bot,
                                         found["file_id"], found["kind"])
            return
        await cheque_confirm.close_question(callback, get_text("cheque_confirm_no_done", lang))
        from handlers.support_relay import relay_media
        await relay_media(bot, user, found["kind"], found["file_id"], found.get("caption") or "")
        await bot.send_message(user.id, get_text("cheque_still_waiting", lang),
                               reply_markup=_cancel_checkout_kb(lang), parse_mode="HTML")
    finally:
        cheque_confirm.end(user.id)


@router.callback_query(F.data.startswith("chek:co:"))
async def stale_cheque_question(callback: CallbackQuery):
    """No cheque is awaited any more — the order was cancelled or already placed."""
    lang = await get_user_language(callback.from_user.id)
    await callback.answer(get_text("cheque_confirm_expired", lang), show_alert=True)
    await cheque_confirm.close_question(callback)


@router.callback_query(F.data == "checkout_cancel", CheckoutStates.waiting_cheque)
async def cancel_online_checkout(callback: CallbackQuery, state: FSMContext):
    """Buyer backed out before sending the cheque → drop the FSM state. No
    order was ever inserted, so there is nothing to roll back; the cart is
    preserved so they can try again."""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    await state.clear()
    await _drop_pending_checkout(callback.from_user.id)
    await _tell_ai(callback.bot, callback.from_user, data, "cancelled")
    await callback.message.edit_text(
        get_text("checkout_cancelled", lang),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML",
    )
    await callback.answer()


async def send_pending_cheque_prompt(bot: Bot, user_id: int, data: dict) -> None:
    """Card details, "send the cheque here" and the cancel button for an
    online checkout still waiting for its cheque (`data` is that FSM data).

    Sent when a Mini App buyer taps "Botga qaytib to'layman", and on /start
    mid-payment. Before 2026-10-11 the chat said nothing in either case, and
    /start silently dropped the pending order."""
    lang = await get_user_language(user_id)
    total = f"{int(data['pending_total']):,}".replace(",", " ")
    await bot.send_message(
        user_id,
        get_text("pending_cheque_reminder", lang) + "\n\n" + get_text(
            "send_payment_cheque", lang,
            total=total, card=PAYMENT_CARD_NUMBER, recipient=PAYMENT_RECIPIENT_NAME,
        ),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text("btn_cancel_checkout", lang),
                                   callback_data="checkout_cancel")],
        ]),
        parse_mode="HTML",
    )


async def _paid_but_short(bot: Bot, message: Message, state: FSMContext, data: dict,
                          exc: "InsufficientStockError", cheque_file_id: str, cheque_kind: str,
                          total: float, lang: str) -> None:
    """The buyer paid by card and sent the cheque, but stock ran short before
    the order could be made. Rare since carts hold their products (Savat
    broni) — e.g. an admin cut the stock by hand — but the money must never
    vanish silently: the cheque goes to every admin with who / what / how
    much, and the buyer is told an admin will contact them."""
    import html
    import logging
    await state.clear()
    await message.answer(
        await stock_gone_text(exc, lang) + "\n\n" + get_text("paid_stock_gone_note", lang),
        reply_markup=main_menu_keyboard(lang),
        parse_mode="HTML",
    )
    try:
        p = await get_product(exc.product_id)
    except Exception:
        p = None
    name = data.get("pending_customer_name") or message.from_user.full_name or "—"
    phone = str(data.get("pending_phone") or "—")
    contact = buyer_contact_link(message.from_user.id, message.from_user.username, name)
    amount = f"{int(total or 0):,}".replace(",", " ")
    product = (p or {}).get("name") or str(exc.product_id)
    caption = "\n".join([
        "⚠️ <b>To'langan, lekin buyurtma tuzilmadi</b>",
        "",
        f"👤 {html.escape(name, quote=False)} · {html.escape(phone, quote=False)}",
        f"💬 {contact}",
        f"💰 {amount} so'm — chek ilovada",
        f"❌ Yetmadi: {html.escape(product, quote=False)} — "
        f"so'raldi {float(exc.requested):g}, bor {float(exc.available or 0):g}",
        "",
        "Mijoz bilan bog'laning: pulni qaytaring yoki boshqa mahsulot taklif qiling.",
    ])[:1024]
    for admin_id in ADMIN_IDS:
        try:
            if cheque_kind == "photo":
                await bot.send_photo(admin_id, cheque_file_id, caption=caption, parse_mode="HTML")
            else:
                await bot.send_document(admin_id, cheque_file_id, caption=caption, parse_mode="HTML")
        except Exception as err:
            logging.getLogger(__name__).warning("paid-but-short alert to %s failed: %s", admin_id, err)


async def _forward_cheque_to_admins(bot: Bot, order_id: int, customer_name: str,
                                     kind: str, file_id: str, skip=frozenset(),
                                     reply_markup=None) -> None:
    """Forward a payment cheque (photo or document) to every admin in parallel.
    `skip` holds admins who already got it (the Mini App upload fallback).
    `reply_markup` — the AI card order's "✅ To'lov tasdiqlandi" button."""
    import asyncio
    import logging
    logger = logging.getLogger(__name__)

    async def _send(admin_id: int) -> None:
        try:
            admin_lang = await get_user_language(admin_id)
            caption = get_text("cheque_from_customer", admin_lang,
                               order_id=order_id, name=customer_name)
            if kind == "photo":
                await bot.send_photo(chat_id=admin_id, photo=file_id,
                                     caption=caption, parse_mode="HTML", reply_markup=reply_markup)
            else:
                await bot.send_document(chat_id=admin_id, document=file_id,
                                        caption=caption, parse_mode="HTML", reply_markup=reply_markup)
        except Exception as exc:
            logger.warning("Cheque forward to admin %s failed: %s", admin_id, exc)

    await asyncio.gather(*(_send(aid) for aid in ADMIN_IDS if aid not in skip),
                         return_exceptions=True)


async def notify_low_stock(bot: Bot, low_stock: list[dict]) -> None:
    """A checkout just pushed products past the stock limit — run the stock
    watcher right away so admins hear about it within seconds. The watcher
    (stock_alerts.py) is the single place alerts come from: it also covers
    stock changes outside checkout and never repeats an alert for a product
    that is still at the same level."""
    if not low_stock:
        return
    import stock_alerts
    try:
        await stock_alerts.check_now(bot)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Immediate stock check failed")


async def _notify_sellers(bot: Bot, order_id: int, items: list, data: dict, lang: str):
    """Notify admins (who act as sellers) about a new order"""
    # Read back what the buyer actually spent in Keto — see the note below.
    saved_order = await get_order(order_id)
    keto_used = int((saved_order or {}).get("keto_redeemed") or 0)
    # 🧭 Qayerdan (owner, 2026-11-17): bot / sayt / ilova, AI, Instagram, reklama…
    # Stored once on the order (order_origin.py), shown under the card's title.
    import order_origin
    origin = await order_origin.record(order_id, data.get("user_id"), data.get("placed") or "bot")
    contact = buyer_contact_link(
        data.get("user_id"),
        data.get("username"),
        data.get("customer_name"),
    )
    import asyncio
    import logging
    from keyboards import seller_order_keyboard
    logger = logging.getLogger(__name__)
    import order_groups
    await order_groups.refresh()

    async def _push_one(admin_id: int, buttons: bool = True) -> None:
        admin_lang = await get_user_language(admin_id)
        saved_total = 0
        import promotions

        def row_of(item: dict) -> str:
            nonlocal saved_total
            if item.get("is_bonus"):
                # Free aksiya line — no price to show, and it has to stand out
                # so whoever packs the order actually puts the gift in the box.
                return (f"🎁 <b>BONUS:</b> {promotions.bonus_label(item, admin_lang)} — "
                        f"{promotions.bonus_price_html(item, admin_lang)}")
            unit = get_display_unit(item['unit'], admin_lang)
            new_p = f"{int(item['price']):,}".replace(",", " ")
            op = item.get("original_price")
            dp = item.get("discount_percent")
            if dp and op and op > item["price"]:
                # Show old → new with the badge so the seller sees the discount.
                old_p = f"{int(op):,}".replace(",", " ")
                price_part = f"<s>{old_p}</s> {new_p} 🔥-{dp}%"
                saved_total += (op - item["price"]) * item["quantity"]
            else:
                price_part = new_p
            return (f"{_escape_html(item['name'])} — {_fmt_qty(item['quantity'])} "
                    f"{unit} × {price_part}")
        # Raqamlangan, kategoriyaga ajratilgan (egasi, 2026-12-18) — order_groups.py.
        import order_groups
        items_text = "".join(line + "\n" for line in order_groups.render(items, admin_lang, row_of))
        saved_block = ""
        if saved_total > 0:
            saved_block = get_text("new_order_discount_total", admin_lang,
                                   amount=f"{int(saved_total):,}".replace(",", " "))
        # Everything below is typed by the buyer and lands inside an
        # HTML-parsed template. Unescaped, a single "&" in an address made
        # Telegram reject the message, and the except-block below wrote that
        # off as "the admin blocked us" — so the order arrived and no seller
        # was ever told about it.
        note = data.get("address_note")
        note_block = f"\n📝 {_escape_html(note)}" if note else ""
        # The street + a Yandex Maps link in place of raw coordinates — from
        # the saved row, since not every flow that reaches here carries them.
        import order_admin_feed
        address_html = order_admin_feed.address_html(saved_order or data, admin_lang) or "—"
        sec = data.get("secondary_phone")
        secondary_block = f"\n📞 {_escape_html(sec)}" if sec else ""
        if data.get("delivery_method") == uzpost.METHOD:
            # What the buyer actually paid for the parcel, and where it goes.
            delivery_fee = charged_delivery_fee(data.get("total"), keto_used, items)
            delivery_fee_block = delivery_fee_text(uzpost.METHOD, delivery_fee, admin_lang)
            office = (saved_order or {}).get("post_office") or data.get("post_office_line") \
                or uzpost.index_in_text(data.get("address"))
            delivery_fee_block += get_text("uzpost_admin_line", admin_lang,
                                           kg=uzpost.fmt_kg(uzpost.parcel_kg(items)),
                                           office=_escape_html(office or get_text("uzpost_office_admin_picks", admin_lang)))
        else:
            joined_with = (saved_order or {}).get("delivery_joined_with")
            delivery_fee = 0 if joined_with else delivery_fee_for(
                data.get("delivery_method"), goods_subtotal(items),
                lat=data.get("latitude"), lng=data.get("longitude"), address=data.get("address"))
            delivery_fee_block = delivery_fee_text(data.get("delivery_method"), delivery_fee, admin_lang,
                                                   data.get("latitude"), data.get("longitude"),
                                                   data.get("address"))
            if joined_with:
                import joint_delivery
                delivery_fee_block += "\n" + joint_delivery.ADMIN_NOTE.format(id=joined_with)
            elif data.get("delivery_method") == "self":
                import courier_zone
                extra = courier_zone.extra_fee(data.get("latitude"), data.get("longitude"))
                line = courier_zone.breakdown_text(delivery_fee - extra, data.get("latitude"),
                                                   data.get("longitude"), admin_lang)
                if line:
                    delivery_fee_block += "\n" + line
        try:
            text = get_text("new_order_notification", admin_lang,
                order_id=order_id,
                name=_escape_html(data["customer_name"]),
                history_block=await order_history_block(data.get("user_id"), order_id, admin_lang),
                phone=_escape_html(data["phone"]),
                secondary_block=secondary_block,
                contact=contact,          # already-escaped markup — buyer_contact_link
                address=address_html,          # already escaped — order_admin_feed
                note_block=note_block,
                delivery=get_delivery_method_name(data.get("delivery_method"), admin_lang),
                payment_block=payment_status_block(data.get("payment_method"), data.get("status"), admin_lang,
                                                   data.get("address_note"), data.get("cheque_file_id")),
                items=items_text,
                delivery_fee_block=delivery_fee_block,
                total=f"{int(data['total']):,}".replace(",", " "),
                saved_block=saved_block,
            )
            text = order_origin.with_line(text, order_origin.line(origin, admin_lang))
            note = mystery_gift.admin_note(goods_subtotal(items), admin_lang)
            if note:
                text += "\n" + note
            if data.get("delivery_method") == "pickup":
                text += "\n" + get_text("pickup_instructions", admin_lang,
                    address=_escape_html(data.get("address") or ""),
                    map_url=_escape_html_attr(data.get("pickup_map_url") or ""))
            # The total above is already net of any Keto the buyer spent, so
            # without saying so the payment reads as short. Taken from the
            # order row rather than the caller's dict: three different flows
            # reach this notifier and only one of them carries the amount.
            if keto_used:
                text += "\n" + get_text(
                    "admin_order_keto_line", admin_lang,
                    amount=f"{keto_used:,}".replace(",", " "),
                    full=f"{int(data['total']) + keto_used:,}".replace(",", " "),
                )
            card = await bot.send_message(
                chat_id=admin_id,
                text=text,
                # An order watcher (config.ORDER_WATCHER_IDS) is not an admin:
                # the status buttons would do nothing for them, so none.
                reply_markup=seller_order_keyboard(
                    admin_lang, order_id, "pending",
                    buyer_username=data.get("username"),
                    is_admin=True,
                ) if buttons else None,
                parse_mode="HTML",
                # The pin follows as its own message; a map preview of the
                # 🗺 link on top of it would just push the card off screen.
                disable_web_page_preview=True,
            )
            # Holat o'zgarsa shu kartochka tahrirlanadi (order_admin_feed, 2026-11-13).
            import order_admin_feed
            await order_admin_feed.remember_card(order_id, admin_id, card)
            # 📌 Tasdiqlanguncha adminning chatida pin (owner, 2026-11-11) —
            # order_pins.status_changed tasdiqlanishi bilan olib tashlaydi.
            if buttons:
                import order_pins
                await order_pins.pin(bot, order_id, admin_id, card.message_id)
            # Send location pin right after the order text so they group together
            if data.get("latitude") and data.get("longitude"):
                await bot.send_location(
                    chat_id=admin_id,
                    latitude=data["latitude"],
                    longitude=data["longitude"],
                )
        except Exception as exc:
            # Bot blocked / chat never started → expected. Anything else worth seeing.
            logger.warning("New-order notification to admin %s failed: %s", admin_id, exc)

    import roles
    managers = [u for u in roles.staff_with("orders")]          # «Buyurtmalar» roli — tugmalari bilan
    watchers = [w for w in dict.fromkeys([*ORDER_WATCHER_IDS, *roles.staff_with("courier")])
                if w not in ADMIN_IDS and w not in managers]
    await asyncio.gather(*(_push_one(aid) for aid in [*ADMIN_IDS, *managers]),
                         *(_push_one(w, buttons=False) for w in watchers),
                         return_exceptions=True)
