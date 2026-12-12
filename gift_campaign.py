"""
Sovg'a kampaniyasi — free 100 gr Eritritol on every big-enough order (2026-09-17).

Owner's brief, verbatim decisions:
  * who     — anyone who places their OWN order through the bot or its Mini
              App during the campaign; admin and shop accounts never get it
              (their orders are internal and would wreck the accounting);
  * when    — every order, any size (was ≥111 000 so'm until 17.09 11:30 —
              see MIN_ORDER), not once per person;
  * how     — the gift is put into the order automatically as a 0-so'm line,
              no code or button needed;
  * money   — each delivered gift is booked into Chiqimlar at cost, and kept
              OUT of cost-of-goods (database.item_cost_qty) so profit isn't
              charged for it twice;
  * launch  — starts by itself the first time the bot boots with this module,
              announced to every user at 09:00 Tashkent, runs 30 days from
              that announcement.

Gift lines reuse the aksiya bonus shape (is_bonus=True, price 0) so every
existing renderer, the seller's packing notification and create_order's
best-effort stock decrement handle them unchanged; `is_gift` is what tells
the accounting apart.

Public API:
  ensure_started()                  -> create the campaign row on first boot
  is_active()                       -> bool, 60s cached
  gift_lines(user_id, items)        -> [] or [gift line] for an order item list
  cart_hint(user_id, subtotal, lang)-> "🎁 sovg'a qo'shiladi" / "yana X so'm" / ""
  scheduler_loop(bot)               -> announce, expire, book expenses, stock alerts
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import database
from config import ADMIN_IDS, WEBAPP_URL

logger = logging.getLogger(__name__)

CAMPAIGN_KEY = "eritritol_100gr_2026_09"
# Owner, 2026-09-17 11:30: "111.000 so'mga emas balki har qanday bot orqali
# qilingan buyurtmaga" — the threshold is gone, every order gets the gift.
# (Was 111 000 from launch until then.) Kept as a knob: >0 brings the
# "yana X so'm qo'shsangiz" hint back automatically.
# Owner, 2026-12-01: "100gr eritritol bonusni o'chirib tur 3 kunga, keyin har
# 200.000 va undan yuqori buyurtmalar uchun joriy qilamiz, hamma buyurtmalar
# uchun emas" — off until RESUME_AT, then one pack per order from 200 000. Comes
# back without any message to buyers; the admins get one note. Ends 30.12 as before.
MIN_ORDER = 200_000          # so'm, goods subtotal
RESUME_AT = datetime(2026, 12, 4, 4, 0)     # UTC — 04.12 09:00 Tashkent
RESUME_KEY = "gift-resume-200k-2026-12-04"
DURATION_DAYS = 30           # counted from the announcement
ANNOUNCE_HOUR = 9            # 09:00 Tashkent
ANNOUNCE_WINDOW_HOURS = 3    # 09:00-11:59; a deploy at 14:00 waits for tomorrow 09:00
TZ_OFFSET = timedelta(hours=5)
CHECK_EVERY = 300            # 5 min: announce on time, book expenses promptly
CACHE_TTL = 60
SEND_DELAY = 0.05

# The gift product is looked up by name so it survives a re-import of the
# catalogue with new ids. The pattern insists on exactly 100 gr — "Eritritol
# 1000gr" must never be handed out by accident.
_NAME_FRAGMENT = "eritr"
_SIZE_RE = re.compile(r"(?<!\d)100\s*(gr|g|г|гр)\b", re.IGNORECASE)

# Owner, 2026-12-04: "100gr eritritol bonus o'rniga 100gr steviyaga almashtiramiz,
# tozasiz emas, kgligisi, ... tan narxini chiqarib ayira olasanmi?" — the gift is
# 100 g weighed out of «Steviya 1000g» (sold by the kg, not «Toza steviya»). The
# line takes GIFT_KG off that product's stock, and the delivered gift is booked in
# Chiqimlar at its cost_price × GIFT_KG (60 000 × 0.1 = 6 000 on 04.12).
GIFT_FRAGMENT = "stevi"
GIFT_RE = re.compile(r"^\s*steviya\s*1000\s*(g|gr|г)\b", re.IGNORECASE)
GIFT_KG = 0.1
# What the gift line shows crossed out («<s>25 000 so'm</s> → bepul»). Owner,
# 2026-12-08: "sovg'aga berilayotgan steviya narxi eritritoldek 15000 emas, balki
# 25000 so'm" — a fixed sum, not 10% of the kilo price (that gave 15 000).
# Display only: stock goes by GIFT_KG, Chiqimlar by cost_price × GIFT_KG.
GIFT_VALUE = 25_000
GIFT_NAME = {"uz": "Steviya 100 gr", "ru": "Стевия 100 г"}

# ─────────────── admin sozlamasi (egasi, 2026-12-11: «bonuslarni adminlar o'zlari o'zgartira oladigan qil») ───────────────
# Admin panel «🎁 Aksiya / Bonus» → «🎁 Sovg'a kampaniyasi»: yoqish/o'chirish, sovg'a mahsuloti (katalogdan), ombordan
# ayiriladigan miqdor, nomi (uz/ru), ko'rinadigan qiymati, minimal summa, tugash sanasi. Yuqoridagi konstantalar —
# standart (sozlama yo'q yoki baza ishlamasa). Allaqachon berilgan buyurtmalar o'zgarmaydi (qatorda o'z miqdori bor).
SETTING_KEYS = ("enabled", "product_id", "kg", "name_uz", "name_ru", "value", "min_order")
_cfg: dict = {}


def defaults() -> dict:
    """Standart — modul konstantalari, chaqiruv paytida o'qiladi (testlar va kelajakdagi tuzatishlar ularni almashtiradi)."""
    return {"enabled": True, "product_id": None, "kg": GIFT_KG, "name_uz": GIFT_NAME["uz"], "name_ru": GIFT_NAME["ru"],
            "value": GIFT_VALUE, "min_order": MIN_ORDER}


def setting(key: str):
    v = _cfg.get(key)
    return defaults()[key] if v is None else v


def min_order() -> int:
    return int(setting("min_order"))


def gift_kg() -> float:
    return float(setting("kg"))


def gift_value() -> int:
    return int(setting("value"))


def gift_name(lang: str = "uz") -> str:
    return str(setting("name_ru") if lang == "ru" else setting("name_uz"))


def _in_stock(prod: dict | None) -> bool:
    return bool(prod) and float(prod.get("quantity") or 0) >= gift_kg()

_state_cache: tuple[float, dict | None] = (0.0, None)
_product_cache: tuple[float, dict | None] = (0.0, None)


# ─────────────────────────────── state ──────────────────────────────────────

def _now_tk() -> datetime:
    return datetime.utcnow() + TZ_OFFSET


def fmt_sum(value: float) -> str:
    return f"{int(round(value)):,}".replace(",", " ")


async def ensure_started() -> dict:
    """Idempotent: first boot creates the row, later boots only read it."""
    global _state_cache
    row = await database.ensure_gift_campaign(CAMPAIGN_KEY)
    _state_cache = (time.monotonic(), row)
    return row


async def _state(force: bool = False) -> dict | None:
    global _state_cache
    ts, row = _state_cache
    if force or time.monotonic() - ts > CACHE_TTL:
        row = await database.get_gift_campaign(CAMPAIGN_KEY)
        _state_cache = (time.monotonic(), row)
    return row


