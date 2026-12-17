"""👥 Xodim rollari (egasi, 2026-12-01: "bizda adminlar uchun rollar ham kerak
ekan, va barchaga o'ziga berilgan rollarga tegishli bo'limlar ochiladi").

To'liq admin — config.ADMIN_IDS, hamma narsa, hech nima o'zgarmadi. Boshqa
xodimga bitta yoki bir nechta ROL beriladi (SECTIONS); u ADMIN_IDS ga tushmaydi:
adminlarga ketadigan hisobot va xabarlar unga bormaydi. Saqlanishi: admins.role
= 'staff' (faqat Call Centre bo'lsa 'operator'), admins.sections = "orders,stats".

Qanday ochiladi: GrantMiddleware har bir tugma/buyruq/kiritma uchun qaraydi —
xodim roliga kirsa, shu bitta harakat davomida u `in ADMIN_IDS` tekshiruvidan
o'tadi (config.AdminIds). Ro'yxatda YO'Q hamma narsa yopiq: yangi admin tugmasi
xodimga o'z-o'zidan ochilib qolmaydi.

Hech bir rolda yo'q (faqat to'liq admin): adminlar va rollar, hammaga xabar
(broadcast, aksiya e'loni, video), buyurtmani o'chirish, bloklash,
tokenlar/kalitlar, maqsadlarni o'zgartirish, yetkazish narxlari, /admin sayti (parol bilan).
"""
from __future__ import annotations

import logging
import re
from contextvars import ContextVar

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

import config
from config import ADMIN_IDS, OPERATOR_IDS, STAFF_SECTIONS

logger = logging.getLogger(__name__)

