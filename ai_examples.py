"""AI namunalar banki: "mijoz yozdi → biz shunday javob berdik" (egasi, 2026-12-01: "buni qanday qilib odamdek
o'qitish mumkin?" → jonli so'zlashuv, namunalar banki va «✏️ To'g'rilash» tugmasi).

Har mijoz xabariga eng o'xshash TOP ta TASDIQLANGAN namuna AI'ga ko'rsatiladi (bot, sayt, guruh, Instagram izoh va
Direct). Namuna faqat USLUB: narx va faktni AI katalogdan oladi, {narx} qolib ketsa — kod gapni olib tashlaydi.

Holatlar: draft (qoralama, AI ko'rmaydi) → on → off. Boshlang'ich 97 ta — qoralama; admin /namunalar da tasdiqlaydi.
Suhbatlar mavzusidagi «✏️ To'g'rilash»: bot shaxsiy chatga oxirgi savol-javobni yuboradi, admin yaxshirog'ini reply
qilib yozadi — darhol bankka (on). Telefon, @username va havoladagi shaxsiy ma'lumot saqlashdan oldin yashiriladi.

Hech bir funksiya xato ko'tarmaydi: bank ishlamasa ham suhbat davom etadi.
"""
from __future__ import annotations

import html
import logging
import re
import time

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database
from config import ADMIN_IDS
from translit import cyr_to_lat, lat_to_cyr

logger = logging.getLogger(__name__)
router = Router(name="ai_examples")

TOP = 5
MIN_SCORE = 0.22
CACHE_SECONDS = 60
PAGE = 8
TEXT_MAX = 600
SITUATIONS = {"salom": "Salom", "rahmat": "Rahmat", "qisqa": "Qisqa gap", "narx": "Narx, bormi", "aksiya": "Aksiya",
              "maslahat": "Maslahat", "retsept": "Retsept", "sogliq": "Sog'liq", "yetkazish": "Yetkazish",
              "manzil": "Manzil", "tolov": "To'lov", "buyurtma": "Buyurtma", "shikoyat": "Norozilik",
              "noaniq": "Tushunarsiz", "admin": "Admin to'g'rilagan"}

_table_ready = False
_cache: dict = {"at": float("-inf"), "rows": []}


