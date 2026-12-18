"""
Telegram Mini App (WebApp) server — aiohttp API alongside the bot
"""
import datetime as _dt
import functools
import hashlib
import hmac
import json
import logging
import math
import os
import re
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, unquote

from aiohttp import web
from aiogram import Bot

import database
import promotions


def _json_default(obj):
    """JSON fallback for types asyncpg returns that json.dumps can't handle.
    Without this, e.g. AVG() over a NUMERIC column comes back as Decimal and
    every endpoint that touches it 500s with a TypeError."""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (_dt.datetime, _dt.date, _dt.time)):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


_safe_dumps = functools.partial(json.dumps, default=_json_default)


def _json(data, *, status=200, **kwargs):
    """Drop-in for web.json_response that tolerates Decimal/datetime."""
    return web.json_response(data, status=status, dumps=_safe_dumps, **kwargs)

from config import BOT_TOKEN, ITEMS_PER_PAGE, SUPPORT_USERNAME, PAYMENT_CARD_NUMBER, PAYMENT_RECIPIENT_NAME
from database import (
    get_products_by_category, get_discounted_products, get_product, search_products,
    get_top_ordered_products, get_top_active_customers, get_all_products_paginated,
    get_popular_products,
    get_cart, add_to_cart, remove_from_cart, clear_cart,
    get_cart_item, set_cart_quantity,
    get_delivery_zones, get_product_rating, get_product_media,
    create_order, get_user_language, update_user_language,
    add_product_view, effective_price, active_discount,
    get_user_orders, get_order, cancel_order, get_user, create_user,
    get_product_reviews, add_review, delete_review, get_user_review,
    get_pickup_settings,
    InsufficientStockError, InsufficientKetoError, LEADERBOARD_EXCLUDED_USER_IDS,
)
import gamification
import mystery_gift
from gamification import EARN_RATE as KETO_EARN_RATE
from handlers.cart import free_delivery_hint
from locales import CATEGORIES, get_category_name, get_unit_name, get_display_unit, get_text, get_delivery_method_name, localize_product_text
from config import ADMIN_IDS

logger = logging.getLogger(__name__)

# Cache Telegram file URLs for 30 minutes
_photo_cache: dict[str, tuple[str, float]] = {}
PHOTO_CACHE_TTL = 1800


# Reject initData older than this. Telegram doesn't refresh initData while the
# Mini App is open (it's set once at launch), so 5-min was too aggressive and
# locked users out mid-browse. 24h matches Telegram's own published guidance.
def _parse_ttl() -> int:
    raw = os.getenv("WEBAPP_INIT_DATA_TTL", "").strip()
    if not raw:
        return 86400
    try:
        return int(raw)
    except ValueError:
        logger.warning("WEBAPP_INIT_DATA_TTL=%r is not an integer; falling back to 86400", raw)
        return 86400


INIT_DATA_MAX_AGE = _parse_ttl()


