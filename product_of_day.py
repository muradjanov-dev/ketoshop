"""
Kun mahsuloti — one product a day, to every buyer and to the channel.

Each day at SEND_HOUR Tashkent time the shop spotlights a single product: the
exact same card the catalogue shows (photo, description, price, stock, Keto
cashback, aksiya bonus, rating — see product_card.py), with working
«Savatga qo'shish» / «Sharhlar» / cart buttons, so a buyer orders straight
from the broadcast without opening the catalogue.

The same card goes to the channel at the same moment, in Cyrillic (owner,
2026-09-19), where a callback button would be meaningless — it carries one
url button instead, t.me/<bot>?start=prod_<id>, which lands the reader on
this very card in private (see product_card.open_from_link).

Which product: every eligible product gets exactly one turn per cycle, and
within a cycle the ones the channel has never carried go first (2026-11-09),
then the most promising — discounted, most-viewed and best-selling first,
nearly-out-of-stock last. Once every product has had its
turn the cycle rolls over and the ranking is recomputed from fresh numbers.
State lives in the DB, so restarts and redeploys can't repeat a day.

Language: every buyer reads it in their own (users.language), same rule as
the rest of the bot.
"""
import asyncio
import logging
import re
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramForbiddenError,
    TelegramBadRequest,
    TelegramRetryAfter,
)

import database
import product_card
from config import ADMIN_IDS, REQUIRED_CHANNEL_ID

logger = logging.getLogger(__name__)

# Asia/Tashkent is a fixed UTC+5 offset (no DST) — avoid a tzdata dependency.
TZ_OFFSET = timedelta(hours=5)
SEND_HOUR = 13          # 13:00 Tashkent (owner's pick: lunchtime)
CHECK_EVERY = 900       # re-check every 15 minutes
SEND_DELAY = 0.05       # ~20 sends/sec, under Telegram's broadcast limit

# The channel reads Cyrillic (owner, 2026-09-19) — the personal messages
# still follow each buyer's own users.language.
CHANNEL_LANG = "uz_cyr"

# Owner, 2026-12-02: no selling words in the channel (channel_words.py).
_CHANNEL_BUTTON = {
    "uz": "🛍 Sog'lom mahsulotlar dunyosini kashf eting",
    "ru": "🛍 Откройте мир полезных продуктов",
}


def _now_tk() -> datetime:
    return datetime.utcnow() + TZ_OFFSET


# ───────────────────────────── choosing today's ─────────────────────────────

def score(product: dict, sold_month: dict[int, float]) -> float:
    """How strong a spotlight this product makes today. Attention and proven
    sales pull it forward, a deep discount more so; a nearly-empty shelf pushes
    it back — a spike on three units left is a cancelled order, not a sale."""
    qty = float(product.get("quantity") or 0)
    views = float(product.get("views_30d") or 0)
    sold = float(sold_month.get(product["id"], 0))

    s = min(views / 5.0, 4.0) + min(sold / 3.0, 3.0)
    if database.active_discount(product.get("discount_percent"),
                                product.get("discount_until")) > 0:
        s += 3.0
    if qty >= 10:
        s += 1.0
    elif qty < 3:
        s -= 2.0
    if product.get("photo_id"):
        s += 0.5          # a card without a photo sells far worse
    return s


async def pick_product() -> tuple[dict | None, int]:
    """Today's product and the cycle it belongs to. The cycle rolls over when
    every eligible product has already had its turn."""
    state = await database.get_product_of_day_state()
    cycle = int(state["cycle"])
    candidates = await database.get_product_of_day_candidates(cycle)
    if not candidates:
        cycle = await database.bump_product_of_day_cycle()
        candidates = await database.get_product_of_day_candidates(cycle)
    if not candidates:
        return None, cycle

    try:
        top = await database.get_top_products("30d", limit=500)
        sold_month = {t["product_id"]: t["qty"] for t in top}
    except Exception:
        logger.warning("Spotlight: monthly sales lookup failed", exc_info=True)
        sold_month = {}

    # ❄️ Qish oylarida — avval sovuqqa mos eng foydali mahsulot (qish_mahsulot.py,
    # egasi 2026-12-06). Yo'q bo'lsa — odatdagi tartib.
    winter = await _winter_pick(sold_month)
    if winter:
        return winter, cycle

    best = max(candidates, key=lambda p: rank(p, sold_month))
    return best, cycle