async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS ai_examples (
            id SERIAL PRIMARY KEY,
            seed_key TEXT UNIQUE,
            situation TEXT NOT NULL DEFAULT 'admin',
            lang TEXT NOT NULL DEFAULT 'uz',
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            bad_answer TEXT,
            status TEXT NOT NULL DEFAULT 'draft',
            by_admin BIGINT,
            created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            updated_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
        )
    """)
    from ai_examples_seed import REMOVED, SEED
    await conn.executemany(
        """INSERT INTO ai_examples (seed_key, situation, lang, question, answer) VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (seed_key) DO NOTHING""", list(SEED))
    await conn.execute("DELETE FROM ai_examples WHERE seed_key = ANY($1::text[]) AND by_admin IS NULL", list(REMOVED))
    _table_ready = True


# ─────────────────────────────── tanlash ───────────────────────────────

def _plain(text: str | None) -> str:
    text = re.sub(r"https?://\S+|@[\w.]+|\[[^\]]*\]", " ", text or "").lower()
    text = cyr_to_lat(text).lower() if re.search("[а-яёўқғҳ]", text) else text
    text = re.sub(r"['ʻʼ’‘`]", "", text)
    for a, b in (("sh", "w"), ("x", "h"), ("q", "k"), ("ts", "s")):      # "wunaqa", "рахмат", "кандай" — bir xil o'qiladi
        text = text.replace(a, b)
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _grams(text: str) -> set[str]:
    out = set()
    for word in text.split():
        padded = f" {word} "
        out |= {padded[i:i + 3] for i in range(len(padded) - 2)}
    return out


def score(question: str, example: str) -> float:
    """0…1: uch harfli bo'laklar o'xshashligi (so'z qo'shimchasi va yozuv farqiga chidamli)."""
    a, b = _grams(_plain(question)), _grams(_plain(example))
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def pick(question: str, rows: list[dict], lang: str, top: int = TOP) -> list[dict]:
    """Eng o'xshash namunalar, yaxshisi birinchi. Ruscha savolga ruscha, qolganiga o'zbekcha."""
    want = "ru" if lang == "ru" else "uz"
    ranked = sorted(((score(question, r["question"]), r) for r in rows if r["lang"] == want),
                    key=lambda p: (-p[0], -p[1]["id"]))
    return [r for s, r in ranked[:top] if s >= MIN_SCORE]


def _language(text: str) -> str:
    try:
        from ai_sales import customer_language
        return customer_language(text) or ("uz_cyr" if re.search("[а-яёўқғҳ]", text or "", re.IGNORECASE) else "lat")
    except Exception:
        return "lat"


def render(question: str, chosen: list[dict], lang: str) -> str:
    if not chosen:
        return ""
    def show(text: str) -> str:
        return lat_to_cyr(text) if lang == "uz_cyr" else text
    lines = [f"MIJOZ: {show(r['question'])}\nBIZ: {show(r['answer'])}" for r in chosen]
    return ("[NAMUNALAR — shu ohangda, shunday qisqa yoz. So'zma-so'z ko'chirma; narx, mahsulot va faktni faqat katalog "
            "va vositalardan ol ({narx} kabi belgilarni yozma). Vaziyat boshqa bo'lsa — namunaga emas, vaziyatga qara]\n"
            + "\n".join(lines))


async def _rows() -> list[dict]:
    if time.monotonic() - _cache["at"] < CACHE_SECONDS:
        return _cache["rows"]
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch("SELECT id, lang, question, answer FROM ai_examples WHERE status = 'on'")
    _cache.update(at=time.monotonic(), rows=[dict(r) for r in rows])
    return _cache["rows"]


async def block(question: str | None) -> str:
    """Shu xabarga namunalar bloki yoki "" (tasdiqlangani yo'q, o'xshashi yo'q, xato)."""
    try:
        text = (question or "").strip()
        rows = await _rows() if text else []
        lang = _language(text)
        return render(text, pick(text, rows, lang), lang)
    except Exception:
        logger.warning("AI examples unavailable", exc_info=True)
        return ""


_PLACEHOLDER = re.compile(r"[^.!?\n]*\{[a-z_' ]+\}[^.!?\n]*[.!?]?\s*", re.IGNORECASE)


def without_placeholders(reply: str) -> str:
    """Namunadagi {narx} javobda qolib ketsa — o'sha gap olinadi."""
    if not reply or "{" not in reply:
        return reply
    rest = _PLACEHOLDER.sub("", reply).strip()
    return rest if re.search(r"\w", rest) else re.sub(r"\{[a-z_' ]+\}", "", reply, flags=re.IGNORECASE).strip()


# ─────────────────────────────── saqlash ───────────────────────────────

def mask(text: str) -> str:
    """Namuna boshqa mijozlarga ham ko'rinadigan uslubga aylanadi — shaxsiy ma'lumot qolmasin."""
    text = re.sub(r"\[[^\]]*\]", " ", text or "")
    text = re.sub(r"(?<!\d)\+?\d(?:[\s\-()]*\d){6,}(?!\d)",
                  lambda m: m.group(0) if "993641343" in re.sub(r"\D", "", m.group(0)) else "…", text)
    text = re.sub(r"(?<![\w/.])@(?!ketoshop)[\w.]+", "…", text)
    return " ".join(text.split())[:TEXT_MAX]


async def add(question: str, answer: str, admin_id: int, bad: str | None = None) -> int:
    answer = (answer or "").strip()[:TEXT_MAX]
    question = mask(question)
    lang = _language(answer)
    if lang == "uz_cyr":                 # o'zbekcha namunalar lotinda turadi, kirillga kod o'giradi
        answer, question = cyr_to_lat(answer), cyr_to_lat(question)
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        row = await conn.fetchval(
            """INSERT INTO ai_examples (lang, question, answer, bad_answer, status, by_admin)
               VALUES ($1, $2, $3, $4, 'on', $5) RETURNING id""",
            "ru" if lang == "ru" else "uz", question, mask(answer),
            mask(bad) if bad else None, admin_id)
    _cache["at"] = float("-inf")
    return int(row)


async def update(example_id: int, admin_id: int, *, status: str | None = None, answer: str | None = None) -> bool:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        done = await conn.fetchval(
            """UPDATE ai_examples SET status = COALESCE($2, status), answer = COALESCE($3, answer), by_admin = $4,
                      updated_at = NOW() AT TIME ZONE 'UTC' WHERE id = $1 RETURNING id""",
            example_id, status, (answer or "").strip()[:TEXT_MAX] or None, admin_id)
    _cache["at"] = float("-inf")
    return done is not None


async def approve(ids: list[int], admin_id: int) -> int:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch(
            """UPDATE ai_examples SET status = 'on', by_admin = $2, updated_at = NOW() AT TIME ZONE 'UTC'
               WHERE id = ANY($1::int[]) AND status = 'draft' RETURNING id""", ids, admin_id)
    _cache["at"] = float("-inf")
    return len(rows)


async def counts() -> dict:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        return {r["status"]: int(r["n"]) for r in
                await conn.fetch("SELECT status, COUNT(*) AS n FROM ai_examples GROUP BY status")}


async def _drafts(limit: int = PAGE) -> list[dict]:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        return [dict(r) for r in await conn.fetch(
            "SELECT * FROM ai_examples WHERE status = 'draft' ORDER BY id LIMIT $1", limit)]


async def _one(example_id: int) -> dict | None:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        row = await conn.fetchrow("SELECT * FROM ai_examples WHERE id = $1", example_id)
    return dict(row) if row else None


# ─────────────────────────────── /namunalar ───────────────────────────────

def _e(text) -> str:
    return html.escape(str(text or ""), quote=False)


async def _page(admin_note: str = "") -> tuple[str, InlineKeyboardMarkup]:
    rows, n = await _drafts(), await counts()
    head = (f"{admin_note}🗣 <b>AI namunalari</b>\n✅ ishlayapti: <b>{n.get('on', 0)}</b> · "
            f"📝 ko'rilmagan: <b>{n.get('draft', 0)}</b> · ❌ olingan: {n.get('off', 0)}\n")
    if not rows:
        return head + "\nHammasi ko'rib chiqildi 🎉\nYangi namuna: suhbat ostidagi «✏️ To'g'rilash».", \
            InlineKeyboardMarkup(inline_keyboard=[])
    lines = [f"<b>{i}.</b> {_e(SITUATIONS.get(r['situation'], r['situation']))}\n👤 {_e(r['question'])}\n🌿 {_e(r['answer'])}"
             for i, r in enumerate(rows, 1)]
    text = head + "\n" + "\n\n".join(lines) + "\n\nYoqmaganini raqamidan ochib o'zgartirsangiz bo'ladi, keyin qolganini tasdiqlaysiz."
    numbers = [InlineKeyboardButton(text=f"✏️ {i}", callback_data=f"aiex:open:{r['id']}") for i, r in enumerate(rows, 1)]
    ids = f"{rows[0]['id']}-{rows[-1]['id']}"
    return text, InlineKeyboardMarkup(inline_keyboard=[
        *(numbers[i:i + 4] for i in range(0, len(numbers), 4)),
        [InlineKeyboardButton(text=f"✅ Shu {len(rows)} tasi ma'qul", callback_data=f"aiex:ok:{ids}")]])


def _card(r: dict) -> tuple[str, InlineKeyboardMarkup]:
    text = (f"✏️ <b>Namuna #n{r['id']}</b> · {_e(SITUATIONS.get(r['situation'], r['situation']))}\n\n"
            f"👤 {_e(r['question'])}\n🌿 {_e(r['answer'])}\n\n"
            "O'zgartirish uchun shu xabarga <b>reply</b> qilib yaxshiroq javobni yozsangiz bo'ladi.")
    return text, InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Ma'qul", callback_data=f"aiex:on:{r['id']}"),
        InlineKeyboardButton(text="❌ Kerak emas", callback_data=f"aiex:off:{r['id']}")],
        [InlineKeyboardButton(text="◀️ Ro'yxat", callback_data="aiex:list:0")]])