def _validate_init_data(init_data: str, bot_token: str, allow_app: bool = False) -> dict | None:
    """Validate Telegram WebApp initData and return parsed data.
    Returns dict with user info on success, None on failure (bad hash, expired,
    or malformed).

    initData carrying `ks_sid` was minted by this server for the Android
    app's shop view (app_auth.mint_web_init_data). Only the shop's own /api/*
    accepts it (allow_app=True, which then checks the app session is still
    live); the courier board and anything else that reads initData refuse it."""
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", "")
        if not received_hash:
            return None
        if "ks_sid" in parsed and not allow_app:
            logger.info("initData rejected: app-minted outside the shop API")
            return None

        # Build data-check-string: sorted key=value pairs joined by \n
        data_check = "\n".join(
            f"{k}={v}" for k, v in sorted(parsed.items())
        )

        # HMAC-SHA256(secret_key, data_check_string)
        secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        computed_hash = hmac.new(secret_key, data_check.encode(), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(computed_hash, received_hash):
            logger.info("initData rejected: HMAC mismatch")
            return None

        # Replay protection: reject initData older than INIT_DATA_MAX_AGE.
        # Without this, a captured initData stays valid forever — anyone with
        # a copy could impersonate the user (place orders, write reviews, etc.).
        try:
            auth_date = int(parsed.get("auth_date", "0"))
        except ValueError:
            logger.info("initData rejected: auth_date not parseable")
            return None
        age = time.time() - auth_date
        if auth_date <= 0 or age > INIT_DATA_MAX_AGE:
            logger.info("initData rejected: stale (age=%.0fs, limit=%ds)",
                        age, INIT_DATA_MAX_AGE)
            return None

        # Parse user JSON
        user_data = parsed.get("user")
        if user_data:
            parsed["user"] = json.loads(unquote(user_data))

        return parsed
    except Exception:
        logger.exception("initData validation failed")
        return None


# ───────────── botni ishga tushirish sharti (2026-10-14) ─────────────
# Owner: "Mini appni yoki saytni ishlatish uchun botni ishga tushurish shart
# bo'lsin". A buyer who never pressed START can't be written to — no order
# status, no cheque echo (the 502s of 2026-10-11), no onboarding video, no
# gift — so the Mini App asks them to start the bot first.
#
# Telegram has no "did this user start the bot" call; a chat action is the
# quiet probe: it succeeds only when the bot may write to them (started and
# not blocked). Cached, and it fails OPEN — a Telegram hiccup must never lock
# buyers out of the shop.
BOT_ACCESS_PATH = "/api/bot-access"
_BOT_ACCESS_OK_TTL = 1800      # s — re-probed at most every 30 min while fine
_BOT_ACCESS_NO_TTL = 3         # s — the gate polls; don't hit Telegram per request
_bot_access: dict[int, tuple[float, bool]] = {}


async def bot_can_write(bot, user_id: int) -> bool:
    if bot is None or user_id in ADMIN_IDS:
        return True
    import time
    now = time.monotonic()
    hit = _bot_access.get(user_id)
    if hit and now - hit[0] < (_BOT_ACCESS_OK_TTL if hit[1] else _BOT_ACCESS_NO_TTL):
        return hit[1]
    from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
    try:
        await bot.send_chat_action(user_id, "typing")
        ok = True
    except (TelegramForbiddenError, TelegramBadRequest):
        ok = False          # never started, blocked the bot, or account gone
    except Exception:
        logger.warning("bot access probe for %s failed — letting them in", user_id, exc_info=True)
        return True
    _bot_access[user_id] = (now, ok)
    return ok


async def site_gate(bot, user_id: int) -> dict:
    """Kanal, keyin bot (owner, 2026-11-08: "sayt uchun ham kanal obunasini
    talab qil, keyin bot obunasini ham"). The shop opens once the buyer is
    in the channel AND the bot can write to them. Both checks are cached and
    fail open; admins pass."""
    from config import BOT_USERNAME, REQUIRED_CHANNEL_USERNAME
    if bot is None or user_id in ADMIN_IDS:
        subscribed = True
    else:
        import subscription_gate
        subscribed = await subscription_gate.is_subscribed_for_site(bot, user_id)
    started = await bot_can_write(bot, user_id)
    return {"ok": subscribed and started, "bot": BOT_USERNAME,
            "channel": REQUIRED_CHANNEL_USERNAME.lstrip("@"),
            "subscribed": subscribed, "started": started}


async def ensure_site_user(request: web.Request, user_id: int) -> bool | None:
    """Create the users row for a Telegram-verified Mini App buyer who has
    none yet — they reached the shop without the bot's /start (Telegram lets
    a Mini App launch allow the bot to write) — and run the new-joiner steps
    a /start would: the admins' note, the 100 Keto, YANGI5
    (handlers/start._process_new_user). True when the row is new, False when
    it existed, None for initData without a usable profile."""
    telegram_user = request.get("telegram_user")
    if not isinstance(telegram_user, dict) or telegram_user.get("id") != user_id:
        return None
    name_parts = [
        value.strip()
        for value in (telegram_user.get("first_name"), telegram_user.get("last_name"))
        if isinstance(value, str) and value.strip()
    ]
    is_new = await get_user(user_id) is None
    # create_user uses INSERT ... ON CONFLICT DO NOTHING to preserve existing
    # profile, contact and language fields.
    inserted = await create_user(
        user_id,
        username=telegram_user.get("username"),
        full_name=" ".join(name_parts) or None,
        language=request.get("user_lang", "uz"),
    )
    # False: the bot's /start registered them a moment ago — it greets them.
    if not is_new or inserted is False:
        return False
    # YANGI5 waits for them before the shop's first /api/promo, which starts
    # it; the rest of the welcome runs in the background below.
    import welcome_promo
    await welcome_promo.mark_pending(user_id)
    # The gift's ceremony waits for their first language pick in the bot.
    # Best-effort, off the hot path.
    import asyncio
    from types import SimpleNamespace
    from handlers.start import _process_new_user
    tg_user = SimpleNamespace(id=user_id, username=telegram_user.get("username"),
                              full_name=" ".join(name_parts) or None)
    asyncio.create_task(_process_new_user(request.app["bot"], tg_user, None))
    return True


async def api_bot_access(request: web.Request):
    """The Mini App's gate check — open even while the gate is shut."""
    gate = await site_gate(request.app.get("bot"), request["user_id"])
    # The Mini App's first call on every launch — START pressed or not — so a
    # tracked link (t.me/<bot>/shop?startapp=<kod>, shop_links.py) is counted
    # here. The code comes from the signed initData, never from the client.
    import shop_links
    await shop_links.record_open(request["user_id"], request.get("start_param"),
                                 request.get("auth_date"))
    # Through the gate without ever pressing START in the bot — registered
    # here, so they too are members (2026-11-08: 12 of 15 people who came in
    # through a link had no users row).
    if gate["ok"]:
        try:
            await ensure_site_user(request, request["user_id"])
        except Exception:
            logger.exception("Site registration failed for %s", request["user_id"])
    return _json(gate)


@web.middleware
async def auth_middleware(request: web.Request, handler):
    """Validate Telegram WebApp initData on /api/* routes."""
    path = request.path

    # Skip auth for static files, root page, photo proxy, and the health probe.
    if not path.startswith("/api/") or path.startswith("/api/photo/") or path == "/healthz":
        return await handler(request)

    auth_header = request.headers.get("Authorization", "")
    app_session = None
    if auth_header.startswith("Bearer "):
        # The Android app (app_auth.py): a device-bound session instead of
        # initData. Same routes, same rules from here on.
        import app_auth
        app_session = await app_auth.authenticate(request)
        if isinstance(app_session, web.Response):
            return app_session
        user = dict(app_session.profile, id=app_session.user_id)
        user_id = app_session.user_id
        request["app_session"] = app_session.id
        request["start_param"] = ""
        request["auth_date"] = None
    elif auth_header.startswith("tma "):
        init_data_raw = auth_header[4:]
        bot_token = request.app["bot_token"]
        parsed = _validate_init_data(init_data_raw, bot_token, allow_app=True)
        if not parsed:
            return _json({"error": "invalid initData"}, status=403)

        user = parsed.get("user", {})
        user_id = user.get("id") if isinstance(user, dict) else None
        if not isinstance(user_id, int) or isinstance(user_id, bool):
            return _json({"error": "invalid initData"}, status=403)
        if "ks_sid" in parsed:
            # The Android app's shop view: valid only while its app session
            # is — a logout or «Chiqarib yuborish» ends it at once.
            import app_auth
            if not await app_auth.web_session_ok(parsed["ks_sid"], user_id, parsed.get("auth_date")):
                return _json({"error": "invalid initData"}, status=403)
            request["app_session"] = int(parsed["ks_sid"])
        # ?startapp=<kod> of the link that launched the Mini App, and the
        # launch's own time — one launch counts once however often the page reloads.
        request["start_param"] = parsed.get("start_param") or ""
        request["auth_date"] = parsed.get("auth_date")
    else:
        return _json({"error": "unauthorized"}, status=401)
    request["user_id"] = user_id
    # Keep only the Telegram profile carried by successfully verified initData
    # (for the app: the one Telegram gave the bot when the login was approved).
    # Mutating routes may use this data to create a missing user row.
    request["telegram_user"] = user
    # Use saved language from DB, fall back to Telegram app language
    db_lang = await get_user_language(user.get("id")) if user.get("id") else None
    if db_lang and db_lang in ("uz", "uz_cyr", "ru"):
        request["user_lang"] = db_lang
    else:
        request["user_lang"] = user.get("language_code", "uz")
        if request["user_lang"] not in ("uz", "uz_cyr", "ru"):
            request["user_lang"] = "uz"

    # The shop is for channel members the bot can reach — see site_gate.
    if path != BOT_ACCESS_PATH:
        gate = await site_gate(request.app.get("bot"), user_id)
        if not gate["ok"]:
            return _json({"error": "start_bot", **gate}, status=403)

    response = await handler(request)
    if app_session is not None and isinstance(response, web.Response):
        # Personal data never sits in a shared cache.
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if isinstance(response, web.Response) and not response.headers.get("Content-Encoding"):
        # JSON gzipped for the Mini App too (2026-11-18: "bosh sahifa sekin") —
        # the catalogue list is ~10x smaller on a phone's mobile link.
        body = response.body if isinstance(response.body, bytes) else b""
        if len(body) > 1024 and "gzip" in request.headers.get("Accept-Encoding", ""):
            response.enable_compression(web.ContentCoding.gzip)
    try:
        import activity
        label = activity.site_action(request.method, path)
        if label and response.status < 400:
            activity.log_site(user_id, label)
    except Exception:
        logger.exception("Site activity logging failed")
    return response


# ===== ROUTES =====

async def healthz(request: web.Request):
    """Public health probe — returns 200 + a SELECT 1 ping so Railway
    (or any uptime monitor) can verify both the webapp and DB are alive."""
    import database
    try:
        if database.pool is not None:
            async with database.pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
        return _json({"status": "ok", "db": "ok"})
    except Exception as exc:
        logger.warning("Health check DB ping failed: %s", exc)
        return _json({"status": "degraded", "db": "down"}, status=503)


async def index(request: web.Request):
    """Serve the Mini App HTML (no-cache so updates deploy instantly)."""
    html_path = Path(__file__).parent / "webapp" / "index.html"
    html = html_path.read_text(encoding="utf-8")
    html = html.replace("{{SUPPORT_USERNAME}}", SUPPORT_USERNAME)
    # The games' questions live in quiz_bank.py, shared with the bot's
    # question every 2 days (daily_quiz.py).
    import quiz_bank
    html = html.replace("{{GAME_BANK}}", quiz_bank.bank_json())
    import site_music
    html = html.replace("{{MUSIC_PLAYLIST}}", json.dumps(site_music.playlist(), ensure_ascii=False)
                        .replace("</", "<\\/"))
    # Yangi alifbo switch (alphabet.py) — the page converts its own text.
    import alphabet
    html = html.replace("{{NEW_ALPHABET}}", "1" if alphabet.is_on() else "0")
    return web.Response(
        text=html,
        content_type="text/html",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


async def api_categories(request: web.Request):
    """Return list of categories with localized names."""
    lang = request.get("user_lang", "uz")
    cats = []
    for key in CATEGORIES:
        name = get_category_name(key, lang)
        cats.append({"key": key, "name": name})
    
    # Add Sets category
    from locales import get_text
    cats.append({"key": "sets", "name": get_text("btn_sets", lang)})
    
    return _json(cats)


# Counts and a photo for every catalog tile (2026-11-04), the same for every
# buyer, so kept for five minutes rather than counted on each opening.
_TILES = {"at": 0.0, "data": None}


async def api_category_tiles(request: web.Request):
    """GET /api/category-tiles — {total, discounts: {count, photo_url},
    categories: {key: {count, photo_url}}} for the Mini App's category tiles."""
    now = time.monotonic()
    if _TILES["data"] is None or now - _TILES["at"] > 300:
        import database
        raw = await database.get_category_tiles()
        cats = {k: {"count": v["count"], "photo_url": photo_url(v["photo"])} for k, v in raw["categories"].items()}
        total = sum(v["count"] for v in cats.values())
        from database import get_active_sets_for_catalog
        sets = await get_active_sets_for_catalog()
        cats["sets"] = {"count": len(sets),
                        "photo_url": photo_url(next((s.get("image_url") for s in sets if s.get("image_url")), None))}
        _TILES.update(at=now, data={
            "total": total,
            "discounts": {"count": raw["discounts"]["count"], "photo_url": photo_url(raw["discounts"]["photo"])},
            "categories": cats,
        })
    return _json(_TILES["data"])


async def api_products(request: web.Request):
    """Return paginated products, optionally filtered by category."""
    lang = request.get("user_lang", "uz")
    category = request.query.get("category", "")
    page = int(request.query.get("page", "0"))
    # Home page requests every product in a category at once (no "N more"
    # pager there) — capped so a bad query string can't force a huge scan.
    per_page = min(int(request.query.get("per_page", ITEMS_PER_PAGE)), 200)

    # Discounts pseudo-category: active-discount products across all categories.
    if category == "discounts":
        products, total = await get_discounted_products(page=page, per_page=per_page)
        return _json({
            "products": await _serialize_products(products, lang, request.get("user_id")),
            "total": total,
            "page": page,
            "pages": (total + per_page - 1) // per_page,
        })

    # Sets category
    if category == "sets":
        from database import get_active_sets_for_catalog
        sets = await get_active_sets_for_catalog()
        import bot_discount
        bot_prices = await bot_discount.display_prices([dict(s, is_set=True) for s in sets])
        stock = await _sets_stock(sets, request.get("user_id"))
        serialized = [_apply_set_stock(_serialize_set(s, lang, bp), stock[s["id"]])
                      for s, bp in zip(sets, bot_prices)]

        # Paginate sets
        total = len(serialized)
        start = page * per_page
        sliced = serialized[start : start + per_page]
        
        return _json({
            "products": sliced,
            "total": total,
            "page": page,
            "pages": (total + per_page - 1) // per_page,
        })

    if not category or category not in CATEGORIES:
        # "Hammasi/All" tab — genuinely paginated across every category, not
        # just a first-page slice, so infinite scroll actually reaches everything.
        products, total = await get_all_products_paginated(page=page, per_page=per_page)
        return _json({
            "products": await _serialize_products(products, lang, request.get("user_id")),
            "total": total,
            "page": page,
            "pages": (total + per_page - 1) // per_page,
        })

    products, total = await get_products_by_category(category, page=page, per_page=per_page)
    return _json({
        "products": await _serialize_products(products, lang, request.get("user_id")),
        "total": total,
        "page": page,
        "pages": (total + per_page - 1) // per_page,
    })


async def api_product_detail(request: web.Request):
    """Return single product detail."""
    product_id = int(request.match_info["id"])
    lang = request.get("user_lang", "uz")
    p = await get_product(product_id)
    if not p or p.get("is_active", 0) == 0:
        return _json({"error": "not_found"}, status=404)
    
    try:
        await add_product_view(product_id, request.get("user_id"))
    except Exception:
        pass

    avg_rating, review_count = await get_product_rating(product_id)
    media = await get_product_media(product_id)
    # What this buyer can still take — other buyers' carts hold the rest.
    from database import apply_holds
    p = (await apply_holds([p], request.get("user_id")))[0]
    data = (await _serialize_products([p], lang, with_holds=False))[0]
    data["rating"] = avg_rating
    data["review_count"] = review_count
    data["description"] = localize_product_text(
        p.get("description"), p.get("description_ru"), lang
    )
    # 🧾 Tarkibi (product_composition.py) — "" when nobody has written it.
    data["composition"] = localize_product_text(
        p.get("composition"), p.get("composition_ru"), lang
    ) or ""
    # Seller identity is internal — admins only (owner request 2026-07-30),
    # never shown to regular buyers.
    data["seller_name"] = p.get("seller_name", "") if request.get("user_id") in ADMIN_IDS else ""
    data["quantity"] = p.get("quantity", 0)
    data["out_of_stock"] = p.get("quantity", 0) <= 0
    # Sold out: has this buyer already asked to hear when it's back?
    data["restock_waiting"] = False
    if data["out_of_stock"] and request.get("user_id"):
        try:
            from database import is_waiting_restock
            data["restock_waiting"] = await is_waiting_restock(request["user_id"], product_id)
        except Exception:
            logger.exception("restock_waiting lookup failed")
    data["media"] = [
        {
            "url": f"/api/photo/{m['file_id']}",
            "type": m["media_type"],
        }
        for m in media
    ]
    # Personal advice from this buyer's past orders (product_tips) — shown
    # under the name, above the description. None for an anonymous viewer.
    data["tip"] = None
    if request.get("user_id"):
        import product_tips
        data["tip"] = await product_tips.tip_for(request["user_id"], p, lang)
    return _json(data)


async def api_set_detail(request: web.Request):
    set_id = int(request.match_info["id"])
    lang = request.get("user_lang", "uz")
    from database import get_set
    s = await get_set(set_id)
    if not s or s.get("is_active", 0) == 0:
        return _json({"error": "not_found"}, status=404)
    
    # serialize set like a product
    import bot_discount
    data = _serialize_set(s, lang, await bot_discount.display_price(dict(s, is_set=True)))
    stock = (await _sets_stock([s], request.get("user_id")))[s["id"]]
    _apply_set_stock(data, stock)
    # The parts one per line (the missing one marked) and what they cost one
    # by one — the sheet used to show only "Tarkibi: Bodom uni (1.0), …" and
    # always offered «Savatga qo'shish», even when a part had run out.
    data["description"] = localize_product_text(s.get("description"), s.get("description_ru"), lang) or ""
    data["items"] = [{
        "id": i["product_id"],
        "name": localize_product_text(i.get("name"), i.get("name_ru"), lang),
        "quantity": _num_text(i["quantity"]),
        "unit": get_display_unit(i.get("unit") or "piece", lang),
        "price": float(i.get("price") or 0),
        "photo_url": photo_url(i.get("image_url") or i.get("photo_id")),
        "out_of_stock": i["product_id"] in stock["short"],
    } for i in s["items"]]
    data["original_total"] = float(s.get("original_total") or 0)
    data["restock_waiting"] = False
    return _json(data)


def _review_display_name(full_name: str | None, username: str | None) -> str:
    return full_name or (f"@{username}" if username else "Anonim")


async def api_product_reviews(request: web.Request):
    """Public — every buyer can read a product's reviews (owner request
    2026-07-30: "keyingi userlar shu izohlarni ko'rib xulosa qila olishadi").
    Includes is_admin so the Mini App shows a delete button only to admins;
    the actual delete is still authorized server-side, not just hidden."""
    product_id = int(request.match_info["id"])
    user_id = request["user_id"]
    reviews = await get_product_reviews(product_id)
    my_review = await get_user_review(user_id, product_id)
    return _json({
        "reviews": [
            {
                "id": r["id"],
                "rating": r["rating"],
                "comment": r.get("comment"),
                "name": _review_display_name(r.get("full_name"), r.get("username")),
                "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
                "is_mine": r["user_id"] == user_id,
            }
            for r in reviews
        ],
        "is_admin": user_id in ADMIN_IDS,
        "my_review": {"rating": my_review["rating"], "comment": my_review.get("comment")} if my_review else None,
    })


async def api_product_review_submit(request: web.Request):
    """Write (or update) the current user's own review for this product —
    one per buyer per product, same as the bot's flow (see handlers/reviews.py)."""
    product_id = int(request.match_info["id"])
    user_id = request["user_id"]
    if not await get_product(product_id):
        return _json({"error": "not found"}, status=404)

    try:
        b = await request.json()
        rating = int(b.get("rating"))
        if rating < 1 or rating > 5:
            raise ValueError
    except Exception:
        return _json({"error": "rating must be 1-5"}, status=400)

    comment = (b.get("comment") or "").strip()[:1000] or None
    await add_review(user_id=user_id, product_id=product_id, rating=rating, comment=comment)
    return _json({"ok": True})


async def api_review_delete(request: web.Request):
    """Admin-only moderation (owner request 2026-07-30: "xavfsizlik uchun")."""
    if request["user_id"] not in ADMIN_IDS:
        return _json({"error": "forbidden"}, status=403)
    review_id = int(request.match_info["id"])
    await delete_review(review_id)
    return _json({"ok": True})


# The podium's window only advances once a day (see
# database.get_top_ordered_products), so recomputing it on every home-page
# load meant re-reading a month of orders for an answer that cannot change
# until midnight. Cached under the local date; the dict never holds more
# than the current day's entry.
_TOP_CACHE: dict[str, list] = {}


# ⭐ TOP takliflar — saytning eng tepasidagi animatsiyali banner va popup (egasi,
# 2026-11-26: "5 kg va 2 kg lik steviyalarni saytda top mahsulotlar deb pop up
# chiqar va saytni eng tepasida animatsiya bilan tursin"). Faqat faol, sotuvda bor
# va chegirmadagilari chiqadi — aksiya tugasa, banner o'zi yo'qoladi.
TOP_OFFER_IDS = tuple(int(x) for x in os.getenv("TOP_OFFER_IDS", "173,174").split(",") if x.strip().isdigit())


async def api_top_offers(request: web.Request):
    lang = request.get("user_lang", "uz")
    products = []
    for pid in TOP_OFFER_IDS:
        p = await database.get_product(pid)
        if not p or not p.get("is_active") or p.get("b2b_only") or float(p.get("quantity") or 0) <= 0:
            continue
        if not database.active_discount(p.get("discount_percent"), p.get("discount_until")):
            continue
        products.append(p)
    return _json(await _serialize_products(products, lang, request.get("user_id")) if products else [])


async def api_top(request: web.Request):
    """Storefront podium — a daily-rotating slice of the recent bestsellers."""
    lang = request.get("user_lang", "uz")
    from datetime import datetime, timedelta
    day = (datetime.utcnow() + timedelta(hours=5)).strftime("%Y-%m-%d")
    products = _TOP_CACHE.get(day)
    if products is None:
        products = await get_top_ordered_products(limit=3)
        _TOP_CACHE.clear()
        _TOP_CACHE[day] = products
    return _json(await _serialize_products(products, lang, request.get("user_id")))


# Ten minutes: the ranking barely moves within a day, but the row only shows
# products in stock, so a sold-out one should leave it soon. Price, discount
# and holds are applied per request by _serialize_products.
_POPULAR_CACHE: dict[int, list] = {}
POPULAR_CACHE_SECONDS = 600


async def api_popular(request: web.Request):
    """«🔥 Ko'p olinadi» — the home row with a one-tap «+ Savatga»
    (database.get_popular_products): most site visitors never open a single
    product, so the bestsellers can go into the cart from the home page."""
    lang = request.get("user_lang", "uz")
    import time
    bucket = int(time.time() // POPULAR_CACHE_SECONDS)
    products = _POPULAR_CACHE.get(bucket)
    if products is None:
        products = await get_popular_products(limit=10)
        _POPULAR_CACHE.clear()
        _POPULAR_CACHE[bucket] = products
    return _json(await _serialize_products(products, lang, request.get("user_id")))


def _leaderboard_display_name(full_name: str | None) -> str | None:
    """"First L." from a free-text Telegram display name — strips emoji/
    punctuation so a name like "❤️Umida❤️ Muhammadali❤️" becomes "Umida M."
    Returns None if nothing nameable is left."""
    if not full_name:
        return None
    cleaned = "".join(ch for ch in full_name if ch.isalpha() or ch in " '’-")
    words = [w for w in cleaned.split() if w]
    if not words:
        return None
    first = words[0].capitalize()
    if len(words) > 1:
        return f"{first} {words[-1][0].upper()}."
    return first


async def api_leaderboard(request: web.Request):
    """Top-5 most active real customers (last 30 days) for the marketing
    podium — first name + last initial only, no username/price/order count."""
    customers = await get_top_active_customers(days=30, limit=5)
    names = [n for c in customers if (n := _leaderboard_display_name(c["full_name"]))]
    return _json(names)


async def api_search(request: web.Request):
    """Search products by name, in Latin or Cyrillic (search_text.py).

    When nothing matches, the closest names come back instead, each marked
    "near": true — the Mini App shows them under «topilmadi, balki
    shulardir?» (an older page simply shows them as results)."""
    import database
    lang = request.get("user_lang", "uz")
    q = request.query.get("q", "").strip()
    if len(q) < 2:
        return _json([])
    products, total = await search_products(q, page=0, per_page=20)
    near = not products
    if near:
        products = await database.search_suggestions(q, limit=4)
    items = await _serialize_products(products, lang, request.get("user_id"))
    if near:
        for item in items:
            item["near"] = True
    return _json(items)


async def api_cart(request: web.Request):
    """Get user's cart."""
    user_id = request["user_id"]
    lang = request.get("user_lang", "uz")
    items = await get_cart(user_id)
    result = []
    total = 0
    for item in items:
        discount = active_discount(item.get("discount_percent"), item.get("discount_until"))
        unit_price = effective_price(item["price"], discount, item.get("discount_until"))
        item_total = unit_price * item["cart_quantity"]
        total += item_total
        result.append({
            "cart_id": item["cart_id"],
            "product_id": item["product_id"],
            "name": item["name"],
            "price": unit_price,
            "original_price": item["price"],
            "discount_percent": discount,
            "quantity": item["cart_quantity"],
            "unit": get_display_unit(item["unit"], lang),
            # kg/g products are sold as integer pieces; everything else allows
            # 0.5 increments. Frontend uses this to pick the qty-stepper step.
            "packaged": item["unit"] in ("kg", "g"),
            "available": float(item.get("stock") or 0),
            "total": item_total,
            "photo_url": photo_url(item.get("photo_id")),
        })

    # Free aksiya bonuses earned by what's in the cart. Recomputed on every
    # read rather than stored on the cart row, so a quantity change or a
    # campaign ending is reflected the moment the page refreshes.
    bonus_input = [
        {"product_id": it.get("product_id"), "quantity": it["cart_quantity"], "is_set": it.get("is_set", False)}
        for it in items
    ]
    promo = await promotions.get_active()
    bonuses = promotions.compute_bonuses(promo, bonus_input)
    # 10% bot-order discount (bot_discount.py). `total` stays the shelf sum —
    # the client measures free delivery on it (owner: before the discount);
    # gift and surprise thresholds read the paid sum, as checkout does.
    import bot_discount
    bot_pct = await bot_discount.percent_for(user_id)
    bot_saved = await bot_discount.cart_saving(items, bot_pct)
    pay_total = total - bot_saved
    # An admin sees the cart exactly as a customer does (`preview`); only
    # their own order, at checkout, stays full price.
    bot_shown_pct, bot_shown, bot_preview = bot_pct, bot_saved, False
    if not bot_saved and (preview_pct := await bot_discount.preview_percent_for(user_id)):
        bot_shown_pct = preview_pct
        bot_shown = await bot_discount.cart_saving(items, preview_pct)
        bot_preview = bot_shown > 0
    # The 111 000 so'm gift shows up in the Mini App's existing 🎁 block the
    # moment the cart qualifies; below it, gift_hint tells how much is left.
    import gift_campaign
    gifts = await gift_campaign.gift_lines(user_id, [{"price": pay_total, "quantity": 1}])
    bonuses = bonuses + gifts
    gift_hint = "" if gifts else await gift_campaign.cart_hint(user_id, pay_total, lang)
    misses = promotions.compute_near_misses(promo, bonus_input)

    def _nm(m):
        name = localize_product_text(m.get("trigger_name"), m.get("trigger_name_ru"), lang)
        bname = localize_product_text(m.get("bonus_name"), m.get("bonus_name_ru"), lang)
        bname = promotions.bonus_display_name(bname, m.get("bonus_unit"))
        return {
            "product_id": m["trigger_product_id"],
            "name": name,
            "needed": promotions.fmt_amount(m["needed"]),
            "needed_unit": promotions.trigger_unit_label(m, lang),
            "bonus": f"{promotions.fmt_amount(m['bonus_amount'])} {promotions.unit_label(m['bonus_unit'], lang)} {bname}",
        }

    return _json({
        "items": result,
        "total": total,
        "bonuses": [
            {"name": promotions.bonus_display_name(
                 localize_product_text(b.get("name"), b.get("name_ru"), lang), b.get("unit")),
             "amount": promotions.fmt_amount(b["quantity"]),
             "unit": promotions.unit_label(b["unit"], lang),
             # Shelf price of the giveaway, struck through client-side so the
             # bonus reads as money saved rather than a valueless freebie.
             "value": round(float(b.get("bonus_value") or 0)),
             "photo_url": photo_url(b.get("photo_id"))}
            for b in bonuses
        ],
        "bonuses_value": round(promotions.bonuses_total_value(bonuses)),
        "near_misses": [_nm(m) for m in misses[:3]],
        # Plain text (HTML tags stripped) for the Mini App's nudge area.
        "gift_hint": re.sub(r"<[^>]+>", "", gift_hint),
        # The two standing promises a growing cart runs into: the surprise
        # pack at 400 000 and free Tashkent delivery at 800 000. Sent as
        # text so the client only has to place them.
        "mystery_hint": re.sub(r"<[^>]+>", "", mystery_gift.cart_hint(pay_total, lang)),
        "delivery_hint": re.sub(r"<[^>]+>", "", free_delivery_hint(total, lang)),
        # 10% bot-order discount: the client shows the line and takes
        # `amount` off the grand total. None when it doesn't apply.
        "bot_discount": {
            "percent": bot_shown_pct,
            "amount": round(bot_shown),
            "pay_total": round(total - bot_shown),
            "label": bot_discount.saving_label(lang, bot_shown_pct),
            # Admin: shown like a customer's, not taken off at checkout.
            "preview": bot_preview,
            "note": bot_discount.admin_cart_note(lang) if bot_preview else "",
            "checkout_note": bot_discount.admin_checkout_note(lang, bot_shown_pct) if bot_preview else "",
        } if bot_shown > 0 else None,
    })


async def api_restock_wait(request: web.Request):
    """"🔔 Kelganda menga xabar bering" from the product sheet (owner,
    2026-10-14) — restock_notify.py tells the buyer once it's back."""
    import restock_notify
    try:
        data = await request.json()
        set_id = int(data["set_id"]) if data.get("set_id") else None
        product_id = None if set_id else int(data.get("product_id"))
    except Exception:
        return _json({"error": "bad_request"}, status=400)
    lang = request.get("user_lang", "uz")
    if set_id:
        # A set comes back when its missing parts do: the buyer waits for
        # each of them (told per part, the same message as for a product).
        from database import get_set
        the_set = await get_set(set_id)
        if not the_set or not the_set.get("is_active"):
            return _json({"error": "not_found"}, status=404)
        short = (await _sets_stock([the_set], request["user_id"]))[set_id]["short"]
        got = [await restock_notify.subscribe(request["user_id"], pid, lang, "site") for pid in short]
        got = [g for g in got if g != "not_found"]
        status = ("added" if "added" in got else "already" if "already" in got else "in_stock")
        return _json({"ok": True, "status": status})
    status = await restock_notify.subscribe(request["user_id"], product_id, lang, "site")
    if status == "not_found":
        return _json({"error": "not_found"}, status=404)
    return _json({"ok": True, "status": status})


async def api_cart_add(request: web.Request):
    """Add item to cart. Mini App quantities are integers only — we round
    here as a defense in depth: even if a customised client sends 0.5, the
    server rounds it up to 1 before persisting so the cart stays on the
    integer grid the bot side already assumes."""
    user_id = request["user_id"]
    data = await request.json()
    product_id = data.get("product_id")
    set_id = data.get("set_id")
    quantity = float(data.get("quantity", 1.0))
    if quantity <= 0:
        return _json({"error": "invalid_quantity"}, status=400)
        
    if product_id:
        product_id = int(product_id)
        from database import get_product
        product = await get_product(product_id)
        if not product or (product.get("quantity") or 0) <= 0:
            return _json({"error": "out_of_stock"}, status=400)
        # How much more fits is decided by add_to_cart below — it puts in
        # only what no other buyer's cart holds (Savat broni).
    elif set_id:
        set_id = int(set_id)
        from database import get_set
        the_set = await get_set(set_id)
        if not the_set or not the_set.get("is_active"):
            return _json({"error": "not_found"}, status=404)

    # Whether this product/set was already in the cart — only a NEW line gets
    # the "savatingizga qo'shildi" chat message, so the Mini App's own stepper
    # (which also posts here) doesn't send one per tap.
    from database import get_cart_line_for_product, get_cart_line_for_set
    if product_id:
        _line, before = await get_cart_line_for_product(user_id, product_id)
    else:
        _line, before = await get_cart_line_for_set(user_id, set_id) if set_id else (None, 0)

    # Cart rows reference users(user_id). Telegram-verified Mini App users may
    # arrive here before sending /start to the bot, so ensure their row exists
    # — a new one is a new joiner too (ensure_site_user).
    if await ensure_site_user(request, user_id) is None:
        return _json({"error": "invalid initData"}, status=403)
    added = await add_to_cart(user_id, product_id=product_id, quantity=quantity, set_id=set_id) - float(before or 0)
    if added <= 0:
        reason = await _limit_reason(user_id, product_id, set_id)
        body = {"error": reason}
        if reason == "held" and product_id and not set_id:
            # They asked for it: on the waitlist, told when the hold runs out
            # (owner, 2026-10-16: "so'ragan odamga push borsin").
            import cart_reservations
            body["waiting"] = await cart_reservations.wait_for_hold(
                user_id, int(product_id), request.get("user_lang", "uz"), "held")
        if set_id:
            # Which part stops the set — the sheet names it instead of a bare
            # «Savatga qo'shib bo'lmadi» (11.11: sets 28 opens, 0 adds).
            short = set((await _sets_stock([the_set], user_id))[set_id]["short"])
            lang = request.get("user_lang", "uz")
            body["missing"] = [localize_product_text(i.get("name"), i.get("name_ru"), lang)
                               for i in the_set["items"] if int(i["product_id"]) in short]
        return _json(body, status=409)

    if not before:
        import asyncio
        from handlers.cart import send_added_to_cart
        lang = request.get("user_lang", "uz")
        item = product if product_id else the_set
        name = localize_product_text(item.get("name"), item.get("name_ru"), lang) or item.get("name") or ""
        # Fire-and-forget: the Mini App gets its "ok" immediately; the chat
        # message follows a moment later.
        asyncio.create_task(send_added_to_cart(request.app["bot"], user_id, name, lang))
    if added < quantity:
        # Only part of it was free — the Mini App says how much went in.
        return _json({"ok": True, "added": added, "partial": True})
    return _json({"ok": True, "added": added})


async def _limit_reason(user_id: int, product_id: int | None, set_id: int | None) -> str:
    """"held" — the rest sits in other buyers' carts (Savat broni, may come
    back within 24 h); "out_of_stock" — the shelf really has no more."""
    from database import pool, stock_view, _set_components
    try:
        if set_id:
            async with pool.acquire() as conn:
                pids = [p for p, _ in await _set_components(conn, int(set_id))]
        else:
            pids = [product_id]
        view = await stock_view(pids, user_id)
        if any(v["held"] > 0 for v in view.values()):
            return "held"
    except Exception:
        logger.warning("cart limit reason lookup failed", exc_info=True)
    return "out_of_stock"


async def api_cart_remove(request: web.Request):
    """Remove one of the buyer's own cart lines. Cart ids are sequential, so
    the ownership check is what stops one buyer emptying another's cart."""
    body = await request.json()
    cart_id = int(body["cart_id"])
    item = await get_cart_item(cart_id)
    if not item or item["user_id"] != request["user_id"]:
        return _json({"error": "not_found"}, status=404)
    await remove_from_cart(cart_id)
    return _json({"ok": True})


async def api_cart_update(request: web.Request):
    """Set a cart line's quantity. Validates ownership and stock.

    Quantities are integers only — the previous half-step path for non-kg
    units led to 0.5 entries that confused buyers and the bot side (which
    has always stepped by 1). We round the incoming value and clamp to a
    minimum of 1, regardless of unit."""
    user_id = request["user_id"]
    body = await request.json()
    cart_id = int(body["cart_id"])
    raw_quantity = float(body.get("quantity", 0))

    item = await get_cart_item(cart_id)
    if not item or item["user_id"] != user_id:
        return _json({"error": "not_found"}, status=404)

    # Quantity ≤ 0 → drop the line. Saves the user a separate × tap when
    # they decrement to zero.
    if raw_quantity <= 0:
        await remove_from_cart(cart_id)
        return _json({"ok": True, "removed": True})

    quantity = max(1, int(round(raw_quantity)))
    # get_cart_item's "stock" is already what this buyer may have — the shelf
    # minus other buyers' holds (Savat broni); set_cart_quantity enforces it.
    stock = float(item.get("stock") or 0)
    if quantity > stock:
        reason = await _limit_reason(user_id, item.get("product_id"), item.get("set_id"))
        return _json({"error": "held" if reason == "held" else "exceeds_stock", "available": stock}, status=400)

    got = await set_cart_quantity(cart_id, quantity)
    if got < quantity:
        return _json({"ok": True, "quantity": got,
                      "limit": await _limit_reason(user_id, item.get("product_id"), item.get("set_id"))})
    return _json({"ok": True, "quantity": got})


async def api_cart_clear(request: web.Request):
    """Clear user's cart."""
    user_id = request["user_id"]
    await clear_cart(user_id)
    return _json({"ok": True})


async def api_courier_quote(request: web.Request):
    """Ketoshop kuryeri narxi shu pin uchun: asosiy narx tumanga qarab (district_fees.py,
    egasi 2026-12-12), chegaradan tashqarida + har km 3 000 (courier_zone.py). Sayt
    checkout'i narxni oldindan ko'rsatadi; buyurtma narxini server baribir qayta hisoblaydi."""
    import courier_zone
    import district_fees
    try:
        lat, lng = float(request.query["lat"]), float(request.query["lng"])
    except (KeyError, ValueError):
        return _json({"error": "invalid_location"}, status=400)
    import delivery_prices
    km = courier_zone.billable_km(lat, lng)
    import joint_delivery    # shu joyga hali yo'lga chiqmagan buyurtma — yetkazish bepul, birga
    joined = await joint_delivery.waive("self", request.get("user_id"), lat, lng)
    return _json({"ok": courier_zone.courier_ok(lat, lng), "inside": courier_zone.inside_city(lat, lng),
                  "km": km, "extra": courier_zone.extra_fee(lat, lng), "per_km": delivery_prices.per_km(),
                  "joined": joined, "base": delivery_prices.courier_base(lat, lng), "free_from": delivery_prices.free_from(),
                  "district": district_fees.district_label(district_fees.district_of(lat, lng),
                                                           request.get("user_lang", "uz")),
                  "reason": delivery_prices.courier_reason(request.get("user_lang", "uz"))})


async def api_delivery_prices(request: web.Request):
    """GET /api/delivery/prices — bugungi yetkazish narxlari (delivery_prices.py: admin sozlamasi + faol aksiya).
    Sayt kuryer narxi va «bepul yetkazish» chegarasini shundan oladi; buyurtma narxini server baribir o'zi hisoblaydi."""
    import delivery_prices
    return _json(delivery_prices.for_client())


async def api_savat(request: web.Request):
    """GET /api/savat — 📦 Oylik savat konstruktori (oylik_savat.py): katalog,
    tayyor savatlar, mijozning obunasi va oxirgi manzili. Hozircha faqat adminlar."""
    import oylik_savat
    uid = request["user_id"]
    if not oylik_savat.allowed(uid):
        return _json({"allowed": False})
    lang = request.get("user_lang", "uz")
    sub = await oylik_savat.get(uid)
    return _json({
        "allowed": True, "lang": lang, "tiers": [{"sum": s, "percent": d} for s, d in oylik_savat.TIERS],
        "min_sum": oylik_savat.MIN_SUM, "free_courier_sum": oylik_savat.FREE_COURIER_SUM,
        "gift_from": oylik_savat.GIFT_FROM,
        "gift": await oylik_savat.gift_text(uid, lang),
        "catalog": await oylik_savat.catalog(lang),
        "subscription": {"items": sub["items"], "day": sub["day"], "delivery": sub["delivery"],
                         "status": sub["status"]} if sub else None,
        "defaults": await oylik_savat.defaults(uid),
        "test": not oylik_savat.PUBLIC,
    })


async def _savat_body(request: web.Request):
    import oylik_savat
    try:
        body = await request.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    items = oylik_savat.clean_items(body.get("items"))
    delivery = oylik_savat.clean_delivery(body.get("delivery"))
    products = await oylik_savat.products_for(items)
    return body, items, delivery, oylik_savat.price(items, products, delivery)


async def api_savat_quote(request: web.Request):
    """POST /api/savat/quote {items, delivery} — narx, chegirma, tejash (saqlamaydi)."""
    import oylik_savat
    if not oylik_savat.allowed(request["user_id"]):
        return _json({"error": "forbidden"}, status=403)
    parsed = await _savat_body(request)
    if parsed is None:
        return _json({"error": "bad_request"}, status=400)
    return _json({"ok": True, "quote": parsed[3]})


async def api_savat_save(request: web.Request):
    """POST /api/savat {items, day, delivery} — obunani saqlaydi, botda savat
    animatsiyasini yuboradi."""
    import oylik_savat
    uid = request["user_id"]
    if not oylik_savat.allowed(uid):
        return _json({"error": "forbidden"}, status=403)
    parsed = await _savat_body(request)
    if parsed is None:
        return _json({"error": "bad_request"}, status=400)
    body, items, delivery, quote = parsed
    try:
        day = int(body.get("day"))
    except (TypeError, ValueError):
        day = 0
    if not oylik_savat.DAY_MIN <= day <= oylik_savat.DAY_MAX:
        return _json({"error": "day"}, status=400)
    if not quote["ready"]:
        return _json({"error": "too_small", "min_sum": oylik_savat.MIN_SUM}, status=400)
    if not delivery["phone"]:
        return _json({"error": "phone"}, status=400)
    if delivery["method"] != "pickup" and not delivery["address"]:
        return _json({"error": "address"}, status=400)
    await oylik_savat.save(uid, items, day, delivery)
    bot = request.app.get("bot")
    if bot is not None:
        lang = request.get("user_lang", "uz")
        import asyncio
        asyncio.create_task(oylik_savat.send_card(bot, uid, lang))
    return _json({"ok": True, "quote": quote})


async def api_uzpost_quote(request: web.Request):
    """📮 What UzPost «Bir Qadam» costs for this buyer's cart, and the post
    office nearest to their pin (uzpost.py) — the Mini App shows both before
    the order is placed; /api/checkout prices it again from the final lines."""
    import uzpost
    from handlers.cart import uzpost_far_for, uzpost_far_note
    try:
        lat, lng = float(request.query.get("lat")), float(request.query.get("lng"))
    except (TypeError, ValueError):
        return _json({"error": "invalid_location"}, status=400)
    lines = [{"name": it.get("name"), "quantity": it.get("cart_quantity"),
              "unit": it.get("unit"), "is_set": it.get("is_set")}
             for it in await get_cart(request["user_id"])]
    office = await uzpost.nearest_office(lat, lng)
    far = uzpost.is_far(office["region"]) if office else uzpost_far_for(lat, lng, None)
    region = uzpost.region_key(office["region"] if office else None, lat, lng)
    kg = uzpost.parcel_kg(lines)
    return _json({
        "fee": uzpost.buyer_fee(lines, far, region),
        "far_note": uzpost_far_note(request.get("user_lang", "uz")) if far else "",
        "kg": kg,
        "kg_text": uzpost.fmt_kg(kg),
        "office": dict(uzpost.localize(office, request.get("user_lang", "uz")),
                       map_url=uzpost.map_url(office)) if office else None,
    })


async def api_checkout_phone(request: web.Request):
    """GET /api/checkout/phone — the buyer's own last number, to fill the
    checkout's phone field ('+998 90 123 45 67'), or "" when none is known.
    Only ever this user's own data. Any trouble answers "": the buyer then
    types it, as before."""
    import database
    from phone_utils import format_uz_phone
    try:
        phone = await database.get_checkout_phone(request["user_id"])
    except Exception:
        logger.exception("Checkout phone lookup failed")
        phone = None
    return _json({"phone": format_uz_phone(phone) if phone else ""})


async def api_checkout(request: web.Request):
    """Process checkout from the webapp."""
    import re
    user_id = request["user_id"]
    lang = request.get("user_lang", "uz")
    body = await request.json()

    from phone_utils import normalize_uz_phone
    phone = normalize_uz_phone(body.get("phone"))
    address = (body.get("address") or "").strip()
    latitude = body.get("latitude")
    longitude = body.get("longitude")
    payment_method = body.get("payment_method", "cash")
    delivery_method = (body.get("delivery_method") or "").strip() or None
    # Optional buyer-reviewed/corrected address line. Coords stay
    # authoritative for the courier's pin; this is the human-readable
    # 📝 note alongside. Capped to 500 to match the bot's note flow.
    address_note = (body.get("address_note") or "").strip()[:500] or None

    if not phone:
        return _json({"error": "invalid_phone"}, status=400)
    pickup_snapshot = {"pickup_map_url": None}
    from handlers.cart import verify_uzbekistan, get_location_address_text, delivery_fee_for, _is_tashkent
    if delivery_method == "pickup":
        import pickup
        settings = await get_pickup_settings()
        try:
            details = pickup.checkout_values(body, settings)
        except pickup.PickupUnavailable:
            return _json({"error": "pickup_unavailable"}, status=409)
        if payment_method not in ("cash", "online"):
            return _json({"error": "invalid_payment_method"}, status=400)
        address = details["address"]
        latitude = longitude = None
        address_note = None
        pickup_snapshot = {"pickup_map_url": details["pickup_map_url"]}
    else:
        if not latitude or not longitude:
            return _json({"error": "invalid_location"}, status=400)
        if not await verify_uzbekistan(float(latitude), float(longitude)):
            return _json({"error": "outside_uzbekistan"}, status=400)
        # Ketoshop's own courier only exists inside Tashkent.
        if delivery_method == "self" and not _is_tashkent(float(latitude), float(longitude)):
            return _json({"error": "invalid_delivery_method"}, status=400)
        if payment_method == "cash" and delivery_method != "self":
            return _json({"error": "cash_not_available"}, status=400)
        if not address:
            readable = await get_location_address_text(float(latitude), float(longitude))
            address = f"📍 {latitude:.6f}, {longitude:.6f}"
            if readable:
                address += f" — {readable}"

    cart_items = await get_cart(user_id)
    if not cart_items:
        return _json({"error": "cart_empty"}, status=400)

    items_data = []
    for item in cart_items:
        discount = active_discount(item.get("discount_percent"), item.get("discount_until"))
        unit_price = effective_price(item["price"], discount, item.get("discount_until"))
        items_data.append({
            "product_id": item.get("product_id"),
            "set_id": item.get("set_id"),
            "is_set": item.get("is_set", False),
            "name": item["name"],
            "quantity": item["cart_quantity"],
            "price": unit_price,
            "original_price": item["price"],
            "discount_percent": discount,
            "unit": item["unit"],
            "seller_id": item.get("seller_id"),
        })
    # 10% bot-order discount, same as the bot's checkout (bot_discount.py).
    import bot_discount
    bot_saved = await bot_discount.apply(items_data, await bot_discount.percent_for(user_id))
    # Free aksiya bonuses become 0-so'm lines inside items_data, exactly as on
    # the bot side — create_order freezes them into orders.items and the
    # admin's order notification shows them to whoever packs the box. They add
    # nothing to the totals (price is 0).
    items_data.extend(await promotions.bonuses_for_items(items_data))
    # 111 000 so'm gift (gift_campaign.py) — same line shape, same freeze.
    import gift_campaign
    items_data.extend(await gift_campaign.gift_lines(user_id, items_data))

    total = sum(item["price"] * item["quantity"] for item in items_data)
    subtotal = total  # product-only, before delivery fee — what Keto earns off of
    # Ketoshop courier: 25 000, free from FREE_DELIVERY_FROM of products —
    # measured before the 10% bot discount (owner, 2026-10-08).
    if delivery_method == "uzpost":
        # 📮 Priced from the final lines (gift included) and the office the
        # parcel goes to — the region of that office decides the far rate.
        import uzpost
        from handlers.cart import uzpost_far_for
        office = await uzpost.nearest_office(latitude, longitude)
        far = uzpost.is_far(office["region"]) if office else \
            uzpost_far_for(latitude, longitude, address)
        region = uzpost.region_key(office["region"] if office else None, latitude, longitude, address)
        pickup_snapshot["post_office"] = uzpost.office_line(office) or None
        total += delivery_fee_for(delivery_method, subtotal + bot_saved, items_data, far, region=region)
    elif delivery_method != "pickup":
        import joint_delivery    # shu manzilga hali yo'lga chiqmagan buyurtma bor — yetkazish bitta
        if not await joint_delivery.waive(delivery_method, user_id, latitude, longitude, address):
            total += delivery_fee_for(delivery_method, subtotal + bot_saved,
                                      lat=latitude, lng=longitude, address=address)

    # Preview of the Keto reward this order will earn once delivered (see
    # gamification.py) — shown on the order-success screen so the buyer
    # knows upfront, not just after delivery. Zero for admin/internal
    # accounts, which never actually earn (mirrors gamification._is_eligible).
    expected_keto = 0
    if user_id not in ADMIN_IDS and user_id not in LEADERBOARD_EXCLUDED_USER_IDS:
        expected_keto = int(subtotal * KETO_EARN_RATE)

    # Keto-as-discount (opt-in, off by default — see
    # gamification.is_redemption_enabled). Never trust the client's flag
    # state: re-derive whether this is even allowed server-side, and clamp
    # to the buyer's *current* balance regardless of what they requested.
    keto_redeem = 0
    if await gamification.is_redemption_enabled(user_id):
        try:
            requested = int(body.get("keto_redeem") or 0)
        except (TypeError, ValueError):
            requested = 0
        if requested > 0:
            buyer = await get_user(user_id)
            balance = int(buyer["keto_balance"]) if buyer else 0
            keto_redeem = max(0, min(requested, balance, int(total)))
    total -= keto_redeem

    # Customer name from the Telegram profile the auth middleware verified
    # (initData in the Mini App, the approved login in the Android app).
    user = request.get("telegram_user") or {}
    customer_name = " ".join(filter(None, [user.get("first_name"), user.get("last_name")])) or "—"
    customer_username = user.get("username")

    bot: Bot = request.app["bot"]

    # Online payments: defer order creation until the cheque actually arrives.
    # Same model as the bot's _create_and_process_order — we stash everything
    # in FSM state and return without an order_id. The order is inserted by
    # /api/checkout/cheque (Mini App upload) or process_cheque_photo /
    # _document (bot chat upload). This guarantees no half-real orders sit
    # in the DB when a buyer abandons before paying.
    if payment_method == "online":
        # The cart stays held while they pay (Savat broni) — a fresh hold.
        from database import extend_cart_hold
        await extend_cart_hold(user_id)
        storage = request.app.get("storage")
        if storage is None:
            logger.error("FSM storage unavailable — cannot defer online checkout for user %s", user_id)
            return _json({"error": "server_misconfigured"}, status=500)

        try:
            from aiogram.fsm.context import FSMContext
            from aiogram.fsm.storage.base import StorageKey
            from handlers.cart import CheckoutStates

            key = StorageKey(bot_id=bot.id, chat_id=user_id, user_id=user_id)
            state = FSMContext(storage=storage, key=key)
            await state.set_state(CheckoutStates.waiting_cheque)
            await state.update_data(
                lang=lang,
                pending_items=items_data,
                pending_total=total,
                pending_customer_name=customer_name,
                pending_phone=phone,
                pending_address=address,
                pending_address_note=address_note,
                pending_secondary_phone=None,  # Mini App doesn't collect a backup number yet
                pending_delivery_method=delivery_method,
                pending_latitude=float(latitude) if latitude is not None else None,
                pending_longitude=float(longitude) if longitude is not None else None,
                pending_keto_redeem=keto_redeem,
                pending_pickup_map_url=pickup_snapshot["pickup_map_url"],
                pending_post_office=pickup_snapshot.get("post_office"),
            )
        except Exception:
            logger.exception("Failed to stash pending checkout for user %s", user_id)
            return _json({"error": "server_error"}, status=500)

        # No order_id here — the order doesn't exist yet. Card details come
        # back so the Mini App's cheque page can render them with copy buttons.
        return _json({
            "ok": True,
            "awaiting_cheque": True,
            "total": total,
            "expected_keto": expected_keto,
            "keto_redeemed": keto_redeem,
            "payment_card": PAYMENT_CARD_NUMBER,
            "payment_recipient": PAYMENT_RECIPIENT_NAME,
        })

    # Cash flow: create the order now, notify sellers.
    try:
        order_id, low_stock = await create_order(
            user_id=user_id,
            customer_name=customer_name,
            phone=phone,
            address=address,
            items=items_data,
            total=total,
            payment_method=payment_method,
            latitude=latitude,
            longitude=longitude,
            delivery_method=delivery_method,
            address_note=address_note,
            keto_redeem=keto_redeem,
            **pickup_snapshot,
        )
    except InsufficientStockError as exc:
        return await _stock_gone(exc, request)
    except InsufficientKetoError:
        return _json({"error": "keto_balance_changed"}, status=409)

    if low_stock:
        from handlers.cart import notify_low_stock
        await notify_low_stock(bot, low_stock)

    from handlers.cart import _notify_sellers
    await _notify_sellers(bot, order_id, items_data, {
        "placed": "app" if request.get("app_session") else "webapp",   # order_origin.py
        "customer_name": customer_name,
        "phone": phone,
        "secondary_phone": None,  # Mini App doesn't collect a backup number yet
        "address": address,
        "address_note": address_note,
        "total": total,
        "latitude": float(latitude) if latitude is not None else None,
        "longitude": float(longitude) if longitude is not None else None,
        **pickup_snapshot,
        "user_id": user_id,
        "username": customer_username,
        "delivery_method": delivery_method,
        "payment_method": payment_method,
    }, lang)
    from handlers.cart import send_order_thanks
    await send_order_thanks(bot, user_id, order_id, delivery_method)

    response = {"ok": True, "order_id": order_id, "total": total, "keto_redeemed": keto_redeem}
    if delivery_method == "pickup":
        response.update(delivery_method="pickup", pickup_address=address,
                        pickup_map_url=pickup_snapshot["pickup_map_url"])
    return _json(response)



async def _alert_paid_but_short(bot, user_id: int, data: dict, exc: InsufficientStockError,
                                total: float, file_bytes: bytes, filename: str, is_image: bool) -> None:
    """The buyer paid by card and uploaded the cheque, but stock ran short
    before the order could be made (rare since carts hold their products —
    Savat broni). They may retry with a smaller cart, but the money is
    already sent: every admin gets the cheque and who / what / how much, so
    it can be refunded or settled. Never raises."""
    import html as _html
    from aiogram.types import BufferedInputFile
    try:
        p = await get_product(exc.product_id)
    except Exception:
        p = None
    name = data.get("pending_customer_name") or "—"
    caption = "\n".join([
        "⚠️ <b>To'langan, lekin buyurtma tuzilmadi</b> (sayt)",
        "",
        f"👤 {_html.escape(name, quote=False)} · {_html.escape(str(data.get('pending_phone') or '—'), quote=False)}",
        f"💬 <a href=\"tg://user?id={int(user_id)}\">Telegram</a>",
        f"💰 {int(total or 0):,} so'm — chek ilovada".replace(",", " "),
        f"❌ Yetmadi: {_html.escape((p or {}).get('name') or str(exc.product_id), quote=False)} — "
        f"so'raldi {float(exc.requested):g}, bor {float(exc.available or 0):g}",
        "",
        "Mijoz savatni o'zgartirib qayta urinishi mumkin. Bog'lanib, farqini qaytaring "
        "yoki boshqa mahsulot taklif qiling.",
    ])[:1024]
    for admin_id in ADMIN_IDS:
        try:
            doc = BufferedInputFile(file_bytes, filename=filename or "chek")
            if is_image:
                await bot.send_photo(admin_id, photo=doc, caption=caption, parse_mode="HTML")
            else:
                await bot.send_document(admin_id, document=doc, caption=caption, parse_mode="HTML")
        except Exception as err:
            logger.warning("paid-but-short alert to %s failed: %s", admin_id, err)


async def _stock_gone(exc: InsufficientStockError, request: web.Request):
    """409 for a checkout that hit empty stock — names the product so the Mini
    App can tell the buyer WHICH line to fix (owner request 2026-09-30), and
    logs it so the admins can see what keeps running out."""
    name, name_ru = None, None
    try:
        p = await get_product(exc.product_id)
        if p:
            name, name_ru = p.get("name"), p.get("name_ru")
    except Exception:
        pass
    lang = request.get("user_lang", "uz")
    logger.warning("Checkout stock_gone: user=%s product=%s (%s) requested=%s available=%s",
                   request.get("user_id"), exc.product_id, name, exc.requested, exc.available)
    return _json({
        "error": "stock_gone",
        "product_id": exc.product_id,
        "name": localize_product_text(name, name_ru, lang) if name else None,
        "requested": exc.requested,
        "available": exc.available,
    }, status=409)

async def api_assistant(request: web.Request):
    """POST /api/assistant {"text": "..."} — saytdagi «Yordamchi» (site_assistant):
    botdagi AI sotuvchi javobi va rasmli kartochkalar (mahsulot, savat, o'z
    buyurtmalari). Hech narsa Telegram'ga yuborilmaydi — javob shu yerda."""
    try:
        body = await request.json()
    except Exception:
        return _json({"error": "bad_request"}, status=400)
    text = str((body or {}).get("text") or "").strip()
    if not text:
        return _json({"error": "empty"}, status=400)
    import site_assistant
    user = dict(request.get("telegram_user") or {}, id=request["user_id"])
    result = await site_assistant.ask(request.app.get("bot"), user, text, request.get("user_lang", "uz"))
    return _json(result)


async def api_orders(request: web.Request):
    """Return the buyer's recent orders with full details for the Mini App
    "My Orders" page (status, lifecycle timestamps, items, delivery + payment)."""
    user_id = request["user_id"]
    lang = request.get("user_lang", "uz")
    rows = await get_user_orders(user_id)

    result = []
    for o in rows:
        items_raw = o.get("items")
        items = json.loads(items_raw) if isinstance(items_raw, str) else (items_raw or [])
        result.append({
            "id": o["id"],
            "status": o["status"],
            "total": o["total"],
            "created_at": o["created_at"].isoformat() if o.get("created_at") else None,
            "confirmed_at": o["confirmed_at"].isoformat() if o.get("confirmed_at") else None,
            "shipped_at": o["shipped_at"].isoformat() if o.get("shipped_at") else None,
            "delivered_at": o["delivered_at"].isoformat() if o.get("delivered_at") else None,
            "delivery_method": o.get("delivery_method"),
            "pickup_map_url": o.get("pickup_map_url"),
            "payment_method": o.get("payment_method"),
            "address": o.get("address"),
            "items": [
                {
                    "name": it.get("name"),
                    "quantity": it.get("quantity"),
                    "unit": get_display_unit(it.get("unit", ""), lang),
                    "price": it.get("price"),
                }
                for it in items
            ],
        })
    return _json(result)


async def api_order_cancel(request: web.Request):
    """Buyer-initiated cancel from the Mini App (parity with bot My Orders → ❌).

    Validates ownership + cancellable state, runs the atomic cancel_order
    helper (which restores stock in one tx), and notifies admins in parallel.
    """
    user_id = request["user_id"]
    try:
        order_id = int(request.match_info["id"])
    except (KeyError, ValueError):
        return _json({"error": "bad_request"}, status=400)

    order = await get_order(order_id)
    if not order or order["user_id"] != user_id:
        return _json({"error": "not_found"}, status=404)
    if order["status"] not in ("pending", "confirmed"):
        return _json({"error": "cannot_cancel"}, status=409)

    cancelled = await cancel_order(order_id)
    if cancelled is None:
        return _json({"error": "not_found"}, status=404)

    # Notify admins with the shared order card (same as the bot path)
    import order_admin_feed
    order_admin_feed.status_changed(request.app["bot"], order_id, order["status"], "cancelled",
                                    "Mijozning o'zi (Mini App)")

    return _json({"ok": True, "order_id": order_id})


async def _read_cheque_upload(request: web.Request) -> tuple[bytes, str, str] | dict:
    """Pull the multipart 'file' field off the request and read it into
    memory with a 10 MB cap. Returns (bytes, content_type, filename) on
    success, or a dict {"error": ..., "status": int} ready to hand to _json
    on failure. Caps mirror Telegram's photo limit so we reject early
    instead of streaming megabytes only to bounce."""
    MAX_BYTES = 10 * 1024 * 1024
    raw = request.get("raw_body")
    if raw is not None:
        # The Android app sends the file itself as the body (image/* or
        # application/pdf) — app_auth.read_body already read and capped it
        # while checking the signature.
        if not raw:
            return {"error": "empty_file", "status": 400}
        content_type = (request.content_type or "").lower()
        name = re.sub(r"[^A-Za-z0-9._-]", "", request.headers.get("X-File-Name", ""))[:80]
        return raw, content_type, name or ("cheque.jpg" if content_type.startswith("image/") else "cheque.pdf")
    reader = await request.multipart()
    file_field = None
    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "file":
            file_field = part
            break
    if file_field is None:
        return {"error": "no_file", "status": 400}

    content_type = (file_field.headers.get("Content-Type") or "").lower()
    filename = file_field.filename or ("cheque.jpg" if content_type.startswith("image/") else "cheque.bin")

    buf = bytearray()
    while True:
        chunk = await file_field.read_chunk(64 * 1024)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > MAX_BYTES:
            return {"error": "file_too_large", "status": 413}
    if not buf:
        return {"error": "empty_file", "status": 400}
    return bytes(buf), content_type, filename


async def _store_cheque_file(bot: Bot, user_id: int, lang: str, order_id: int,
                             customer_name: str, file_bytes: bytes, filename: str,
                             is_image: bool) -> tuple[str, str, int | None] | None:
    """Upload a Mini App cheque to Telegram once and return
    (file_id, kind, admin_id_that_already_has_it) so the order can store it
    and the other admins get it by file_id, without re-uploading the bytes.

    The buyer's own chat comes first, so they keep a copy of what they sent.
    If the bot can't write there (they opened the shop without ever pressing
    START, or blocked the bot), the cheque goes straight to an admin instead.
    Before 2026-10-11 that case answered "Chekni yuborib bo'lmadi" after the
    order already existed, so every retry left one more order with no cheque
    and no admin notice. A picture Telegram refuses as a photo (HEIC, a very
    long screenshot) is sent as a document. None only if every chat refused."""
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.types import BufferedInputFile

    async def _send(chat_id: int, caption: str) -> tuple[str, str]:
        if is_image:
            try:
                sent = await bot.send_photo(chat_id=chat_id,
                                            photo=BufferedInputFile(file_bytes, filename=filename),
                                            caption=caption, parse_mode="HTML")
                return sent.photo[-1].file_id, "photo"
            except TelegramBadRequest as exc:
                logger.warning("Cheque for order %s refused as a photo (%s) — sending as a document",
                               order_id, exc)
        sent = await bot.send_document(chat_id=chat_id,
                                       document=BufferedInputFile(file_bytes, filename=filename),
                                       caption=caption, parse_mode="HTML")
        return sent.document.file_id, "document"

    try:
        file_id, kind = await _send(user_id, get_text("cheque_received", lang, order_id=order_id))
        return file_id, kind, None
    except Exception as exc:
        logger.warning("Cheque echo to buyer %s failed (order %s): %s — sending it to the admins directly",
                       user_id, order_id, exc)

    for admin_id in ADMIN_IDS:
        try:
            caption = get_text("cheque_from_customer", await get_user_language(admin_id),
                               order_id=order_id, name=customer_name)
            file_id, kind = await _send(admin_id, caption)
            return file_id, kind, admin_id
        except Exception as exc:
            logger.warning("Cheque upload to admin %s failed (order %s): %s", admin_id, order_id, exc)
    return None


async def api_checkout_cheque(request: web.Request):
    """Upload payment cheque for a deferred online checkout.

    The order does NOT exist yet when this is called — /api/checkout for
    online stashes the order details in FSM state instead of inserting a
    row. This endpoint reads that stashed data, calls create_order (which
    reserves stock atomically), attaches the cheque, fans the notifications
    out, and clears the FSM state.

    If stock has run out between the checkout submission and the cheque
    upload, the order is never created — the FSM is preserved so the buyer
    can adjust their cart and retry."""
    user_id = request["user_id"]
    lang = request.get("user_lang", "uz")

    storage = request.app.get("storage")
    if storage is None:
        return _json({"error": "server_misconfigured"}, status=500)

    bot: Bot = request.app["bot"]

    from aiogram.fsm.context import FSMContext
    from aiogram.fsm.storage.base import StorageKey
    from handlers.cart import CheckoutStates

    key = StorageKey(bot_id=bot.id, chat_id=user_id, user_id=user_id)
    state = FSMContext(storage=storage, key=key)
    data = await state.get_data()
    items_data = data.get("pending_items")
    if not items_data:
        # No deferred checkout pending — either the buyer never started one,
        # or the state expired. The Mini App should re-route them to the
        # checkout page so they start over.
        return _json({"error": "no_pending_checkout"}, status=409)

    upload = await _read_cheque_upload(request)
    if isinstance(upload, dict):
        return _json({"error": upload["error"]}, status=upload["status"])
    file_bytes, content_type, filename = upload
    is_image = content_type.startswith("image/")

    # Re-clamp the pledged Keto redemption against the *current* balance —
    # time may have passed between checkout submission and the cheque
    # actually arriving. Any shortfall is added back to the charged total
    # rather than silently handed out as an extra discount.
    total = data["pending_total"]
    keto_redeem = int(data.get("pending_keto_redeem") or 0)
    if keto_redeem > 0:
        buyer = await get_user(user_id)
        balance = int(buyer["keto_balance"]) if buyer else 0
        actual_redeem = min(keto_redeem, balance)
        if actual_redeem < keto_redeem:
            total += (keto_redeem - actual_redeem)
        keto_redeem = actual_redeem

    # Reserve stock + create order. If this fails the buyer keeps their FSM
    # so they can try again with a smaller cart — no cheque uploaded yet.
    try:
        order_id, low_stock = await create_order(
            user_id=user_id,
            customer_name=data.get("pending_customer_name") or "—",
            phone=data["pending_phone"],
            address=data["pending_address"],
            items=items_data,
            total=total,
            payment_method="online",
            latitude=data.get("pending_latitude"),
            longitude=data.get("pending_longitude"),
            delivery_method=data.get("pending_delivery_method"),
            address_note=data.get("pending_address_note"),
            secondary_phone=data.get("pending_secondary_phone"),
            keto_redeem=keto_redeem,
            pickup_map_url=data.get("pending_pickup_map_url"),
            post_office=data.get("pending_post_office"),
        )
    except InsufficientStockError as exc:
        await _alert_paid_but_short(bot, user_id, data, exc, total, file_bytes, filename, is_image)
        return await _stock_gone(exc, request)
    except InsufficientKetoError:
        # Balance dropped again in the instant between the re-clamp above and
        # the transaction (vanishingly rare) — retry once with no redemption
        # rather than leave the buyer's paid-for order un-created.
        total += keto_redeem
        keto_redeem = 0
        try:
            order_id, low_stock = await create_order(
                user_id=user_id,
                customer_name=data.get("pending_customer_name") or "—",
                phone=data["pending_phone"],
                address=data["pending_address"],
                items=items_data,
                total=total,
                payment_method="online",
                latitude=data.get("pending_latitude"),
                longitude=data.get("pending_longitude"),
                delivery_method=data.get("pending_delivery_method"),
                address_note=data.get("pending_address_note"),
                secondary_phone=data.get("pending_secondary_phone"),
                keto_redeem=0,
                pickup_map_url=data.get("pending_pickup_map_url"),
                post_office=data.get("pending_post_office"),
            )
        except InsufficientStockError as exc:
            await _alert_paid_but_short(bot, user_id, data, exc, total, file_bytes, filename, is_image)
            return await _stock_gone(exc, request)

    # The deferred checkout is a real order now — drop it from the FSM before
    # anything else can fail, so a retry can never create a second order.
    await state.clear()

    customer_name = data.get("pending_customer_name") or "—"
    stored = await _store_cheque_file(bot, user_id, lang, order_id, customer_name,
                                      file_bytes, filename, is_image)
    if stored is None:
        # Telegram refused every chat. The Mini App retries against
        # /api/orders/{order_id}/cheque, which attaches to this same order.
        logger.error("Cheque for order %s could not be uploaded anywhere", order_id)
        return _json({"error": "telegram_upload_failed", "order_id": order_id}, status=502)
    file_id, kind, admin_with_copy = stored

    from handlers.cart import _forward_cheque_to_admins, _notify_sellers, notify_low_stock
    from database import set_order_cheque

    await set_order_cheque(order_id, file_id, kind)

    if low_stock:
        await notify_low_stock(bot, low_stock)

    await _forward_cheque_to_admins(bot, order_id, customer_name, kind, file_id,
                                    skip={admin_with_copy})
    await _notify_sellers(bot, order_id, items_data, {
        "placed": "app" if request.get("app_session") else "webapp",   # order_origin.py
        "customer_name": customer_name,
        "phone": data["pending_phone"],
        "secondary_phone": data.get("pending_secondary_phone"),
        "address": data["pending_address"],
        "address_note": data.get("pending_address_note"),
        "total": total,
        "latitude": data.get("pending_latitude"),
        "longitude": data.get("pending_longitude"),
        "user_id": user_id,
        "username": None,
        "delivery_method": data.get("pending_delivery_method"),
        "payment_method": "online",
        "pickup_map_url": data.get("pending_pickup_map_url"),
    }, lang)
    from handlers.cart import send_order_thanks
    await send_order_thanks(bot, user_id, order_id, data.get("pending_delivery_method"))

    response = {"ok": True, "order_id": order_id, "total": total, "keto_redeemed": keto_redeem}
    if data.get("pending_delivery_method") == "pickup":
        response.update(delivery_method="pickup", pickup_address=data["pending_address"],
                        pickup_map_url=data.get("pending_pickup_map_url"))
    return _json(response)


async def api_checkout_pay_in_chat(request: web.Request):
    """"Botga qaytib to'layman" on the Mini App cheque page — the buyer will
    send the cheque from the chat. The online checkout writes nothing there
    by itself, so put the card details and the cancel button in the chat
    before the Mini App closes."""
    user_id = request["user_id"]
    storage = request.app.get("storage")
    if storage is None:
        return _json({"error": "server_misconfigured"}, status=500)
    bot: Bot = request.app["bot"]

    from aiogram.fsm.context import FSMContext
    from aiogram.fsm.storage.base import StorageKey

    state = FSMContext(storage=storage, key=StorageKey(bot_id=bot.id, chat_id=user_id, user_id=user_id))
    data = await state.get_data()
    if not data.get("pending_items"):
        return _json({"error": "no_pending_checkout"}, status=409)

    from handlers.cart import send_pending_cheque_prompt
    try:
        await send_pending_cheque_prompt(bot, user_id, data)
    except Exception as exc:
        # Never pressed START: /start in the chat shows the same prompt.
        logger.warning("Pay-in-chat prompt to %s failed: %s", user_id, exc)
        return _json({"error": "bot_cant_write"}, status=502)
    return _json({"ok": True})


async def api_order_cheque(request: web.Request):
    """Accept a payment-cheque upload from the Mini App for an online-paid
    order. Mirrors the bot's CheckoutStates.waiting_cheque flow:

    - Validates ownership + that the order is the right kind/status to accept a cheque
    - Sends the file to the buyer's bot chat to give them a record + grab a Telegram file_id
    - Forwards the cheque to admins via _forward_cheque_to_admins
    - Notifies sellers (deferred until cheque arrives, same as the bot path)
    - Clears the FSM "waiting_cheque" state so a follow-up bot photo doesn't double-fire
    """
    user_id = request["user_id"]
    lang = request.get("user_lang", "uz")
    try:
        order_id = int(request.match_info["id"])
    except (KeyError, ValueError):
        return _json({"error": "bad_request"}, status=400)

    order = await get_order(order_id)
    if not order or order["user_id"] != user_id:
        return _json({"error": "not_found"}, status=404)
    if order.get("payment_method") != "online":
        return _json({"error": "not_online_payment"}, status=409)
    if order["status"] not in ("pending", "confirmed"):
        return _json({"error": "wrong_status"}, status=409)

    upload = await _read_cheque_upload(request)
    if isinstance(upload, dict):
        return _json({"error": upload["error"]}, status=upload["status"])
    file_bytes, content_type, filename = upload
    is_image = content_type.startswith("image/")

    bot: Bot = request.app["bot"]
    customer_name = order.get("customer_name") or "—"

    stored = await _store_cheque_file(bot, user_id, lang, order_id, customer_name,
                                      file_bytes, filename, is_image)
    if stored is None:
        return _json({"error": "telegram_upload_failed", "order_id": order_id}, status=502)
    file_id, kind, admin_with_copy = stored

    from handlers.cart import _forward_cheque_to_admins, _notify_sellers
    from database import set_order_cheque
    await set_order_cheque(order_id, file_id, kind)
    await _forward_cheque_to_admins(bot, order_id, customer_name, kind, file_id,
                                    skip={admin_with_copy})

    items_raw = order.get("items")
    items = json.loads(items_raw) if isinstance(items_raw, str) else (items_raw or [])
    await _notify_sellers(bot, order_id, items, {
        "placed": "app" if request.get("app_session") else "webapp",   # order_origin.py
        "customer_name": customer_name,
        "phone": order.get("phone", ""),
        "secondary_phone": order.get("secondary_phone"),
        "address": order.get("address", ""),
        "address_note": order.get("address_note"),
        "total": order["total"],
        "latitude": order.get("latitude"),
        "longitude": order.get("longitude"),
        "user_id": user_id,
        "username": None,
        "delivery_method": order.get("delivery_method"),
        "payment_method": "online",
    }, lang)

    # Clear the FSM state — bot's photo handler watches for waiting_cheque
    # and would otherwise re-process if the buyer also sends a photo from
    # the bot chat after Mini App submission.
    storage = request.app.get("storage")
    if storage is not None:
        try:
            from aiogram.fsm.context import FSMContext
            from aiogram.fsm.storage.base import StorageKey

            key = StorageKey(bot_id=bot.id, chat_id=user_id, user_id=user_id)
            state = FSMContext(storage=storage, key=key)
            await state.clear()
        except Exception:
            logger.exception("Failed to clear waiting_cheque state for user %s", user_id)

    return _json({"ok": True, "order_id": order_id})


async def api_geocode(request: web.Request):
    """Reverse-geocode lat/lng to a human-readable address. Used by the
    Mini App's map picker so the buyer sees what address the pin is on
    while they're choosing it."""
    try:
        lat = float(request.query.get("lat", ""))
        lng = float(request.query.get("lng", ""))
    except ValueError:
        return _json({"error": "bad_coords"}, status=400)

    from handlers.cart import get_location_address_text
    try:
        address = await get_location_address_text(lat, lng)
    except Exception:
        logger.exception("Reverse geocode failed for %s,%s", lat, lng)
        address = None
    return _json({"address": address or ""})


async def api_get_lang(request: web.Request):
    """Return user's saved language preference. `is_admin` lets the Mini App
    skip the birdsong's night silence for admins, so they can test it."""
    lang = request.get("user_lang", "uz")
    # Yangi alifbo (alphabet.py): the Mini App gets it baked into its HTML;
    # the Android app reads it here and converts Latin text the same way.
    import alphabet
    import oylik_savat
    uid = request.get("user_id")
    return _json({"lang": lang, "is_admin": uid in ADMIN_IDS,
                  "new_alphabet": alphabet.is_on(),
                  "oylik_savat": oylik_savat.allowed(uid), "oylik_savat_test": not oylik_savat.PUBLIC})


async def api_keto_status(request: web.Request):
    """Whether Keto-as-discount is currently switched on (owner's admin-panel
    toggle, off by default) + this buyer's spendable balance — the checkout
    page uses this to decide whether to show the redemption option at all."""
    user_id = request["user_id"]
    enabled = await gamification.is_redemption_enabled(user_id)
    balance = 0
    if enabled:
        buyer = await get_user(user_id)
        balance = int(buyer["keto_balance"]) if buyer else 0
    # `rate` feeds the "+N Keto" badge on every product and cart line — this
    # buyer's own cashback rate (Keto level), 0 when nothing should be shown.
    rate = await gamification.buyer_rate(user_id) or 0
    return _json({"enabled": enabled, "balance": balance, "rate": rate})


async def api_site_time(request: web.Request):
    """POST /api/site-time — one beat of real, active time on the site
    (site_time.py). Only the server counts the time and pays the rungs."""
    import site_time
    try:
        body = await request.json()
    except Exception:
        return _json({"ok": False, "error": "bad_json"}, status=400)
    try:
        data, status = await site_time.handle_beat(request["user_id"], body)
    except Exception:
        logger.exception("Site-time beat failed for %s", request["user_id"])
        return _json({"ok": False}, status=500)
    return _json(data, status=status)


async def api_site_time_here(request: web.Request):
    """POST /api/site-time/here — the buyer tapped «Davom etyapsizmi? ✅»."""
    import site_time
    try:
        body = await request.json()
    except Exception:
        return _json({"ok": False, "error": "bad_json"}, status=400)
    try:
        data, status = await site_time.handle_presence(request["user_id"], body)
    except Exception:
        logger.exception("Site-time presence failed for %s", request["user_id"])
        return _json({"ok": False}, status=500)
    return _json(data, status=status)


async def api_set_lang(request: web.Request):
    """Update user's language preference."""
    user_id = request["user_id"]
    body = await request.json()
    new_lang = body.get("lang", "uz")
    if new_lang not in ("uz", "uz_cyr", "ru"):
        new_lang = "uz"
    await update_user_language(user_id, new_lang)
    return _json({"ok": True, "lang": new_lang})


async def api_photo(request: web.Request):
    """Proxy Telegram file bytes (cached path for 30 min)."""
    import aiohttp as _aiohttp

    file_id = request.match_info["file_id"]
    bot: Bot = request.app["bot"]

    # Resolve file path (cached)
    now = time.time()
    url = None
    if file_id in _photo_cache:
        cached_url, ts = _photo_cache[file_id]
        if now - ts < PHOTO_CACHE_TTL:
            url = cached_url

    if not url:
        try:
            file = await bot.get_file(file_id)
            url = f"https://api.telegram.org/file/bot{bot.token}/{file.file_path}"
            _photo_cache[file_id] = (url, now)
        except Exception:
            return web.Response(status=404)

    # Proxy the actual bytes instead of redirecting
    try:
        async with _aiohttp.ClientSession() as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return web.Response(status=404)
                data = await resp.read()
                content_type = resp.content_type or "image/jpeg"
                return web.Response(
                    body=data,
                    content_type=content_type,
                    headers={"Cache-Control": "public, max-age=1800"},
                )
    except Exception:
        return web.Response(status=404)


# ===== HELPERS =====

async def api_recipes(request: web.Request):
    """Today's recipe — only today's, never an archive (owner: "har kuni
    faqat 1 ta retsept ko'rsat ... hammasini emas"). recipes.py."""
    import recipes
    lang = request.get("user_lang", "uz")
    await recipes.sync()
    current, _, next_at = recipes.schedule()
    return _json({
        "current": await recipes.view(current, lang),
        "next_at": next_at.strftime("%d.%m"),
        "labels": recipes.labels(lang),
    })


async def api_recipe_one(request: web.Request):
    """One published recipe by slug — the channel post's link names its
    recipe, so a post opened days later still shows that one. Future recipes
    stay hidden (recipes.find), and so do ones still waiting for a photo."""
    import recipes
    await recipes.sync()
    recipe = recipes.find(request.match_info["slug"])
    if not recipe:
        return _json({"error": "not_found"}, status=404)
    return _json(await recipes.view(recipe, request.get("user_lang", "uz")))


async def api_recipe_to_cart(request: web.Request):
    """"🛒 Barcha masalliqlarni savatga" — one pack of every in-stock product."""
    import recipes
    from database import get_cart_count
    await recipes.sync()
    recipe = recipes.find(request.match_info["slug"])
    if not recipe:
        return _json({"error": "not_found"}, status=404)
    user_id = request["user_id"]
    result = await recipes.add_all_to_cart(user_id, recipe, request.get("user_lang", "uz"))
    result["cart_count"] = await get_cart_count(user_id)
    return _json({"ok": True, **result})


async def _welcome_promo(request: web.Request, lang: str):
    try:
        import welcome_promo
        user_id = request.get("user_id")
        if not user_id:
            return None
        # A new member who came to the site without picking a language in the
        # bot (owner, 2026-11-08: "ularga ham 8 soatlik 5%") — their 8 hours
        # start here; the site greets them with fireworks. No-op otherwise.
        bot = request.app.get("bot")
        if bot is not None:
            await welcome_promo.maybe_start(bot, user_id, lang)
        return await welcome_promo.site_payload(user_id, lang)
    except Exception:
        logger.warning("YANGI5 site payload failed", exc_info=True)
        return None


async def api_promo(request: web.Request):
    """The running aksiya, or {"active": false}.

    Everything the Mini App needs to render the banner, the aksiya sheet and
    the 🎁 badges in one round trip — the badge list is sent as trigger_ids so
    the client can mark cards without a per-product lookup."""
    lang = request.get("user_lang", "uz")
    # The two standing promises ride along with the aksiya payload: the Mini
    # App reads this endpoint once per session, and rendering the lines here
    # keeps the thresholds (config.py) and their wording out of the client.
    import bot_discount
    perks = {
        # "Bot orqali buyurtma qilib, istalgan summaga 10% chegirma" — first
        # in the strip while the discount is on, "" otherwise.
        "bot_discount": await bot_discount.reminder(lang),
        # The home page's announcement card (None while the discount is off).
        "bot_discount_banner": await bot_discount.site_banner(lang),
        # YANGI5 countdown for a new member (welcome_promo.py); None otherwise.
        "welcome_promo": await _welcome_promo(request, lang),
        "mystery": re.sub(r"<[^>]+>", "", mystery_gift.card_line(lang)),
        "delivery": re.sub(r"<[^>]+>", "", mystery_gift.free_delivery_card_line(lang)),
    }
    promo = await promotions.get_active()
    if not promo:
        return _json({"active": False, "perks": perks})

    rules = promo.get("bonuses") or []
    return _json({
        "active": True,
        "name": promotions.promo_name(promo, lang),
        "conditions": promotions.promo_conditions(promo, lang),
        "days_left": promotions.days_left(promo),
        "image_url": promo.get("image_url"),
        "bonuses": [promotions.rule_line(r, lang) for r in rules],
        "trigger_ids": sorted({r["trigger_product_id"] for r in rules}),
        "perks": perks,
    })


def photo_url(ref) -> str | None:
    """Image address for the Mini App. A Telegram file_id goes through the
    /api/photo proxy; an image uploaded on /admin is already a URL ("/img/7",
    or an absolute https link) and is served as is. Sets carry the latter in
    image_url — sent as photo_id with no photo_url, their picture never
    showed in the shop, and in the cart it turned into "/api/photo//img/7"."""
    if not ref:
        return None
    # A light, ready-made copy for the shop (photo_thumbs.py, 2026-11-28:
    # "sayt rasmlari sekin ochilyapti"): /p/tg/<file_id>, /p/img/<N>.
    import photo_thumbs
    return photo_thumbs.url_for(ref)


def _serialize_product(p: dict, lang: str, bot_price: float | None = None) -> dict:
    # Russian translation when available; Latin → Cyrillic transliteration
    # for "uz_cyr" users; Latin source as-is for everyone else.
    name = localize_product_text(p.get("name"), p.get("name_ru"), lang)
    description = localize_product_text(p.get("description"), p.get("description_ru"), lang)

    discount_until = p.get("discount_until")
    discount = active_discount(p.get("discount_percent"), discount_until)
    final_price = effective_price(p["price"], discount, discount_until)
    # 10% bot/site-order price (bot_discount.display_prices) — the card shows
    # it the way it shows a 🔥 discount: struck shelf price, new price, −10%.
    # Display only: the cart and checkout price from the database.
    if bot_price is not None:
        import bot_discount
        discount = bot_discount.shown_percent(p["price"], bot_price)
        final_price, discount_until = bot_price, None

    # Aksiya bonus this product triggers, if any — read from the shared
    # in-process cache (no query, no await) so it costs nothing on the hot
    # path that serializes 200 products for the home page.
    bonus = promotions.bonus_hint(promotions.cached_active(), p["id"], lang)

    return {
        "id": p["id"],
        "name": name,
        "description": description,
        "price": final_price,
        "original_price": p["price"],
        "discount_percent": discount,
        "discount_until": discount_until.isoformat() if discount and discount_until else None,
        "unit": get_display_unit(p["unit"], lang),
        "packaged": p["unit"] in ("kg", "g"),
        "out_of_stock": (p.get("quantity") or 0) <= 0,
        "held_out": bool(p.get("held_out")),
        "category": p["category"],
        "photo_url": photo_url(p.get("image_url") or p.get("photo_id")),
        "bonus": bonus,
    }


async def _serialize_products(products: list[dict], lang: str, viewer: int | None = None,
                              *, with_holds: bool = True) -> list[dict]:
    """`viewer` sees what other buyers' carts hold as taken (Savat broni):
    a product whose last pieces are all held comes out of stock with
    `held_out` — the Mini App shows "⏳ Band", not "sold out". Pass
    with_holds=False for dicts that already went through apply_holds."""
    import bot_discount
    if with_holds:
        from database import apply_holds
        products = await apply_holds(products, viewer)
    bot_prices = await bot_discount.display_prices(products)
    return [_serialize_product(p, lang, bp) for p, bp in zip(products, bot_prices)]


def _serialize_set(s: dict, lang: str, bot_price: float | None = None) -> dict:
    """A set as a product card; the 10% shows the same way as on products."""
    import bot_discount
    data = {
        "id": s["id"],
        # Same rule as product names: ru translation, Cyrillic for uz_cyr.
        "name": localize_product_text(s["name"], s.get("name_ru"), lang),
        "price": s["set_price"],
        "photo_id": s["image_url"],
        "photo_url": photo_url(s["image_url"]),
        "unit": get_display_unit("piece", lang),
        "quantity": 999,
        "is_set": True,
    }
    if bot_price is not None:
        data.update(price=bot_price, original_price=s["set_price"],
                    discount_percent=bot_discount.shown_percent(s["set_price"], bot_price))
    return data


def _num_text(v) -> int | float:
    v = float(v or 0)
    return int(v) if v.is_integer() else v


def set_capacity(items: list[dict], view: dict[int, dict]) -> dict:
    """How many of one set a buyer can put in the cart now, from its parts —
    the same rule database._line_cap enforces when it goes in: each part's
    free stock (shelf minus other buyers' holds, `view` from
    database.stock_view) divided by what one set takes, the scarcest part
    decides. {"available": n, "short": [product ids that stop it],
    "held": True when every stopping part is only held in other carts}."""
    caps, short, held = [], [], True
    for it in items:
        need = float(it.get("quantity") or 0)
        if need <= 0:
            continue
        pid = int(it["product_id"])
        v = view.get(pid) or {"shelf": 0.0, "held": 0.0, "free": 0.0}
        free = float(v["free"]) if it.get("is_active", 1) else 0.0
        can = math.floor(free / need + 1e-9)
        caps.append(can)
        if can <= 0:
            short.append(pid)
            if not it.get("is_active", 1) or float(v["shelf"]) < need:
                held = False
    if not caps:
        return {"available": int(database.SET_WITHOUT_ITEMS_STOCK), "short": [], "held": False}
    available = min(caps)
    return {"available": available, "short": short, "held": bool(short) and held}


async def _sets_stock(sets: list[dict], viewer: int | None) -> dict[int, dict]:
    """{set_id: set_capacity(...)} for `viewer`, one stock query for all.
    A failed lookup shows the set as before (orderable); adding it is still
    checked by the database, so nothing wrong can get into a cart."""
    pids = {int(i["product_id"]) for s in sets for i in s.get("items") or []}
    try:
        view = await database.stock_view(pids, viewer) if pids else {}
    except Exception:
        logger.warning("set stock lookup failed", exc_info=True)
        return {s["id"]: {"available": int(database.SET_WITHOUT_ITEMS_STOCK), "short": [], "held": False}
                for s in sets}
    return {s["id"]: set_capacity(s.get("items") or [], view) for s in sets}


def _apply_set_stock(data: dict, stock: dict) -> dict:
    """A set card says what the buyer can really do: a set whose part has run
    out is «Yo'lda 🚚» like a sold-out product (it stays on the shelf), one
    whose part sits in other carts is «⏳ Band»."""
    available = int(stock["available"])
    data["quantity"] = min(max(available, 0), int(database.SET_WITHOUT_ITEMS_STOCK))
    data["out_of_stock"] = available <= 0
    data["held_out"] = available <= 0 and bool(stock.get("held"))
    return data


# The Mini App tracker's batches (see "SITE ANALYTICS" in webapp/index.html).
# Anything malformed is dropped silently — analytics must never cost a buyer
# an error, and a bad client can't push more than 60 short rows per call.
TRACK_KINDS = {"open", "view", "time", "scroll", "row", "search", "cart_add", "fav", "checkout", "game",
               "assistant", "party"}            # party: «🛒 Xarid qilish» on the Keto gift card (2026-11-18)
_TRACK_SID = re.compile(r"[A-Za-z0-9_-]{6,40}")


def clean_track_batch(body) -> tuple[str, list[tuple]] | None:
    """(session_id, [(kind, screen, ref, src, ms)…]) or None for a bad batch."""
    if not isinstance(body, dict):
        return None
    sid, events = body.get("sid"), body.get("ev")
    if not isinstance(sid, str) or not _TRACK_SID.fullmatch(sid) or not isinstance(events, list):
        return None

    def text(e, key, limit):
        v = e.get(key)
        if v is None or isinstance(v, (dict, list, bool)):
            return None
        v = str(v).strip()[:limit]
        return v or None

    rows = []
    for e in events[:60]:
        if not isinstance(e, dict) or e.get("k") not in TRACK_KINDS:
            continue
        ms = e.get("ms")
        ms = int(ms) if isinstance(ms, (int, float)) and not isinstance(ms, bool) and 0 <= ms <= 600_000 else None
        rows.append((e["k"], text(e, "s", 32), text(e, "r", 80), text(e, "f", 48), ms))
    return sid, rows


async def api_track(request: web.Request):
    import database
    try:
        body = await request.json()
    except Exception:
        return _json({"ok": False}, status=400)
    batch = clean_track_batch(body)
    if batch is None:
        return _json({"ok": False}, status=400)
    sid, rows = batch
    if rows:
        try:
            await database.insert_site_events(request["user_id"], sid, rows)
        except Exception:
            logger.exception("Site analytics insert failed")
    return _json({"ok": True})


async def api_site_feedback_due(request: web.Request):
    """GET /api/site-feedback/due — may the Mini App show the «sayt qulaymi?»
    sheet to this buyer now (site_feedback.ask_due). Any trouble answers no:
    not asking is always the safe side."""
    import database
    import site_feedback
    user_id = request["user_id"]
    try:
        state = await database.get_site_feedback_ask(user_id)
    except Exception:
        logger.exception("Site feedback ask state unavailable")
        return _json({"due": False})
    internal = user_id in ADMIN_IDS or user_id in LEADERBOARD_EXCLUDED_USER_IDS
    due = site_feedback.ask_due(state["asks"], state["last_asked_at"], state["answered"],
                                internal, _dt.datetime.utcnow())
    return _json({"due": due})


async def api_site_feedback_shown(request: web.Request):
    """POST /api/site-feedback/shown — the sheet is on screen: that is an ask,
    whether the buyer answers, closes it or just leaves the app."""
    import database
    try:
        await database.mark_site_feedback_asked(request["user_id"])
    except Exception:
        logger.exception("Site feedback ask not recorded")
    return _json({"ok": True})


async def api_site_feedback(request: web.Request):
    """Stars + comment about how convenient the site is, from the Mini App's
    feedback sheet (owner, 2026-10-13), relayed to every admin. A second
    send from the same buyer within the cooldown is accepted but dropped."""
    import site_feedback
    try:
        data = await request.json()
    except Exception:
        return _json({"error": "bad_json"}, status=400)
    parsed = site_feedback.parse(data)
    if not parsed:
        return _json({"error": "empty"}, status=400)
    user_id = request["user_id"]
    if not site_feedback.allow(user_id):
        return _json({"ok": True, "duplicate": True})
    rating, comment = parsed
    try:
        import database
        await database.save_site_feedback(user_id, rating, comment, request.get("user_lang", "uz"))
    except Exception:
        logger.exception("Site feedback could not be stored")
    text = site_feedback.admin_text(request.get("telegram_user"), user_id, rating, comment,
                                    request.get("user_lang", "uz"))
    await site_feedback.notify_admins(request.app["bot"], text)
    return _json({"ok": True})


async def api_pickup_config(request: web.Request):
    """Customer-visible pickup instructions, behind Telegram initData auth."""
    import pickup
    return _json(pickup.public_config(await get_pickup_settings()))


# ===== APP FACTORY =====

async def _static_cache_headers(request: web.Request, response: web.StreamResponse) -> None:
    """/static/ files: a versioned one (?v=…) is kept by the phone for a week —
    a new release changes the version; any other is checked with the server
    each time (a 304 when unchanged) instead of being downloaded again."""
    if not request.path.startswith("/static/") or response.status not in (200, 304):
        return
    response.headers["Cache-Control"] = ("public, max-age=604800, immutable" if request.query.get("v")
                                         else "no-cache")


def create_webapp(bot: Bot, storage=None) -> web.Application:
    """Create and return aiohttp Application."""
    app = web.Application(middlewares=[auth_middleware])
    app["bot"] = bot
    app["bot_token"] = BOT_TOKEN
    app["storage"] = storage

    # 📱 The Android app's login and session routes (/app/v1/*), and the
    # server-driven part of the app (version, features, home blocks).
    import app_auth
    import app_config
    import app_terms
    app_auth.add_routes(app)
    # 🎮 O'yinlar markazi: /api/games/state, /api/games/finish (games.py).
    import games
    games.add_routes(app)
    app_config.add_routes(app)
    app_terms.add_routes(app)
    # 📲 Push (push.py) and the app's own updates (app_release.py).
    import app_release
    import push
    push.add_routes(app)
    app_release.add_routes(app)
    # 🔔 Brauzer bildirishnomasi: /bildirishnoma, /sw.js, /wpush/* (web_push.py).
    import web_push
    web_push.add_routes(app)
    # 📞 Call Centre CRM: /callcentre + /cc/api/* (o'z initData tekshiruvi).
    import call_centre
    call_centre.add_routes(app)

    app.router.add_get("/healthz", healthz)
    app.router.add_get("/", index)
    app.router.add_get(BOT_ACCESS_PATH, api_bot_access)
    app.router.add_get("/api/categories", api_categories)
    app.router.add_get("/api/category-tiles", api_category_tiles)
    app.router.add_get("/api/pickup-config", api_pickup_config)
    app.router.add_get("/api/promo", api_promo)
    app.router.add_get("/api/products", api_products)
    app.router.add_post("/api/restock-wait", api_restock_wait)
    app.router.add_get("/api/top", api_top)
    app.router.add_get("/api/top-offers", api_top_offers)
    app.router.add_get("/api/popular", api_popular)
    app.router.add_get("/api/leaderboard", api_leaderboard)
    app.router.add_get("/api/product/{id}", api_product_detail)
    app.router.add_get("/api/set/{id}", api_set_detail)
    app.router.add_get("/api/recipes", api_recipes)
    app.router.add_get("/api/recipes/{slug}", api_recipe_one)
    app.router.add_post("/api/recipes/{slug}/cart", api_recipe_to_cart)
    app.router.add_get("/api/product/{id}/reviews", api_product_reviews)
    app.router.add_post("/api/product/{id}/reviews", api_product_review_submit)
    app.router.add_post("/api/reviews/{id}/delete", api_review_delete)
    app.router.add_get("/api/search", api_search)
    app.router.add_get("/api/cart", api_cart)
    app.router.add_post("/api/cart/add", api_cart_add)
    app.router.add_post("/api/cart/remove", api_cart_remove)
    app.router.add_post("/api/cart/update", api_cart_update)
    app.router.add_post("/api/cart/clear", api_cart_clear)
    app.router.add_post("/api/checkout", api_checkout)
    app.router.add_get("/api/checkout/phone", api_checkout_phone)
    app.router.add_get("/api/uzpost/quote", api_uzpost_quote)
    app.router.add_get("/api/courier/quote", api_courier_quote)
    app.router.add_get("/api/delivery/prices", api_delivery_prices)
    app.router.add_get("/api/savat", api_savat)
    app.router.add_post("/api/savat/quote", api_savat_quote)
    app.router.add_post("/api/savat", api_savat_save)
    app.router.add_post("/api/site-feedback", api_site_feedback)
    app.router.add_get("/api/site-feedback/due", api_site_feedback_due)
    app.router.add_post("/api/site-feedback/shown", api_site_feedback_shown)
    app.router.add_post("/api/track", api_track)
    app.router.add_post("/api/site-time", api_site_time)
    app.router.add_post("/api/site-time/here", api_site_time_here)
    app.router.add_post("/api/checkout/cheque", api_checkout_cheque)
    app.router.add_post("/api/checkout/pay-in-chat", api_checkout_pay_in_chat)
    app.router.add_get("/api/orders", api_orders)
    app.router.add_post("/api/orders/{id}/cancel", api_order_cancel)
    app.router.add_post("/api/orders/{id}/cheque", api_order_cheque)
    app.router.add_get("/api/geocode", api_geocode)
    app.router.add_get("/api/lang", api_get_lang)
    app.router.add_post("/api/lang", api_set_lang)
    app.router.add_get("/api/keto/status", api_keto_status)
    app.router.add_post("/api/assistant", api_assistant)
    app.router.add_get("/api/photo/{file_id}", api_photo)
    import photo_thumbs
    photo_thumbs.setup(app)              # /p/<tg|img>/<ref> — light copies, cached for a year

    # Admin website (/admin) + uploaded-image serving (/img/{id}).
    # Its own password auth (see admin_web.py); auth_middleware ignores these
    # paths because they don't start with /api/.
    from admin_web import setup_admin_routes
    setup_admin_routes(app)
    # Meta webhook (Instagram/Facebook izohlari) — imzo X-Hub-Signature-256
    # bilan tekshiriladi, sessiya yoki initData emas (meta_comments.py).
    import meta_comments
    meta_comments.setup_routes(app)
    import site_music
    site_music.setup_routes(app)        # /music/<id>.mp3 — the site's background recordings

    # Serve the webapp/ directory at /static/ so we can self-host vendor
    # assets (Leaflet, etc) instead of relying on a CDN — flaky CDN
    # reachability from Telegram webviews was the difference between the
    # map picker rendering and showing a blank modal.
    app.router.add_static("/static/", path=Path(__file__).parent / "webapp", show_index=False)
    app.on_response_prepare.append(_static_cache_headers)

    return app