async def _winter_pick(sold_month: dict[int, float]) -> dict | None:
    import qish_mahsulot
    if not qish_mahsulot.is_winter(_now_tk().date()):
        return None
    try:
        everything = await database.get_product_of_day_candidates(-1)      # sotuvda borlarning hammasi
        if not any(qish_mahsulot.place(p) is not None for p in everything):
            return None
        recent = await database.get_product_of_day_recent(qish_mahsulot.RECENT_DAYS)
        return qish_mahsulot.pick(everything, recent, lambda p: score(p, sold_month))
    except Exception:
        logger.warning("Spotlight: winter pick failed — the usual order", exc_info=True)
        return None


def _extra(product: dict, lang: str, day=None) -> str | None:
    """Kartochka ostidagi blok: bugungi retsept."""
    import product_ideas
    return product_ideas.recipe_block(product, lang, _recipe_seed(day or _now_tk().date()))


def with_winter(caption: str, product: dict, lang: str, day=None) -> str:
    """❄️ qishki qator — mahsulot nomidan keyingi qatorda, tepada (egasi,
    2026-12-06: "mahsulot nomidan keyingi qatorga qo'y tepaga")."""
    import qish_mahsulot
    if not caption or not qish_mahsulot.is_winter(day or _now_tk().date()):
        return caption
    line = qish_mahsulot.line(product, lang)
    if not line or line in caption:
        return caption
    head, sep, rest = caption.partition("\n")
    return f"{head}\n{line}{sep}{rest}" if sep else f"{head}\n{line}"


def rank(product: dict, sold_month: dict[int, float]) -> tuple:
    """Order within a cycle. A product the channel has never carried comes
    before every repeat (owner, 2026-11-09: "kanalga kun mahsuloti sifatida
    hali chiqmagan mahsulotlarni chiqar") — otherwise a new cycle opens with
    the same bestsellers again while new or restocked goods wait at the back.
    Among equals, the score decides as before."""
    return (not product.get("in_channel"), score(product, sold_month),
            product.get("views_30d") or 0, -product["id"])


# ──────────────────────────────── sending ───────────────────────────────────

async def _send_to_user(bot: Bot, user_id: int, product: dict, lang: str,
                        captions: product_card.CaptionCache, day=None) -> bool:
    import gamification
    rate = await gamification.buyer_rate(user_id)
    caption = with_winter(await captions.get(lang, rate), product, lang, day)
    try:
        await product_card.send_card(bot, user_id, product, lang, rate=rate, caption=caption)
        return True
    except (TelegramForbiddenError, TelegramBadRequest, TelegramRetryAfter):
        # Blocked the bot / never started it / deactivated — skip quietly.
        # Rate limits are retried per request in the card sender. Replaying
        # the whole card here could duplicate an already delivered photo.
        return False
    except Exception:
        logger.exception("Spotlight send failed for user %s", user_id)
        return False


def _recipe_seed(day=None) -> int:
    """Which of the family's recipes today's card carries — by date, so the
    same product brings a different recipe the next time it comes round."""
    return (day or _now_tk().date()).toordinal()


async def broadcast(bot: Bot, product: dict, day=None) -> tuple[int, int]:
    """Send the card to every eligible buyer, each in their own language."""
    user_ids = await database.get_all_user_ids()
    langs = await database.get_user_languages(user_ids)
    # «🍳 Bugungi retsept» — a whole recipe with this product inside the card
    # (owner, 2026-10-16). It is what turns a product announcement into
    # something worth reading, and it carries the product with it instead of
    # selling it. It replaced the one-line "Bugungi g'oya".
    captions = product_card.CaptionCache(product, extra_for=lambda lang: _extra(product, lang, day))
    sent = failed = 0
    import push_cap
    for uid in user_ids:
        if not await push_cap.claim(uid, "kun_mahsuloti"):
            continue
        ok = await _send_to_user(bot, uid, product, langs.get(uid, "uz"), captions, day)
        sent += ok
        failed += not ok
        await asyncio.sleep(SEND_DELAY)
    return sent, failed


