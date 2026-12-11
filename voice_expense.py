"""💸 Xarajatni ovoz bilan kiritish.

Egasi, 2026-12-01: "Umumiy xarajatlarni ham kiritishni o'rgan, faqat
buyurtmalarni emas, ularni kategoriyaga bo'lib" — «rasxodga 425 ming yozib
qo'y benzin uchun».

Ovoz bitta joydan (voice_order.on_voice): AI buyurtmami, xarajatmi ajratadi.
Xarajat bo'lsa shu yerga keladi: nomi, summasi va kategoriyasi bitta kartochkada,
hammasi tugma bilan o'zgaradi. «✅ Saqlash» bosilmaguncha hech narsa yozilmaydi.
Kategoriya — admin saytidagi ro'yxatdan; mosi bo'lmasa yangisi taklif qilinadi
(🆕) va faqat saqlanganda yaratiladi. Summani KOD tekshiradi: matnda shu son
eshitilmagan bo'lsa ogohlantiradi. Faqat to'liq admin.
"""
from __future__ import annotations

import html
import logging
import math
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="voice_expense")

NAME_MAX, CATEGORY_MAX, MAX_ITEMS = 200, 60, 10
MAX_AMOUNT = 10_000_000_000


class ExpenseStates(StatesGroup):
    review = State()
    edit = State()


RULES = """
- kind — "expense": do'kon XARAJATI aytilgan bo'lsa (rasxod, xarajat, chiqim, to'ladim, sarfladim, yozib qo'y: benzin, ijara,
  maosh, reklama, qadoq...); "order": mijoz buyurtmasi. Mijozga sotilgan mahsulot — buyurtma, do'konga olingan narsa — xarajat.
- expenses — faqat xarajatlar (buyurtmada bo'sh): name (nima uchun, qisqa: "Benzin"), amount (summa, son: "425 ming" → 425000,
  "1 million 200" → 1200000), currency ("usd" faqat dollar aytilgan bo'lsa, aks holda "uzs"), category (XARAJAT KATEGORIYALARI
  dagi AYNAN shu nom; mosi yo'q bo'lsa qisqa yangi nom, masalan "Transport"). Xarajatda mijoz va mahsulot maydonlari bo'sh."""

SCHEMA = {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["name", "amount", "currency", "category"],
    "properties": {"name": {"type": "string"}, "amount": {"type": "number"},
                   "currency": {"type": "string", "enum": ["uzs", "usd"]}, "category": {"type": "string"}}}}


async def categories() -> list[dict]:
    """The site's own categories, then the automatic kinds (id 'auto:kuryer'),
    which a hand-entered expense may take too (2026-12-02)."""
    try:
        own = await database.get_expense_categories()
    except Exception:
        logger.warning("Expense categories unavailable", exc_info=True)
        own = []
    return own + [{"id": "auto:" + k, "name": database.EXPENSE_KINDS[k]} for k in database.EXPENSE_KINDS_MANUAL]


def _plain(name: str) -> str:
    """«🚚 Kuryer» = «kuryer»: letters only."""
    return re.sub(r"[^\w']", "", str(name or "").lower())


def is_expense(raw: dict) -> bool:
    return raw.get("kind") == "expense" and bool(raw.get("expenses")) and not raw.get("items")


def full_admin(user_id: int) -> bool:
    """Never a limited staff member, whatever is opened to them right now."""
    return list.__contains__(ADMIN_IDS, user_id)


# ───────────────────────── AI javobi → kartochka ─────────────────────────

