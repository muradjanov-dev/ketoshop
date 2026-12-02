"""Reklama izohlariga qayta, to'g'ri javob (egasi, 2026-12-02: "reklama izohidagilarga qayta xabar yozsak ularga
ko'rinadimi? ... juda ko'p noto'g'ri javoblar berilgan ekan, ularga qayta to'g'ri javob bilan ai javob berib chiqishi
kerak").

Ikki bosqich, egasi bitta tugma bilan boshlaydi (/reklama_qayta):
1) REJA (hech narsa yuborilmaydi). Reklama ostidagi javob olgan izohlar (Instagram):
   * qolip javob olganlar ("Direct orqali javob yubordik", "Keto Shop — соғлом ҳаёт…", "каналимизда билиб олинг") va
     savoli bor bo'lsa (shunchaki 🔥, rahmat emas) — qayta javob kerak;
   * boshqalarida (AI yoki admin yozgan) — AI yangi javob yozadi va hakam (ai_eval.judge, A/B ko'r-ko'rona) eski va
     yangini baholaydi; eski BAD_SCORE dan past va yangisi kamida GAP ball yaxshi bo'lsagina — qayta javob.
   Keyingi qayta yozish (comment_followup) olganlar, spam, takrorlar va matnsizlar — tegilmaydi.
2) YUBORISH. Navbat bilan, kuniga DAILY tadan, 10:00–21:00, ig_guard tezligida (hamma Instagram yozishlari bilan
   bitta navbat). Har biridan oldin izoh hali bormi — Graph'dan tekshiriladi (post yoki izoh o'chgan bo'lsa — «gone»).
   Javob o'sha izohning o'zi ostiga: Instagram izoh egasiga bildirishnoma yuboradi; reklama to'xtagan bo'lsa ham izoh
   va unga javob joyida qoladi.

Hech narsa egasi «✅ Yuborishni boshlash» ni bosmaguncha ketmaydi. /reklama_qayta — holat, reja, namunalar, to'xtatish.
"""
from __future__ import annotations

import asyncio
import html
import logging
import random
import re
from datetime import datetime, timedelta

import aiohttp
from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import database

logger = logging.getLogger(__name__)
router = Router(name="ad_reanswer")

SETTING = "ad_reanswer_on"
DAILY = 60
PER_TICK = 4
EVERY = 600
HOURS = (10, 21)
BAD_SCORE = 6
GAP = 2
PARALLEL = 3
SORRY = {"lat": "Kechikib javob berayotganimiz uchun uzr 🙏 ", "cyr": "Кечикиб жавоб бераётганимиз учун узр 🙏 ",
         "ru": "Извините за поздний ответ 🙏 "}
FIX = {"lat": "Avvalgi javobimizni aniqlashtiramiz 🙏 ", "cyr": "Аввалги жавобимизни аниқлаштирамиз 🙏 ",
       "ru": "Уточним наш прошлый ответ 🙏 "}

_TEMPLATE = re.compile(
    r"Direct orqali javob yubordik|Direct'?ingizni tekshiring|Ответили вам в Директ|Проверьте, пожалуйста, Директ|"
    r"Keto Shop — соғлом ҳаёт|соғлом ҳаёт тарзини тарғиб|каналимизда билиб олинг|мос танловни топинг|"
    r"Сизга шахсийдан ҳавола юбордик", re.IGNORECASE)
_TRIVIAL = re.compile(r"^[\W\d_]*$|^\W*(?:rahmat|raxmat|рахмат|раҳмат|спасибо|zo'?r|зўр|super|супер|ok|ок|\+)+\W*$",
                      re.IGNORECASE)

_table_ready = False
_planning: dict = {"task": None, "done": 0, "total": 0}


