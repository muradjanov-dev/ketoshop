"""
Product search handler
"""
import html

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from database import (get_user_language, search_products, search_suggestions, effective_price,
                      active_discount, get_cart_badge)
from locales import get_text, get_unit_name, get_display_unit, localize_product_text
from keyboards import back_to_menu_keyboard, cart_shortcut_row
from search_text import fold

router = Router()

SEARCH_PER_PAGE = 5


def page_callback(page: int, query: str) -> str:
    """search_page:<page>:<query> within Telegram's 64-byte callback limit.
    A Cyrillic letter takes 2 bytes, and now that Cyrillic queries find
    products they can run to several pages; a query too long to fit goes as
    its search key (fold), which finds the same products."""
    data = f"search_page:{page}:{query}"
    if len(data.encode("utf-8")) <= 64:
        return data
    data = f"search_page:{page}:{fold(query)}"
    while len(data.encode("utf-8")) > 64:
        data = data[:-1]
    return data


class SearchStates(StatesGroup):
    waiting_query = State()


@router.callback_query(F.data == "search")
async def start_search(callback: CallbackQuery, state: FSMContext):
    """Prompt user to enter search query"""
    lang = await get_user_language(callback.from_user.id)
    await state.set_state(SearchStates.waiting_query)
    await state.update_data(lang=lang)

    await callback.message.edit_text(
        get_text("search_prompt", lang),
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(SearchStates.waiting_query)
async def process_search(message: Message, state: FSMContext):
    """Execute search and show results"""
    data = await state.get_data()
    lang = data.get("lang", "uz")
    query = message.text.strip()

    # Minimum length validation
    if len(query) < 2:
        await message.answer(get_text("search_too_short", lang))
        return

    await state.clear()
    await _show_search_results(message, query, lang, page=0, user_id=message.from_user.id)


@router.callback_query(F.data.startswith("reco_shop:"))
async def reco_shop(callback: CallbackQuery):
    """Call to action under a personal recommendation (personal_recommend.py).

    Runs the catalogue search for the product family that message was built
    around, so the recipe the buyer just read is one tap from the ingredients
    it needs instead of a hunt through the categories."""
    from personal_recommend import shop_term_for

    key = callback.data.split(":", 1)[1]
    lang = await get_user_language(callback.from_user.id)
    await _show_search_results(callback.message, shop_term_for(key), lang,
                               page=0, is_callback=True,
                               user_id=callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data.startswith("search_page:"))
async def search_navigate(callback: CallbackQuery):
    """Navigate search result pages"""
    parts = callback.data.split(":", 2)
    page = int(parts[1])
    query = parts[2]
    lang = await get_user_language(callback.from_user.id)

    await callback.message.delete()
    await _show_search_results(callback.message, query, lang, page=page, is_callback=True, user_id=callback.from_user.id)
    await callback.answer()


async def _show_search_results(message: Message, query: str, lang: str, page: int = 0,
                                is_callback: bool = False, user_id: int | None = None):
    """Show search results with pagination. Latin and Cyrillic queries find
    the same products (search_text.py); when nothing matches, the closest
    names are offered as buttons instead of a dead end."""
    products, total = await search_products(query, page=page, per_page=SEARCH_PER_PAGE)
    cart_count, cart_total = (await get_cart_badge(user_id)) if user_id is not None else (0, 0)
    shown_query = html.escape(query, quote=False)

    if not products:
        near = await search_suggestions(query, limit=3)
        text = get_text("search_empty", lang, query=shown_query)
        rows = []
        if near:
            text += "\n\n" + get_text("search_near", lang)
            rows = [[InlineKeyboardButton(
                text=localize_product_text(p.get("name"), p.get("name_ru"), lang),
                callback_data=f"product:{p['id']}",
            )] for p in near]
        rows.append([InlineKeyboardButton(text=get_text("btn_search", lang), callback_data="search")])
        menu = back_to_menu_keyboard(lang, cart_count, cart_total)
        await message.answer(
            text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows + menu.inline_keyboard),
            parse_mode="HTML"
        )
        return

    total_pages = (total + SEARCH_PER_PAGE - 1) // SEARCH_PER_PAGE
    start_num = page * SEARCH_PER_PAGE

    text = get_text("search_results", lang, query=shown_query, count=total)

    import bot_discount
    bot_prices = await bot_discount.display_prices(products)

    buttons = []
    for (i, p), bot_price in zip(enumerate(products, start_num + 1), bot_prices):
        discount = active_discount(p.get("discount_percent"), p.get("discount_until"))
        unit_price = effective_price(p["price"], discount, p.get("discount_until"))
        if bot_price is not None:
            discount, unit_price = bot_discount.shown_percent(p["price"], bot_price), bot_price
        price_str = f"{int(unit_price):,}".replace(",", " ")
        if discount > 0:
            # Avval asl narx (egasi, 2026-12-02).
            price_str = f"<s>{int(p['price']):,}</s> → ".replace(",", " ") + price_str + f" 🔥-{discount}%"
        prod_name = localize_product_text(p.get("name"), p.get("name_ru"), lang)
        text += get_text("search_item", lang,
            i=i,
            name=prod_name,
            price=price_str,
            unit=get_display_unit(p["unit"], lang),
        )
        # Open the detail card first (price, description, reviews, photo)
        # instead of jumping straight to quantity selection — that's the same
        # contract the catalog uses.
        buttons.append([InlineKeyboardButton(
            text=prod_name,
            callback_data=f"product:{p['id']}"
        )])

    # Pagination row
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(
            text="◀️",
            callback_data=page_callback(page - 1, query)
        ))
    nav_row.append(InlineKeyboardButton(
        text=f"{page + 1}/{total_pages}",
        callback_data="noop"
    ))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(
            text="▶️",
            callback_data=page_callback(page + 1, query)
        ))
    if total_pages > 1:
        buttons.append(nav_row)

    buttons.append([InlineKeyboardButton(
        text=get_text("btn_search", lang),
        callback_data="search"
    )])
    cart_row = cart_shortcut_row(lang, cart_count, cart_total)
    if cart_row:
        buttons.append(cart_row)
    buttons.append([InlineKeyboardButton(
        text=get_text("btn_back_to_menu", lang),
        callback_data="main_menu"
    )])

    await message.answer(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode="HTML"
    )
