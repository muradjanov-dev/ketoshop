"""
Start, language selection, main menu, and help handlers
"""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart, CommandObject, Command
from aiogram.fsm.context import FSMContext

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from database import (
    create_user, get_user_language, update_user_language, get_user, is_user_banned,
    mark_kabinetim_intro_seen, was_menu_keyboard_sent, mark_menu_keyboard_sent,
)
from locales import get_text
from keyboards import (
    language_keyboard, main_menu_keyboard, back_to_menu_keyboard,
    persistent_menu_keyboard,
)
from config import ADMIN_IDS, SUPPORT_USERNAME
import logging
import onboarding_video

_LANG_LABELS = {
    "uz": "🇺🇿 O'zbek (Lotin)", "uz_cyr": "🇺🇿 Ўзбек (Кирилл)", "ru": "🇷🇺 Русский",
}

router = Router()


async def _welcome(lang: str) -> str:
    """Welcome text + the 10% bot-order reminder while it is on (bot_discount.py)."""
    import bot_discount
    return get_text("welcome", lang) + await bot_discount.footer(lang)


# Every localized label of the two persistent-keyboard buttons. Pressing one
# arrives as an ordinary text message, so the handlers below have to recognise
# the button by its text in whichever language the user picked.
_MENU_BTN_TEXTS = {get_text("btn_kb_menu", lg) for lg in ("uz", "uz_cyr", "ru")}
_CART_BTN_TEXTS = {get_text("btn_kb_cart", lg) for lg in ("uz", "uz_cyr", "ru")}


def _is_private_chat(message: Message) -> bool:
    return message.chat.type == "private"


async def ensure_menu_keyboard(bot, user_id: int, lang: str) -> None:
    """Put the persistent 🏠/🛒 keyboard under this user's input box, once.

    Telegram keeps a reply keyboard until it's replaced, so this only needs to
    happen a single time per chat — users.menu_keyboard_sent records that it
    did. Best-effort: a failure here must never derail /start."""
    try:
        if await was_menu_keyboard_sent(user_id):
            return
        await bot.send_message(
            user_id,
            get_text("persistent_kb_hint", lang),
            reply_markup=persistent_menu_keyboard(lang),
            parse_mode="HTML",
        )
        await mark_menu_keyboard_sent(user_id)
    except Exception:
        pass


@router.message(F.text.in_(_MENU_BTN_TEXTS))
async def menu_button_pressed(message: Message, state: FSMContext):
    """🏠 Bosh menyu — the way home from anywhere, including out of a stuck
    "waiting for X" flow (same escape-hatch behaviour as the inline
    main_menu button, which is why this clears the FSM too)."""
    if not _is_private_chat(message):
        return
    await state.clear()
    lang = await get_user_language(message.from_user.id)
    await message.answer(
        await _welcome(lang),
        reply_markup=main_menu_keyboard(lang, is_admin=message.from_user.id in ADMIN_IDS),
        parse_mode="HTML",
    )


@router.message(F.text.in_(_CART_BTN_TEXTS))
async def cart_button_pressed(message: Message, state: FSMContext):
    """🛒 Savat — jumps straight to the cart from any screen."""
    if not _is_private_chat(message):
        return
    await state.clear()
    from handlers.cart import render_cart_message
    lang = await get_user_language(message.from_user.id)
    await render_cart_message(message, lang)


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext):
    """/menu — the same landing spot as /start, minus the language prompt.
    Registered in the bot's command list so typing "/" offers it."""
    if not _is_private_chat(message):
        return
    await state.clear()
    lang = await get_user_language(message.from_user.id)
    await ensure_menu_keyboard(message.bot, message.from_user.id, lang)
    await message.answer(
        await _welcome(lang),
        reply_markup=main_menu_keyboard(lang, is_admin=message.from_user.id in ADMIN_IDS),
        parse_mode="HTML",
    )