async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS ad_reanswers (
            comment_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            old_reply TEXT,
            new_reply TEXT,
            old_score INTEGER,
            new_score INTEGER,
            reason TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            note TEXT,
            planned_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            sent_at TIMESTAMP
        )
    """)
    _table_ready = True


def script_of(text: str) -> str:
    from ai_sales import customer_language
    lang = customer_language(text or "")
    return {"ru": "ru", "uz_cyr": "cyr"}.get(lang or "", "cyr" if re.search("[а-яё]", text or "", re.I) else "lat")


def is_template(reply: str | None) -> bool:
    return bool(_TEMPLATE.search(reply or ""))


def worth_asking(text: str | None) -> bool:
    """Shunchaki emoji, + yoki rahmat emas — savol yoki fikr."""
    clean = re.sub(r"@[\w.]+", " ", text or "").strip()
    return bool(clean) and not _TRIVIAL.match(clean)


# ─────────────────────────────── reja ───────────────────────────────

async def candidates() -> list[dict]:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch(
            """SELECT m.* FROM meta_comments m
                WHERE m.ad_id IS NOT NULL AND m.platform = 'ig' AND m.status IN ('answered', 'ai_answered')
                  AND COALESCE(m.text, '') <> '' AND COALESCE(m.reply_text, '') <> ''
                  AND COALESCE(m.followup_text, '') = '' AND COALESCE(m.followup2_text, '') = ''
                  AND COALESCE(m.followup3_text, '') = ''
                  AND NOT EXISTS (SELECT 1 FROM ad_reanswers a WHERE a.comment_id = m.comment_id)
                ORDER BY m.created_at DESC""")
    return [dict(r) for r in rows]


async def _save(comment_id: str, kind: str, old: str, new: str | None, status: str, *, old_score=None,
                new_score=None, reason: str = "") -> None:
    async with database.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO ad_reanswers (comment_id, kind, old_reply, new_reply, old_score, new_score, reason, status)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8) ON CONFLICT (comment_id) DO NOTHING""",
            comment_id, kind, old, new, old_score, new_score, reason[:300], status)


async def plan_one(client, row: dict, kb: dict) -> str:
    """Bitta izoh: 'planned' (qayta javob kerak), 'keep' (eskisi yaxshi) yoki 'skip'."""
    import ai_eval
    import comment_ai
    import meta_comments as mc
    old = row.get("reply_text") or ""
    template = is_template(old)
    if not worth_asking(row.get("text")):
        await _save(row["comment_id"], "trivial", old, None, "keep")
        return "keep"
    caption, image = await mc.post_context(row)
    draft = await comment_ai.draft(dict(row, post_caption=caption, post_image=image), kb)
    if draft is None or draft.category == "spam" or not (draft.reply or "").strip():
        await _save(row["comment_id"], "template" if template else "judged", old, None, "skip")
        return "skip"
    new = comment_ai.finalize(row.get("text"), draft.reply)
    if template:
        await _save(row["comment_id"], "template", old, new, "planned")
        return "planned"
    talk = f"{row.get('text')}\n(Instagram reklamasi ostidagi izoh. Post: {caption[:400]})"
    new_is_a = random.random() < 0.5
    verdict = await ai_eval.judge(client, talk, *((new, old) if new_is_a else (old, new)))
    if not verdict:
        return "retry"
    v = ai_eval.unblind(verdict, new_is_a)
    status = "planned" if v["old"] < BAD_SCORE and v["new"] - v["old"] >= GAP else "keep"
    await _save(row["comment_id"], "judged", old, new, status, old_score=v["old"], new_score=v["new"],
                reason=v["reason"])
    return status


async def build_plan() -> dict:
    """Hammasi uchun reja (fonda). Hech narsa yuborilmaydi."""
    import ai_eval
    import comment_ai
    client = await ai_eval._client()
    if client is None:
        return {"error": "AI kaliti yo'q"}
    kb = comment_ai.kb_with_defaults((await database.get_meta_comments_state()).get("kb"))
    rows = await candidates()
    _planning.update(done=0, total=len(rows))
    sem = asyncio.Semaphore(PARALLEL)
    stats: dict = {}

    async def one(row):
        async with sem:
            try:
                result = await plan_one(client, row, kb)
            except Exception:
                logger.exception("ad reanswer plan failed for %s", row.get("comment_id"))
                result = "error"
            stats[result] = stats.get(result, 0) + 1
            _planning["done"] += 1
    await asyncio.gather(*(one(r) for r in rows))
    return stats


