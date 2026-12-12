"""Keto sovg'a mijozlar guruhiga (egasi, 2026-12-07: «ketish xavfida bo'lgan mijozlarga 5000 Keto
sovg'a qil, Keto shop nomidan tantanali ravishda»).

Guruh — 🧭 Boshqaruv markazidagi mijoz segmenti (decision_intel.customers, Kaplan–Meier): «risk» =
«Xavf ostida» (≥2 xarid, qaytish ehtimoli eng yuqorisining 30–70% i). Mijoz telefon bo'yicha
aniqlanadi; Telegram ID — uning o'z bot/sayt buyurtmalaridan, bo'lmasa users.phone dan.

Har mijozga har kampaniyada (`campaign`) bir marta: keto_ledger kind='gift', note=kampaniya —
qayta bosilsa ikki marta berilmaydi. Xabar users.language da (uz / uz_cyr / ru), admin qo'lda
boshlagani uchun push_cap darvozasidan o'tmaydi (push_cap.py izohi).
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta

import database

logger = logging.getLogger(__name__)

SEGMENTS = {"risk": "Xavf ostida", "lost": "Yo'qotilgan", "loyal": "Doimiy, faol", "one": "Bir martalik", "new": "Yangi"}
MAX_AMOUNT = 20000
KIND = "gift"


def _t(uz: str, ru: str, lang: str) -> str:
    if lang == "ru":
        return ru
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        return lat_to_cyr(uz)
    return uz


def _fmt(n: int) -> str:
    return f"{int(n):,}".replace(",", " ")


def _first_name(name: str) -> str:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not name or name in ("—", "-") or re.search(r"\d", name):
        return ""
    return name.split(" ")[0][:30]


def message(lang: str, name: str, amount: int, balance: int) -> str:
    who = html.escape(_first_name(name))
    if lang == "ru":
        head = f"🎉 <b>{who}, здравствуйте!</b>" if who else "🎉 <b>Здравствуйте, дорогой клиент!</b>"
        return (f"{head}\n\n"
                f"От имени всей команды <b>Keto shop</b> — сердечное спасибо, что выбираете нас и возвращаетесь снова. "
                f"Вы наш ценный клиент! 🎁\n\n"
                f"В знак благодарности мы дарим вам <b>{_fmt(amount)} Keto</b> ✨\n"
                f"1 Keto = 1 сум — их можно использовать как скидку при следующем заказе.\n\n"
                f"💰 Ваш баланс: <b>{_fmt(balance)} Keto</b>\n\n"
                f"Будем рады видеть вас снова! 💚\n"
                f"С уважением, команда Keto shop")
    head = f"🎉 <b>Hurmatli {who}!</b>" if who else "🎉 <b>Hurmatli mijozimiz!</b>"
    uz = (f"{head}\n\n"
          f"<b>Keto shop</b> jamoasi nomidan bizni tanlab, qayta-qayta xarid qilganingiz uchun chin dildan rahmat! "
          f"Siz biz uchun qadrli mijozsiz 🎁\n\n"
          f"Shu munosabat bilan hisobingizga <b>{_fmt(amount)} Keto</b> sovg'a qilindi ✨\n"
          f"1 Keto = 1 so'm — keyingi buyurtmangizda chegirma sifatida ishlatishingiz mumkin.\n\n"
          f"💰 Balansingiz: <b>{_fmt(balance)} Keto</b>\n\n"
          f"Sizni yana kutib qolamiz! 💚\n"
          f"Hurmat bilan, Keto shop jamoasi")
    return _t(uz, "", lang)


def _markup(lang: str):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=_t("🛍 Katalog", "🛍 Каталог", lang), callback_data="catalog")]])


async def recipients(segment: str = "risk") -> dict:
    """Guruhdagi mijozlar va ularning Telegram ID si. Hech narsa yozmaydi."""
    import decision_intel as di
    import internal_analytics as ia
    import config
    staff = set(config.ADMIN_IDS) | set(database.LEADERBOARD_EXCLUDED_USER_IDS)
    async with database.pool.acquire() as conn:
        orders = [dict(r) for r in await conn.fetch(
            """SELECT id, user_id, customer_name, phone, total, items, status, created_at, delivered_at, delivery_method, source
                 FROM orders WHERE COALESCE(source, '') <> 'test' AND created_at IS NOT NULL""")]
        users = [dict(r) for r in await conn.fetch("SELECT user_id, phone, language, keto_balance FROM users")]
    now = datetime.utcnow() + timedelta(hours=database.DISPLAY_TZ_OFFSET_HOURS)
    seg: dict[str, str] = {}
    di.customers(orders, now.date(), None, seg_out=seg)
    by_phone: dict[str, int] = {}
    for u in users:
        d = re.sub(r"\D", "", u.get("phone") or "")
        if len(d) >= 9 and u["user_id"] not in staff:
            by_phone.setdefault(d[-9:], u["user_id"])
    info = {u["user_id"]: u for u in users}
    cust: dict[str, dict] = {}
    for o in sorted(orders, key=lambda o: o["created_at"]):
        k = ia._phone_key(o)
        if not k or seg.get(k) != segment or o.get("status") == "cancelled" or not di._retail(o):
            continue
        c = cust.setdefault(k, {"key": k, "name": "", "orders": 0, "last": None, "uid": None})
        c["orders"] += 1
        c["last"] = o["created_at"]
        c["name"] = (o.get("customer_name") or c["name"] or "").strip()
        if o.get("source") not in ("manual", "b2b") and o.get("user_id") and o["user_id"] not in staff:
            c["uid"] = o["user_id"]
    out, unreachable = [], []
    for k, c in cust.items():
        uid = c["uid"] or (by_phone.get(k) if not k.startswith("u") else None)
        row = {"name": c["name"] or "—", "phone": "•••• " + k[-4:] if not k.startswith("u") else "",
               "orders": c["orders"], "last": c["last"].strftime("%Y-%m-%d") if c["last"] else None}
        if uid and uid in info:
            row.update(user_id=uid, lang=info[uid].get("language") or "uz",
                       balance=int(info[uid].get("keto_balance") or 0))
            out.append(row)
        else:
            unreachable.append(row)
    # bir Telegram akkaunt ikki telefon bilan — bir marta
    seen, uniq = set(), []
    for r in out:
        if r["user_id"] not in seen:
            seen.add(r["user_id"])
            uniq.append(r)
    return {"segment": segment, "segment_name": SEGMENTS.get(segment, segment),
            "customers": len(cust), "reachable": uniq, "unreachable": unreachable}


async def credit_once(user_id: int, amount: int, campaign: str) -> int | None:
    """Yangi balans; shu kampaniyada allaqachon berilgan bo'lsa — None."""
    async with database.pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext('keto_gift'), $1::int)", int(user_id % 2147483647))
            if await conn.fetchval("SELECT 1 FROM keto_ledger WHERE user_id = $1 AND kind = $2 AND note = $3",
                                   user_id, KIND, campaign):
                return None
            await conn.execute("INSERT INTO keto_ledger (user_id, order_id, amount, kind, note) VALUES ($1, NULL, $2, $3, $4)",
                               user_id, amount, KIND, campaign)
            return await conn.fetchval(
                "UPDATE users SET keto_balance = keto_balance + $1, keto_lifetime = keto_lifetime + $1 "
                "WHERE user_id = $2 RETURNING keto_balance", amount, user_id)


