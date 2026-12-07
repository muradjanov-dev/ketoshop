"""🔎 Buyurtmani raqami bo'yicha qidirish — admin «Buyurtmalar» bo'limida va
kuryer panelida (/courier). Egasi, 2026-12-07: "botda zakazlar bo'limida raqam
bo'yicha buyurtmani qidirsa bo'ladigan imkoniyat qo'sh kuryer panelda ham".

Admin: buyurtma raqami (1234 yoki #1234) → o'sha buyurtma kartochkasi;
telefon raqami (7+ raqam) → shu telefondagi oxirgi buyurtmalar ro'yxati.
Kuryer: buyurtma raqami → kuryer kartochkasi, holatiga mos tugmalar bilan.
"""
import html
import re
from types import SimpleNamespace

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
from config import ADMIN_IDS

router = Router()

MAX_ID_DIGITS = 6          # 6 tagacha raqam — buyurtma raqami, 7+ — telefon
PHONE_TAIL = 9             # telefonning oxirgi 9 raqami (998 siz ham topiladi)


class OrderSearch(StatesGroup):
    admin = State()
    courier = State()


def parse_query(text: str) -> tuple[str, str] | None:
    """("id", "1234") | ("phone", "901234567") | None.

    "#1234", "1234", "№ 1234" → buyurtma raqami; "+998 90 123-45-67" → telefon."""
    text = (text or "").strip()
    if not text or re.search(r"[^\d\s#№+()\-.]", text):
        return None
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    if len(digits) <= MAX_ID_DIGITS and not text.startswith("+"):
        return "id", str(int(digits))
    if len(digits) >= 7:
        return "phone", digits[-PHONE_TAIL:]
    return None


def _is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _som(value) -> str:
    return f"{int(value or 0):,}".replace(",", " ")


# ── Admin ────────────────────────────────────────────────────────────────

def _admin_prompt(lang: str) -> str:
    if lang == "ru":
        return ("🔎 <b>Поиск заказа</b>\n\nНапишите номер заказа (например, <code>1234</code>) "
                "или номер телефона клиента.")
    return ("🔎 <b>Buyurtmani qidirish</b>\n\nBuyurtma raqamini yozing (masalan, <code>1234</code>) "
            "yoki mijozning telefon raqamini.")


def _admin_back(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="⬅️ Назад" if lang == "ru" else "⬅️ Orqaga", callback_data="admin:orders")]])


@router.callback_query(F.data == "osearch:admin")
async def admin_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer()
        return
    lang = await database.get_user_language(callback.from_user.id)
    await state.set_state(OrderSearch.admin)
    await callback.message.edit_text(_admin_prompt(lang), reply_markup=_admin_back(lang), parse_mode="HTML")
    await callback.answer()