@router.message(Command("kabinet"))
async def cmd_kabinet(message: Message, state: FSMContext):
    """Typed shortcut into Kabinetim — same screen as the menu button, minus
    the one-time intro (which only makes sense on a first visit)."""
    await state.clear()
    user_id = message.from_user.id
    lang = await get_user_language(user_id)
    user = await get_user(user_id)
    if not user:
        await ensure_registered(message.bot, message.from_user)
        user = await get_user(user_id)
    text, keyboard = await build_kabinetim_view(message.bot, user_id, lang, user or {})
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.message(Command("yordam"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    lang = await get_user_language(message.from_user.id)
    await message.answer(
        get_text("help_text", lang, support_username=SUPPORT_USERNAME),
        reply_markup=build_help_keyboard(lang, video=await onboarding_video.has_videos()),
        parse_mode="HTML",
    )


async def _remind_pending_cheque(message: Message, state: FSMContext) -> None:
    """/start in the middle of paying for an online order (state_guard.py
    keeps that state) — put the card details and the cancel button back in
    front of the buyer so the cheque they send next lands on the order."""
    if not _is_private_chat(message):
        return
    data = await state.get_data()
    if not data.get("pending_items"):
        return
    from handlers.cart import send_pending_cheque_prompt
    try:
        await send_pending_cheque_prompt(message.bot, message.from_user.id, data)
    except Exception:
        import logging
        logging.getLogger(__name__).warning(
            "Pending-cheque reminder to %s failed", message.from_user.id, exc_info=True)


@router.message(CommandStart(deep_link=True))
async def cmd_start_deep_link(message: Message, command: CommandObject, state: FSMContext):
    """A /start carrying a payload — the channel's daily product link
    (?start=prod_<id>, see product_card.py), a Facebook/Instagram ad link
    (?start=fb_<reklama>, see ad_sources.py), a blogger's personal link
    (?start=<bloger nomi>, see bloggers.py) or the older Keto musobaqasi
    share link (?start=ref<user_id>). The shapes can't collide: the ad and
    product prefixes are reserved, and bloggers.parse_payload refuses both
    those and anything that looks like 'ref<digits>'."""
    import referral_contest
    import bloggers
    import ad_sources
    import product_card
    import recipe_channel
    import person_folder
    # ?start=igu<kod> — Instagram Direct'dagi shaxsiy havola: Telegram va Instagram
    # papkalari bog'lanadi (person_folder.py), keyin oddiy START.
    # ?start=oylik_savat — kanaldagi Oylik savat posti tugmasi (oylik_kanal.py): oddiy START,
    # keyin oylik savat kartasi.
    # ?start=wpush_<id> — brauzerdagi bildirishnoma sahifasidan tasdiqlash (web_push.py).
    if (command.args or "").startswith("wpush_") and _is_private_chat(message):
        import web_push
        await web_push.start_link(message, command.args[len("wpush_"):][:40])
        return
    if command.args == "oylik_savat":
        await _handle_start(message, None, None, None)
        if _is_private_chat(message):
            import oylik_savat
            lang = await get_user_language(message.from_user.id) or "uz"
            try:
                await oylik_savat.send_card(message.bot, message.from_user.id, lang)
            except Exception:
                logging.getLogger(__name__).warning("oylik savat card from channel failed", exc_info=True)
        await _remind_pending_cheque(message, state)
        return
    if person_folder.parse_payload(command.args):
        if _is_private_chat(message):
            await person_folder.link_from_start(message.from_user.id, command.args)
        await _handle_start(message, None, None, None)
        await _remind_pending_cheque(message, state)
        return
    referrer_id = referral_contest.parse_ref_payload(command.args)
    # ?start=retsept[_<slug>] — the channel's recipe link (recipe_channel.py)
    recipe_link = recipe_channel.parse_payload(command.args)
    # ?start=sayt — the site's entry screen sent them to press START.
    site_return = is_site_payload(command.args)
    ad_source = ad_sources.parse_payload(command.args)
    product_id = product_card.parse_product_payload(command.args)
    # ?start=<kod> — a tracked ad link (shop_links.py, /sayt_havola): counted
    # here, answered with «🛍 Do'konni ochish». Only when no other reader
    # claims the payload, and never read as a blogger's code.
    shop_code = None
    if _is_private_chat(message) and not (recipe_link or site_return or referrer_id
                                          or ad_source or product_id is not None):
        import shop_links
        shop_code = await shop_links.note_start(message.from_user.id, command.args)
    blogger_code = None if (recipe_link or site_return or shop_code) else bloggers.parse_payload(command.args)
    await _handle_start(message, referrer_id, blogger_code, ad_source,
                        product_id=product_id, recipe_link=recipe_link,
                        site_return=site_return, shop_code=shop_code)
    await _remind_pending_cheque(message, state)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    """Handle /start — show language selection"""
    await _handle_start(message, None)
    await _remind_pending_cheque(message, state)


async def _handle_start(message: Message, referrer_id: int | None,
                        blogger_code: str | None = None,
                        ad_source: str | None = None,
                        product_id: int | None = None,
                        recipe_link: str | None = None,
                        site_return: bool = False,
                        shop_code: str | None = None):
    if not _is_private_chat(message):
        return

    # Check if user is banned
    if await is_user_banned(message.from_user.id):
        lang = await get_user_language(message.from_user.id)
        await message.answer(get_text("you_are_banned", lang))
        return

    is_new = await ensure_registered(message.bot, message.from_user, referrer_id,
                                     blogger_code, ad_source)
    # Returning users get the persistent keyboard here — many have been using
    # the bot since before it existed and have nothing under their input box.
    # A brand-new user is skipped on purpose: they're about to pick a language
    # one tap from now, and set_language sends it in that language instead, so
    # doing it here too would just mean the same explainer twice.
    if not is_new:
        lang = await get_user_language(message.from_user.id)
        await ensure_menu_keyboard(message.bot, message.from_user.id, lang)

    # Came in from the channel's «Kun mahsuloti» post: open that product's
    # card straight away. A returning buyer gets it and nothing else — they
    # came to look at a product, not to pick a language again.
    if product_id is not None:
        import product_card
        lang = await get_user_language(message.from_user.id)
        opened = await product_card.open_from_link(message.bot, message.from_user.id,
                                                   product_id, lang)
        if opened and not is_new:
            return

    # Came in from the channel's new-recipe post: the recipe with a button
    # that opens it in the Mini App.
    if recipe_link:
        import recipe_channel
        lang = await get_user_language(message.from_user.id)
        opened = await recipe_channel.open_from_link(message.bot, message.from_user.id, lang,
                                                     recipe_link)
        if opened and not is_new:
            return

    # Came from the site's entry screen: a returning buyer goes straight back
    # to the shop; a new one picks a language first and gets the button after
    # the welcome (set_language).
    if site_return:
        if not is_new:
            await send_back_to_site(message.bot, message.from_user.id,
                                    await get_user_language(message.from_user.id))
            return
        remember_site_return(message.from_user.id)

    # Came from a tracked ad link (?start=kepak): the shop, at once. A
    # returning buyer gets just the button; a new one the language picker
    # with the button right under it — one tap from the shop either way.
    if shop_code:
        if not is_new:
            await send_open_shop(message.bot, message.from_user.id,
                                 await get_user_language(message.from_user.id))
            return
        await message.answer(get_text("choose_language", "uz"), reply_markup=language_keyboard())
        await send_open_shop(message.bot, message.from_user.id, telegram_lang(message.from_user))
        return

    await message.answer(
        get_text("choose_language", "uz"),
        reply_markup=language_keyboard()
    )


async def ensure_registered(bot, tg_user, referrer_id: int | None = None,
                             blogger_code: str | None = None,
                             ad_source: str | None = None) -> bool:
    """Create the user row if this is their very first contact with the bot,
    wiring up referral crediting + the owner's "who joined / who invited
    them" admin notification. Returns True if a new row was created.

    Shared by cmd_start (the normal path) and subscription_gate.py: a
    not-yet-channel-subscribed user's /start gets blocked by that middleware
    before this router ever sees it, so their referral payload would
    otherwise be silently lost — the gate calls this directly once they
    confirm subscription (see subscription_gate.py's CHECK_CALLBACK branch)."""
    user = await get_user(tg_user.id)
    if user:
        return False
    if not await create_user(
        user_id=tg_user.id,
        username=tg_user.username,
        full_name=tg_user.full_name,
        language="uz",
    ):
        return False   # the Mini App registered them a moment ago (webapp_server.ensure_site_user)
    await _process_new_user(bot, tg_user, referrer_id, blogger_code, ad_source)
    return True


# ───── back to the site (owner, 2026-11-08: "kanal obunasini talab qil,
# keyin bot obunasini ham keyin ularni yana saytga yo'naltir") ─────
# The site's entry screen opens the bot with ?start=sayt. A new member is
# remembered until their language pick (in-process, like the subscription
# gate's pending payloads), then handed a button back to the shop.
SITE_PAYLOAD = "sayt"
_site_return: set[int] = set()
_BACK_TO_SITE = {
    "uz": ("✅ <b>Tayyor!</b> Endi do'konga qayting va xaridni davom ettiring 👇",
           "🛍 Do'konga qaytish"),
    "ru": ("✅ <b>Готово!</b> Возвращайтесь в магазин и продолжайте покупки 👇",
           "🛍 Вернуться в магазин"),
}


def is_site_payload(payload: str | None) -> bool:
    return (payload or "").strip().lower() == SITE_PAYLOAD


def remember_site_return(user_id: int) -> None:
    _site_return.add(user_id)


# ?start=<kod> — someone from an ad, usually here for the first time
# (owner, 2026-11-08: "/start kepak buyrug'ini qabul qilish va «Do'konni
# ochish» tugmasi").
_OPEN_SHOP = {
    "uz": ("🛍 <b>Ketoshop do'koni</b> — keto va sog'lom ovqatlanish mahsulotlari.\n\n"
           "Do'konni ochish uchun pastdagi tugmani bosing 👇",
           "🛍 Do'konni ochish"),
    "ru": ("🛍 <b>Магазин Ketoshop</b> — товары для кето и здорового питания.\n\n"
           "Нажмите кнопку ниже, чтобы открыть магазин 👇",
           "🛍 Открыть магазин"),
}


def telegram_lang(tg_user) -> str:
    """Before a language is picked: Telegram's own, as the gate guesses it."""
    return "ru" if (getattr(tg_user, "language_code", None) or "").startswith("ru") else "uz"


async def send_open_shop(bot, user_id: int, lang: str) -> None:
    """«🛍 Do'konni ochish» for an ad-link arrival. Never raises."""
    await send_back_to_site(bot, user_id, lang, texts=_OPEN_SHOP)


async def send_back_to_site(bot, user_id: int, lang: str, texts: dict | None = None) -> None:
    """«🛍 Do'konga qaytish» — opens the Mini App. Never raises."""
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
    from config import WEBAPP_URL
    text, button = (texts or _BACK_TO_SITE)["ru" if lang == "ru" else "uz"]
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text, button = lat_to_cyr(text), lat_to_cyr(button)
    try:
        await bot.send_message(
            user_id, text, parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text=button, web_app=WebAppInfo(url=WEBAPP_URL))]]))
    except Exception:
        import logging
        logging.getLogger(__name__).warning("Back-to-site button to %s failed", user_id, exc_info=True)