# key: (nomi, nima qiladi, tugmalar, holatlar, buyruqlar). Tugma: aniq matn, yoki
# oxiri * bo'lsa — shu bilan boshlanadi.
SECTIONS: dict[str, dict] = {
    "courier": {
        "icon": "🚚", "name": "Kuryer",
        "about": "kuryer paneli, buyurtma kartochkalari, «Yo'lga chiqdi» / «Yetkazildi», marshrut",
        "calls": (), "states": (), "commands": ()},            # handlers/courier.py o'zi tekshiradi
    "callcentre": {
        "icon": "📞", "name": "Call Centre operatori",
        "about": "Call Centre CRM: o'z qo'ng'iroqlari, KPI va daromadi",
        "calls": (), "states": (), "commands": ()},            # call_centre.py o'zi tekshiradi
    "orders": {
        "icon": "📦", "name": "Buyurtmalar",
        "about": "buyurtma kartochkalari, holatini o'zgartirish, tahrirlash, qo'lda va ovozli buyurtma, mijozga yozish",
        "calls": ("admin_menu:products", "admin:orders", "admin:orders:*", "seller_order:*", "order_act:*", "oedit:*", "oe:*",
                  "msgclient:*", "admin:manual_order", "mancat:*", "manprod:*", "manualback", "manualpop", "manualfinish",
                  "manualpay:*", "manualdel:*", "manualstatus:*", "manualconfirm:*", "voice_order:start", "vord:*", "ved:*"),
        "states": ("AdminStates:manual_*", "VoiceStates:*", "OrderEditStates:*", "MessageClientStates:*"),
        "commands": ("ovozli_buyurtma",)},
    "b2b": {
        "icon": "🏢", "name": "B2B savdo",
        "about": "optom buyurtma, optom narxlar, B2B savdolar ro'yxati",
        "calls": ("admin_menu:products", "admin:b2b_*", "admin:b2bprice:*", "b2bc:*", "b2bswap:*", "b2beritritol:*", "b2bconfirm:*",
                  "mancat:*", "manprod:*", "manualback", "manualpop", "manualfinish"),
        "states": ("AdminStates:b2b_*", "AdminStates:manual_pick_*", "AdminStates:manual_quantity", "AdminStates:manual_discount"),
        "commands": ()},
    "products": {
        "icon": "🛍", "name": "Mahsulotlar",
        "about": "mahsulot va to'plam qo'shish, nomi, rasmi, narxi, qoldig'i; ombor ro'yxati",
        "calls": ("admin_menu:products", "seller:add_product", "selcat:*", "unit:*", "saletype:*", "seller:add_set", "setcat:*",
                  "setprod:*", "set_back_to_cats", "set_remove_last", "set_finish_items", "set_skip_photo", "seller:my_products",
                  "seller_prods_page:*", "seller:find_prod", "seller:find_again", "view_prod:*", "edit_prod:*", "editf:*", "editcat:*", "editunit:*",
                  "editsaletype:*", "edit_media:*", "del_media:*", "add_media:*", "del_prod:*", "confirm_del:*", "plink:*"),
        "states": ("AddProductStates:*", "EditProductStates:*", "AddSetStates:*", "ProductLinkStates:*"),
        "commands": ("ombor", "mahsulot_havola")},
    "stats": {
        "icon": "📊", "name": "Hisobotlar",
        "about": "statistika, oylik hisobot, mahsulot savdosi, qayta sotuv, Excel, narx ro'yxati",
        "calls": ("admin_menu:stats", "admin:stats", "admin:stats:*", "admin:monthly_stats", "admin:monthly_stats:*", "admin:targets",
                  "admin:product_sales", "admin:retention", "retstat:*", "admin:excel", "admin:excel:*", "admin:list_quote",
                  "listquote:*", "ordorig:*"),
        "states": ("AdminStates:list_quote_input",),
        "commands": ("mahsulot_savdosi", "qayta_sotuv", "buyurtma_manba")},
    "customers": {
        "icon": "💬", "name": "Mijozlar va xabarlar",
        "about": "mijozlar ro'yxati, botga yozilgan xabarlarga javob, sharhlar",
        "calls": ("admin_menu:users", "admin:users", "admin:users:*", "admin:user_detail:*",
                  "admin:msgs", "admin:msgs:*", "admin:msg:*", "freereply:*", "freecancel:*", "sharh:*"),
        "states": ("SupportReplyStates:*",),
        "commands": ("xabarlar", "sharhlar")},
    "marketing": {
        "icon": "🚀", "name": "Marketing",
        "about": "chegirma, aksiya (e'lonsiz), Keto holati, blogerlar, referallar",
        "calls": ("admin_menu:marketing", "admin:bulk_discount", "bulkcat:*", "bulkdisc:*", "admin:keto", "admin:promo", "admin:promo:*",
                  "admin:bloger", "admin:bloger:*", "admin:referrals", "refstat:*", "refstat_list"),
        "states": ("AdminStates:bulk_discount_*", "PromoAdminStates:*", "BloggerAdminStates:*"),
        "commands": ("blogerlar", "referallar")},
    "ads": {
        "icon": "📣", "name": "Reklama va havolalar",
        "about": "Meta reklama natijalari, havolalar, leadlar",
        "calls": ("admin_menu:ads", "ads:*", "adsv:*", "shoplnk:*", "adsrc:*", "adm_ads:*", "plink:*"),
        "states": ("AdsMenuStates:link_name", "ProductLinkStates:*"),
        "commands": ("reklama", "reklama_manba", "reklama_havola", "sayt_havola", "sayt_havolalar", "mahsulot_havola")},
}
KEYS = tuple(SECTIONS)

# Bo'lim ichida ham faqat to'liq admin: hammaga xabar, o'chirish, kalitlar.
FULL_ONLY = ("admin:promo:announce:*", "admin:bloger:del*", "admin:bloger:send:*", "adm_ads:token*")

current: ContextVar[frozenset] = ContextVar("staff_sections", default=frozenset())


# ───────────────────────── kimda nima bor ─────────────────────────

def parse(raw) -> frozenset:
    return frozenset(k for k in str(raw or "").split(",") if k in SECTIONS)


def join(sections) -> str:
    return ",".join(k for k in KEYS if k in sections)


def sections_of(user_id: int | None) -> frozenset:
    """The roles of a limited staff member; empty for a full admin and for buyers."""
    if user_id is None or list.__contains__(ADMIN_IDS, user_id):
        return frozenset()
    own = STAFF_SECTIONS.get(user_id) or frozenset()
    return own | {"callcentre"} if user_id in OPERATOR_IDS else own


def has(user_id: int | None, key: str) -> bool:
    return key in sections_of(user_id)


def staff_with(key: str) -> list[int]:
    return [u for u in STAFF_SECTIONS if has(u, key)]