def channel_link_line(product_id: int, lang: str = CHANNEL_LANG) -> str:
    """«👉 Соғлом маҳсулотлар дунёсини кашф этинг 👈» to this product — a link in the caption, not a
    button: a button hides the post's comments (channel_link.py). A link, not a
    callback: a channel reader may never have opened the bot."""
    import channel_link
    label = _CHANNEL_BUTTON["ru"] if lang == "ru" else _CHANNEL_BUTTON["uz"]
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        label = lat_to_cyr(label)
    return channel_link.link_line(product_card.product_link(product_id), label)


def _som(value) -> str:
    return f"{int(value):,}".replace(",", " ")


async def with_price(caption: str, product: dict) -> str:
    """The channel post always says the price (owner, 2026-11-30: "buni narxi
    bilan qo'y"): the AI rewrite may drop it. Added only when «30 000 сўм» is
    not already there — «400 000 сўмдан» of a promise is not the price."""
    final, discount, _ = await product_card.shown_price(product)
    digits = r"[ \u00a0.,]?".join(re.escape(d) for d in str(int(final)))
    plain = re.sub(r"<[^>]+>", "", caption)
    if re.search(rf"(?<!\d){digits}\s*сўм(?!дан)", plain):
        return caption
    old = f"<s>{_som(product['price'])}</s> → " if discount > 0 else ""
    percent = f" (−{discount}%)" if discount > 0 else ""
    return f"{caption.rstrip()}\n\n💰 Нархи: {old}<b>{_som(final)} сўм</b>{percent}"


async def post_to_channel(bot: Bot, product: dict, day=None) -> bool:
    """The same card in the channel. Failure here never stops the broadcast —
    the channel is a bonus reach, the buyers are the point."""
    if not REQUIRED_CHANNEL_ID:
        return False
    import channel_cap
    import gamification
    if not await channel_cap.claim("mahsulot"):     # kuniga ko'pi bilan 2 ta post (channel_cap.py)
        return False
    try:
        # No single reader to rate, so the channel advertises the entry-level
        # cashback every buyer is guaranteed — never more than they'd get.
        rate = gamification.EARN_RATE if await gamification.is_enabled() else None
        # 5000+ belgilik tavsif: kartochkada boshi, qolgani yig'iladigan iqtibosda
        # (long_description.py, egasi 2026-12-08).
        import long_description
        from locales import localize_product_text
        desc = localize_product_text(product.get("description"), product.get("description_ru"), CHANNEL_LANG) or ""
        card, rest = product, ""
        if long_description.needs_fold(desc):
            lead, rest = long_description.split_lead(desc)
            card = dict(product, description=lead, description_ru=lead)
        caption = await product_card.build_caption(
            card, CHANNEL_LANG, rate, _extra(product, CHANNEL_LANG, day))
        import channel_voice
        caption = await channel_voice.rewrite(caption, "kun_mahsuloti", 1024 - 120)
        caption = await with_price(caption, product)
        caption = with_winter(caption, product, CHANNEL_LANG, day)
        caption = f"{caption.rstrip()}\n\n{channel_link_line(product['id'])}"
        sent = await product_card.send_product_message(bot, REQUIRED_CHANNEL_ID, product, caption, None)
        if rest:
            try:
                await long_description.post_folded(bot, REQUIRED_CHANNEL_ID, rest, CHANNEL_LANG,
                                                   getattr(sent, "message_id", None))
            except Exception:
                logger.exception("Spotlight: folded description failed (card is out)")
        return True
    except Exception:
        logger.exception("Spotlight channel post failed")
        await channel_cap.release("mahsulot")
        return False


async def _notify_admins(bot: Bot, text: str):
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML)
        except Exception:
            pass