async def _process_new_user(bot, tg_user, referrer_id: int | None,
                             blogger_code: str | None = None,
                             ad_source: str | None = None) -> None:
    """Best-effort: referral crediting + the owner's "who joined / who
    invited them" notification must never block registration itself."""
    import referral_contest

    valid_referrer = None
    try:
        if referrer_id and referrer_id != tg_user.id:
            if await get_user(referrer_id):
                valid_referrer = referrer_id
    except Exception:
        pass

    # Blogger partner link (bloggers.py) — ties this brand-new buyer to the
    # blogger whose link they came through, for good. Self-guarded, so a
    # mistyped code just means no attribution, never a broken registration.
    # Runs BEFORE the notification below, which names whoever brought them in.
    blogger = None
    if blogger_code:
        import bloggers
        blogger = await bloggers.attach_new_user(blogger_code, tg_user.id, bot)

    # Facebook/Instagram ad link (ad_sources.py) — the same shape as the
    # blogger attribution above, and equally self-guarded. A payload can only
    # ever be one of the two, so at most one of these actually records.
    source = None
    if ad_source:
        import ad_sources
        source = await ad_sources.attach_new_user(ad_source, tg_user.id, ad_source)

    # Tracked shop link (shop_links.py): they opened the Mini App through
    # t.me/<bot>/shop?startapp=<kod> first — named in the notice. Never raises.
    import shop_links
    shop_link = await shop_links.last_open(tg_user.id)

    try:
        await referral_contest.notify_admins_new_user(
            bot, tg_user.id, tg_user.username, tg_user.full_name, valid_referrer,
            blogger, source, shop_link=shop_link,
        )
    except Exception:
        pass

    if valid_referrer:
        try:
            await referral_contest.award_referral(valid_referrer, tg_user.id, bot)
        except Exception:
            pass

    # Har bir yangi foydalanuvchiga 10 Keto start bonusi — referal orqali
    # kelib, uni yuqorida olgan bo'lsa, qayta berilmaydi.
    import referral_program
    await referral_program.grant_welcome_bonus(bot, tg_user.id)
    # Today's recipe, sent after the video once they pick a language
    # (welcome_recipe.py, owner 2026-10-14). Never raises.
    import welcome_recipe
    await welcome_recipe.mark_pending(tg_user.id)
    # YANGI5: 5% on the first order for 8 hours from the language pick
    # (welcome_promo.py, owner 2026-11-06). Never raises.
    import welcome_promo
    await welcome_promo.mark_pending(tg_user.id)