def _active_row(row: dict | None) -> bool:
    if not row:
        return False
    # The gift starts together with the 09:00 announcement, not at deploy
    # (owner, 2026-09-17: "eritritol sovg'asini ham 9 dan boshla ertalab") —
    # nobody gets a gift they were never told about, and a night-time deploy
    # doesn't quietly start the 30 days early.
    ends = row.get("ends_at")
    if row.get("announced_at") is None or ends is None or paused():
        return False
    return _utcnow() < ends


def _utcnow() -> datetime:
    return datetime.utcnow()


def paused() -> bool:
    return _utcnow() < RESUME_AT


async def is_active() -> bool:
    return bool(setting("enabled")) and _active_row(await _state())


def is_internal_user(user_id: int | None) -> bool:
    """An admin or shop account — orders placed on behalf of someone else, or
    tests. They SEE the gift like anybody else (owner, 2026-09-20: the panel
    should look the same from an admin account), but their giveaways are not
    booked into Chiqimlar, or every test order would show up as a real cost.
    The exclusion lives in database.get_unbooked_gift_orders."""
    if not user_id:
        return False
    return user_id in ADMIN_IDS or user_id in database.LEADERBOARD_EXCLUDED_USER_IDS


def is_eligible_user(user_id: int | None) -> bool:
    """Whether this buyer is shown the gift at all. Only a missing user id
    disqualifies now — see is_internal_user for what admins still skip."""
    return bool(user_id)


async def gift_product(force: bool = False) -> dict | None:
    """The live «Steviya 1000g» product row the 100 g gift is weighed out of
    (since 2026-12-04; Eritritol 100gr before), or None if it's not in the
    catalogue (renamed, deactivated). Never «Toza steviya». Cached briefly —
    it's read on every cart render."""
    global _product_cache
    ts, prod = _product_cache
    if force or time.monotonic() - ts > CACHE_TTL:
        prod = None
        if setting("product_id"):                  # admin katalogdan tanlagan mahsulot
            cand = await database.get_product(int(setting("product_id")))
            prod = cand if cand and cand.get("is_active", 1) else None
            _product_cache = (time.monotonic(), prod)
            return prod
        for cand in await database.find_products_by_name_fragment(GIFT_FRAGMENT):
            name = cand["name"] or ""
            if GIFT_RE.search(name) and "toza" not in name.lower():
                prod = cand
                break
        _product_cache = (time.monotonic(), prod)
    return prod


def paid_subtotal(items: list[dict]) -> float:
    """Goods total that counts toward the threshold — bonus/gift lines are 0
    anyway, delivery and Keto discounts live outside items."""
    total = 0.0
    for it in items:
        if it.get("is_bonus") or it.get("is_gift"):
            continue
        qty = it.get("quantity", it.get("cart_quantity", 0))
        total += float(it.get("price") or 0) * float(qty or 0)
    return total


# ─────────────────────────────── gift line ──────────────────────────────────

async def gift_lines(user_id: int | None, items: list[dict]) -> list[dict]:
    """The gift as a 0-so'm order line when this order qualifies, else [].

    Qualifies = campaign running, buyer not an admin/shop account, goods
    subtotal ≥ MIN_ORDER, gift product in the catalogue with at least one in
    stock. Out of stock means no line (a promised gift that can't be packed
    is worse than none) — the scheduler tells the admins so they restock.

    A personal gift offer (retention.py — 2nd order, win-back, new Keto level)
    gives the same pack on an order of ANY size. It never adds a second gift:
    when the order already qualifies for the campaign, the one line carries
    the offer's tag and spends the offer."""
    if not is_eligible_user(user_id):
        return []
    if any(it.get("is_gift") for it in items):
        return []                                   # never twice in one order
    import retention
    offer = await retention.active_offer(user_id)
    subtotal = paid_subtotal(items)
    campaign = await is_active() and subtotal > 0 and subtotal >= min_order()
    if not campaign and not offer:
        return []
    prod = await gift_product()
    if not _in_stock(prod):
        return []
    line = _gift_line(prod)
    if offer:
        line["retention_offer_id"] = int(offer["id"])
        if not campaign:
            line["promo_name"], line["promo_name_ru"] = "Shaxsiy sovg'a", "Личный подарок"
    return [line]


def _gift_line(prod: dict) -> dict:
    return {
        "product_id": int(prod["id"]),
        "set_id": None,
        "is_set": False,
        "is_bonus": True,
        "is_gift": True,
        "name": gift_name("uz"),
        "name_ru": gift_name("ru"),
        # One 100 g pack weighed out of the kilo product. Unit "dona" so the
        # bonus renderers print "1 dona"; stock and cost go by GIFT_KG.
        "quantity": 1,
        "unit": "dona",
        "stock_quantity": gift_kg(),
        "price": 0,
        "original_price": 0,
        "discount_percent": 0,
        "bonus_value": gift_value(),
        "photo_id": prod.get("photo_id"),
        "promo_name": "Sovg'a",
        "promo_name_ru": "Подарок",
        "seller_id": None,
    }


_HINT = {
    "personal": {
        "uz": "🎁 <b>Shaxsiy sovg'angiz:</b> bu buyurtmaga <b>{name}</b> bepul qo'shiladi — summadan qat'i nazar ({until} gacha).",
        "ru": "🎁 <b>Ваш личный подарок:</b> к этому заказу бесплатно добавится <b>{name}</b> — на любую сумму (до {until}).",
    },
    "added": {
        "uz": "🎁 <b>Sovg'a!</b> Bu buyurtmaga <b>{name}</b> bepul qo'shiladi.",
        "ru": "🎁 <b>Подарок!</b> К этому заказу бесплатно добавится <b>{name}</b>.",
    },
    "missing": {
        "uz": "🎁 Yana <b>{left} so'm</b>lik mahsulot qo'shsangiz — <b>{name}</b> sovg'a!",
        "ru": "🎁 Добавьте товаров ещё на <b>{left} сум</b> — и <b>{name}</b> в подарок!",
    },
}

# The standing promise, printed at the foot of every product card so a buyer
# meets it while they are still choosing — not only once the cart is full.
# It says "per order" because that is what gift_lines() actually adds: one
# pack per order, however many products are in it.
_CARD = {
    "uz": "🎁 Botdan bergan <b>har bir buyurtmangizga</b> <b>{name}</b> sovg'a!",
    "ru": "🎁 <b>К каждому заказу</b> в боте — <b>{name}</b> в подарок!",
}
_CARD_MIN = {
    "uz": "🎁 Botdan <b>{min} so'm va undan yuqori</b> buyurtmangizga <b>{name}</b> sovg'a!",
    "ru": "🎁 К заказу в боте <b>от {min} сум</b> — <b>{name}</b> в подарок!",
}


async def card_line(lang: str) -> str:
    """The gift line for a product card, or '' when there is nothing to
    promise (campaign over, or the gift itself out of stock — a promise that
    can't be packed is worse than none)."""
    if not await is_active():
        return ""
    prod = await gift_product()
    if not _in_stock(prod):
        return ""
    name = gift_name(lang)
    if min_order() > 0:
        return _loc(_CARD_MIN, lang, name=name, min=fmt_sum(min_order()))
    return _loc(_CARD, lang, name=name)


