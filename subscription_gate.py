"""
Channel-subscription gate — owner request 2026-07-27: to use the bot at
all, a buyer must first be subscribed to the KETO Shop channel. Polite,
one-screen nudge: join button + a "✅ Tekshirish" button that re-checks.

Registered as an outer middleware (see bot.py) so it runs before every
handler — admins are exempt, and the gate's own Check button is always
let through so it can do its own (uncached) re-check.

Membership status is cached in-process (not persisted) with a short TTL:
losing the cache on redeploy just costs one extra Bot API call per active
user, which is fine at this bot's scale. Every check fails OPEN — if the
Bot API call errors (e.g. the bot isn't an admin in the channel, or the
channel ID is wrong), users are let through rather than locked out, since
a config mistake here must never take down the whole bot.
"""
import logging
import time

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS, OPERATOR_IDS, STAFF_SECTIONS, REQUIRED_CHANNEL_ID, REQUIRED_CHANNEL_USERNAME

logger = logging.getLogger(__name__)

CHECK_CALLBACK = "check_subscription"
CACHE_TTL = 3600  # 1 hour — see module docstring
_SUBSCRIBED_STATUSES = {"member", "administrator", "creator"}

_cache: dict[int, tuple[bool, float]] = {}

# A not-yet-subscribed user's very first /start never reaches handlers/
# start.py — this middleware returns before the router sees it — so a
# deep-link payload (/start ref<id>, or a blogger's /start <bloger nomi>)
# would otherwise be lost the moment someone shares their link with a new
# user who isn't already in the channel (the common case — and for a blogger
# link it is the ONLY case). Stash it here and replay it once they confirm
# subscription (see CHECK_CALLBACK branch below).
# In-process only, same durability tradeoff as the membership _cache above.
_pending_start_payload: dict[int, str] = {}


async def _is_subscribed(bot, user_id: int, force: bool = False) -> bool:
    now = time.monotonic()
    if not force:
        cached = _cache.get(user_id)
        if cached and now - cached[1] < CACHE_TTL:
            return cached[0]
    try:
        member = await bot.get_chat_member(REQUIRED_CHANNEL_ID, user_id)
        subscribed = member.status in _SUBSCRIBED_STATUSES
    except Exception:
        logger.warning("Could not verify channel membership for user %s — failing open", user_id, exc_info=True)
        subscribed = True
    _cache[user_id] = (subscribed, now)
    return subscribed


_site_recheck_at: dict[int, float] = {}
SITE_RECHECK = 5   # s — the site's join screen polls; a "not yet" is re-asked this often


async def is_subscribed_for_site(bot, user_id: int) -> bool:
    """The Mini App's channel check (webapp_server.site_gate, owner
    2026-11-08). Shares the bot's cache, but a "not yet" is asked again every
    few seconds: the site's entry screen waits while the buyer goes to join.
    Fails open like the bot's."""
    now = time.monotonic()
    cached = _cache.get(user_id)
    if cached and not cached[0]:
        if now - _site_recheck_at.get(user_id, 0) < SITE_RECHECK:
            return False
        subscribed = await _is_subscribed(bot, user_id, force=True)
    else:
        subscribed = await _is_subscribed(bot, user_id)
    if not subscribed:
        _site_recheck_at[user_id] = now
    return subscribed


async def _awaiting_cheque(data: dict) -> bool:
    """True while the user owes the bot a payment cheque for an order they
    already placed (CheckoutStates.waiting_cheque) — never block that."""
    state = data.get("state")
    if state is None:
        return False
    from handlers.cart import CheckoutStates
    try:
        return await state.get_state() == CheckoutStates.waiting_cheque.state
    except Exception:
        logger.warning("Could not read FSM state in the subscription gate", exc_info=True)
        return False