def title(sections) -> str:
    return " · ".join(f"{SECTIONS[k]['icon']} {SECTIONS[k]['name']}" for k in KEYS if k in sections)


def icons(sections) -> str:
    return "".join(SECTIONS[k]["icon"] for k in KEYS if k in sections)


# Tugmadagi belgilar: bitta son (bitlar), qoralama hech qayerda saqlanmaydi.
def to_mask(sections) -> int:
    return sum(1 << i for i, k in enumerate(KEYS) if k in sections)


def from_mask(mask: int) -> frozenset:
    return frozenset(k for i, k in enumerate(KEYS) if mask >> i & 1)


# ───────────────────────── nima ochiq ─────────────────────────

def _match(value: str, patterns) -> bool:
    return any(value.startswith(p[:-1]) if p.endswith("*") else value == p for p in patterns)


def _any(sections, kind: str, value: str) -> bool:
    return any(_match(value, SECTIONS[k][kind]) for k in sections)


def call_allowed(sections, data: str) -> bool:
    if not sections or _match(data, FULL_ONLY):
        return False
    if data == "admin_panel":
        return bool(panel_rows(sections))
    return _any(sections, "calls", data)


def command_of(text: str | None) -> str:
    m = re.match(r"/([A-Za-z0-9_]+)", text or "")
    return m.group(1).lower() if m else ""


def command_allowed(sections, command: str) -> bool:
    if command == "admin":
        return bool(panel_rows(sections))
    return _any(sections, "commands", command)


def event_allowed(sections, event, raw_state: str | None) -> bool:
    if not sections:
        return False
    if isinstance(event, CallbackQuery):
        return call_allowed(sections, event.data or "")
    command = command_of(event.text or event.caption)
    if command and command_allowed(sections, command):
        return True
    # «/skip», «/cancel» — kiritish paytidagi buyruqlar ham shu holatga tegishli
    return bool(raw_state) and (not command or command in ("skip", "cancel")) and _any(sections, "states", raw_state)


def _private(event) -> bool:
    chat = event.chat if isinstance(event, Message) else getattr(event.message, "chat", None)
    return getattr(chat, "type", None) == "private"


COURIER_ONLY = frozenset({"courier"})


class GrantMiddleware(BaseMiddleware):
    """Opens one action to a staff member whose role covers it."""

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        sections = sections_of(user.id) if user else frozenset()
        if not sections and user and user.id in config.COURIER_TABLE_IDS \
                and not list.__contains__(ADMIN_IDS, user.id):
            sections = COURIER_ONLY          # /addcourier kuryeri: faqat kuryer menyusi
        if not sections or not _private(event):
            return await handler(event, data)
        shown = current.set(sections)
        grant = config.STAFF_GRANT.set(user.id if event_allowed(sections, event, data.get("raw_state")) else None)
        try:
            return await handler(event, data)
        finally:
            config.STAFF_GRANT.reset(grant)
            current.reset(shown)


# ───────────────────────── menyular ─────────────────────────

MENUS = (("stats", "📊 Statistika va Hisobot"), ("products", "📦 Mahsulot va Buyurtma"), ("users", "👥 Foydalanuvchilar"),
         ("marketing", "🚀 Marketing va Aksiya"), ("ads", "📣 Reklama va havolalar"))


def panel_rows(sections) -> list[list[InlineKeyboardButton]]:
    return [[InlineKeyboardButton(text=text, callback_data=f"admin_menu:{key}")] for key, text in MENUS
            if _any(sections, "calls", f"admin_menu:{key}")]


def direct_rows(sections) -> list[list[InlineKeyboardButton]]:
    """Kuryer and Call Centre open in their own window."""
    from keyboards import courier_panel_button
    rows = []
    if "courier" in sections:
        button = courier_panel_button()
        if button:
            rows.append([button])
        rows.append([InlineKeyboardButton(text="📦 Kuryer: yangi buyurtmalar", callback_data="courier:new_orders"),
                     InlineKeyboardButton(text="🚚 Meniki", callback_data="courier:my_orders")])
    if "callcentre" in sections and config.WEBAPP_URL:
        rows.append([InlineKeyboardButton(text="📞 Call Centre CRM", web_app=WebAppInfo(url=f"{config.WEBAPP_URL}/callcentre"))])
    return rows


