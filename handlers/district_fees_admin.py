"""🏙 Tuman narxlari — adminlar istalgan tumanga istalgan kuryer narxini qo'yadi
(egasi, 2026-12-12: "manual to'g'rilash imkoni ham bo'lsin, istalgan tumanga
istalgan narx belgilash imkoniyati adminlar uchun").

/tuman_narx yoki Admin panel → 📦 Mahsulot va Buyurtma → 🏙 Tuman narxlari:
tuman tugmasi → yangi narxni yozish → darhol bot, sayt va AI shu narxni oladi
(district_fees.set_fee). Faqat to'liq adminlar: tnarx:* hech bir rolda yo'q.
"""
from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import district_fees
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router()

ALL = "_hammasi"


class DistrictFeeStates(StatesGroup):
    fee = State()


def _som(value) -> str:
    return f"{int(value):,}".replace(",", " ")


def menu_text() -> str:
    return ("🏙 <b>Kuryer narxi — tumanlar bo'yicha</b>\n\n"
            f"{district_fees.table_text()}\n\n"
            "«Boshqa joylar» — shahar chekkasi va tuman aniqlanmagan manzillar; shahardan tashqarida unga "
            "har km uchun 3 000 so'm qo'shiladi. 800 000 so'mdan yuqori buyurtmada asosiy narx bepul.\n"
            f"Mijozga narx yonida ko'rinadi: <i>{html.escape(district_fees.reason_text('uz'))}</i>\n\n"
            "O'zgartirish uchun tumanni bosing 👇")


def menu_keyboard() -> InlineKeyboardMarkup:
    keys = sorted(district_fees.NAMES, key=lambda k: (k == district_fees.OTHER, district_fees.name(k)))
    buttons = [InlineKeyboardButton(text=f"{district_fees.name(k)} — {_som(district_fees.fee_of(k))}",
                                    callback_data=f"tnarx:set:{k}") for k in keys]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton(text="🏙 Hamma tumanga bitta narx", callback_data=f"tnarx:set:{ALL}")])
    rows.append([InlineKeyboardButton(text="↩️ Boshlang'ich narxlar (30 000 / 35 000)", callback_data="tnarx:reset")])
    rows.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="admin_menu:products")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _show(target: Message | CallbackQuery) -> None:
    if isinstance(target, CallbackQuery):
        message = target.message
        try:
            if message.photo or message.video or message.document:
                raise ValueError("media")
            await message.edit_text(menu_text(), reply_markup=menu_keyboard(), parse_mode="HTML")
            return
        except Exception:
            # Photo message or "not modified" — a fresh message is always fine here.
            await message.answer(menu_text(), reply_markup=menu_keyboard(), parse_mode="HTML")
            return
    await target.answer(menu_text(), reply_markup=menu_keyboard(), parse_mode="HTML")


@router.message(Command("tuman_narx"))
async def cmd_district_fees(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.clear()
    await _show(message)


@router.callback_query(F.data == "tnarx:menu")
async def cb_menu(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return await callback.answer()
    await state.clear()
    await _show(callback)
    await callback.answer()


@router.callback_query(F.data.startswith("tnarx:set:"))
async def cb_set(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return await callback.answer()
    key = callback.data.split(":", 2)[2]
    if key != ALL and key not in district_fees.NAMES:
        return await callback.answer("Tuman topilmadi", show_alert=True)
    await state.set_state(DistrictFeeStates.fee)
    await state.update_data(district=key)
    if key == ALL:
        title = "<b>Hamma tumanlar va boshqa joylar</b>"
        now = ""
    else:
        title = f"<b>{html.escape(district_fees.name(key))}</b>"
        now = f"\nHozir: {_som(district_fees.fee_of(key))} so'm."
    await callback.message.answer(
        f"🏙 {title} uchun yangi kuryer narxini yozing (so'mda), masalan <code>30000</code> yoki "
        f"<code>35 000</code>.{now}\n\nBepul qilish — <code>0</code>.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✖️ Bekor qilish", callback_data="tnarx:menu")]]),
        parse_mode="HTML")
    await callback.answer()


@router.message(DistrictFeeStates.fee)
async def on_fee(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    fee = district_fees.parse_fee(message.text or "")
    if fee is None:
        await message.answer(f"Narxni raqam bilan yozing, masalan <code>30000</code> "
                             f"(0 dan {_som(district_fees.MAX_FEE)} gacha).", parse_mode="HTML")
        return
    key = (await state.get_data()).get("district")
    keys = list(district_fees.NAMES) if key == ALL else [key]
    if not keys or keys == [None]:
        await state.clear()
        await _show(message)
        return
    try:
        for k in keys:
            await district_fees.set_fee(k, fee, message.from_user.id)
    except Exception:
        logger.exception("district fee save failed")
        await message.answer("❌ Saqlab bo'lmadi, birozdan keyin qayta urinib ko'ring.")
        return
    await state.clear()
    who = "Hamma tumanlar" if key == ALL else district_fees.name(key)
    logger.info("District fee set by %s: %s = %s", message.from_user.id, ",".join(keys), fee)
    await message.answer(f"✅ {html.escape(who)} — endi {_som(fee)} so'm. Bot, sayt va AI darhol shu narxni oladi.",
                         parse_mode="HTML")
    await _show(message)


@router.callback_query(F.data == "tnarx:reset")
async def cb_reset(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return await callback.answer()
    await callback.message.answer(
        "↩️ Hamma tuman narxi boshlang'ich holatga qaytsinmi?\n"
        "Shayxontohur, Olmazor, Chilonzor — 30 000; qolganlari — 35 000.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Ha, qaytarish", callback_data="tnarx:reset_ok"),
            InlineKeyboardButton(text="✖️ Yo'q", callback_data="tnarx:menu")]]))
    await callback.answer()


@router.callback_query(F.data == "tnarx:reset_ok")
async def cb_reset_ok(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return await callback.answer()
    try:
        await district_fees.reset_all()
    except Exception:
        logger.exception("district fee reset failed")
        return await callback.answer("Saqlab bo'lmadi", show_alert=True)
    logger.info("District fees reset by %s", callback.from_user.id)
    await callback.answer("✅ Qaytarildi")
    await _show(callback)