async def send_today(bot: Bot, day=None) -> dict | None:
    """Pick, post to the channel, broadcast, log. Returns a small summary, or
    None when there is nothing sendable (empty catalogue / everything out of
    stock). The day is stamped BEFORE the long broadcast, so a redeploy in the
    middle of one can't start it over."""
    product, cycle = await pick_product()
    if product is None:
        return None

    day = day or _now_tk().date()
    await database.record_product_of_day(product["id"], cycle, 0, 0, False, day)

    channel_ok = await post_to_channel(bot, product, day)
    sent, failed = await broadcast(bot, product, day)
    await database.record_product_of_day(product["id"], cycle, sent, failed, channel_ok, day)

    logger.info("Kun mahsuloti #%s '%s': %d ok, %d failed, channel=%s",
                product["id"], product.get("name"), sent, failed, channel_ok)
    return {"product": product, "cycle": cycle, "sent": sent,
            "failed": failed, "channel_ok": channel_ok}


async def _tick(bot: Bot):
    state = await database.get_product_of_day_state()
    if not state["enabled"]:
        return

    now_tk = _now_tk()
    if state["last_sent_date"] == now_tk.date():
        await _channel_catch_up(bot, state, now_tk)
        return  # already went out today
    if now_tk.hour < SEND_HOUR:
        return

    result = await send_today(bot, now_tk.date())
    if result is None:
        await _notify_admins(
            bot,
            "⚠️ <b>Kun mahsuloti yuborilmadi</b>\n"
            "Zaxirada bor mahsulot topilmadi — omborni to'ldiring.",
        )
        return

    p = result["product"]
    await _notify_admins(
        bot,
        f"📦 <b>Kun mahsuloti:</b> {p.get('name')}"
        f"{'' if p.get('in_channel') else ' 🆕 kanalda birinchi marta'}\n"
        f"✅ {result['sent']} ta yetkazildi, ⚠️ {result['failed']} ta yetmadi.\n"
        f"📣 Kanal: {'yuborildi' if result['channel_ok'] else 'yuborilmadi'}\n"
        f"🔄 Aylanma: {result['cycle'] + 1}-doira",
    )


CATCH_UP_UNTIL = 22      # Toshkent: kechroq kanalga qo'yilmaydi


async def _channel_catch_up(bot: Bot, state: dict, now_tk: datetime) -> bool:
    """Bugungi kun mahsuloti mijozlarga ketib, kanalga chiqmagan bo'lsa (masalan,
    kanal chegarasi to'sgan — 2026-12-06, /kun_now 09:05) — kanalga bir marta
    qo'yiladi. Kun mahsuloti endi chegaradan tashqarida (channel_cap.EXEMPT)."""
    pid = state.get("last_product_id")
    if not REQUIRED_CHANNEL_ID or not pid or now_tk.hour >= CATCH_UP_UNTIL:
        return False
    row = await database.get_product_of_day_log(pid)
    if not row or row.get("channel_ok"):
        return False
    if not await database.claim_release_notes(f"kun-mahsuloti-kanal-{now_tk.date().isoformat()}"):
        return False
    product = await database.get_product(pid)
    if not product or not await post_to_channel(bot, product, now_tk.date()):
        return False
    await database.record_product_of_day(pid, row["cycle"], row.get("sent") or 0, row.get("failed") or 0, True)
    await _notify_admins(bot, f"📣 <b>Kun mahsuloti kanalga ham chiqdi:</b> {product.get('name')}")
    return True


async def scheduler_loop(bot: Bot):
    """Background task: every CHECK_EVERY seconds, is today's spotlight due?"""
    logger.info("Product-of-the-day scheduler started (%02d:00 Tashkent)", SEND_HOUR)
    try:
        if await database.arm_product_of_day():
            logger.info("Product-of-the-day armed on first boot")
            await _notify_admins(
                bot,
                "🌟 <b>Kun mahsuloti yoqildi</b>\n"
                f"Har kuni soat {SEND_HOUR:02d}:00 da bitta mahsulot barcha "
                "mijozlarga (o'z tilida) va kanalga chiqadi.\n"
                "To'xtatish: /kun_off · Holat: /kun_status",
            )
    except Exception:
        logger.exception("Arming the daily spotlight failed")
    while True:
        try:
            await _tick(bot)
        except Exception:
            logger.exception("Product-of-the-day tick failed")
        await asyncio.sleep(CHECK_EVERY)