@router.message(OrderSearch.admin, F.text, F.chat.type == "private")
async def admin_query(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await state.clear()
        return
    lang = await database.get_user_language(message.from_user.id)
    query = parse_query(message.text)
    if query is None:
        await message.answer(
            ("Нужен номер заказа или телефона. Попробуйте ещё раз." if lang == "ru"
             else "Buyurtma yoki telefon raqamini yozsangiz bo'ladi. Yana bir bor urinib ko'ring."),
            reply_markup=_admin_back(lang))
        return

    kind, value = query
    if kind == "id":
        order_id = int(value)
        if await database.get_order(order_id) is None:
            await message.answer(
                (f"❌ Заказ #{order_id} не найден. Напишите другой номер." if lang == "ru"
                 else f"❌ #{order_id} raqamli buyurtma topilmadi. Boshqa raqam yozib ko'ring."),
                reply_markup=_admin_back(lang))
            return
        await state.clear()
        from handlers.seller import render_order_card
        placeholder = await message.answer(f"🔎 #{order_id}…")
        await render_order_card(SimpleNamespace(message=placeholder, from_user=message.from_user), order_id)
        return

    orders = await database.find_orders_by_phone(value, limit=10)
    if not orders:
        await message.answer(
            ("❌ По этому телефону заказов нет. Напишите другой номер." if lang == "ru"
             else "❌ Bu telefon raqamida buyurtma topilmadi. Boshqa raqam yozib ko'ring."),
            reply_markup=_admin_back(lang))
        return
    await state.clear()
    from locales import get_order_status
    rows = [[InlineKeyboardButton(
        text=f"#{o['id']} — {get_order_status(o['status'], lang)} — {_som(o['total'])} so'm"
             f" · {o['created_at'].strftime('%d.%m.%y') if o.get('created_at') else ''}",
        callback_data=f"seller_order:{o['id']}")] for o in orders]
    rows.append([InlineKeyboardButton(text="🔎 " + ("Искать ещё" if lang == "ru" else "Yana qidirish"),
                                      callback_data="osearch:admin")])
    rows += _admin_back(lang).inline_keyboard
    name = html.escape(orders[0].get("customer_name") or "—")
    head = (f"📱 <b>…{value[-7:]}</b> · {name}\n" +
            (f"Найдено заказов: {len(orders)}" if lang == "ru" else f"Topilgan buyurtmalar: {len(orders)}") +
            (" (последние 10)" if lang == "ru" and len(orders) >= 10 else
             " (oxirgi 10 tasi)" if len(orders) >= 10 else ""))
    await message.answer(head, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")


# ── Kuryer ───────────────────────────────────────────────────────────────

COURIER_PROMPT = "🔎 <b>Buyurtmani qidirish</b>\n\nBuyurtma raqamini yozing (masalan, <code>1234</code>)."


def _courier_back() -> list[list[InlineKeyboardButton]]:
    return [[InlineKeyboardButton(text="🔙 Asosiy menyu", callback_data="courier:menu")]]


def courier_view(order: dict, user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    """Kuryer kartochkasi: ma'lumot + faqat hozir mumkin bo'lgan tugmalar."""
    from handlers.courier import _CARRYING, _NOT_READY, _WAITING
    from locales import get_order_status
    status = order.get("status")
    oid = order["id"]
    pickup = order.get("delivery_method") == "pickup"
    created = order.get("created_at")
    text = (
        f"🛒 <b>Buyurtma #{oid}</b> · {get_order_status(status, 'uz')}\n"
        f"👤 Ism: {html.escape(order.get('customer_name') or '—')}\n"
        f"📞 Telefon: {html.escape(order.get('phone') or '—')}\n"
        f"📍 Manzil: {html.escape(order.get('address') or '—')}\n"
        f"💵 Summa: {_som(order.get('total'))} so'm\n"
        + (f"🕒 Vaqt: {created.strftime('%d.%m %H:%M')}\n" if created else "")
    )
    rows = []
    if status in _WAITING and not pickup and order.get("courier_id") is None:
        step = [InlineKeyboardButton(text="🚚 Yo'lga chiqdi", callback_data=f"courier:pickup:{oid}:0")]
        if status in _NOT_READY:
            step.insert(0, InlineKeyboardButton(text="📦 Tayyor", callback_data=f"courier:ready:{oid}:0"))
        rows.append(step)
    elif status in _CARRYING and order.get("courier_id") == user_id:
        rows.append([
            InlineKeyboardButton(text="🏁 Yetkazildi", callback_data=f"courier:delivered:{oid}:0"),
            InlineKeyboardButton(text="❌ Bekor qilish", callback_data=f"courier:cancel:{oid}:0"),
        ])
    elif pickup:
        text += "\n🏪 Mijoz o'zi olib ketadi — kuryer kerak emas."
    elif status in _CARRYING:
        text += "\n🚚 Bu buyurtmani boshqa kuryer olib ketgan."
    rows.append([InlineKeyboardButton(text="🔎 Yana qidirish", callback_data="osearch:courier")])
    rows += _courier_back()
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "osearch:courier")
async def courier_start(callback: CallbackQuery, state: FSMContext):
    from handlers.courier import is_courier
    if not await is_courier(callback.from_user.id):
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    await state.set_state(OrderSearch.courier)
    markup = InlineKeyboardMarkup(inline_keyboard=_courier_back())
    if callback.message.photo or callback.message.location:
        await callback.message.answer(COURIER_PROMPT, reply_markup=markup, parse_mode="HTML")
    else:
        await callback.message.edit_text(COURIER_PROMPT, reply_markup=markup, parse_mode="HTML")
    await callback.answer()


@router.message(OrderSearch.courier, F.text, F.chat.type == "private")
async def courier_query(message: Message, state: FSMContext):
    from handlers.courier import is_courier
    if not await is_courier(message.from_user.id):
        await state.clear()
        return
    query = parse_query(message.text)
    back = InlineKeyboardMarkup(inline_keyboard=_courier_back())
    if query is None or query[0] != "id":
        await message.answer("Buyurtma raqamini yozsangiz bo'ladi, masalan: 1234", reply_markup=back)
        return
    order = await database.get_order(int(query[1]))
    if order is None:
        await message.answer(f"❌ #{query[1]} raqamli buyurtma topilmadi. Boshqa raqam yozib ko'ring.",
                             reply_markup=back)
        return
    await state.clear()
    text, markup = courier_view(dict(order), message.from_user.id)
    await message.answer(text, reply_markup=markup, parse_mode="HTML")
    if order.get("latitude") and order.get("longitude"):
        try:
            await message.answer_location(latitude=order["latitude"], longitude=order["longitude"])
        except Exception:
            pass