async def _resend_menu_keyboard(bot, user_id: int, lang: str) -> None:
    """Same as ensure_menu_keyboard but unconditional — used after a language
    switch, where the already-sent keyboard is now in the wrong language."""
    try:
        await bot.send_message(
            user_id,
            get_text("persistent_kb_hint", lang),
            reply_markup=persistent_menu_keyboard(lang),
            parse_mode="HTML",
        )
        await mark_menu_keyboard_sent(user_id)
    except Exception:
        pass


@router.callback_query(F.data.startswith("lang:"))
async def set_language(callback: CallbackQuery):
    """Set user language"""
    # Check if user is banned
    if await is_user_banned(callback.from_user.id):
        lang = callback.data.split(":")[1]
        await callback.message.edit_text(get_text("you_are_banned", lang))
        await callback.answer()
        return

    lang = callback.data.split(":")[1]
    await create_user(
        user_id=callback.from_user.id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
        language=lang
    )
    await update_user_language(callback.from_user.id, lang)
    is_admin = callback.from_user.id in ADMIN_IDS
    # Re-send in the language just chosen, so the persistent buttons aren't
    # left labelled in whatever the previous pick was.
    await _resend_menu_keyboard(callback.bot, callback.from_user.id, lang)
    await callback.message.edit_text(
        await _welcome(lang),
        reply_markup=main_menu_keyboard(lang, is_admin=is_admin),
        parse_mode="HTML"
    )
    await callback.answer(get_text("language_set", lang))
    # The 100 Keto start gift, handed over with ceremony in the language just
    # picked (owner, 2026-10-13) — only for a brand-new user, once; a no-op
    # for anyone else, including a returning user switching language.
    import referral_program
    await referral_program.celebrate(callback.bot, callback.from_user.id, lang,
                                     callback.from_user.first_name)
    # …then the YANGI5 timer: its 8 hours start now. Brand-new users only.
    import welcome_promo
    await welcome_promo.maybe_start(callback.bot, callback.from_user.id, lang)
    # How-to-order videos (owner, 2026-10-11) — in the language just picked,
    # once per user ever; a no-op until the admin uploads them or if they
    # switched auto-send off. Never raises.
    await onboarding_video.maybe_send_to_new_user(callback.bot, callback.from_user.id, lang)
    # …and then today's recipe from the site, in full with its photo — a
    # reason to stay (owner, 2026-10-14). Brand-new users only, once.
    import welcome_recipe
    await welcome_recipe.maybe_send(callback.bot, callback.from_user.id, lang)
    # Came from the site's entry screen — last of all, the way back to it.
    if callback.from_user.id in _site_return:
        _site_return.discard(callback.from_user.id)
        await send_back_to_site(callback.bot, callback.from_user.id, lang)


