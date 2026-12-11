"""🔗 Istalgan mahsulotga olib boradigan havola (egasi, 2026-12-11: "istalgan mahsulotga redirect qilib yuboradiggan
link yasash feature ni adminlar uchun qo'shib ber").

Admin mahsulotni nomi (yoki raqami) bilan topadi va ikkita havola oladi:
  🛍 sayt   https://t.me/<bot>/shop?startapp=product-<id>  — Mini App o'sha mahsulot oynasida ochiladi
  🤖 bot    https://t.me/<bot>?start=prod_<id>             — botda mahsulot kartasi (product_card.py)
Havola o'zgarmaydi: mahsulot nomi, narxi, rasmi o'zgarsa ham ishlayveradi.

Qayerdan: /mahsulot_havola [nom], admin paneli → «🛍 Mahsulotlar» va «📣 Reklama va havolalar» →
«🔗 Mahsulot havolasi», mahsulotni tahrirlash menyusi → «🔗 Havolasi». Kirish: to'liq adminlar va
«Mahsulotlar» yoki «Reklama» roli (roles.py).
"""
from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
from config import ADMIN_IDS, BOT_USERNAME

logger = logging.getLogger(__name__)
router = Router(name="product_links")

START_APP_PREFIX = "product-"     # webapp/index.html shu bilan boshlangan start_param'ni mahsulot deb ochadi
MAX_RESULTS = 12


class ProductLinkStates(StatesGroup):
    query = State()


def site_link(product_id: int) -> str:
    return f"https://t.me/{BOT_USERNAME}/shop?startapp={START_APP_PREFIX}{int(product_id)}"


def bot_link(product_id: int) -> str:
    import product_card
    return product_card.product_link(int(product_id))


def links_text(product: dict) -> str:
    pid = int(product["id"])
    price = product.get("price")
    price_s = f" — {int(float(price)):,} so'm".replace(",", " ") if price else ""
    return (f"🔗 <b>{html.escape(product.get('name') or '', quote=False)}</b>{price_s}\n\n"
            f"🛍 <b>Saytda ochadi</b> (mahsulot oynasi):\n<code>{site_link(pid)}</code>\n\n"
            f"🤖 <b>Botda ochadi</b> (mahsulot kartasi):\n<code>{bot_link(pid)}</code>\n\n"
            "<i>Havolani bossangiz nusxa olinadi. Kanal, Instagram, mijozga yozishda — istalgan joyga qo'ying. "
            "Bot havolasi yangi odamga ham ishlaydi (START bosadi, karta o'zi ochiladi).</i>")


def _again_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔗 Boshqa mahsulot", callback_data="plink:ask")]])


def _cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✖️ Bekor qilish", callback_data="plink:cancel")]])


def _choices_kb(products: list[dict]) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=(p.get("name") or f"#{p['id']}")[:60], callback_data=f"plink:{int(p['id'])}")]
            for p in products[:MAX_RESULTS]]
    rows.append([InlineKeyboardButton(text="✖️ Bekor qilish", callback_data="plink:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def find(query: str) -> list[dict]:
    """Raqam bo'lsa — o'sha mahsulot (faol bo'lsa); aks holda sayt qidiruvi (lotin/kirill farqsiz)."""
    q = (query or "").strip().lstrip("#")
    if q.isdigit():
        p = await database.get_product(int(q))
        return [p] if p and p.get("is_active") else []
    found, _ = await database.search_products(q, 0, 50)
    return found


async def _answer_query(message: Message, state: FSMContext, query: str) -> None:
    query = (query or "").strip()
    if not query:
        await state.set_state(ProductLinkStates.query)
        await message.answer("🔗 <b>Mahsulot havolasi</b>\n\nMahsulot nomini yozing — masalan: <code>chia</code> "
                             "yoki <code>kokos uni</code>. Raqamini bilsangiz, raqamini yozsangiz ham bo'ladi.",
                             parse_mode="HTML", reply_markup=_cancel_kb())
        return
    products = await find(query)
    if not products:
        await state.set_state(ProductLinkStates.query)
        await message.answer(f"🔎 «{html.escape(query, quote=False)}» bo'yicha mahsulot topilmadi. Boshqacha yozib ko'ring.",
                             parse_mode="HTML", reply_markup=_cancel_kb())
        return
    await state.clear()
    if len(products) == 1:
        await message.answer(links_text(products[0]), parse_mode="HTML", disable_web_page_preview=True,
                             reply_markup=_again_kb())
        return
    more = f"\n(ko'rsatilgani {MAX_RESULTS} tasi — aniqroq yozsangiz kamayadi)" if len(products) > MAX_RESULTS else ""
    await message.answer(f"🔎 {len(products)} ta mahsulot topildi — qaysi biri?{more}", reply_markup=_choices_kb(products))


@router.message(Command("mahsulot_havola"), F.chat.type == "private")
async def cmd_link(message: Message, command: CommandObject, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await _answer_query(message, state, command.args or "")


@router.message(ProductLinkStates.query, F.text, F.chat.type == "private")
async def on_query(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    text = message.text.strip()
    if text.startswith("/"):          # boshqa buyruq — kutishni to'xtatamiz
        await state.clear()
        return
    await _answer_query(message, state, text)


@router.callback_query(F.data.startswith("plink:"))
async def cb_link(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Faqat adminlar uchun", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    if action == "cancel":
        await state.clear()
        await callback.answer("Bekor qilindi")
        return
    if action == "ask":
        await callback.answer()
        await _answer_query(callback.message, state, "")
        return
    if not action.isdigit():
        await callback.answer()
        return
    product = await database.get_product(int(action))
    if not product:
        await callback.answer("Mahsulot topilmadi", show_alert=True)
        return
    await state.clear()
    await callback.answer()
    await callback.message.answer(links_text(product), parse_mode="HTML", disable_web_page_preview=True,
                                  reply_markup=_again_kb())
