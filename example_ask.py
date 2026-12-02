"""AI o'zi so'raydi: kun davomida adminlarga bir tugmalik savollar (egasi, 2026-12-02: "biz bittalab alohida yozib
o'tira olmaymiz, sen o'zing, so'rab tur kun davomida").

SLOTS vaqtlarida (Toshkent) navbatma-navbat:
  * pick — kechagi-bugungi haqiqiy suhbatlardan eng sun'iy chiqqan 2 ta javob (PICKS), har birida ikki jonli variant.
    Har biriga bitta tugma: 1️⃣ / 2️⃣ / 👌 hozirgisi yaxshi / ⏭. Tanlangani ai_examples bankiga tushadi. O'zi yozmoqchi
    bo'lgan admin suhbat ostidagi «✏️ To'g'rilash» dan foydalanadi.
  * pack — 10 ta boshlang'ich namuna: yoqmaganini ❌, qolgani bitta tugma bilan tasdiqlanadi.
Tezlik (egasi, 2026-12-02: "sinovni 2 x ga ko'paytirsak"): kartochka soni emas, ichidagisi ikki baravar.

Egasi, 2026-12-02: "kuniga 100 ta variant ko'rsatib tur bu juda qulay ekan, men senga bo'ladi bo'lmasligini aytib
turaman" — har soat (09:00–21:00), kartochka faqat egasiga (ai_sales.OWNER_IDS): kuniga ~100 ta (navbatma-navbat
PICKS ta suhbat va PACK ta tayyor namuna; tayyor namunalar tugasa — faqat suhbatlar).

Kartochka ovozsiz boradi; birinchi javob hammasida yopadi. Oxirgi MAX_OPEN ta savol javobsiz bo'lsa,
yangisi yuborilmaydi (to'planib qolmasin). Mijozga hech narsa ketmaydi. Variantlarni hozirgi GPT modeli yozadi; fakt
qo'shib yuborsa (asl javobda yo'q raqam) — o'sha variant tashlanadi.

/namuna_sorov on | off | hozir
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import re
from datetime import datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import ai_examples
import database
from config import ADMIN_IDS

logger = logging.getLogger(__name__)
router = Router(name="example_ask")

SETTING = "example_ask"
TZ = timedelta(hours=5)
SLOTS = tuple((h, 0) for h in range(9, 22))    # har soat 09:00–21:00 — 13 marta
SLOT_WINDOW = 45                    # daqiqa: server kechroq yonsa ham shu oraliqda yuboriladi
MAX_OPEN = 4                        # bir soatda 2 ta kartochka ketishi mumkin
OPEN_HOURS = 20                     # shundan eski javobsiz savol endi to'sqinlik qilmaydi
LOOK_BACK_HOURS = 36
PACK = 10
PICKS = 6
PER_CARD = 3
ANSWER_SHOWN = 160                  # kartochkada hozirgi javobdan shuncha belgi (6 suhbat 4096 ga sig'sin)
VARIANT_MAX = 220
USAGE_TAG = " · o'qitish"

RULES = """Sen Ketoshop (keto va PP mahsulotlari do'koni) sotuvchisining javobini jonli odamnikiga aylantirasan.
Senga MIJOZ xabari va do'konning HOZIRGI JAVOBI beriladi. Ikki xil yaxshiroq javob yoz (variants).

- Toshkentda telefonda yozishadigan xushmuomala sotuvchidek: qisqa, oddiy, iliq so'zlashuv. Ko'pi bilan 2 gap,
  180 belgi. Ro'yxat, muqaddima, umumiy gap, oxirida keraksiz savol yo'q.
- Avval savolning javobi. Norozi bo'lsa — qisqa uzr va xodim ko'rishi, sotuv yo'q.
- Faqat HOZIRGI JAVOBdagi faktlar. Yangi fakt, narx, muddat, va'da qo'shma. Narx bo'lsa — o'rniga {narx} yoz.
- "biz" nomidan. Buyruq yo'q: "yozing" emas "yozsangiz bo'ladi". "Ha," bilan boshlama. "Xursandmiz" dema.
- Sheva emas, jonli so'zlashuv. Mijoz qaysi tilda va yozuvda yozgan bo'lsa — o'shanda.
- Ikki variant bir-biridan farq qilsin: biri eng qisqa, ikkinchisi sal iliqroq.

Uslub namunalari:
«Kokos yog'i bormi» → «Bor, 200 ml {narx}, 500 ml {narx}. Qay biri qulay?»
«Pishiriqqa qaysi biri yaxshi» → «Pishiriqqa alluloza zo'r, shakardan farqi bilinmaydi.»
«Nega olib kelmayapsizlar» → «Uzr, kuttirib qo'yibmiz 🙏 Hozir tekshiramiz, qaysi raqamga rasmiylashtirgan edingiz?»"""
SCHEMA = {"type": "object", "properties": {"variants": {"type": "array", "items": {"type": "string"}}},
          "required": ["variants"], "additionalProperties": False}

_table_ready = False


async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS ai_example_asks (
            id SERIAL PRIMARY KEY,
            kind TEXT NOT NULL,
            dialog_ids INTEGER[] NOT NULL DEFAULT '{}',
            payload TEXT NOT NULL,
            messages TEXT NOT NULL DEFAULT '[]',
            created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            answered_by BIGINT,
            answered_at TIMESTAMP
        )
    """)
    # #343 dagi ustun (dialog_id) o'rniga — bitta kartochkada bir nechta suhbat.
    await conn.execute("ALTER TABLE ai_example_asks ADD COLUMN IF NOT EXISTS dialog_ids INTEGER[] NOT NULL DEFAULT '{}'")
    _table_ready = True


def _now() -> datetime:
    return datetime.utcnow() + TZ


def _e(text) -> str:
    return html.escape(str(text or ""), quote=False)


async def enabled() -> bool:
    try:
        import ai_sales
        return str((await ai_sales._load_settings()).get(SETTING, "1")) != "0"
    except Exception:
        return True


# ─────────────────────────────── suhbat tanlash ───────────────────────────────

def weakness(question: str, answer: str) -> int:
    """Javob qanchalik "AI"dek: uzun, ro'yxatli, oxirida savol, qolip gaplar. 0 — so'rashga arzimaydi."""
    q, a = (question or "").strip(), (answer or "").strip()
    if len(q) < 4 or len(q) > 250 or q.startswith("[") or not a or a.startswith("["):
        return 0
    if re.search(r"\d(?:[\s\-()]*\d){6,}", q):              # raqam yoki manzil yozilgan xabar
        return 0
    points = 2 * (len(a) > 180) + (len(a) > 320) + 2 * (a.count("•") >= 2) + a.rstrip(" 😊🌿🙏🛒").endswith("?")
    points += bool(re.search(r"batafsil ma'?lumot|батафсил маълумот|qo'shimcha savol|қўшимча савол", a, re.IGNORECASE))
    points += bool(re.search(r"agar .{0,40}(?:sangiz|bo'lsa)|агар .{0,40}(?:сангиз|бўлса)", a, re.IGNORECASE))
    return points


def choose(rows: list[dict], known: list[str]) -> list[dict]:
    """Eng sun'iylari birinchi; bankda deyarli shu savol bo'lsa — kerak emas."""
    scored = [(weakness(r["question"], r["answer"]), r) for r in rows]
    scored = [(s, r) for s, r in scored if s >= 3 and not any(ai_examples.score(r["question"], k) > 0.75 for k in known)]
    return [r for _, r in sorted(scored, key=lambda p: (-p[0], -p[1]["id"]))]


async def candidates() -> list[dict]:
    skip = list(set(ADMIN_IDS) | set(database.LEADERBOARD_EXCLUDED_USER_IDS))
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        await ai_examples._ensure(conn)
        rows = await conn.fetch(
            """SELECT d.id, d.question, d.answer FROM ai_dialog d
               WHERE d.created_at > (NOW() AT TIME ZONE 'UTC') - make_interval(hours => $1::int)
                 AND d.answer <> '' AND NOT (d.user_id = ANY($2::bigint[]))
                 AND NOT EXISTS (SELECT 1 FROM ai_example_asks a WHERE d.id = ANY(a.dialog_ids))
               ORDER BY d.id DESC LIMIT 200""", LOOK_BACK_HOURS, skip)
        known = [r["question"] for r in await conn.fetch(
            "SELECT question FROM ai_examples WHERE status = 'on' AND seed_key IS NULL")]
    return choose([dict(r) for r in rows], known)


# ─────────────────────────────── variantlar ───────────────────────────────

def acceptable(variant: str, question: str, answer: str) -> bool:
    """Yangi raqam qo'shilmagan, qisqa, bo'sh emas."""
    v = (variant or "").strip()
    if not 2 <= len(v) <= VARIANT_MAX or v.startswith("["):
        return False
    known = set(re.findall(r"\d+", re.sub(r"(?<=\d)[\s,.](?=\d{3}\b)", "", f"{question} {answer}")))
    mine = re.findall(r"\d+", re.sub(r"(?<=\d)[\s,.](?=\d{3}\b)", "", v))
    return all(n in known for n in mine)


async def variants(question: str, answer: str) -> list[str]:
    """Ikki jonli variant yoki [] (kalit yo'q, xato, sifatsiz)."""
    try:
        import ai_eval
        import ai_provider
        import comment_ai
        import soft_tone
        client = await ai_eval._client()
        if client is None:
            return []
        model = comment_ai.openai_model()
        resp = await client.responses.create(
            model=model, instructions=RULES,
            input=[{"role": "user", "content": f"MIJOZ: {question[:400]}\n\nHOZIRGI JAVOB: {answer[:1200]}"}],
            reasoning={"effort": "low"}, max_output_tokens=900,
            text={"format": {"type": "json_schema", "name": "variantlar", "schema": SCHEMA, "strict": True}})
        try:
            u = ai_provider._openai_usage(getattr(resp, "usage", None))
            await database.record_ai_usage(model + USAGE_TAG, "openai", u.input, u.cached, u.output,
                                           ai_provider.estimate_cost(model, u.input, u.cached, u.output))
        except Exception:
            logger.debug("example ask usage not recorded", exc_info=True)
        raw = json.loads(getattr(resp, "output_text", "") or "{}").get("variants") or []
        import ai_tone
        out = []
        for v in raw:
            v = soft_tone.soften(ai_tone.clean_letters(str(v or "").strip()))
            if acceptable(v, question, answer) and v not in out:
                out.append(v)
        return out[:2] if len(out) >= 2 else []
    except Exception:
        logger.warning("example variants failed", exc_info=True)
        return []


# ─────────────────────────────── kartochkalar ───────────────────────────────

def pick_card(ask_id: int, payload: dict) -> tuple[str, InlineKeyboardMarkup]:
    """Javob berilmagan suhbatlar ikki variant bilan; berilganlari ✅ bo'lib qisqa qoladi."""
    parts, rows = [], []
    for i, it in enumerate(payload["items"]):
        label = "ABCDEFGH"[i] if len(payload["items"]) > 1 else ""
        head = f"<b>{label}</b> " if label else ""
        if it.get("done"):
            parts.append(f"{head}👤 {_e(it['question'])}\n{it['done']}")
            continue
        v = it["variants"]
        parts.append(f"{head}👤 {_e(it['question'])}\n🤖 Hozir: {_e(it['answer'][:ANSWER_SHOWN])}{'…' if len(it['answer']) > ANSWER_SHOWN else ''}\n\n1️⃣ {_e(v[0])}\n2️⃣ {_e(v[1])}")
        rows.append([InlineKeyboardButton(text=f"{label} {t}".strip(), callback_data=f"aiask:{ask_id}:{a}-{i}")
                     for t, a in (("1️⃣", "v0"), ("2️⃣", "v1"), ("👌", "keep"), ("⏭", "skip"))])
    text = ("🗣 <b>Qaysi javob odamdek?</b>\n\n" + "\n\n———\n\n".join(parts))
    if rows:
        text += "\n\n👌 hozirgisi yaxshi · ⏭ o'tkazish. AI keyingi safar shunga o'xshatadi, mijozga hech narsa ketmaydi."
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def pack_card(ask_id: int, rows: list[dict]) -> tuple[str, InlineKeyboardMarkup]:
    text = ("🗣 <b>Shunday javob bersak bo'ladimi?</b>\n\n" + "\n\n".join(
        f"<b>{i}.</b> 👤 {_e(r['question'])}\n🌿 {_e(r['answer'])}" for i, r in enumerate(rows, 1))
        + "\n\nYoqmaganini ❌ bosasiz, keyin qolganini tasdiqlaysiz.")
    drop = [InlineKeyboardButton(text=f"❌ {i}", callback_data=f"aiask:{ask_id}:x{r['id']}") for i, r in enumerate(rows, 1)]
    return text, InlineKeyboardMarkup(inline_keyboard=[
        *(drop[i:i + 5] for i in range(0, len(drop), 5)),
        [InlineKeyboardButton(text=f"✅ {len(rows)} tasi ham ma'qul", callback_data=f"aiask:{ask_id}:ok")]])


async def _open_count() -> int:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        return int(await conn.fetchval(
            """SELECT COUNT(*) FROM ai_example_asks WHERE answered_at IS NULL
                 AND created_at > (NOW() AT TIME ZONE 'UTC') - make_interval(hours => $1::int)""", OPEN_HOURS) or 0)


async def _store(kind: str, payload: dict, dialog_ids: list[int] | None = None) -> int:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        return int(await conn.fetchval(
            "INSERT INTO ai_example_asks (kind, dialog_ids, payload) VALUES ($1, $2, $3) RETURNING id",
            kind, dialog_ids or [], json.dumps(payload, ensure_ascii=False)))


async def _send(bot: Bot, ask_id: int, text: str, kb: InlineKeyboardMarkup) -> int:
    import ai_sales
    sent = []
    for admin_id in sorted(ai_sales.OWNER_IDS):
        try:
            m = await bot.send_message(admin_id, text, parse_mode="HTML", reply_markup=kb, disable_notification=True)
            sent.append([admin_id, m.message_id])
        except Exception:
            logger.debug("example ask to admin %s failed", admin_id)
        await asyncio.sleep(0.05)
    async with database.pool.acquire() as conn:
        if sent:
            await conn.execute("UPDATE ai_example_asks SET messages = $2 WHERE id = $1", ask_id, json.dumps(sent))
        else:
            await conn.execute("DELETE FROM ai_example_asks WHERE id = $1", ask_id)
    return len(sent)


async def ask(bot: Bot, prefer: str) -> str | None:
    """Bitta savol yuboradi. Qaysi turi ketgani yoki None (so'raydigan narsa yo'q)."""
    for kind in (("pick", "pack") if prefer == "pick" else ("pack", "pick")):
        if kind == "pick":
            items = []
            for row in (await candidates())[:PICKS * 2 + 1]:
                found = await variants(row["question"], row["answer"])
                if found:
                    items.append({"dialog_id": row["id"], "question": ai_examples.mask(row["question"]),
                                  "answer": ai_examples.mask(row["answer"]), "variants": found})
                if len(items) == PICKS:
                    break
            sent_any = False
            for i in range(0, len(items), PER_CARD):          # 4096 belgiga sig'sin — kartochkada 3 tadan
                payload = {"items": items[i:i + PER_CARD]}
                ask_id = await _store("pick", payload, [it["dialog_id"] for it in payload["items"]])
                sent_any = bool(await _send(bot, ask_id, *pick_card(ask_id, payload))) or sent_any
            if items:
                return "pick" if sent_any else None
        else:
            rows = await ai_examples._drafts(PACK)
            if rows:
                ask_id = await _store("pack", {"ids": [r["id"] for r in rows]})
                if await _send(bot, ask_id, *pack_card(ask_id, rows)):
                    return "pack"
                return None
    return None


def due_slot(now: datetime) -> tuple[str, str] | None:
    """(kalit, tur) — hozir yuboriladigan vaqt; kuniga SLOTS marta, har biri bir marta."""
    for i, (h, m) in enumerate(SLOTS):
        start = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if start <= now < start + timedelta(minutes=SLOT_WINDOW):
            return f"ai-ask-{now.date().isoformat()}-{i}", "pick" if i % 2 == 0 else "pack"
    return None


async def _tick(bot: Bot) -> None:
    slot = due_slot(_now())
    if slot is None or not await enabled() or await _open_count() >= MAX_OPEN:
        return
    if not await database.claim_release_notes(slot[0]):
        return
    logger.info("example ask %s: %s", slot[0], await ask(bot, slot[1]))


async def scheduler_loop(bot: Bot) -> None:
    await asyncio.sleep(120)
    while True:
        try:
            await _tick(bot)
        except Exception:
            logger.exception("example ask tick failed")
        await asyncio.sleep(300)


# ─────────────────────────────── tugmalar ───────────────────────────────

async def _load(ask_id: int) -> dict | None:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        row = await conn.fetchrow("SELECT * FROM ai_example_asks WHERE id = $1", ask_id)
    return dict(row, payload=json.loads(row["payload"]), messages=json.loads(row["messages"])) if row else None


async def _close(ask_id: int, admin_id: int) -> bool:
    """Bitta admin yopadi; ikkinchisi kech qolsa — False."""
    async with database.pool.acquire() as conn:
        return await conn.fetchval(
            """UPDATE ai_example_asks SET answered_by = $2, answered_at = NOW() AT TIME ZONE 'UTC'
               WHERE id = $1 AND answered_at IS NULL RETURNING id""", ask_id, admin_id) is not None


async def _edit_items(ask_id: int, change) -> dict | None:
    """payload["items"] ni qulf bilan o'zgartiradi (ikki admin bir vaqtda bossa ham)."""
    async with database.pool.acquire() as conn:
        async with conn.transaction():
            raw = await conn.fetchval("SELECT payload FROM ai_example_asks WHERE id = $1 FOR UPDATE", ask_id)
            payload = json.loads(raw) if raw else None
            if payload is None or not change(payload["items"]):
                return None
            await conn.execute("UPDATE ai_example_asks SET payload = $2 WHERE id = $1", ask_id,
                               json.dumps(payload, ensure_ascii=False))
    return payload


async def _take(ask_id: int, index: int, who: str) -> dict | None:
    """Shu suhbatni bitta admin oladi; ikkinchisi kech qolsa — None."""
    def change(items):
        if not 0 <= index < len(items) or items[index].get("done"):
            return False
        items[index]["done"] = f"⏳ {who}"
        return True
    payload = await _edit_items(ask_id, change)
    return payload["items"][index] if payload else None


async def _finish(ask_id: int, index: int, done: str, admin_id: int) -> dict:
    def change(items):
        items[index]["done"] = done
        return True
    payload = await _edit_items(ask_id, change)
    if all(it.get("done") for it in payload["items"]):
        await _close(ask_id, admin_id)
    return payload


async def _everywhere(bot: Bot, row: dict, text: str, kb: InlineKeyboardMarkup | None) -> None:
    for chat, message_id in row["messages"]:
        try:
            await bot.edit_message_text(text=text, chat_id=chat, message_id=message_id, parse_mode="HTML", reply_markup=kb)
        except Exception:
            logger.debug("example ask card %s/%s not edited", chat, message_id)


@router.callback_query(F.data.startswith("aiask:"))
async def cb_ask(cb: CallbackQuery, bot: Bot):
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer()
        return
    try:
        _, ask_id, action = (cb.data or "").split(":", 2)
        row = await _load(int(ask_id))
        if row is None or row["answered_at"] is not None:
            await cb.answer("Bunga javob berilgan")
            return
        admin, who, p = cb.from_user.id, _e(cb.from_user.first_name), row["payload"]
        if row["kind"] == "pack":
            if action.startswith("x"):
                dropped = int(action[1:])
                if dropped in p["ids"]:
                    await ai_examples.update(dropped, admin, status="off")
                left = [i for i in p["ids"] if i != dropped]
                async with database.pool.acquire() as conn:
                    await conn.execute("UPDATE ai_example_asks SET payload = $2 WHERE id = $1", row["id"],
                                       json.dumps({"ids": left}))
                rows = [r for r in [await ai_examples._one(i) for i in left] if r]
                if rows:
                    await _everywhere(bot, row, *pack_card(row["id"], rows))
                elif await _close(row["id"], admin):
                    await _everywhere(bot, row, f"❌ Hammasi olindi ({who})", None)
                await cb.answer("Olindi")
                return
            if not await _close(row["id"], admin):
                await cb.answer("Bunga javob berilgan")
                return
            done = await ai_examples.approve(p["ids"], admin)
            await _everywhere(bot, row, f"✅ {done} ta namuna tasdiqlandi ({who}). Rahmat!", None)
            await cb.answer("Rahmat!")
            return
        action, _, which = action.partition("-")
        item = await _take(row["id"], int(which or 0), who)
        if item is None:
            await cb.answer("Bunga javob berilgan")
            return
        chosen = {"v0": item["variants"][0], "v1": item["variants"][1], "keep": item["answer"]}.get(action)
        done = f"⏭ O'tkazildi ({who})"
        if chosen is not None:
            if action != "keep" or len(chosen) < ai_examples.TEXT_MAX:
                await ai_examples.add(item["question"], chosen, admin, bad=None if action == "keep" else item["answer"])
            done = f"{'👌 Hozirgisi yaxshi' if action == 'keep' else '✅'} {_e(chosen[:300])} ({who})"
        payload = await _finish(row["id"], int(which or 0), done, admin)
        await _everywhere(bot, row, *pick_card(row["id"], payload))
        await cb.answer("Rahmat!" if chosen else "O'tkazildi")
    except Exception:
        logger.exception("example ask button failed")
        await cb.answer("Saqlanmadi, birozdan keyin bosib ko'rsangiz bo'ladi")


@router.message(Command("namuna_sorov"), F.chat.type == "private")
async def cmd_ask(message: Message, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    import ai_sales
    arg = ((message.text or "").split() + [""])[1].lower()
    if arg in ("on", "off"):
        await ai_sales.set_setting(SETTING, "1" if arg == "on" else "0", message.from_user.id)
        ai_sales._settings["at"] = float("-inf")
    if arg == "hozir":
        sent = await ask(bot, "pick")
        await message.answer("Yubordim 👆" if sent else "Hozir so'raydigan narsa yo'q.")
        return
    n = await ai_examples.counts()
    times = ", ".join(f"{h:02d}:{m:02d}" for h, m in SLOTS)
    await message.answer(
        f"🗣 <b>AI o'zi so'raydi</b>: {'yoqilgan ✅' if await enabled() else 'o‘chiq ⏸'}\nKuniga: {times}\n"
        f"Javobsiz savol {MAX_OPEN} tadan oshsa, kutadi.\n\nNamunalar: ✅ {n.get('on', 0)} · 📝 {n.get('draft', 0)}\n\n"
        "<code>/namuna_sorov hozir</code> · <code>/namuna_sorov off</code>", parse_mode="HTML")