@router.callback_query(F.data == "change_lang")
async def change_language(callback: CallbackQuery):
    """Show language selection"""
    await callback.message.edit_text(
        get_text("choose_language", "uz"),
        reply_markup=language_keyboard()
    )
    await callback.answer()


@router.callback_query(F.data == "main_menu")
async def show_main_menu(callback: CallbackQuery, state: FSMContext):
    """Show main menu — also the buyer's escape hatch out of any stuck
    "waiting for X" flow (owner complaint, 2026-08-12), so it always forgets
    whatever the bot was previously waiting for."""
    await state.clear()
    lang = await get_user_language(callback.from_user.id)
    is_admin = callback.from_user.id in ADMIN_IDS
    text = await _welcome(lang)
    keyboard = main_menu_keyboard(lang, is_admin=is_admin)

    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


async def _send_or_edit(callback: CallbackQuery, text: str, keyboard) -> None:
    """A photo-message can't take edit_text (Telegram rejects it) — delete +
    resend instead. See ketoshop-photo-message-edit-bug memory."""
    if callback.message.photo:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    else:
        try:
            await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
        except Exception:
            await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "kabinetim")
async def show_kabinetim(callback: CallbackQuery):
    """Personal-data hub: name/phone/language + Keto balance/level + link to
    order history — everything about "me" in one place (owner request,
    2026-07-26). First-ever visit shows a one-time explainer instead (owner
    request 2026-07-27), tracked via users.kabinetim_intro_seen."""
    user_id = callback.from_user.id
    lang = await get_user_language(user_id)
    user = await get_user(user_id)

    if user and not user.get("kabinetim_intro_seen"):
        await mark_kabinetim_intro_seen(user_id)
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=get_text("btn_kabinetim_intro_continue", lang), callback_data="kabinetim:go"),
        ]])
        await _send_or_edit(callback, get_text("kabinetim_intro", lang), keyboard)
        await callback.answer()
        return

    await _render_kabinetim(callback, user_id, lang, user)