def start_plan() -> bool:
    task = _planning.get("task")
    if task is not None and not task.done():
        return False
    _planning["task"] = asyncio.create_task(build_plan())
    return True


async def counts() -> dict:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch("SELECT status, kind, COUNT(*) AS n FROM ad_reanswers GROUP BY status, kind")
        today = await conn.fetchval(
            "SELECT COUNT(*) FROM ad_reanswers WHERE status = 'sent' AND sent_at > (NOW() AT TIME ZONE 'UTC') - INTERVAL '24 hours'")
    out: dict = {"today": int(today or 0)}
    for r in rows:
        out.setdefault(r["status"], {})[r["kind"]] = int(r["n"])
    return out


async def samples(limit: int = 5) -> list[dict]:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch(
            """SELECT a.*, m.text, m.username, m.ad_name FROM ad_reanswers a JOIN meta_comments m USING (comment_id)
                WHERE a.status = 'planned' ORDER BY random() LIMIT $1""", limit)
    return [dict(r) for r in rows]


# ─────────────────────────────── yuborish ───────────────────────────────

def final_text(row: dict) -> str:
    lead = (SORRY if row["kind"] == "template" else FIX)[script_of(row.get("text") or row.get("new_reply") or "")]
    return lead + (row.get("new_reply") or "").strip()


async def enabled() -> bool:
    import ai_sales
    return str((await ai_sales._load_settings()).get(SETTING, "0")) == "1"


async def _next(limit: int) -> list[dict]:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        rows = await conn.fetch(
            """SELECT a.*, m.id AS mc_id, m.platform, m.parent_id, m.username, m.text, m.media_id
                 FROM ad_reanswers a JOIN meta_comments m USING (comment_id)
                WHERE a.status = 'planned' ORDER BY m.created_at DESC LIMIT $1""", limit)
    return [dict(r) for r in rows]


async def _mark(comment_id: str, status: str, note: str = "") -> None:
    async with database.pool.acquire() as conn:
        await conn.execute(
            "UPDATE ad_reanswers SET status = $2, note = $3, sent_at = CASE WHEN $2 = 'sent' THEN "
            "NOW() AT TIME ZONE 'UTC' ELSE sent_at END WHERE comment_id = $1", comment_id, status, note[:300])


async def send_some(now_tk: datetime | None = None) -> dict:
    import ig_guard
    import meta_comments as mc
    now_tk = now_tk or (datetime.utcnow() + timedelta(hours=5))
    stats = {"sent": 0, "gone": 0, "failed": 0}
    if not HOURS[0] <= now_tk.hour < HOURS[1] or not await enabled() or not await ig_guard.writable():
        return {"wait": 1}
    room = DAILY - (await counts())["today"]
    if room <= 0:
        return {"daily": 1}
    await mc.load_token()
    if not mc.token():
        return {"no_token": 1}
    async with aiohttp.ClientSession() as session:
        ident = await mc.identity(session)
        for row in await _next(min(PER_TICK, room)):
            try:
                await mc._graph(session, "GET", row["comment_id"], ident["page_token"], {"fields": "id"})
            except mc.GraphError as e:
                if mc.guarded(e):
                    break
                await _mark(row["comment_id"], "gone", str(e))
                stats["gone"] += 1
                continue
            text = final_text(row)
            try:
                await mc.reply_public(session, ident, row, text)
            except mc.GraphError as e:
                if mc.guarded(e):
                    break                        # tun, chegara yoki pauza — keyingi aylanishda
                await _mark(row["comment_id"], "failed", str(e))
                stats["failed"] += 1
                continue
            await _mark(row["comment_id"], "sent")
            await database.update_meta_comment(row["mc_id"], reply_text=text, reply_kind="public",
                                               note="🔁 Reklama izohiga qayta javob")
            stats["sent"] += 1
    return stats