async def ai_line() -> str:
    """AI (bot, sayt, Instagram) uchun aksiya qatori yoki '' — card_line bilan bir shart:
    aksiya ishlayapti va sovg'a omborda bor. gift_lines qoidasi: botdan yoki saytdan
    berilgan, mahsulotlari MIN_ORDER va undan yuqori har bir buyurtmaga bitta paket."""
    if not await is_active():
        return ""
    prod = await gift_product()
    if not _in_stock(prod):
        return ""
    row = await _state()
    until = ((row["ends_at"] + TZ_OFFSET).strftime("%d.%m") if row and row.get("ends_at") else "")
    if min_order() > 0:
        head = (f"Sovg'a aksiyasi: Telegram bot yoki sayt orqali berilgan, mahsulotlari (yetkazishsiz, chegirmadan keyin) "
                f"{fmt_sum(min_order())} so'm va undan yuqori buyurtmaga {gift_name()} ({prod.get('name') or ''} dan) "
                "bepul qo'shiladi. "
                f"{fmt_sum(min_order())} so'mdan kam buyurtmaga sovg'a YO'Q")
    else:
        head = (f"Sovg'a aksiyasi: Telegram bot yoki sayt orqali berilgan HAR BIR buyurtmaga {gift_name()} "
                f"bepul qo'shiladi — summadan qat'i nazar")
    return (head
            + (f", {until} gacha" if until else "")
            + ". Bitta buyurtmaga bitta sovg'a; ikki alohida buyurtma — ikki sovg'a. Sovg'a savat va "
              "buyurtma kartasida o'zi chiqadi, mijoz hech narsa qilmaydi. Admin qo'lda kiritgan "
              "buyurtmaga avtomatik qo'shilmaydi.")


def _loc(entry: dict, lang: str, **fmt) -> str:
    text = (entry.get("ru") if lang == "ru" else entry.get("uz")) or entry.get("uz", "")
    text = text.format(**fmt)
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


async def cart_hint(user_id: int | None, subtotal: float, lang: str) -> str:
    """One line for the cart / checkout / reminder: the gift is already earned,
    or how much more to add to earn it. '' when the campaign doesn't apply.

    A buyer with a personal gift offer (retention.py) gets it whatever the
    sum, so they're told that — never "add X more", which would contradict
    the offer they were sent."""
    if not is_eligible_user(user_id):
        return ""
    import retention
    offer = await retention.active_offer(user_id)
    if not offer and not await is_active():
        return ""
    prod = await gift_product()
    if not _in_stock(prod):
        return ""
    name = gift_name(lang)
    if offer:
        return _loc(_HINT["personal"], lang, name=name,
                    until=retention.offer_until_text(offer, lang))
    if subtotal >= min_order() or min_order() <= 0:
        return _loc(_HINT["added"], lang, name=name)
    return _loc(_HINT["missing"], lang, left=fmt_sum(min_order() - subtotal), name=name)


# ─────────────────────────────── announcement ───────────────────────────────

_ANNOUNCE = {
    "uz": (
        "🎁 <b>Ketoshopdan sovg'a — 30 kun davomida!</b>\n\n"
        "Assalomu alaykum! Sog'lom hayotni biz bilan tanlaganingiz uchun "
        "Sizga rahmat aytmoqchimiz 🤍\n\n"
        "Bugundan boshlab <b>30 kun</b> davomida bot orqali "
        "<b>{min_order} so'm va undan ortiq</b> buyurtma bergan har bir "
        "mijozimizga <b>100 gr Eritritol</b> — mutlaqo <b>BEPUL!</b>\n\n"
        "✅ Hech qanday kod shart emas — sovg'a buyurtmangizga "
        "<b>avtomatik qo'shiladi</b>\n"
        "✅ Har safar {min_order} so'm va undan ortiq buyurtma berganingizda — yana sovg'a\n"
        "✅ Shakarsiz shirinlik: pishiriq, choy va desertlar uchun\n\n"
        "⏳ Aksiya {until} gacha amal qiladi.\n\n"
        "👇 Hoziroq tanlang:"
    ),
    "ru": (
        "🎁 <b>Подарок от Ketoshop — целых 30 дней!</b>\n\n"
        "Здравствуйте! Хотим поблагодарить вас за то, что вы выбираете "
        "здоровую жизнь вместе с нами 🤍\n\n"
        "С сегодняшнего дня в течение <b>30 дней</b> каждому, кто оформит "
        "заказ через бот на <b>{min_order} сум и больше</b>, — "
        "<b>100 г эритрита</b> совершенно <b>БЕСПЛАТНО!</b>\n\n"
        "✅ Никаких промокодов — подарок <b>добавится к заказу автоматически</b>\n"
        "✅ Каждый раз при заказе от {min_order} сум — снова подарок\n"
        "✅ Сладость без сахара: для выпечки, чая и десертов\n\n"
        "⏳ Акция действует до {until}.\n\n"
        "👇 Выбирайте прямо сейчас:"
    ),
}


def announcement_text(lang: str, until: datetime) -> str:
    until_str = until.strftime("%d.%m.%Y")
    if lang == "ru":
        return _ANNOUNCE["ru"].format(until=until_str, min_order=fmt_sum(min_order()))
    text = _ANNOUNCE["uz"].format(until=until_str, min_order=fmt_sum(min_order()))
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