async def _send(bot, uid: int, text: str, markup) -> bool:
    from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
    for attempt in range(2):
        try:
            await bot.send_message(uid, text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True)
            return True
        except TelegramRetryAfter as exc:
            if attempt:
                return False
            await asyncio.sleep(exc.retry_after + 1)
        except (TelegramForbiddenError, TelegramBadRequest):
            return False
        except Exception:
            logger.exception("keto gift message to %s failed", uid)
            return False
    return False


def in_control(campaign: str, user_id: int, holdout: float) -> bool:
    """Nazorat guruhi: kampaniya + mijozdan barqaror xesh — bir xil mijoz har safar bir xil guruhda (qayta ishga
    tushsa ham), taqsimot tasodifiy. holdout — ulush (0.2 = har 5 mijozdan 1 tasiga sovg'a berilmaydi)."""
    import hashlib
    if holdout <= 0:
        return False
    h = int(hashlib.sha256(f"{campaign}:{user_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return h < holdout


async def _record_group(campaign: str, user_id: int, grp: str) -> None:
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS keto_gift_groups (
                campaign TEXT NOT NULL,
                user_id BIGINT NOT NULL,
                grp TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (campaign, user_id)
            )""")
        await conn.execute("INSERT INTO keto_gift_groups (campaign, user_id, grp) VALUES ($1, $2, $3) "
                           "ON CONFLICT DO NOTHING", campaign, user_id, grp)


async def give(bot, segment: str, amount: int, campaign: str, holdout: float = 0.0) -> dict:
    """Keto yozadi va tabrik yuboradi. Xabar yetmasa ham Keto qoladi (keyin botga kirganda ko'radi).
    holdout > 0 (egasi, 2026-12-12: «tizim qancha foyda keltirayotganini raqamda») — shuncha ulush mijozga sovg'a
    berilmaydi va ular nazorat guruhi bo'lib yoziladi: «💰 Tizim foydasi» farqni isbotlangan deb ko'rsatadi."""
    r = await recipients(segment)
    credited, skipped, sent, not_sent, control = 0, 0, 0, [], 0
    for row in r["reachable"]:
        uid = row["user_id"]
        if in_control(campaign, uid, holdout):
            await _record_group(campaign, uid, "control")
            control += 1
            continue
        if holdout > 0:
            await _record_group(campaign, uid, "gift")
        bal = await credit_once(uid, amount, campaign)
        if bal is None:
            skipped += 1
            continue
        credited += 1
        lang = row["lang"]
        text = message(lang, row["name"], amount, int(bal))
        if await _send(bot, uid, text, _markup(lang)):
            sent += 1
            try:
                import ai_dialog
                await ai_dialog.record(uid, "bot", "[Do'kon o'zi yozdi]", text)
            except Exception:
                logger.warning("keto gift to %s not recorded in ai_dialog", uid, exc_info=True)
        else:
            not_sent.append(uid)
        await asyncio.sleep(0.05)
    res = {"segment": segment, "amount": amount, "campaign": campaign, "customers": r["customers"],
           "reachable": len(r["reachable"]), "unreachable": len(r["unreachable"]),
           "credited": credited, "already": skipped, "sent": sent, "not_sent": len(not_sent), "control": control}
    logger.info("keto gift: %s", res)
    try:
        import config
        report = (f"🎁 <b>Keto sovg'a</b> — «{SEGMENTS.get(segment, segment)}» mijozlari\n"
                  f"Guruhda: {r['customers']} mijoz, Telegram orqali topildi: {len(r['reachable'])}\n"
                  f"Keto berildi: {credited} × {_fmt(amount)} = {_fmt(credited * amount)} Keto\n"
                  f"Tabrik yetdi: {sent}" + (f", yetmadi: {len(not_sent)}" if not_sent else "")
                  + (f"\nAvval olgan: {skipped}" if skipped else "")
                  + (f"\nNazorat guruhi (sovg'asiz, ta'sirni isbotlash uchun): {control}" if control else "")
                  + (f"\nTelegram ID topilmadi: {len(r['unreachable'])}" if r["unreachable"] else ""))
        for aid in config.ADMIN_IDS:
            try:
                await bot.send_message(aid, report, parse_mode="HTML")
            except Exception:
                pass
    except Exception:
        logger.warning("keto gift report failed", exc_info=True)
    return res


# Bir martalik yuborish (egasi, 2026-12-07: «ketish xavfida bo'lgan mijozlarga 5000 keto sovg'a qil
# Keto shop nomidan tantanali ravishda»). Deploydan keyin birinchi kunduzgi oynada bir marta.
ONE_OFF = {"key": "keto_gift_xavf_5000_2026-12-07", "segment": "risk", "amount": 5000,
           "campaign": "xavf_5000_2026-12-07", "last_day": "2026-12-10"}
SEND_FROM, SEND_UNTIL = 9, 21


async def scheduler_loop(bot) -> None:
    await asyncio.sleep(90)
    while True:
        now = datetime.utcnow() + timedelta(hours=database.DISPLAY_TZ_OFFSET_HOURS)
        if now.strftime("%Y-%m-%d") > ONE_OFF["last_day"]:
            return
        if SEND_FROM <= now.hour < SEND_UNTIL:
            try:
                if await database.claim_release_notes(ONE_OFF["key"]):
                    await give(bot, ONE_OFF["segment"], ONE_OFF["amount"], ONE_OFF["campaign"])
            except Exception:
                logger.exception("keto gift one-off failed")
            return
        await asyncio.sleep(600)