@router.callback_query(F.data == "kabinetim:go")
async def kabinetim_after_intro(callback: CallbackQuery):
    """Continue button from the one-time intro screen."""
    user_id = callback.from_user.id
    lang = await get_user_language(user_id)
    user = await get_user(user_id)
    await _render_kabinetim(callback, user_id, lang, user)


async def build_kabinetim_view(bot, user_id: int, lang: str, user: dict):
    """(text, keyboard) for Kabinetim — shared by the inline button and the
    /kabinet command."""
    import gamification

    profile = await gamification.get_profile(user_id)

    level = profile["level"]
    next_level = profile["next_level"]
    # Level + its cashback, and the way to the next one in so'm rather than
    # Keto points (sadoqat darajalari, 2026-09-17) — in the buyer's own script.
    rate = gamification.rate_label(gamification.earn_rate(profile["lifetime"]))
    level_line = f"{level['emoji']} " + gamification._L(lang)(
        f"<b>{level['label']['uz']}</b> · keshbek {rate}",
        f"<b>{level['label']['ru']}</b> · кешбэк {rate}",
    )
    if next_level:
        progress_line = gamification.next_level_progress(profile["lifetime"], lang)
    else:
        progress_line = get_text("kabinetim_top_level", lang)

    name = user.get("full_name") or "—"
    phone = user.get("phone") or get_text("kabinetim_no_phone", lang)
    lang_label = _LANG_LABELS.get(lang, lang)

    # Lazy-create the pinned Keto card the first time this user opens
    # Kabinetim, rather than only on their first earned award — otherwise a
    # buyer who hasn't ordered yet never gets one (owner report 2026-07-27).
    try:
        if not user.get("keto_pin_message_id") and await gamification.is_enabled():
            await gamification.ensure_pinned_card(bot, user_id, lang)
    except Exception:
        pass

    text = get_text("kabinetim_title", lang,
        name=name, phone=phone, lang_label=lang_label,
        balance=f"{profile['balance']:,}".replace(",", " "),
        level_line=level_line,
        progress_line=progress_line,
        unlocked=profile["achievements_unlocked"],
        total=profile["achievements_total"],
    )
    rows = [
        [InlineKeyboardButton(text=get_text("btn_my_orders", lang), callback_data="my_orders")],
        [InlineKeyboardButton(text=get_text("btn_achievements", lang), callback_data="kabinetim:achievements")],
    ]
    # Bloger kabineti — shown only to registered partner bloggers, whose own
    # link/clients/earnings live one tap from here (see bloggers.py). This is
    # the section's only entry point besides the /bloger command, which is why
    # it hangs off Kabinetim (async) rather than the synchronous main menu.
    import bloggers
    if await bloggers.has_cabinet(user_id):
        rows.append(bloggers.cabinet_row(lang))
    rows.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_kabinetim(callback: CallbackQuery, user_id: int, lang: str, user: dict) -> None:
    text, keyboard = await build_kabinetim_view(callback.bot, user_id, lang, user)
    await _send_or_edit(callback, text, keyboard)
    await callback.answer()