def announcement_keyboard(lang: str) -> InlineKeyboardMarkup:
    from locales import get_text
    rows = []
    if WEBAPP_URL:
        rows.append([InlineKeyboardButton(text=get_text("btn_store", lang),
                                          web_app=WebAppInfo(url=WEBAPP_URL))])
    rows.append([InlineKeyboardButton(text=get_text("btn_catalog", lang), callback_data="catalog")])
    rows.append([InlineKeyboardButton(text=get_text("btn_cart", lang), callback_data="cart")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send(bot: Bot, user_id: int, text: str, markup) -> bool:
    for attempt in range(2):
        try:
            await bot.send_message(user_id, text, parse_mode=ParseMode.HTML,
                                   reply_markup=markup, disable_web_page_preview=True)
            return True
        except TelegramRetryAfter as exc:
            if attempt:
                return False
            await asyncio.sleep(exc.retry_after + 1)
        except (TelegramForbiddenError, TelegramBadRequest):
            return False
        except Exception:
            logger.exception("Gift announcement to %s failed", user_id)
            return False
    return False


# ──────────────── "now on EVERY order" — the festive re-announcement ─────────
# Owner, 2026-09-17: drop the 111 000 so'm minimum and tell everyone
# "tantanali ravishda, rasmi bilan". Sent once (key claimed first), daytime
# only, with the gift product's own photo; text-only if it has none.

UPGRADE_KEY = "gift-no-minimum-2026-09-17"
UPGRADE_WINDOW = (9, 21)

_UPGRADE = {
    "uz": (
        "🎉🎁 <b>SOVG'A ENDI HAR BIR BUYURTMAGA!</b>\n\n"
        "Aziz mijozlarimiz, Sizga katta quvonchli xabarimiz bor! 🥳\n\n"
        "Bugundan boshlab Ketoshop botida berilgan <b>HAR QANDAY buyurtmaga</b> — "
        "summasidan qat'i nazar — <b>100 gr Eritritol</b> mutlaqo <b>BEPUL!</b>\n\n"
        "✨ Minimal summa yo'q — bitta mahsulot olsangiz ham sovg'a\n"
        "✨ Hech qanday kod kerak emas — sovg'a buyurtmangizga o'zi qo'shiladi\n"
        "✨ Har yangi buyurtmangizga — yana sovg'a\n"
        "🍬 Eritritol — shakarsiz shirinlik: choy, qahva, pishiriq va desertlar uchun\n\n"
        "⏳ Aksiya <b>{until}</b> gacha davom etadi.\n\n"
        "Sog'lom hayotni biz bilan tanlaganingiz uchun rahmat! 🤍\n"
        "👇 Hoziroq buyurtma bering:"
    ),
    "ru": (
        "🎉🎁 <b>ПОДАРОК ТЕПЕРЬ К КАЖДОМУ ЗАКАЗУ!</b>\n\n"
        "Дорогие покупатели, у нас для вас большая радостная новость! 🥳\n\n"
        "С сегодняшнего дня к <b>ЛЮБОМУ заказу</b> в боте Ketoshop — "
        "на любую сумму — <b>100 г эритрита</b> совершенно <b>БЕСПЛАТНО!</b>\n\n"
        "✨ Никакой минимальной суммы — подарок даже за один товар\n"
        "✨ Никаких промокодов — подарок добавится к заказу сам\n"
        "✨ Каждый новый заказ — снова подарок\n"
        "🍬 Эритрит — сладость без сахара: для чая, кофе, выпечки и десертов\n\n"
        "⏳ Акция действует до <b>{until}</b>.\n\n"
        "Спасибо, что выбираете здоровую жизнь вместе с нами! 🤍\n"
        "👇 Оформите заказ прямо сейчас:"
    ),
}


def upgrade_text(lang: str, until: datetime) -> str:
    until_str = until.strftime("%d.%m.%Y")
    if lang == "ru":
        return _UPGRADE["ru"].replace("{until}", until_str)
    text = _UPGRADE["uz"].replace("{until}", until_str)
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


async def _send_photo(bot: Bot, user_id: int, photo: str | None, text: str, markup) -> bool:
    """Photo with the announcement as its caption; a plain message when the
    product has no photo or Telegram refuses it."""
    if not photo:
        return await _send(bot, user_id, text, markup)
    for attempt in range(2):
        try:
            await bot.send_photo(user_id, photo, caption=text, parse_mode=ParseMode.HTML, reply_markup=markup)
            return True
        except TelegramRetryAfter as exc:
            if attempt:
                return False
            await asyncio.sleep(exc.retry_after + 1)
        except TelegramForbiddenError:
            return False
        except TelegramBadRequest as exc:
            if "photo" in str(exc).lower() or "file" in str(exc).lower():
                return await _send(bot, user_id, text, markup)
            return False
        except Exception:
            logger.exception("Gift upgrade announcement to %s failed", user_id)
            return False
    return False


async def _product_photo(prod: dict | None) -> str | None:
    """Telegram file_id of the gift product, or its admin-site image as a
    public URL. None when it has neither."""
    if not prod:
        return None
    if prod.get("photo_id"):
        return prod["photo_id"]
    try:
        full = await database.get_product(int(prod["id"]))
        if full and full.get("photo_id"):
            return full["photo_id"]
        if full and full.get("image_url"):
            import promotions
            return promotions._absolute_image(full["image_url"])
    except Exception:
        logger.warning("Gift product photo lookup failed", exc_info=True)
    return None


async def _capped(uid: int) -> bool:
    """Kuniga 2 ta (xarid qilmagan / jim — 1 ta) rejali xabar — push_cap.py."""
    import push_cap
    return await push_cap.claim(uid, "sovga")


async def announce_upgrade(bot: Bot) -> tuple[int, int]:
    row = await _state(force=True)
    until = (row["ends_at"] + TZ_OFFSET) if row and row.get("ends_at") else _now_tk() + timedelta(days=DURATION_DAYS)
    prod = await gift_product(force=True)
    photo = await _product_photo(prod)
    user_ids = await database.get_all_user_ids()
    langs = await database.get_user_languages(user_ids)
    bodies = {lang: (upgrade_text(lang, until), announcement_keyboard(lang)) for lang in ("uz", "uz_cyr", "ru")}
    sent = failed = 0
    for uid in user_ids:
        text, markup = bodies.get(langs.get(uid, "uz")) or bodies["uz"]
        if not await _capped(uid):
            continue
        if await _send_photo(bot, uid, photo, text, markup):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(SEND_DELAY)
    return sent, failed


# ──────────────── mid-campaign reminder (owner, 2026-10-02) ───────────────────
# "Ertaga ertalab hammaga: bot orqali istalgan buyurtmaga 100 gr Eritritol
# sovg'a — xabaringiz bormi? Sovg'a olganlarga esa: yana olishni istaysizmi?
# Manipulyatsiya bo'lmasin." So: two plain, true texts — no "only today", no
# countdown pressure beyond the real end date — sent once, from 09:00 Tashkent
# on REMINDER_FROM, with the gift's photo and the shop button.

REMINDER_KEY = "gift-reminder-2026-10-03"
REMINDER_FROM = datetime(2026, 10, 3).date()
REMINDER_WINDOW = (9, 12)

_REMIND = {
    "new": {
        "uz": (
            "🎁 <b>Xabaringiz bormi?</b>\n\n"
            "Ketoshop botida berilgan <b>istalgan buyurtmaga</b> — summasidan qat'i nazar — "
            "<b>100 gr Eritritol</b> (shakar o'rnini bosuvchi) sovg'a qilinyapti.\n\n"
            "Hech qanday kod kerak emas: sovg'a buyurtmangizga o'zi qo'shiladi.\n"
            "🍬 Eritritol — choy, qahva va pishiriqlar uchun shakarsiz shirinlik.\n\n"
            "⏳ Aksiya <b>{until}</b> gacha davom etadi.\n\n"
            "Kerakli mahsulotlaringiz bo'lsa, do'kon shu yerda 👇"
        ),
        "ru": (
            "🎁 <b>Вы уже знаете?</b>\n\n"
            "К <b>любому заказу</b> в боте Ketoshop — на любую сумму — мы дарим "
            "<b>100 г эритрита</b> (заменитель сахара).\n\n"
            "Никаких промокодов: подарок добавится к заказу сам.\n"
            "🍬 Эритрит — сладость без сахара для чая, кофе и выпечки.\n\n"
            "⏳ Акция действует до <b>{until}</b>.\n\n"
            "Если что-то нужно — магазин здесь 👇"
        ),
    },
    "again": {
        "uz": (
            "🎁 <b>Yana sovg'a olishni istaysizmi?</b>\n\n"
            "Sovg'a qilingan Eritritol sizga yoqdi degan umiddamiz 😊\n\n"
            "Aksiya davom etyapti: botdagi <b>har bir yangi buyurtmaga</b> yana "
            "<b>100 gr Eritritol</b> bepul qo'shiladi — summasidan qat'i nazar.\n\n"
            "⏳ Aksiya <b>{until}</b> gacha davom etadi.\n\n"
            "Keyingi xaridingiz kerak bo'lganda, do'kon shu yerda 👇"
        ),
        "ru": (
            "🎁 <b>Хотите ещё один подарок?</b>\n\n"
            "Надеемся, подаренный эритрит вам понравился 😊\n\n"
            "Акция продолжается: к <b>каждому новому заказу</b> в боте снова добавится "
            "<b>100 г эритрита</b> бесплатно — на любую сумму.\n\n"
            "⏳ Акция действует до <b>{until}</b>.\n\n"
            "Когда понадобится следующая покупка — магазин здесь 👇"
        ),
    },
}


def reminder_text(segment: str, lang: str, until: datetime) -> str:
    entry = _REMIND[segment]
    text = (entry["ru"] if lang == "ru" else entry["uz"]).replace("{until}", until.strftime("%d.%m.%Y"))
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


def reminder_keyboard(lang: str) -> InlineKeyboardMarkup:
    """The shop first (owner: "do'kon inline buttoni bilan"); the bot's own
    catalogue as the fallback when the Mini App URL isn't configured."""
    from locales import get_text
    if WEBAPP_URL:
        row = [InlineKeyboardButton(text=get_text("btn_store", lang), web_app=WebAppInfo(url=WEBAPP_URL))]
    else:
        row = [InlineKeyboardButton(text=get_text("btn_catalog", lang), callback_data="catalog")]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def has_gift_line(raw_items) -> bool:
    import json
    try:
        items = json.loads(raw_items) if isinstance(raw_items, str) else (raw_items or [])
    except (TypeError, ValueError):
        return False
    return any(isinstance(it, dict) and it.get("is_gift") for it in items)


async def gift_receivers(since: datetime) -> set[int]:
    """Buyers with at least one non-cancelled order carrying the gift since
    the campaign was announced."""
    async with database.pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT user_id, items FROM orders
                WHERE created_at >= $1 AND status <> 'cancelled' AND user_id IS NOT NULL""", since)
    return {r["user_id"] for r in rows if has_gift_line(r["items"])}


async def send_reminder(bot: Bot) -> dict:
    row = await _state(force=True)
    until = (row["ends_at"] + TZ_OFFSET) if row and row.get("ends_at") else _now_tk() + timedelta(days=DURATION_DAYS)
    got_gift = await gift_receivers(row["announced_at"]) if row and row.get("announced_at") else set()
    photo = await _product_photo(await gift_product(force=True))
    user_ids = await database.get_all_user_ids()
    langs = await database.get_user_languages(user_ids)
    stats = {"new": 0, "again": 0, "failed": 0}
    for uid in user_ids:
        lang = langs.get(uid, "uz")
        segment = "again" if uid in got_gift else "new"
        if not await _capped(uid):
            continue
        if await _send_photo(bot, uid, photo, reminder_text(segment, lang, until), reminder_keyboard(lang)):
            stats[segment] += 1
        else:
            stats["failed"] += 1
        await asyncio.sleep(SEND_DELAY)
    return stats


async def announce(bot: Bot) -> tuple[int, int]:
    # Stamp FIRST: a crash or redeploy halfway through the broadcast must not
    # re-announce to the people who already got it on the next boot.
    await database.mark_gift_announced(CAMPAIGN_KEY, DURATION_DAYS)
    row = await _state(force=True)
    until = (row["ends_at"] + TZ_OFFSET) if row and row.get("ends_at") else _now_tk() + timedelta(days=DURATION_DAYS)

    user_ids = await database.get_all_user_ids()
    langs = await database.get_user_languages(user_ids)
    sent = failed = 0
    for uid in user_ids:
        lang = langs.get(uid, "uz")
        if not await _capped(uid):
            continue
        if await _send(bot, uid, announcement_text(lang, until), announcement_keyboard(lang)):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(SEND_DELAY)
    return sent, failed


# ──────────────── 30 more days (owner, 2026-10-17) ───────────────────────────
# "Har bir bot orqali buyurtmaga 100gr bepul eritritol aksiyasi davom etadi
# yana 30 kun. buni ertalab e'lon qil hammaga kanalda ham, talablarga va
# takliflarga binoan deb ham gap boshla chiroyli qilib." The first 30 days
# ended on 17.10 in the morning. At 09:00 on EXTEND_FROM the campaign is
# switched back on for EXTEND_DAYS together with the announcement — as at
# launch, nobody gets a gift they weren't told about — and everybody hears it:
# every bot user (the gift's photo + the shop button) and the channel (same
# photo, Cyrillic, no inline button so its comments stay open; the bot is a
# link in the text). Once: the key is claimed before anything is sent.

# Second comeback (owner, 2026-11-17: "100gr eritritol bonus ishlayaptimi? buni
# 3 kun to'xtatib keyin yana davom ettir 40 kunlik qilib"): the 18.10 run ended
# on 17.11 at 09:00; after a 3-day pause (17–19.11) it is back on 20.11 at 09:00
# for 40 days, until 30.12, with the same announcement. The 18.10 key is
# already claimed, so only the new one can fire.
EXTEND_KEY = "gift-extend-2026-11-20"
EXTEND_FROM = datetime(2026, 11, 20).date()
EXTEND_DAYS = 40
EXTEND_WINDOW = (9, 12)
EXTEND_RETRY_DAYS = 2      # 20–22.11 mornings, if the gift product was missing on the first
CHANNEL_LANG = "uz_cyr"

_EXTEND = {
    "uz": (
        "🎉 <b>Talab va takliflaringizga binoan — sovg'a aksiyasi davom etadi!</b>\n\n"
        "Aziz mijozlarimiz, aksiyani davom ettirish haqidagi so'rov va takliflaringizni "
        "oldik — va albatta eshitdik 🤍\n\n"
        "Ketoshop botida berilgan <b>har bir buyurtmaga</b> — summasidan qat'i nazar — "
        "<b>100 gr Eritritol</b> yana <b>{days} kun</b> davomida mutlaqo <b>BEPUL!</b>\n\n"
        "✨ Minimal summa yo'q — bitta mahsulot olsangiz ham sovg'a\n"
        "✨ Hech qanday kod kerak emas — sovg'a buyurtmangizga o'zi qo'shiladi\n"
        "✨ Har yangi buyurtmangizga — yana sovg'a\n"
        "🍬 Eritritol — shakarsiz shirinlik: choy, qahva, pishiriq va desertlar uchun\n\n"
        "⏳ Aksiya <b>{until}</b> gacha davom etadi.\n\n"
        "Sog'lom hayotni biz bilan tanlaganingiz uchun rahmat! 🤍"
    ),
    "ru": (
        "🎉 <b>По вашим просьбам и пожеланиям — акция с подарком продолжается!</b>\n\n"
        "Дорогие покупатели, мы получили ваши просьбы и пожелания продлить акцию — "
        "и, конечно, услышали их 🤍\n\n"
        "К <b>каждому заказу</b> в боте Ketoshop — на любую сумму — <b>100 г эритрита</b> "
        "ещё <b>{days} дней</b> совершенно <b>БЕСПЛАТНО!</b>\n\n"
        "✨ Никакой минимальной суммы — подарок даже за один товар\n"
        "✨ Никаких промокодов — подарок добавится к заказу сам\n"
        "✨ Каждый новый заказ — снова подарок\n"
        "🍬 Эритрит — сладость без сахара: для чая, кофе, выпечки и десертов\n\n"
        "⏳ Акция действует до <b>{until}</b>.\n\n"
        "Спасибо, что выбираете здоровую жизнь вместе с нами! 🤍"
    ),
}
_EXTEND_TAIL = {
    # In the bot the shop button sits right under the message.
    "bot": {"uz": "\n👇 Hoziroq buyurtma bering:", "ru": "\n👇 Оформите заказ прямо сейчас:"},
    # The channel has no button — the bot is a link in the text.
    "channel": {"uz": "\n\n🛍 Sog'lom mahsulotlar dunyosini kashf eting: {bot}", "ru": "\n\n🛍 Откройте мир полезных продуктов: {bot}"},
}


STEVIA_POST_KEY = "gift-steviya-channel-2026-12-04"
STEVIA_POST_WINDOW = (8, 22)       # urgent, but never at night

_STEVIA_POST = (
    "🎁 <b>Sovg'amiz yangilandi: endi 100 gr Steviya!</b>\n\n"
    "{min} so'm va undan yuqori har bir buyurtmangizga <b>100 gr Steviya</b> sovg'a qo'shiladi 🌿\n\n"
    "🍃 Steviya — shakar o'rnini bosuvchi shirinlik: choy, qahva, kompot va pishiriqlar uchun.\n"
    "✅ Hech qanday kod kerak emas — sovg'a o'zi qo'shiladi.\n"
    "⏳ Aksiya {until} gacha davom etadi."
)


def stevia_post_text(until: datetime) -> str:
    """The channel's Cyrillic post; the shop link goes in after the transliteration."""
    import channel_link
    from translit import lat_to_cyr
    body = lat_to_cyr(_STEVIA_POST.replace("{min}", fmt_sum(min_order())).replace("{until}", until.strftime("%d.%m.%Y")))
    return f"{body}\n\n{channel_link.FOOTER_HEAD}\n{channel_link.SHOP_URL}"


async def post_stevia_to_channel(bot: Bot, until: datetime, photo: str | None, chat_id: int | None = None) -> bool:
    from config import REQUIRED_CHANNEL_ID
    target = chat_id or REQUIRED_CHANNEL_ID
    if not target:
        return False
    return await _send_photo(bot, target, photo, stevia_post_text(until), None)


def comeback_day(day) -> bool:
    """The morning the gift comes back and is announced to everyone. The 07:45
    feedback ask and the 08:00 tip skip it, so the announcement isn't cut by
    the daily message cap (push_cap: one a day for most users)."""
    return day == EXTEND_FROM


def extension_text(lang: str, until: datetime, channel: bool = False) -> str:
    """The "davom etadi" announcement. The bot's @username goes in after the
    transliteration, so it stays a working link in Cyrillic too."""
    from config import BOT_USERNAME
    base = "ru" if lang == "ru" else "uz"
    text = (_EXTEND[base] + _EXTEND_TAIL["channel" if channel else "bot"][base]) \
        .replace("{days}", str(EXTEND_DAYS)).replace("{until}", until.strftime("%d.%m.%Y"))
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    bot_link = f'<a href="https://t.me/{BOT_USERNAME}">@{BOT_USERNAME}</a>'
    return text.replace("{bot}", bot_link).replace("{бот}", bot_link)


async def post_extension_to_channel(bot: Bot, until: datetime, photo: str | None,
                                    chat_id: int | None = None) -> bool:
    """The channel's copy — or `chat_id`'s, for the admin preview."""
    from config import REQUIRED_CHANNEL_ID
    target = chat_id or REQUIRED_CHANNEL_ID
    if not target:
        return False
    return await _send_photo(bot, target, photo, extension_text(CHANNEL_LANG, until, channel=True), None)


async def announce_extension(bot: Bot) -> dict:
    row = await _state(force=True)
    until = (row["ends_at"] + TZ_OFFSET) if row and row.get("ends_at") else _now_tk() + timedelta(days=EXTEND_DAYS)
    photo = await _product_photo(await gift_product(force=True))
    channel = await post_extension_to_channel(bot, until, photo)
    user_ids = await database.get_all_user_ids()
    langs = await database.get_user_languages(user_ids)
    bodies = {lang: (extension_text(lang, until), announcement_keyboard(lang)) for lang in ("uz", "uz_cyr", "ru")}
    sent = failed = 0
    for uid in user_ids:
        text, markup = bodies.get(langs.get(uid, "uz")) or bodies["uz"]
        if not await _capped(uid):
            continue
        if await _send_photo(bot, uid, photo, text, markup):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(SEND_DELAY)
    return {"sent": sent, "failed": failed, "channel": channel, "until": until}


# ─────────────────────────────── accounting ─────────────────────────────────

async def book_delivered_gifts() -> tuple[int, float]:
    """Chiqimlar row for every delivered order carrying a gift line.

    Reconciled from the orders table rather than hooked into each "delivered"
    code path (admin bot, courier, seller, web panel all set it) — one sweep
    here can't miss a path that's added later. Cancelled orders are never
    delivered, so they're never booked. Cost is the product's cost_price; if
    that was never filled in, the shelf price stands in and the row says so."""
    orders = await database.get_unbooked_gift_orders()
    if not orders:
        return 0, 0.0
    cost_map = await database.get_all_cost_prices()
    booked, total = 0, 0.0
    for o in orders:
        try:
            import json
            items = json.loads(o["items"] or "[]")
        except (ValueError, TypeError):
            continue
        for it in items:
            if not it.get("is_gift"):
                continue
            pid = it.get("product_id")
            qty = float(it.get("stock_quantity") or 1)
            unit_cost = float(cost_map.get(int(pid), 0.0)) if pid else 0.0
            note = ""
            if unit_cost <= 0:
                unit_cost = float(it.get("bonus_value") or 0) / max(qty, 1)
                note = " (tannarx kiritilmagan — sotuv narxi bo'yicha)"
            amount = round(unit_cost * qty)
            name = f"🎁 Sovg'a: {it.get('name') or gift_name()} — buyurtma #{o['id']}{note}"
            if await database.book_gift_expense(int(o["id"]), name, amount):
                booked += 1
                total += amount
            break                                   # one gift per order
    return booked, total


# ─────────────────────────────── scheduler ──────────────────────────────────

async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode=ParseMode.HTML)
        except Exception:
            pass


async def _tick(bot: Bot) -> None:
    row = await _state(force=True)
    if not row:
        row = await ensure_started()
    now_tk = _now_tk()

    # 1. Announce at the first 09:00 on or after launch.
    if (row.get("announced_at") is None
            and ANNOUNCE_HOUR <= now_tk.hour < ANNOUNCE_HOUR + ANNOUNCE_WINDOW_HOURS):
        prod = await gift_product(force=True)
        if not prod:
            # Don't announce a gift we can't find — tell the admins instead,
            # once a day, and keep checking.
            if await database.claim_gift_stock_alert(CAMPAIGN_KEY, now_tk.date()):
                await _notify_admins(bot, (
                    "⚠️ <b>Sovg'a kampaniyasi e'lon qilinmadi</b>\n"
                    "Katalogda sovg'a mahsuloti topilmadi (admin panel → «🎁 Aksiya / Bonus» → «🎁 Sovg'a kampaniyasi»). "
                    "Mahsulotni faollashtiring — e'lon avtomatik ketadi."))
            return
        sent, failed = await announce(bot)
        await _notify_admins(bot, (
            "🎁 <b>Sovg'a kampaniyasi boshlandi</b>\n"
            f"{fmt_sum(min_order())} so'm va undan yuqori har bir buyurtmaga {prod['name']} — 30 kun.\n"
            f"📣 E'lon: ✅ {sent} ta yetkazildi, ⚠️ {failed} ta yetmadi.\n"
            f"📦 Ombordagi qoldiq: {fmt_sum(float(prod.get('quantity') or 0))}"))
        row = await _state(force=True)

    # 1b. The minimum was dropped mid-campaign: announce "now on EVERY order"
    # once, in daytime, to everyone (claimed before sending).
    if (_active_row(row) and min_order() <= 0
            and UPGRADE_WINDOW[0] <= now_tk.hour < UPGRADE_WINDOW[1]
            and await gift_product() is not None
            and await database.claim_release_notes(UPGRADE_KEY)):
        prod = await gift_product(force=True)
        sent, failed = await announce_upgrade(bot)
        await _notify_admins(bot, (
            "🎉 <b>E'lon yuborildi: Eritritol sovg'asi endi HAR BIR buyurtmaga</b>\n"
            "Minimal summa yo'q — botdagi istalgan buyurtmaga 100 gr Eritritol.\n"
            f"📣 ✅ {sent} ta yetkazildi, ⚠️ {failed} ta yetmadi.\n"
            f"📦 Ombordagi qoldiq: {fmt_sum(float((prod or {}).get('quantity') or 0))} — "
            "endi har buyurtmaga ketadi, zaxirani kuzatib boring."))

    # 1c. The 2026-10-03 reminder: once, from 09:00, only while the campaign
    # is still on and the gift is in the catalogue (claimed before sending).
    if (_active_row(row) and now_tk.date() >= REMINDER_FROM
            and REMINDER_WINDOW[0] <= now_tk.hour < REMINDER_WINDOW[1]
            and await gift_product() is not None
            and await database.claim_release_notes(REMINDER_KEY)):
        stats = await send_reminder(bot)
        await _notify_admins(bot, (
            "🎁 <b>Sovg'a eslatmasi yuborildi</b>\n"
            f"🆕 «Xabaringiz bormi?» — {stats['new']} ta\n"
            f"🔁 «Yana sovg'a olishni istaysizmi?» — {stats['again']} ta\n"
            f"⚠️ Yetmadi: {stats['failed']} ta"))

    # 1d. EXTEND_DAYS more days from 09:00 on EXTEND_FROM (owner, 2026-10-17; again 2026-11-17): the
    # campaign comes back on together with the announcement to everyone and
    # the channel. Claimed first — never twice. Not without the gift product.
    if (row.get("announced_at") is not None and not _active_row(row)
            and EXTEND_FROM <= now_tk.date() <= EXTEND_FROM + timedelta(days=EXTEND_RETRY_DAYS)
            and EXTEND_WINDOW[0] <= now_tk.hour < EXTEND_WINDOW[1]):
        prod = await gift_product(force=True)
        if prod is None:
            if await database.claim_gift_stock_alert(CAMPAIGN_KEY, now_tk.date()):
                await _notify_admins(bot, (
                    "⚠️ <b>Sovg'a aksiyasi uzaytirilmadi</b>\n"
                    "Katalogda sovg'a mahsuloti topilmadi (admin panel → «🎁 Aksiya / Bonus» → «🎁 Sovg'a kampaniyasi»). "
                    "Mahsulotni faollashtiring — uzaytirish va e'lon avtomatik ketadi."))
        elif await database.claim_release_notes(EXTEND_KEY):
            await database.extend_gift_campaign(CAMPAIGN_KEY, EXTEND_DAYS)
            row = await _state(force=True)
            stats = await announce_extension(bot)
            await _notify_admins(bot, (
                f"🎉 <b>Eritritol sovg'asi yana {EXTEND_DAYS} kunga uzaytirildi</b> — "
                f"{stats['until']:%d.%m.%Y} gacha\n"
                "Botdagi har bir buyurtmaga 100 gr Eritritol, minimal summa yo'q.\n"
                f"📣 E'lon: ✅ {stats['sent']} ta yetkazildi, ⚠️ {stats['failed']} ta yetmadi\n"
                f"📢 Kanal: {'✅ chiqdi' if stats['channel'] else '⚠️ chiqmadi'}\n"
                f"📦 Ombordagi qoldiq: {fmt_sum(float(prod.get('quantity') or 0))} — "
                "har buyurtmaga ketadi, zaxirani kuzatib boring."))

    # 1e. Back on after the December pause, from MIN_ORDER — the admins only.
    if _active_row(row) and await database.claim_release_notes(RESUME_KEY):
        prod = await gift_product(force=True)
        await _notify_admins(bot, (
            f"🎁 <b>Sovg'a qayta yoqildi: {gift_name()}</b> (Steviya 1000g dan)\n"
            f"Endi faqat {fmt_sum(min_order())} so'm va undan yuqori buyurtmalarga, bittadan.\n"
            f"📦 Ombordagi qoldiq: {fmt_sum(float((prod or {}).get('quantity') or 0))}\n"
            "Mijozlarga xabar yuborilmadi."))

    # 1f. The Steviya gift in the channel (owner, 2026-12-04: "buni kanalda e'lon
    # qilish kerak", "imtiyozli shoshilinch post qilib chiqaraver"): once, at the
    # first daytime tick after the deploy, out of turn — channel_cap.privileged().
    if (_active_row(row) and STEVIA_POST_WINDOW[0] <= now_tk.hour < STEVIA_POST_WINDOW[1]
            and await database.claim_release_notes(STEVIA_POST_KEY)):
        import channel_cap
        prod = await gift_product(force=True)
        if not prod:
            await database.release_release_notes(STEVIA_POST_KEY)
        else:
            channel_cap.privileged()
            until = row["ends_at"] + TZ_OFFSET
            ok = await post_stevia_to_channel(bot, until, await _product_photo(prod))
            if not ok:
                await database.release_release_notes(STEVIA_POST_KEY)
            await _notify_admins(bot, (
                f"📢 <b>Kanalda e'lon {'chiqdi' if ok else 'CHIQMADI — keyinroq qayta urinadi'}:</b> "
                f"sovg'a endi {gift_name()} ({fmt_sum(MIN_ORDER)} so'mdan, {until:%d.%m} gacha).\n\n"
                "📦 Qadoqlashda: sovg'ali buyurtmaga <b>Steviya 1000g dan 100 g</b> ajratib qo'ying "
                "(Eritritol emas). Ombordan 0,1 kg o'zi ayriladi, tannarxi chiqimga o'zi yoziladi."))

    # 2. Book every delivered gift into Chiqimlar.
    try:
        await book_delivered_gifts()
    except Exception:
        logger.exception("Gift expense booking failed")

    # 3. Campaign over → one wrap-up for the admins.
    if row.get("ends_at") and _utcnow() >= row["ends_at"] and row.get("ended_notified_at") is None:
        await book_delivered_gifts()
        stats = await database.get_gift_campaign_stats(CAMPAIGN_KEY)
        await database.mark_gift_ended_notified(CAMPAIGN_KEY)
        await _notify_admins(bot, (
            "🏁 <b>Sovg'a kampaniyasi tugadi</b>\n"
            f"🛒 Sovg'ali buyurtmalar: {stats['orders']} ta "
            f"(yetkazilgan: {stats['delivered']})\n"
            f"💰 Ularning summasi: {fmt_sum(stats['revenue'])} so'm\n"
            f"🎁 Chiqimlarga yozilgan sovg'alar: {fmt_sum(stats['cost'])} so'm"))
        return

    # Low / out-of-stock alerts for the gift product come from stock_alerts.py,
    # which watches every product the same way — no second alert from here.


async def stats_text() -> str:
    row = await _state(force=True)
    if not row:
        return "🎁 Sovg'a kampaniyasi hali boshlanmagan."
    stats = await database.get_gift_campaign_stats(CAMPAIGN_KEY)
    prod = await gift_product(force=True)
    if row.get("ends_at"):
        until = (row["ends_at"] + TZ_OFFSET).strftime("%d.%m.%Y %H:%M")
        status = ("🟢 faol" if _active_row(row) else
                  f"⏸ to'xtatilgan, {(RESUME_AT + TZ_OFFSET):%d.%m %H:%M} da qayta yonadi" if paused() else "🔴 tugagan")
        window = f"{status}, {until} gacha"
    else:
        window = f"⏳ hali boshlanmagan — {ANNOUNCE_HOUR:02d}:00 dagi e'lon bilan boshlanadi"
    return (
        f"🎁 <b>Sovg'a kampaniyasi — {gift_name()}</b> (Steviya 1000g dan; 04.12 gacha Eritritol 100gr)\n"
        f"Holat: {window}\n"
        + (f"Shart: {fmt_sum(MIN_ORDER)} so'm va undan ortiq buyurtma\n\n" if MIN_ORDER > 0
           else "Shart: botdagi har qanday buyurtma (minimal summa yo'q)\n\n")
        + f"🛒 Sovg'ali buyurtmalar: <b>{stats['orders']}</b> "
        f"(yetkazilgan: {stats['delivered']})\n"
        f"👥 Sovg'a olgan mijozlar: <b>{stats['buyers']}</b> ta "
        f"(qo'lida: {stats['buyers_delivered']} ta)\n"
        f"💰 Ularning summasi: <b>{fmt_sum(stats['revenue'])} so'm</b>\n"
        f"🎁 Chiqimlarga yozildi: <b>{fmt_sum(stats['cost'])} so'm</b>\n"
        f"📦 Omborda: {fmt_sum(float(prod['quantity'])) + ' kg Steviya 1000g' if prod else 'mahsulot topilmadi'}"
    )


# ─────────────────────────────── sozlama: baza ───────────────────────────────

async def ensure_settings_table(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS gift_settings (
            id INTEGER PRIMARY KEY DEFAULT 1,
            data TEXT NOT NULL,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")


async def load_settings() -> None:
    """Bazadan xotiraga; xato bo'lsa — oldingi (yoki standart) qoladi."""
    import json
    global _product_cache
    try:
        async with database.pool.acquire() as conn:
            await ensure_settings_table(conn)
            raw = await conn.fetchval("SELECT data FROM gift_settings WHERE id = 1")
        data = json.loads(raw) if raw else {}
        _cfg.clear()
        _cfg.update({k: v for k, v in data.items() if k in SETTING_KEYS})
        _product_cache = (0.0, None)
    except Exception:
        logger.warning("gift settings: load failed — keeping the last known", exc_info=True)


def clean_settings(body: dict, today) -> tuple[dict, datetime | None]:
    """Paneldan → (sozlama, yangi tugash vaqti UTC yoki None). Xato bo'lsa ValueError (o'zbekcha)."""
    from datetime import date as _date
    out = {"enabled": bool(body.get("enabled", True))}
    pid = body.get("product_id")
    out["product_id"] = int(pid) if str(pid or "").strip().isdigit() else None
    try:
        kg = float(str(body.get("kg") if body.get("kg") not in (None, "") else GIFT_KG).replace(",", "."))
        value = int(round(float(str(body.get("value") if body.get("value") not in (None, "") else GIFT_VALUE).replace(" ", ""))))
        mo = int(round(float(str(body.get("min_order") if body.get("min_order") not in (None, "") else MIN_ORDER).replace(" ", ""))))
    except ValueError:
        raise ValueError("Miqdor, qiymat va minimal summa — son bo'lsin") from None
    if not 0 < kg <= 50:
        raise ValueError("Ombordan ayiriladigan miqdor 0 dan katta (masalan 0,1 — 1 kg li mahsulotdan 100 g)")
    if not 0 <= value <= 10_000_000 or not 0 <= mo <= 100_000_000:
        raise ValueError("Qiymat yoki minimal summa juda katta")
    name_uz = str(body.get("name_uz") or "").strip()[:60] or GIFT_NAME["uz"]
    name_ru = str(body.get("name_ru") or "").strip()[:60] or GIFT_NAME["ru"]
    out.update(kg=kg, value=value, min_order=mo, name_uz=name_uz, name_ru=name_ru)
    ends = None
    if body.get("ends_on"):
        try:
            d = _date.fromisoformat(str(body["ends_on"]))
        except ValueError:
            raise ValueError("Tugash sanasi YYYY-MM-DD") from None
        if d < today:
            raise ValueError("Tugash sanasi o'tib ketgan")
        ends = datetime(d.year, d.month, d.day, 23, 59) - TZ_OFFSET      # Toshkent 23:59 → UTC
    return out, ends


async def save_settings(body: dict) -> dict:
    import json
    global _state_cache
    data, ends = clean_settings(body, _now_tk().date())
    if data["product_id"] and not await database.get_product(data["product_id"]):
        raise ValueError("Bunday mahsulot topilmadi")
    async with database.pool.acquire() as conn:
        await ensure_settings_table(conn)
        await conn.execute(
            """INSERT INTO gift_settings (id, data, updated_at) VALUES (1, $1, CURRENT_TIMESTAMP)
               ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data, updated_at = CURRENT_TIMESTAMP""", json.dumps(data))
        if ends is not None:      # muddat uzaytirilsa — «tugadi» xabari keyingi tugashda yana boradi
            await conn.execute(
                "UPDATE gift_campaigns SET ends_at = $2, ended_notified_at = CASE WHEN $2 > NOW() AT TIME ZONE 'UTC' "
                "THEN NULL ELSE ended_notified_at END WHERE key = $1", CAMPAIGN_KEY, ends)
    _state_cache = (0.0, None)
    await load_settings()
    return await panel()


async def panel() -> dict:
    """Admin panel: amaldagi sozlama, standartlar, holat (faolmi, tugash sanasi, sovg'a mahsuloti, omborda)."""
    row = await _state(force=True)
    prod = await gift_product(force=True)
    return {"settings": {k: setting(k) for k in SETTING_KEYS}, "defaults": defaults(),
            "active": await is_active(), "paused": paused(), "announced": bool(row and row.get("announced_at")),
            "ends_on": ((row["ends_at"] + TZ_OFFSET).date().isoformat() if row and row.get("ends_at") else None),
            "product": ({"id": prod["id"], "name": prod.get("name"), "quantity": float(prod.get("quantity") or 0),
                         "unit": prod.get("unit"), "in_stock": _in_stock(prod)} if prod else None)}


async def scheduler_loop(bot: Bot) -> None:
    await load_settings()
    try:
        await ensure_started()
        logger.info("Gift campaign %s armed", CAMPAIGN_KEY)
    except Exception:
        logger.exception("Gift campaign could not start")
    while True:
        try:
            await _tick(bot)
        except Exception:
            logger.exception("Gift campaign tick failed")
        await asyncio.sleep(CHECK_EVERY)