@router.message(Command("namunalar"), F.chat.type == "private")
async def cmd_examples(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    text, kb = await _page()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("aiex:"))
async def cb_examples(cb: CallbackQuery):
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer()
        return
    _, action, value = (cb.data or "").split(":", 2)
    note = ""
    if action == "open":
        row = await _one(int(value))
        if row:
            text, kb = _card(row)
            await cb.message.answer(text, parse_mode="HTML", reply_markup=kb)
        await cb.answer()
        return
    if action == "ok":
        first, last = map(int, value.split("-"))
        done = await approve([r["id"] for r in await _drafts(PAGE) if first <= r["id"] <= last], cb.from_user.id)
        note = f"✅ {done} ta tasdiqlandi\n\n"
    elif action in ("on", "off"):
        await update(int(value), cb.from_user.id, status=action)
        await cb.answer("✅ Tasdiqlandi" if action == "on" else "❌ Olindi")
        await cb.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="◀️ Ro'yxat", callback_data="aiex:list:0")]]))
        return
    text, kb = await _page(note)
    try:
        await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    except Exception:
        await cb.message.answer(text, parse_mode="HTML", reply_markup=kb)
    await cb.answer()


# ─────────────────────────── «✏️ To'g'rilash» ───────────────────────────

def fix_button(buyer_id: int) -> InlineKeyboardButton:
    return InlineKeyboardButton(text="✏️ To'g'rilash", callback_data=f"aifix:{buyer_id}")