def _gate_text(lang: str) -> str:
    if lang == "ru":
        return (
            "🌿 <b>Добро пожаловать в Ketoshop!</b>\n\n"
            "Чтобы пользоваться ботом, пожалуйста, подпишитесь на наш канал "
            "<b>KETO Shop</b> — там полезные советы, скидки и новинки первыми. 💚\n\n"
            "После подписки нажмите кнопку <b>✅ Проверить</b> ниже."
        )
    return (
        "🌿 <b>Ketoshopga xush kelibsiz!</b>\n\n"
        "Botdan foydalanishdan oldin, iltimos, bizning <b>KETO Shop</b> "
        "kanalimizga obuna bo'ling — u yerda foydali maslahatlar, chegirmalar "
        "va yangiliklardan birinchi bo'lib xabardor bo'lasiz. 💚\n\n"
        "Obuna bo'lgach, pastdagi <b>✅ Tekshirish</b> tugmasini bosing."
    )


def _is_privacy_request(event) -> bool:
    """/malumotlarim va uning tugmalari (customer_portrait.py): saqlangan
    ma'lumotni ko'rish va o'chirish obunasiz ham ishlaydi — Mini App dagi
    Yordamchi obunasiz odam bilan ham gaplashadi."""
    if isinstance(event, Message):
        command = (event.text or "").strip().split(maxsplit=1)[0:1]
        return bool(command) and command[0].split("@")[0].lower() == "/malumotlarim"
    if isinstance(event, CallbackQuery):
        return (event.data or "").startswith("mydata:")
    return False


def _gate_keyboard(lang: str) -> InlineKeyboardMarkup:
    join_text = "📢 Kanalga o'tish" if lang != "ru" else "📢 Перейти в канал"
    check_text = "✅ Tekshirish" if lang != "ru" else "✅ Проверить"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=join_text, url=f"https://t.me/{REQUIRED_CHANNEL_USERNAME}")],
        [InlineKeyboardButton(text=check_text, callback_data=CHECK_CALLBACK)],
    ])


def _not_yet_text(lang: str) -> str:
    return ("😔 Hali obuna bo'lmagansiz. Kanalga qo'shilib, qayta urinib ko'ring."
            if lang != "ru" else "😔 Вы ещё не подписаны. Присоединитесь к каналу и попробуйте снова.")


def _confirmed_text(lang: str) -> str:
    return ("✅ Rahmat! Obuna tasdiqlandi — botdan bemalol foydalanishingiz mumkin."
            if lang != "ru" else "✅ Спасибо! Подписка подтверждена — теперь можно пользоваться ботом.")


def _continue_keyboard(lang: str) -> InlineKeyboardMarkup:
    text = "▶️ Davom etish" if lang != "ru" else "▶️ Продолжить"
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, callback_data="main_menu")]])


class SubscriptionGateMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: TelegramObject, data: dict):
        user = getattr(event, "from_user", None)
        # Call Centre operatorlari ham xodim: /callcentre ga kanalsiz kirsin.
        if user is None or user.id in ADMIN_IDS or user.id in OPERATOR_IDS or user.id in STAFF_SECTIONS:
            return await handler(event, data)
        # The gate is about using the bot one-on-one. In a group the bot also
        # sees every member's message (link_guard.py) — nagging each of them
        # there about the channel would spam the whole group.
        if isinstance(event, Message) and event.chat.type != "private":
            return await handler(event, data)
        if _is_privacy_request(event):
            return await handler(event, data)
        # 📱 Android app login (app_auth.py): confirming who you are is not
        # shopping — the app's own requests still meet the channel gate.
        import app_auth
        if app_auth.is_app_login_event(event):
            return await handler(event, data)

        bot = data["bot"]
        # Best-effort language hint before any DB record exists — Telegram's
        # own client-reported language code, not the bot's saved preference.
        lang = "ru" if (user.language_code or "").startswith("ru") else "uz"

        if isinstance(event, CallbackQuery) and event.data == CHECK_CALLBACK:
            if await _is_subscribed(bot, user.id, force=True):
                # Replay a /start this user fired *before* subscribing, which
                # this middleware blocked outright (handlers/start.py never
                # ran, so they have no users row yet and any referral
                # payload was never processed) — see _pending_start_payload.
                product_id = None
                shop_code = None
                is_new = False
                try:
                    import referral_contest
                    import bloggers
                    import ad_sources
                    import product_card
                    from handlers.start import ensure_registered, is_site_payload, remember_site_return

                    payload = _pending_start_payload.pop(user.id, None)
                    referrer_id = referral_contest.parse_ref_payload(payload)
                    # ?start=sayt — sent here by the site's entry screen.
                    site_return = is_site_payload(payload)
                    if site_return:
                        remember_site_return(user.id)
                    ad_source = ad_sources.parse_payload(payload)
                    product_id = product_card.parse_product_payload(payload)
                    # ?start=<kod> — a tracked ad link, already counted when the
                    # gate first stopped them; now it only brings the shop button.
                    if not (site_return or referrer_id or ad_source or product_id is not None):
                        import shop_links
                        shop_code = await shop_links.code_for_start(payload)
                    blogger_code = None if (site_return or shop_code) else bloggers.parse_payload(payload)
                    is_new = await ensure_registered(bot, user, referrer_id, blogger_code, ad_source)
                except Exception:
                    logger.warning("Deferred registration failed for user %s", user.id, exc_info=True)
                try:
                    if is_new:
                        # A brand-new user picks a language next, exactly as
                        # on a plain /start — that tap is what brings the
                        # welcome, the 100 Keto gift and the how-to-order
                        # video in their language (handlers/start.set_language).
                        # «Davom etish» straight to the menu used to skip all three.
                        from keyboards import language_keyboard
                        from locales import get_text
                        await event.message.edit_text(
                            f"{_confirmed_text(lang)}\n\n{get_text('choose_language', 'uz')}",
                            reply_markup=language_keyboard())
                    else:
                        await event.message.edit_text(_confirmed_text(lang), reply_markup=_continue_keyboard(lang))
                except Exception:
                    pass
                await event.answer()
                if shop_code:
                    from handlers.start import send_open_shop
                    if not is_new:
                        import database
                        lang = await database.get_user_language(user.id)
                    await send_open_shop(bot, user.id, lang)
                # They came from the channel's «Kun mahsuloti» post and were
                # stopped here to subscribe first — now show them the product
                # they actually tapped, not an empty menu.
                if product_id is not None:
                    try:
                        import database
                        import product_card
                        await product_card.open_from_link(
                            bot, user.id, product_id,
                            await database.get_user_language(user.id))
                    except Exception:
                        logger.warning("Deferred product link failed for user %s", user.id, exc_info=True)
            else:
                await event.answer(_not_yet_text(lang), show_alert=True)
            return

        if not await _is_subscribed(bot, user.id):
            # The Mini App isn't gated, so an unsubscribed buyer can place an
            # online order there and then send the cheque in the chat — which
            # this gate used to swallow with the channel nag (2026-10-11).
            if await _awaiting_cheque(data):
                return await handler(event, data)
            if isinstance(event, Message) and (event.text or "").startswith("/start"):
                parts = event.text.split(maxsplit=1)
                if len(parts) > 1:
                    _pending_start_payload[user.id] = parts[1].strip()
                    # A tracked ad link (?start=kepak) is counted now — whether
                    # or not they go on to join the channel.
                    import shop_links
                    await shop_links.note_start(user.id, parts[1].strip())
            if isinstance(event, CallbackQuery):
                await event.answer()
                try:
                    await event.message.edit_text(_gate_text(lang), reply_markup=_gate_keyboard(lang), parse_mode="HTML")
                    return
                except Exception:
                    pass  # message not editable (e.g. it's a photo) — fall through to a fresh message
            chat_id = event.chat.id if isinstance(event, Message) else event.from_user.id
            try:
                await bot.send_message(chat_id, _gate_text(lang), reply_markup=_gate_keyboard(lang), parse_mode="HTML")
            except Exception:
                logger.warning("Could not send subscription gate to %s", chat_id, exc_info=True)
            return

        return await handler(event, data)