def _clean(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def amount_of(value) -> float:
    """A typed or heard sum in so'm: «425 ming», «1,2 mln», «425 000», 0 — not a sum."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        text = str(value or "").lower().replace(" ", " ")
        m = re.search(r"\d[\d\s]*(?:[.,]\d+)*", text)
        if not m:
            return 0.0
        digits = re.sub(r"\s", "", m.group(0))
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", digits):
            digits = re.sub(r"[.,]", "", digits)
        try:
            number = float(digits.replace(",", "."))
        except ValueError:
            return 0.0
        rest = text[m.end():]
        if re.match(r"\s*(mln|million|млн|миллион)", rest):
            number *= 1_000_000
        elif re.match(r"\s*(ming|минг|тысяч|тыс)", rest):
            number *= 1_000
    return round(number) if math.isfinite(number) and 1 <= number <= MAX_AMOUNT else 0.0


def heard(amount: float, text: str) -> bool:
    """Do the sum's own digits stand in what was heard («425 ming» → 425)?"""
    core = str(int(amount)).rstrip("0")
    return bool(core) and core in re.sub(r"\D", "", text)


def build(raw: dict, cats: list[dict], text: str, usd_rate: float | None) -> tuple[list[dict], list[str]]:
    by_name = {_plain(c["name"]): c for c in cats}
    items, warnings = [], []
    for e in (raw.get("expenses") or [])[:MAX_ITEMS]:
        name = _clean(e.get("name"), NAME_MAX) or "Xarajat"
        amount, usd = amount_of(e.get("amount")), 0.0
        if amount and not heard(amount, text):
            warnings.append(f"«{name}»: summa so'zlardan yig'ildi — solishtirib ko'ring")
        if e.get("currency") == "usd" and amount:
            usd, amount = amount, round(amount * usd_rate) if usd_rate else 0.0
            if not amount:
                warnings.append(f"«{name}»: dollar kursi olinmadi — summani so'mda yozing")
        cat = _clean(e.get("category"), CATEGORY_MAX)
        known = by_name.get(_plain(cat))
        items.append({"name": name, "amount": amount, "usd": usd, "category": known["name"] if known else cat,
                      "category_id": known["id"] if known else None})
    return items, warnings


def _som(v) -> str:
    return f"{int(round(float(v or 0))):,}".replace(",", " ")


def _category_text(it: dict) -> str:
    if not it.get("category"):
        return "kategoriyasiz"
    return html.escape(it["category"], quote=False) + ("" if it.get("category_id") else " 🆕")


def card(items: list[dict]) -> tuple[str, InlineKeyboardMarkup]:
    lines, rows = ["💸 <b>Xarajat — tekshirib saqlang</b>", ""], []
    for n, it in enumerate(items):
        usd = f" (${it['usd']:g})" if it.get("usd") else ""
        lines.append(f"{n + 1}. {html.escape(it['name'], quote=False)} — "
                     + (f"<b>{_som(it['amount'])} so'm</b>{usd}" if it["amount"] else "❓ <b>summa</b>")
                     + f"\n    🏷 {_category_text(it)}")
        tag = f"{n + 1}. " if len(items) > 1 else ""
        rows.append([InlineKeyboardButton(text=f"{tag}🏷 Kategoriya", callback_data=f"vex:cat:{n}"),
                     InlineKeyboardButton(text="💰 Summa", callback_data=f"vex:amount:{n}")])
        rows.append([InlineKeyboardButton(text=f"{tag}✏️ Nomi", callback_data=f"vex:name:{n}"),
                     InlineKeyboardButton(text="🗑 O'chirish", callback_data=f"vex:del:{n}")])
    if len(items) > 1:
        lines += ["", f"Jami: <b>{_som(sum(i['amount'] for i in items))} so'm</b>"]
    if any(i.get("category") and not i.get("category_id") for i in items):
        lines += ["", "<i>🆕 — yangi kategoriya, saqlaganda yaratiladi.</i>"]
    if items and all(i["amount"] for i in items):
        rows.append([InlineKeyboardButton(text="✅ Saqlash", callback_data="vex:save")])
    rows.append([InlineKeyboardButton(text="❌ Bekor qilish", callback_data="vex:cancel")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


# ───────────────────────── bot ─────────────────────────

async def start(message: Message, state: FSMContext, wait: Message, raw: dict, text: str, who: str, warn: str, cost_line: str) -> None:
    """From voice_order.on_voice, when an expense was said."""
    if not full_admin(message.from_user.id):
        await state.clear()
        await wait.edit_text("🔒 Xarajatni faqat to'liq admin kiritadi.")
        return
    rate = None
    if any(e.get("currency") == "usd" for e in raw.get("expenses") or []):
        try:
            import targets
            rate, _ = await targets.current_usd_rate()
        except Exception:
            logger.warning("USD rate unavailable for an expense", exc_info=True)
    items, warnings = build(raw, await categories(), text, rate)
    await state.set_data({"lang": (await state.get_data()).get("lang", "uz"), "exp": items})
    head = "📝 <b>Yozilgani</b>:" if who == "matn" else f"🎧 <b>Eshitilgani</b> ({who}):"   # typed (voice_order.TEXT_WHO)
    lines = [head, f"<blockquote expandable>{html.escape(text[:1500], quote=False)}</blockquote>", ""]
    lines += [("" if w.startswith("⚠️") else "⚠️ ") + html.escape(w, quote=False) for w in ([warn] if warn else []) + warnings]
    await wait.edit_text("\n".join(lines + [cost_line]), parse_mode="HTML")
    await _show(message, state)


async def _show(message: Message, state: FSMContext, edit: bool = False) -> None:
    items = (await state.get_data()).get("exp") or []
    await state.set_state(ExpenseStates.review)
    if not items:
        await state.clear()
        await message.answer("Xarajat qolmadi, hech narsa saqlanmadi.")
        return
    text, kb = card(items)
    if edit:
        try:
            await message.edit_text(text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return -1


@router.callback_query(F.data.startswith("vex:"))
async def on_button(cb: CallbackQuery, state: FSMContext):
    if not full_admin(cb.from_user.id):
        await cb.answer()
        return
    items = (await state.get_data()).get("exp")
    if not items:
        await cb.answer("Bu xarajat yopilgan. Ovozni qayta yuboring.", show_alert=True)
        return
    parts = cb.data.split(":")
    action, n = parts[1], _int(parts[2]) if len(parts) > 2 else 0
    if action == "cancel":
        await state.clear()
        await cb.answer()
        await cb.message.edit_text("❌ Bekor qilindi, hech narsa saqlanmadi.")
        return
    if action == "save":
        await cb.answer()
        await _save(cb, state, items)
        return
    if not 0 <= n < len(items):
        await cb.answer()
        return
    await cb.answer()
    if action == "del":
        items.pop(n)
        await state.update_data(exp=items)
        await _show(cb.message, state, edit=True)
    elif action == "cat":
        cats = await categories()
        rows = [[InlineKeyboardButton(text=("✅ " if c["id"] == items[n].get("category_id") else "") + c["name"][:50],
                                      callback_data=f"vex:set:{n}:{c['id']}")] for c in cats[:40]]
        rows += [[InlineKeyboardButton(text="➕ Yangi kategoriya", callback_data=f"vex:newcat:{n}")],
                 [InlineKeyboardButton(text="— Kategoriyasiz", callback_data=f"vex:set:{n}:0")],
                 [InlineKeyboardButton(text="🔙 Orqaga", callback_data=f"vex:back:{n}")]]
        await cb.message.edit_text(f"🏷 «{html.escape(items[n]['name'], quote=False)}» — kategoriyani tanlang:",
                                   reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    elif action == "set":
        cid = ":".join(parts[3:])                # "12" or "auto:kuryer"
        chosen = next((c for c in await categories() if str(c["id"]) == cid), None)
        items[n].update(category=chosen["name"] if chosen else "", category_id=chosen["id"] if chosen else None)
        await state.update_data(exp=items)
        await _show(cb.message, state, edit=True)
    elif action == "back":
        await _show(cb.message, state, edit=True)
    elif action in ("amount", "name", "newcat"):
        await state.update_data(exp_edit=[action, n])
        await state.set_state(ExpenseStates.edit)
        ask = {"amount": "💰 Summani yozing yoki ayting (425 000, 425 ming):", "name": "✏️ Nimaga sarflandi? Yozing yoki ayting:",
               "newcat": "➕ Yangi kategoriya nomini yozing yoki ayting:"}[action]
        await cb.message.answer(ask)


async def _save(cb: CallbackQuery, state: FSMContext, items: list[dict]) -> None:
    if not all(i["amount"] for i in items):
        await cb.message.answer("⚠️ Avval summani kiriting.")
        return
    await state.clear()                        # before writing: a second tap finds nothing to save
    done, failed = [], []
    for it in items:
        try:
            cid, kind = it.get("category_id"), None
            if isinstance(cid, str) and cid.startswith("auto:"):
                cid, kind = None, cid[5:]
            elif cid and not await database.expense_category_exists(cid):
                cid = None
            if not cid and not kind and it.get("category"):
                cid, _ = await database.add_expense_category(it["category"])
            await database.add_expense(it["name"], it["amount"], cid, kind)
            done.append(it)
        except Exception:
            logger.exception("Voice expense was not saved")
            failed.append(it)
    line = lambda it: f"• {html.escape(it['name'], quote=False)} — <b>{_som(it['amount'])} so'm</b> · 🏷 {_category_text(dict(it, category_id=1))}"
    text = []
    if done:
        text += ["✅ <b>Xarajatga yozildi</b>", *map(line, done), "", "<i>Admin saytida «Chiqimlar» bo'limida ko'rinadi.</i>"]
        logger.info("%d expense(s) added by voice by admin %s", len(done), cb.from_user.id)
    if failed:
        text += ["⚠️ <b>Saqlanmadi</b>, qayta kiriting:", *map(line, failed)]
    await cb.message.edit_text("\n".join(text), parse_mode="HTML")


async def _apply(message: Message, state: FSMContext, text: str) -> None:
    data = await state.get_data()
    items, (field, n) = data.get("exp") or [], data.get("exp_edit") or ["", -1]
    text = _clean(text, 300)
    if not 0 <= n < len(items) or not text:
        await _show(message, state)
        return
    if field == "amount":
        amount = amount_of(text)
        if not amount:
            await message.answer("⚠️ Summa tushunarsiz — masalan 425 000 yoki 425 ming")
            return
        items[n].update(amount=amount, usd=0.0)
    elif field == "name":
        items[n]["name"] = text[:NAME_MAX]
    else:
        name = text[:CATEGORY_MAX]
        known = next((c for c in await categories() if _plain(c["name"]) == _plain(name)), None)
        items[n].update(category=known["name"] if known else name, category_id=known["id"] if known else None)
    await state.update_data(exp=items)
    await _show(message, state)


@router.message(ExpenseStates.edit, F.text, ~F.text.startswith("/"))
async def on_text(message: Message, state: FSMContext):
    if full_admin(message.from_user.id):
        await _apply(message, state, message.text)


@router.message(ExpenseStates.edit, F.voice | F.audio | F.video_note)
async def on_voice(message: Message, state: FSMContext):
    import voice_order
    if not full_admin(message.from_user.id):
        return
    if voice_order._too_big(message):
        await message.answer("⚠️ Ovoz 5 daqiqa va 20 MB dan oshmasin.")
        return
    try:
        text, _, _ = await voice_order._hear(message, [])
    except Exception:
        logger.exception("Voice expense: edit by voice failed")
        text = ""
    if not text:
        await message.answer("⚠️ Ovozni tushuna olmadim, yozib yuboring.")
        return
    await message.answer(f"🎧 {html.escape(text[:300], quote=False)}", parse_mode="HTML")
    await _apply(message, state, text.rstrip(" .!"))


@router.message(ExpenseStates.review, F.voice | F.audio | F.video_note | (F.text & ~F.text.startswith("/")))
async def on_other(message: Message):
    if full_admin(message.from_user.id):
        await message.answer("☝️ Avval yuqoridagi xarajatni saqlang yoki bekor qiling.")