async def _dialog(dialog_id: int | None = None, user_id: int | None = None) -> dict | None:
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT id, user_id, question, answer FROM ai_dialog
               WHERE answer <> '' AND ($1::int IS NULL OR id = $1) AND ($2::bigint IS NULL OR user_id = $2)
               ORDER BY id DESC LIMIT 1""", dialog_id, user_id)
    return dict(row) if row else None


@router.callback_query(F.data.startswith("aifix:"))
async def cb_fix(cb: CallbackQuery):
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer("Faqat adminlar uchun")
        return
    row = await _dialog(user_id=int((cb.data or "").split(":", 1)[1]))
    if not row:
        await cb.answer("AI javobi topilmadi", show_alert=True)
        return
    try:
        await cb.bot.send_message(
            cb.from_user.id,
            f"✏️ <b>AI javobini to'g'rilash #d{row['id']}</b>\n\n👤 {_e(row['question'][:900])}\n🤖 {_e(row['answer'][:1500])}\n\n"
            "Siz qanday javob bergan bo'lardingiz? Shu xabarga <b>reply</b> qilib yozsangiz bo'ladi. AI keyingi safar "
            "shunga o'xshatib yozadi. Mijozga hech narsa ketmaydi.", parse_mode="HTML")
        await cb.answer("Shaxsiy chatingizga yubordim ✏️")
    except Exception:
        await cb.answer("Avval botga /start yozsangiz, shaxsiy chatga yuboraman.", show_alert=True)


_TOKEN = re.compile(r"#([dn])(\d+)")


def _reply_token(message: Message) -> tuple[str, int] | None:
    replied = getattr(message, "reply_to_message", None)
    if (message.chat.type != "private" or message.from_user.id not in ADMIN_IDS or replied is None
            or not (replied.from_user and replied.from_user.is_bot) or not (message.text or "").strip()
            or message.text.startswith("/")):
        return None
    text = replied.text or ""
    if not text.startswith("✏️ "):
        return None
    m = _TOKEN.search(text.split("\n", 1)[0])
    return (m.group(1), int(m.group(2))) if m else None


@router.message(lambda m: _reply_token(m) is not None)
async def on_better_answer(message: Message):
    kind, ident = _reply_token(message)
    try:
        if kind == "n":
            ok = await update(ident, message.from_user.id, status="on", answer=message.text)
            await message.answer("✅ Saqlandi, AI shunday javob beradi." if ok else "Namuna topilmadi.")
            return
        row = await _dialog(dialog_id=ident)
        if not row:
            await message.answer("Suhbat topilmadi.")
            return
        new_id = await add(row["question"], message.text, message.from_user.id, bad=row["answer"])
        await message.answer(f"✅ Namunaga qo'shildi (#n{new_id}). AI keyingi o'xshash savolda shunga qaraydi.\n"
                             f"O'chirish: /namuna_ochir {new_id}")
    except Exception:
        logger.exception("AI example not saved")
        await message.answer("Saqlab bo'lmadi, birozdan keyin qayta yozsangiz bo'ladi.")


@router.message(Command("namuna_ochir"), F.chat.type == "private")
async def cmd_delete(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    m = re.search(r"\d+", message.text or "")
    ok = bool(m) and await update(int(m.group(0)), message.from_user.id, status="off")
    await message.answer("❌ Olindi, AI endi bu namunaga qaramaydi." if ok else "Misol: /namuna_ochir 105")