async def loop(bot: Bot) -> None:
    await asyncio.sleep(180)
    while True:
        try:
            stats = await send_some()
            if stats.get("sent") or stats.get("gone") or stats.get("failed"):
                logger.info("ad reanswer: %s", stats)
        except Exception:
            logger.exception("ad reanswer tick failed")
        await asyncio.sleep(EVERY)


# ─────────────────────────────── /reklama_qayta ───────────────────────────────

def _sum(d: dict | None) -> int:
    return sum((d or {}).values())


async def panel() -> tuple[str, InlineKeyboardMarkup]:
    c = await counts()
    on = await enabled()
    running = _planning.get("task") is not None and not _planning["task"].done()
    lines = ["🔁 <b>Reklama izohlariga qayta to'g'ri javob</b>", ""]
    if running:
        lines.append(f"⏳ Reja tuzilyapti: {_planning['done']}/{_planning['total']} (hech narsa yuborilmaydi)")
    planned = c.get("planned") or {}
    lines += [f"📝 Qayta javob kerak: <b>{_sum(planned)}</b> (qolip javob olgan: {planned.get('template', 0)}, "
              f"AI hakam yomon degan: {planned.get('judged', 0)})",
              f"👌 Eski javobi yaxshi: {_sum(c.get('keep'))} · o'tkazildi: {_sum(c.get('skip'))}",
              f"✅ Yuborildi: {_sum(c.get('sent'))} (oxirgi 24 soatda {c['today']}/{DAILY}) · "
              f"🗑 post yoki izoh o'chgan: {_sum(c.get('gone'))} · xato: {_sum(c.get('failed'))}",
              "", f"Yuborish: {'▶️ yoqilgan' if on else '⏸ o‘chiq'} · {HOURS[0]}:00–{HOURS[1]}:00, Instagram xavfsiz tezligida."]
    rows = [[InlineKeyboardButton(text="🔍 Rejani tuzish (yubormaydi)", callback_data="adre:plan")],
            [InlineKeyboardButton(text="👀 5 ta namuna", callback_data="adre:show")],
            [InlineKeyboardButton(text="⏸ To'xtatish" if on else "✅ Yuborishni boshlash",
                                  callback_data="adre:off" if on else "adre:on")]]
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("reklama_qayta"), F.chat.type == "private")
async def cmd_panel(message: Message):
    from config import ADMIN_IDS
    if message.from_user.id not in ADMIN_IDS:
        return
    text, kb = await panel()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("adre:"))
async def cb_panel(cb: CallbackQuery):
    import ai_sales
    from config import ADMIN_IDS
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer()
        return
    action = (cb.data or "").split(":", 1)[1]
    if action in ("on", "off"):
        if not ai_sales.is_owner(cb.from_user.id):
            await cb.answer(ai_sales.OWNER_DENIED, show_alert=True)
            return
        await ai_sales.set_setting(SETTING, "1" if action == "on" else "0", cb.from_user.id)
        ai_sales._settings["at"] = float("-inf")
    elif action == "plan":
        await cb.answer("Reja tuzilyapti, hech narsa yuborilmaydi" if start_plan() else "Reja allaqachon tuzilyapti")
    elif action == "show":
        rows = await samples()
        if not rows:
            await cb.answer("Hali reja yo'q", show_alert=True)
            return
        for r in rows:
            score = f" · baho {r['old_score']}→{r['new_score']}" if r.get("old_score") is not None else ""
            await cb.message.answer(
                f"📣 {html.escape(r.get('ad_name') or '')}{score}\n👤 @{html.escape(r.get('username') or '')}: "
                f"{html.escape((r.get('text') or '')[:300])}\n\n❌ Eski: {html.escape((r.get('old_reply') or '')[:300])}\n"
                f"✅ Yangi: {html.escape(final_text(r)[:500])}", parse_mode="HTML")
    text, kb = await panel()
    try:
        await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    except Exception:
        pass
    if action != "plan":
        await cb.answer()