def main_menu_rows(sections) -> list[list[InlineKeyboardButton]]:
    """What a staff member gets under the buyers' main menu."""
    rows = direct_rows(sections)
    if "orders" in sections:
        rows.append([InlineKeyboardButton(text="🎤 Ovozli buyurtma", callback_data="voice_order:start")])
    if panel_rows(sections):
        rows.append([InlineKeyboardButton(text="🛠 Ish paneli", callback_data="admin_panel")])
    return rows


def trim(keyboard: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    """An admin menu as the current person may use it (full admins: as it is)."""
    sections = current.get()
    if not sections:
        return keyboard
    rows = [[b for b in row if b.callback_data == "main_menu" or (b.callback_data and call_allowed(sections, b.callback_data))]
            for row in keyboard.inline_keyboard]
    return InlineKeyboardMarkup(inline_keyboard=[r for r in rows if r])


# ───────────────────────── yuklash va berish ─────────────────────────

async def load() -> None:
    import database
    STAFF_SECTIONS.clear()
    for row in await database.get_staff_rows():
        sections = parse(row["sections"]) | ({"callcentre"} if row["role"] == "operator" else set())
        if sections and not list.__contains__(ADMIN_IDS, row["user_id"]):
            STAFF_SECTIONS[row["user_id"]] = frozenset(sections)
    if STAFF_SECTIONS:
        logger.info("Loaded %d staff member(s) with roles", len(STAFF_SECTIONS))
    try:
        async with database.pool.acquire() as conn:
            rows = await conn.fetch("SELECT user_id FROM couriers")
        config.COURIER_TABLE_IDS.clear()
        config.COURIER_TABLE_IDS.update(int(r["user_id"]) for r in rows)
    except Exception:
        logger.warning("Courier list not loaded", exc_info=True)


def commands_for(sections) -> list:
    """The «/» menu of a staff member: only the commands of their roles."""
    from aiogram.types import BotCommand
    from keyboards import ADMIN_COMMANDS, OPERATOR_COMMAND
    out = [OPERATOR_COMMAND] if "callcentre" in sections else []
    if "courier" in sections:
        out.append(BotCommand(command="courier", description="🚚 Kuryer paneli"))
    if panel_rows(sections):
        out.append(BotCommand(command="admin", description="🛠 Ish paneli"))
    return out + [c for c in ADMIN_COMMANDS if c.command != "admin" and _any(sections, "commands", c.command)]


async def drop_state(user_id: int) -> None:
    """An unfinished admin step must not outlive the right to it."""
    import database
    try:
        async with database.pool.acquire() as conn:
            await conn.execute("DELETE FROM fsm_state WHERE key LIKE $1", f"%:{int(user_id)}:{int(user_id)}")
    except Exception:
        logger.warning("FSM state of %s not cleared", user_id, exc_info=True)


# Egasi so'ragan birinchi kuryer (2026-12-01). Bir marta beriladi: keyin botdan
# olib tashlansa, restart qaytarmaydi.
SEED = ((556294378, frozenset({"courier"})),
        # Yangi kuryer (egasi, 2026-12-17): faqat kuryer paneli, pul/moliya ko'rinmaydi.
        (490549871, frozenset({"courier"})))


async def seed(bot) -> None:
    import database
    import call_centre_bot
    for user_id, sections in SEED:
        key = f"staff-role-seed:{user_id}"
        try:
            if not await database.claim_release_notes(key):
                continue
            if sections_of(user_id) or list.__contains__(ADMIN_IDS, user_id):
                continue
            await call_centre_bot.apply_role(bot, user_id, "staff", None, sections)
        except Exception:
            logger.exception("Staff role seed for %s failed", user_id)
            try:
                await database.release_release_notes(key)
            except Exception:
                pass


def welcome_text(sections) -> str:
    lines = ["👋 <b>Sizga Keto Shop xodimi sifatida ruxsat berildi.</b>", "", "Sizning rollaringiz:"]
    lines += [f"{SECTIONS[k]['icon']} <b>{SECTIONS[k]['name']}</b> — {SECTIONS[k]['about']}" for k in KEYS if k in sections]
    return "\n".join(lines + ["", "Bo'limlaringiz bosh menyuda: /start"])