@router.callback_query(F.data == "kabinetim:achievements")
async def show_achievements(callback: CallbackQuery):
    import gamification

    user_id = callback.from_user.id
    lang = await get_user_language(user_id)
    profile = await gamification.get_profile(user_id)
    unlocked_codes = profile["unlocked_codes"]

    lines = [get_text("achievements_title", lang,
                       unlocked=profile["achievements_unlocked"], total=profile["achievements_total"])]
    for ach in gamification.ACHIEVEMENTS:
        pick = gamification._L(lang)
        title = pick(ach["title"]["uz"], ach["title"]["ru"])
        desc = pick(ach["desc"]["uz"], ach["desc"]["ru"])
        if ach["code"] in unlocked_codes:
            lines.append(get_text("achievement_unlocked", lang, emoji=ach["emoji"], title=title, desc=desc))
        else:
            lines.append(get_text("achievement_locked", lang, title=title, desc=desc))
    text = "\n".join(lines)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text("btn_back", lang), callback_data="kabinetim")],
    ])
    await _send_or_edit(callback, text, keyboard)
    await callback.answer()


def build_help_keyboard(lang: str, video: bool = False) -> InlineKeyboardMarkup:
    """Shared by the Qo'llanma button and the /yordam command. `video` adds
    «🎬 Qanday buyurtma beriladi?» — only once the admin has uploaded the
    how-to-order videos (onboarding_video.py), never a dead button."""
    rows = []
    if video:
        import onboarding_video
        rows.append([InlineKeyboardButton(text=onboarding_video.button_text(lang),
                                          callback_data="howto_video")])
    return InlineKeyboardMarkup(inline_keyboard=rows + [
        # Language switch moved here from the main menu (per request): the
        # guide is where users look for "how do I change things".
        [InlineKeyboardButton(
            text=get_text("btn_language", lang),
            callback_data="change_lang"
        )],
        [InlineKeyboardButton(
            text=get_text("btn_contact_admin", lang),
            url=f"https://t.me/{SUPPORT_USERNAME}"
        )],
        [InlineKeyboardButton(
            text=get_text("btn_back_to_menu", lang),
            callback_data="main_menu"
        )],
    ])


@router.callback_query(F.data == "help")
async def show_help(callback: CallbackQuery):
    """Show help"""
    lang = await get_user_language(callback.from_user.id)
    await callback.message.edit_text(
        get_text("help_text", lang, support_username=SUPPORT_USERNAME),
        reply_markup=build_help_keyboard(lang, video=await onboarding_video.has_videos()),
        parse_mode="HTML"
    )
    await callback.answer()


def _promo_keyboard(lang: str, page: int, total_pages: int) -> InlineKeyboardMarkup:
    """Catalog + back, plus a page strip when the campaign's rules don't fit
    in one Telegram message (see promotions.screen_pages)."""
    rows = []
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"promo:p:{page - 1}"))
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(text="➡️", callback_data=f"promo:p:{page + 1}"))
        rows.append(nav)
    rows.append([InlineKeyboardButton(text=get_text("btn_catalog", lang), callback_data="catalog")])
    rows.append([InlineKeyboardButton(text=get_text("btn_back_to_menu", lang), callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_promo(callback: CallbackQuery, page: int) -> None:
    """One page of the aksiya screen. The campaign image rides along with the
    first page only — it belongs to the campaign, not to every page."""
    import promotions
    from config import WEBAPP_URL

    lang = await get_user_language(callback.from_user.id)
    pages = await promotions.screen_pages(lang)

    if not pages:
        await _send_or_edit(callback, get_text("promo_none", lang), _promo_keyboard(lang, 0, 1))
        await callback.answer()
        return

    page = max(0, min(page, len(pages) - 1))
    text = pages[page]
    keyboard = _promo_keyboard(lang, page, len(pages))

    promo = await promotions.get_active()
    image_url = (promo or {}).get("image_url") if page == 0 else None
    if image_url and not image_url.startswith("http") and WEBAPP_URL:
        image_url = WEBAPP_URL.rstrip("/") + "/" + image_url.lstrip("/")

    if image_url and image_url.startswith("http"):
        # A photo can't be edited into a text bubble — delete + resend.
        # Telegram caps captions at 1024 chars, so a long shartlar block
        # goes out as its own follow-up message instead of being truncated.
        try:
            await callback.message.delete()
        except Exception:
            pass
        try:
            if len(text) <= 1024:
                await callback.message.answer_photo(image_url, caption=text, parse_mode="HTML", reply_markup=keyboard)
            else:
                await callback.message.answer_photo(image_url, parse_mode="HTML")
                await callback.message.answer(text, parse_mode="HTML", reply_markup=keyboard)
        except Exception:
            await callback.message.answer(text, parse_mode="HTML", reply_markup=keyboard)
    else:
        await _send_or_edit(callback, text, keyboard)
    await callback.answer()


@router.callback_query(F.data == "promo")
async def show_promo(callback: CallbackQuery):
    """The "🎁 <aksiya nomi>" main-menu entry — the campaign's full terms and
    every bonus rule spelled out, with its image when the admin uploaded one.

    The button only appears while a campaign is running (see
    keyboards.main_menu_keyboard), but a stale menu from before it ended can
    still be tapped, so the "no aksiya" fallback is a real path, not dead code."""
    await _render_promo(callback, 0)


@router.callback_query(F.data.startswith("promo:p:"))
async def show_promo_page(callback: CallbackQuery):
    """⬅️/➡️ through a campaign whose bonus list is too long for one message."""
    try:
        page = int(callback.data.rsplit(":", 1)[1])
    except ValueError:
        page = 0
    await _render_promo(callback, page)


@router.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery):
    """Do nothing — used for page info buttons"""
    await callback.answer()
