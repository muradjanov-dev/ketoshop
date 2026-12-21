"""
Admin website — password-protected browser panel at /admin.

Lets shop admins manage products and build "sets" (bundles): several products
grouped under one name, sold at a discounted set price. The UI shows the
combined individual price struck through in red next to the set price.

Auth: a single shared password (ADMIN_WEB_PASSWORD env). On success we set a
signed, HttpOnly session cookie (HMAC over an expiry timestamp, keyed off the
bot token) valid for 7 days. No password stored in the cookie.

Routes (all mounted by setup_admin_routes):
  GET  /admin                     — panel HTML (login form shows if no session)
  POST /admin/api/login           — {password} -> sets session cookie
  POST /admin/api/logout
  GET  /admin/api/session         — {categories: [{key, name_uz, name_ru}, ...]}
  POST /admin/api/categories      — {name_uz, name_ru?} -> create a new product category
  GET  /admin/api/products        — all products (incl. archived)
  GET  /admin/api/products/descriptions        — download every product's text as JSON
  POST /admin/api/products/descriptions        — upload that JSON back with translations filled in
  POST /admin/api/products/descriptions/autofill — write uz+ru text from the family library
  POST /admin/api/translit        — {text} -> {cyr}: the Cyrillic the bot will render
  POST /admin/api/products        — create
  POST /admin/api/products/{id}   — update (partial)
  POST /admin/api/products/{id}/delete   — archive (is_active = 0)
  GET  /admin/api/sets            — all sets with items + computed totals
  POST /admin/api/sets            — create {name, set_price, items:[{product_id, quantity}], …}
  POST /admin/api/sets/{id}       — update (partial; optional items replace)
  POST /admin/api/sets/{id}/delete
  POST /admin/api/upload          — multipart image -> {url: "/img/N"}
  GET  /img/{id}                  — serve an uploaded image (public, cached)
  GET  /admin/api/promos          — every aksiya (campaign) with its bonus rules
  POST /admin/api/promos          — create {name, days, conditions, image_url, bonuses:[…]}
  POST /admin/api/promos/{id}     — update (partial; bonuses replace when supplied)
  POST /admin/api/promos/{id}/delete
  POST /admin/api/promos/{id}/start    — {days?} -> go live (stops any other running one)
  POST /admin/api/promos/{id}/stop     — end it early
  POST /admin/api/promos/{id}/announce — one-time "yangi aksiya" broadcast to all users
  GET  /admin/api/bloggers        — partner bloggers + their referral/earning stats
  POST /admin/api/bloggers        — create {name, code?, user_id?, percent?, max_orders?}
  GET  /admin/api/bloggers/suggest?name=  — the link code that name would get
  POST /admin/api/bloggers/{id}   — update (partial)
  POST /admin/api/bloggers/{id}/delete
  GET  /admin/api/bloggers/{id}/detail — referred buyers + every order + payout
  GET  /admin/api/keto/status     — redemption on/off + every user's Keto balance
  POST /admin/api/keto/redemption — {enabled} -> toggle Keto-as-discount at checkout
  POST /admin/api/keto/gift       — {segment, amount, campaign?, send?} -> Keto gift to a customer segment
  GET/POST /admin/api/district-fees — courier fee per Tashkent district; {district|"*", fee} or {reset: true}
                                    (send false = preview only; each customer once per campaign)
  GET  /admin/api/dashboard       — {period} -> KPI/trend/best-sellers/Keto/regions snapshot for the Dashboard tab,
                                    plus b2b_sales: the wholesale orders behind the B2B KPI tile
  GET  /admin/api/ads             — {period} -> Meta Ads KPIs + per-ad/per-campaign rows + lead counters
  GET  /admin/api/ads/status      — ad-account health (account_status, balance) + per-ad issues_info
  GET  /admin/api/ads/leads       — {limit} -> stored Meta lead-form submissions, newest first
  POST /admin/api/ads/leads/{lead_id}/handled — claim a lead ("Bog'landim"), same as the Telegram button
  GET  /admin/api/courier/board   — Kanban snapshot; {scope} 'all' (default) adds every recent
                                    delivered/cancelled order, 'active' trims to today's deliveries
  POST /admin/api/courier/orders/{id}/move   — {status, from?, notify?} -> guarded status move
  POST /admin/api/courier/orders/{id}/courier — {courier_id|null} -> claim/release a card
  GET  /admin/api/courier/couriers — registered couriers for the card picker
  POST /admin/api/courier/orders/{id}/location — push the buyer's map pin to the admins' Telegram
  GET  /admin/api/portraits       — {q, page, filter} -> «🧑‍🤝‍🧑 Mijozlar»: everyone who talked with the
                                    AI (bot + site), portrait coverage counters, 30 per page (read-only)
  GET  /admin/api/portraits/{user_id} — one customer's card: portrait, AI notes, last 5 orders, Keto

Images are stored in Postgres (web_images) because Railway's filesystem is
ephemeral — see database.py.
"""
import asyncio
import functools
import hashlib
import hmac
import json
import logging
import math
import re
import time
from pathlib import Path

import aiohttp
from aiohttp import web

import courier_board
import database
import stock_units
import portrait_web
from config import ADMIN_WEB_PASSWORD, BOT_TOKEN, ADMIN_IDS, BOT_USERNAME
from locales import CATEGORIES, get_item_unit
# Same tolerant JSON encoder the Mini App uses: aiohttp's default dumps cannot
# serialize the date / datetime / Decimal values asyncpg hands back, and every
# endpoint here that forgot to convert one 500s at render time with nothing to
# show the admin. `/admin/api/promos` was doing exactly that from the moment
# promotions.last_showcase_date (a DATE) was added — the whole Aksiya tab was
# dead. Handing web.json_response this encoder fixes the class of bug rather
# than the one instance.
from webapp_server import _json_default

logger = logging.getLogger(__name__)

_safe_dumps = functools.partial(json.dumps, default=_json_default)


def _json(data, **kwargs):
    """web.json_response that survives whatever asyncpg returns.

    setdefault, not a plain keyword: a couple of handlers used to pass their
    own `dumps=` before this helper existed, and hard-coding it here made
    json_response receive the argument twice — a 500 on exactly the endpoints
    that had been careful enough to handle their own serialisation.
    """
    kwargs.setdefault("dumps", _safe_dumps)
    return web.json_response(data, **kwargs)


SESSION_COOKIE = "safran_admin"
SESSION_TTL = 7 * 24 * 3600          # 7 days
MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # 5 MB per image
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

# Owner of products created through the website. Any admin id works — products
# are shared in this marketplace (admins are the sellers).
WEB_SELLER_ID = sorted(ADMIN_IDS)[0] if ADMIN_IDS else 0


# ─────────────────────────── session handling ───────────────────────────────

def _session_key() -> bytes:
    # Derive a stable signing key from the bot token (never sent to clients).
    return hashlib.sha256(f"admin-session|{BOT_TOKEN}".encode()).digest()


def _make_session() -> str:
    expires = int(time.time()) + SESSION_TTL
    sig = hmac.new(_session_key(), str(expires).encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def _check_session(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    expires_str, _, sig = token.partition(".")
    if not expires_str.isdigit():
        return False
    expected = hmac.new(_session_key(), expires_str.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return False
    return int(expires_str) > time.time()


def _authed(request: web.Request) -> bool:
    return _check_session(request.cookies.get(SESSION_COOKIE))


def require_auth(handler):
    async def wrapped(request: web.Request):
        if not ADMIN_WEB_PASSWORD:
            return _json({"error": "admin panel disabled: ADMIN_WEB_PASSWORD not set"}, status=503)
        if not _authed(request):
            return _json({"error": "unauthorized"}, status=401)
        return await handler(request)
    return wrapped


# ─────────────────────────────── pages ──────────────────────────────────────

async def admin_page(request: web.Request):
    html_path = Path(__file__).parent / "webapp" / "admin.html"
    html = html_path.read_text(encoding="utf-8")
    # Yangi alifbo switch (alphabet.py) — the page converts its own text.
    import alphabet
    html = html.replace("{{NEW_ALPHABET}}", "1" if alphabet.is_on() else "0")
    return web.Response(
        text=html, content_type="text/html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


async def api_login(request: web.Request):
    if not ADMIN_WEB_PASSWORD:
        return _json({"error": "ADMIN_WEB_PASSWORD is not configured on the server"}, status=503)
    try:
        body = await request.json()
    except Exception:
        return _json({"error": "bad request"}, status=400)
    password = str(body.get("password", ""))
    # Constant-time compare + a small delay to blunt brute-forcing.
    ok = hmac.compare_digest(password.encode(), ADMIN_WEB_PASSWORD.encode())
    if not ok:
        import asyncio
        await asyncio.sleep(1.0)
        return _json({"error": "wrong password"}, status=403)
    resp = web.json_response({"ok": True})
    resp.set_cookie(
        SESSION_COOKIE, _make_session(),
        max_age=SESSION_TTL, httponly=True, samesite="Strict",
        secure=request.headers.get("X-Forwarded-Proto", request.scheme) == "https",
        path="/",
    )
    return resp


async def api_logout(request: web.Request):
    resp = web.json_response({"ok": True})
    resp.del_cookie(SESSION_COOKIE, path="/")
    return resp


@require_auth
async def api_session(request: web.Request):
    categories = await database.get_categories()
    for c in categories:
        if c.get("created_at"):
            c["created_at"] = c["created_at"].isoformat()
    # bot_username lets the Blogerlar tab preview a partner link
    # (t.me/<bot>?start=<name>) as the admin types, without hardcoding the
    # bot's name into the page.
    return _json({"ok": True, "categories": categories,
                              "bot_username": BOT_USERNAME})


@require_auth
async def api_pickup_settings(request: web.Request):
    import pickup
    values = await database.get_pickup_settings()
    return _json({**values, "effective_enabled": pickup.public_config(values)["enabled"]})


@require_auth
async def api_pickup_settings_update(request: web.Request):
    import pickup
    try:
        body = await request.json()
    except Exception:
        return _json({"error": "JSON format noto'g'ri"}, status=400)
    values = {"enabled": bool(body.get("enabled")),
              "address": str(body.get("address") or "").strip(),
              "map_url": str(body.get("map_url") or "").strip()}
    invalid = pickup.validate_settings(values)
    if invalid:
        labels = {"address": "Manzil", "map_url": "HTTPS xarita havolasi"}
        return _json({"error": f"{labels[invalid]}ni to'g'ri kiriting."}, status=400)
    saved = await database.save_pickup_settings(values)
    return _json({"ok": True, **saved,
                  "effective_enabled": pickup.public_config(saved)["enabled"]})


@require_auth
async def api_categories_create(request: web.Request):
    """Admin-added category (2026-07-30) — used to be a fixed list. Slugs a
    `key` from name_uz automatically; see database.create_category."""
    try:
        b = await request.json()
        name_uz = _clean_str(b.get("name_uz"), 200)
        if not name_uz:
            raise ValueError
    except Exception:
        return _json({"error": "name_uz is required"}, status=400)

    cat = await database.create_category(name_uz=name_uz, name_ru=_clean_str(b.get("name_ru"), 200))
    if cat.get("created_at"):
        cat["created_at"] = cat["created_at"].isoformat()
    return _json({"ok": True, "category": cat})


# Bo'limlarni boshqarish (egasi, 2026-11-12: "admin panelga ortiqcha
# bo'limlarni o'chirish va tahrirlash imkoniyatini ham qo'shgin").
_CAT_KEY = re.compile(r"^[a-z0-9_]{1,64}$")


@require_auth
async def api_categories_list(request: web.Request):
    """GET /admin/api/categories — hamma bo'limlar (yashiringanlari ham) va
    har birida nechta mahsulot borligi."""
    cats = await database.get_categories(active_only=False)
    counts = await database.category_product_counts()
    for c in cats:
        c.update(counts.get(c["key"], {"total": 0, "active": 0}))
    return _json({"categories": cats})


@require_auth
async def api_categories_update(request: web.Request):
    """POST /admin/api/categories/{key} {name_uz?, name_ru?, is_active?}."""
    key = request.match_info["key"]
    if not _CAT_KEY.match(key):
        return _json({"error": "bo'lim topilmadi"}, status=404)
    try:
        b = await request.json()
    except Exception:
        return _json({"error": "bad request"}, status=400)
    name_uz = _clean_str(b.get("name_uz"), 200) if "name_uz" in b else None
    name_ru = _clean_str(b.get("name_ru"), 200) if "name_ru" in b else None
    if "name_uz" in b and not name_uz:
        return _json({"error": "O'zbekcha nom bo'sh bo'lmasin"}, status=400)
    is_active = b.get("is_active") if isinstance(b.get("is_active"), bool) else None
    cat = await database.update_category(key, name_uz=name_uz, name_ru=name_ru or (None if "name_ru" not in b else name_uz),
                                         is_active=is_active)
    if cat is None:
        return _json({"error": "bo'lim topilmadi yoki o'zgarish yo'q"}, status=404)
    return _json({"ok": True, "category": cat})


@require_auth
async def api_categories_delete(request: web.Request):
    """POST /admin/api/categories/{key}/delete {move_to?} — mahsuloti bor
    bo'lim faqat mahsulotlar boshqa bo'limga ko'chirilsa o'chiriladi."""
    key = request.match_info["key"]
    if not _CAT_KEY.match(key):
        return _json({"error": "bo'lim topilmadi"}, status=404)
    try:
        b = await request.json()
    except Exception:
        b = {}
    move_to = (b or {}).get("move_to") or None
    if move_to is not None and not _CAT_KEY.match(str(move_to)):
        return _json({"error": "ko'chiriladigan bo'lim noto'g'ri"}, status=400)
    result = await database.delete_category(key, move_to)
    if result["error"] == "not_found":
        return _json({"error": "bo'lim topilmadi"}, status=404)
    if result["error"] == "has_products":
        return _json({"error": f"Bu bo'limda {result['products']} ta mahsulot bor — avval ularni qaysi "
                               f"bo'limga ko'chirishni tanlang", "products": result["products"]}, status=409)
    return _json({"ok": True, **result})


# ────────────────────────────── products ────────────────────────────────────

@require_auth
async def api_products_list(request: web.Request):
    import b2b_pricing
    products = await database.admin_list_products(include_inactive=True)
    for p in products:
        # Retail vs wholesale, per kg — see b2b_pricing.compare.
        p["pricing"] = b2b_pricing.compare(p)
        # Katta qadoq (Steviya 5kg): qoldiq panelda kg'da (stock_units.py).
        p["kg_per_pack"] = stock_units.kg_per_pack(p.get("name"), p.get("unit"))
        p["quantity_kg"] = stock_units.to_kg(p.get("quantity"), p) if p["kg_per_pack"] else None
        # datetime → isoformat for JSON
        if p.get("created_at"):
            p["created_at"] = p["created_at"].isoformat()
        if p.get("discount_until"):
            p["discount_until"] = p["discount_until"].isoformat()
    return _json({"products": products})


# ─────────────────── product descriptions (bulk translate) ──────────────────
# Nobody has shell access to the server, so the only way in and out of the
# products table for bulk text work is this pair: download a JSON of every
# product's text, fill the translations in, upload it back. Deliberately
# narrow — the upload writes description/description_ru and nothing else, so
# a stale or hand-edited file can't touch prices, stock or categories.

# Telegram caps a photo caption at 1024 characters and the product card needs
# roughly 350 of them for price/stock/discount. Longer descriptions are sent
# in full as separate text; this is only short-copy guidance for bulk edits.
DESCRIPTION_SOFT_MAX = 650
# Hard cap on a product / set description (owner, 2026-12-08 — was 2000).
from long_description import DESCRIPTION_MAX  # noqa: E402


@require_auth
async def api_translit(request: web.Request):
    """Latin Uzbek -> Cyrillic, so the panel can SHOW what a buyer reading in
    Cyrillic will actually get.

    Cyrillic isn't stored anywhere: the bot transliterates at render time, for
    product text and its own copy alike. Doing it here through the same
    translit module keeps one source of truth — a JavaScript reimplementation
    would drift from the bot the first time a rule changed.
    """
    from translit import lat_to_cyr

    try:
        body = await request.json()
    except Exception:
        body = {}
    text = body.get("text")
    if not isinstance(text, str):
        return _json({"error": "matn yo'q"}, status=400)
    return _json({"cyr": lat_to_cyr(text[:4000])})


@require_auth
async def api_descriptions_export(request: web.Request):
    """Every product's text, as a download."""
    products = await database.admin_list_products(include_inactive=True)
    rows = [{
        "id": p["id"],
        "name": p.get("name") or "",
        "name_ru": p.get("name_ru") or "",
        "category": p.get("category") or "",
        "unit": p.get("unit") or "",
        "is_active": bool(p.get("is_active")),
        "description": p.get("description") or "",
        "description_ru": p.get("description_ru") or "",
    } for p in products]

    payload = _safe_dumps({"count": len(rows), "products": rows}, ensure_ascii=False, indent=2)
    return web.Response(
        body=payload.encode("utf-8"),
        content_type="application/json",
        charset="utf-8",
        headers={"Content-Disposition": 'attachment; filename="ketoshop-tavsiflar.json"'},
    )


@require_auth
async def api_descriptions_autofill(request: web.Request):
    """Fill uz + ru descriptions from the family library (product_descriptions).

    Body: {"overwrite": false} — by default only products with an empty
    description are touched, so text somebody wrote by hand is never
    clobbered by a generic one. Cyrillic isn't stored: the bot renders it
    from the Latin source at display time, like everywhere else.
    """
    import product_descriptions

    try:
        body = await request.json()
    except Exception:
        body = {}
    overwrite = bool(body.get("overwrite"))
    only_ids = body.get("ids")
    wanted = {int(i) for i in only_ids} if isinstance(only_ids, list) else None

    products = await database.admin_list_products(include_inactive=True)
    filled, kept, unmatched = 0, 0, []

    for p in products:
        if wanted is not None and p["id"] not in wanted:
            continue
        has_uz = bool((p.get("description") or "").strip())
        has_ru = bool((p.get("description_ru") or "").strip())
        if has_uz and has_ru and not overwrite:
            kept += 1
            continue

        uz, ru, key = product_descriptions.describe(p.get("name") or "")
        if key is None:
            # Nothing recognised the name — record it so somebody can either
            # rename the product or teach the library a new family, rather
            # than leaving a vague description sitting there unnoticed.
            unmatched.append({"id": p["id"], "name": p.get("name") or ""})

        fields = {}
        if overwrite or not has_uz:
            fields["description"] = uz
        if overwrite or not has_ru:
            fields["description_ru"] = ru
        if not fields:
            kept += 1
            continue
        await database.update_product(p["id"], **fields)
        filled += 1

    return _json({"ok": True, "filled": filled, "kept": kept,
                  "unmatched": unmatched[:50], "unmatched_count": len(unmatched)})


@require_auth
async def api_descriptions_import(request: web.Request):
    """Write back description / description_ru, by product id.

    Skips a product whose text is unchanged, reports every id it could not
    find, and never creates or deletes anything.
    """
    try:
        body = await request.json()
    except Exception:
        return _json({"error": "JSON o'qib bo'lmadi"}, status=400)

    rows = body.get("products") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        return _json({"error": "JSON ichida 'products' ro'yxati bo'lishi kerak"}, status=400)

    existing = {p["id"]: p for p in await database.admin_list_products(include_inactive=True)}
    updated, skipped, long_ones = 0, 0, []
    missing = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            pid = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        current = existing.get(pid)
        if current is None:
            missing.append(pid)
            continue

        fields = {}
        for key in ("description", "description_ru"):
            if key not in row:
                continue
            value = _clean_str(row.get(key), DESCRIPTION_MAX) or ""
            if value != (current.get(key) or ""):
                fields[key] = value
            if len(value) > DESCRIPTION_SOFT_MAX:
                long_ones.append(pid)
        if not fields:
            skipped += 1
            continue
        await database.update_product(pid, **fields)
        updated += 1

    return _json({
        "ok": True, "updated": updated, "skipped": skipped,
        "missing": missing[:50], "missing_count": len(missing),
        "too_long": sorted(set(long_ones))[:50],
        "soft_max": DESCRIPTION_SOFT_MAX,
    })


def _clean_str(v, max_len=500) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s[:max_len] if s else None


# Egasi, 2026-12-21: "dashboard orqali mahsulotlarga description qo'shib edit qilib bo'lmayapti".
# Sabab: bo'lim faqat locales.CATEGORIES (eski 13 ta) dan tekshirilardi — panelda qo'shilgan bo'limdagi
# mahsulot har saqlashda «bad category» bilan qaytardi, tavsif ham yozilmasdi. Endi bazadagi bo'limlar ham.
async def _category_ok(key) -> bool:
    key = str(key or "")
    if not key:
        return False
    if key in CATEGORIES:
        return True
    try:
        return any(c.get("key") == key for c in await database.get_categories(active_only=False))
    except Exception:
        logger.warning("category check failed for %r", key, exc_info=True)
        return False


@require_auth
async def api_products_create(request: web.Request):
    try:
        b = await request.json()
        name = _clean_str(b.get("name"), 200)
        price = float(b.get("price"))
        category = str(b.get("category") or "")
        if not name or price < 0:
            raise ValueError
    except Exception:
        return _json({"error": "Nomi va narxi kiritilishi shart"}, status=400)
    if not await _category_ok(category):
        return _json({"error": "Bo'lim tanlanmagan yoki topilmadi"}, status=400)

    b2b_only = b.get("b2b_only", False)
    if not isinstance(b2b_only, bool):
        return _json({"error": "b2b_only must be a boolean"}, status=400)

    await database.ensure_user_exists(WEB_SELLER_ID, "Ketoshop Admin")
    pid = await database.admin_create_product(
        seller_id=WEB_SELLER_ID,
        name=name,
        price=price,
        category=category,
        unit=_clean_str(b.get("unit"), 20) or "kg",
        # katta qadoqda (Steviya 5kg) kiritilgan son — kg (stock_units.py)
        quantity=stock_units.from_kg(float(b.get("quantity") or 0), {"name": name, "unit": _clean_str(b.get("unit"), 20) or "kg"}),
        description=_clean_str(b.get("description"), DESCRIPTION_MAX),
        name_ru=_clean_str(b.get("name_ru"), 200),
        description_ru=_clean_str(b.get("description_ru"), DESCRIPTION_MAX),
        cost_price=float(b.get("cost_price") or 0),
        b2b_price=float(b.get("b2b_price") or 0),
        b2b_only=b2b_only,
        discount_percent=int(b.get("discount_percent") or 0),
        image_url=_clean_str(b.get("image_url"), 300),
    )
    composition = _composition_fields(b)
    if composition:
        await database.update_product(pid, **composition)
    return _json({"ok": True, "id": pid})


def _composition_fields(b: dict) -> dict:
    """🧾 Tarkibi from the product form. An emptied field goes back to NULL,
    so product_composition may fill a suggestion again; to keep it blank on
    purpose, use the bot («-»)."""
    out = {}
    for key in ("composition", "composition_ru"):
        if key in b:
            out[key] = _clean_str(b.get(key), 1500) or None
    return out


def discount_until_stale(product: dict, new_percent: int) -> bool:
    """Should saving `new_percent` from the panel clear the product's end date?"""
    until = product.get("discount_until")
    if until is None:
        return False
    if int(product.get("discount_percent") or 0) != int(new_percent or 0):
        return True
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if getattr(until, "tzinfo", None) is not None:
        until = until.astimezone(timezone.utc).replace(tzinfo=None)
    return until <= now


@require_auth
async def api_products_update(request: web.Request):
    pid = int(request.match_info["id"])
    current = await database.get_product(pid)
    if not current:
        return _json({"error": "not found"}, status=404)
    try:
        b = await request.json()
    except Exception:
        return _json({"error": "bad request"}, status=400)

    fields = {}
    if "b2b_only" in b:
        if not isinstance(b["b2b_only"], bool):
            return _json({"error": "b2b_only must be a boolean"}, status=400)
        fields["b2b_only"] = b["b2b_only"]
    if "name" in b:             fields["name"] = _clean_str(b["name"], 200)
    if "name_ru" in b:          fields["name_ru"] = _clean_str(b["name_ru"], 200)
    if "description" in b:      fields["description"] = _clean_str(b["description"], DESCRIPTION_MAX)
    if "description_ru" in b:   fields["description_ru"] = _clean_str(b["description_ru"], DESCRIPTION_MAX)
    if "price" in b:            fields["price"] = float(b["price"])
    if "cost_price" in b:       fields["cost_price"] = float(b["cost_price"] or 0)
    # Wholesale price per kg. Admin-only, like cost_price — the buyer
    # serializers never read it.
    if "b2b_price" in b:        fields["b2b_price"] = float(b["b2b_price"] or 0)
    if "unit" in b:             fields["unit"] = _clean_str(b["unit"], 20) or "kg"
    if "quantity" in b:
        # katta qadoqda (Steviya 5kg) kiritilgan son — kg; bazada qadoq soni (stock_units.py)
        fields["quantity"] = stock_units.from_kg(float(b["quantity"] or 0), {
            "name": fields.get("name") or current.get("name"), "unit": fields.get("unit") or current.get("unit")})
    if "discount_percent" in b:
        fields["discount_percent"] = int(b["discount_percent"] or 0)
        # The panel has no end date. A percent set here must not inherit an old,
        # already-passed discount_until from an earlier timed discount — it hid
        # the discount (owner, 2026-11-26: "admin paneldan e'lon qilingan
        # chegirmalarni hammasi ham chiqmadi": Ksantan kamedi 200gr/500g had
        # 07.11 left on them). A new percent, or a stale date, clears it; a
        # still-running timed discount with the same percent keeps its date.
        if discount_until_stale(current, fields["discount_percent"]):
            fields["discount_until"] = None
    if "image_url" in b:        fields["image_url"] = _clean_str(b["image_url"], 300)
    if "is_active" in b:        fields["is_active"] = 1 if b["is_active"] else 0
    fields.update(_composition_fields(b))
    if "category" in b:
        cat = str(b["category"] or "")
        if not cat or cat == current.get("category"):
            pass                       # o'zgarmagan (yoki tanlanmagan) — bo'lim o'z joyida qoladi
        elif not await _category_ok(cat):
            return _json({"error": "Bo'lim topilmadi — boshqa bo'lim tanlang"}, status=400)
        else:
            fields["category"] = cat
    if not fields:
        return _json({"error": "nothing to update"}, status=400)

    await database.update_product(pid, **fields)
    return _json({"ok": True})


@require_auth
async def api_products_delete(request: web.Request):
    pid = int(request.match_info["id"])
    await database.delete_product(pid)  # soft delete: is_active = 0
    return _json({"ok": True})


# ──────────────────────────────── sets ──────────────────────────────────────

def _parse_set_items(raw) -> list[dict]:
    """Validate items payload: non-empty list of {product_id, quantity>0}."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("items must be a non-empty list")
    items = []
    for it in raw:
        pid = int(it["product_id"])
        qty = float(it.get("quantity", 1))
        if qty <= 0:
            raise ValueError("quantity must be positive")
        items.append({"product_id": pid, "quantity": qty})
    return items


@require_auth
async def api_sets_list(request: web.Request):
    sets = await database.get_sets(active_only=False)
    for s in sets:
        if s.get("created_at"):
            s["created_at"] = s["created_at"].isoformat()
    return _json({"sets": sets})


@require_auth
async def api_sets_create(request: web.Request):
    try:
        b = await request.json()
        name = _clean_str(b.get("name"), 200)
        set_price = float(b.get("set_price"))
        items = _parse_set_items(b.get("items"))
        if not name or set_price < 0:
            raise ValueError
    except Exception as e:
        return _json({"error": f"invalid payload: {e}"}, status=400)

    # Every member product must exist and be active.
    for it in items:
        p = await database.get_product(it["product_id"])
        if not p or not p["is_active"]:
            return _json({"error": f"product {it['product_id']} not found or archived"}, status=400)

    sid = await database.create_set(
        name=name, set_price=set_price, items=items,
        name_ru=_clean_str(b.get("name_ru"), 200),
        description=_clean_str(b.get("description"), DESCRIPTION_MAX),
        description_ru=_clean_str(b.get("description_ru"), DESCRIPTION_MAX),
        image_url=_clean_str(b.get("image_url"), 300),
    )
    return _json({"ok": True, "id": sid})


@require_auth
async def api_sets_update(request: web.Request):
    sid = int(request.match_info["id"])
    if not await database.get_set(sid):
        return _json({"error": "not found"}, status=404)
    try:
        b = await request.json()
    except Exception:
        return _json({"error": "bad request"}, status=400)

    fields = {}
    if "name" in b:           fields["name"] = _clean_str(b["name"], 200)
    if "name_ru" in b:        fields["name_ru"] = _clean_str(b["name_ru"], 200)
    if "description" in b:    fields["description"] = _clean_str(b["description"], DESCRIPTION_MAX)
    if "description_ru" in b: fields["description_ru"] = _clean_str(b["description_ru"], DESCRIPTION_MAX)
    if "set_price" in b:      fields["set_price"] = float(b["set_price"])
    if "image_url" in b:      fields["image_url"] = _clean_str(b["image_url"], 300)
    if "is_active" in b:      fields["is_active"] = 1 if b["is_active"] else 0

    items = None
    if "items" in b:
        try:
            items = _parse_set_items(b["items"])
        except Exception as e:
            return _json({"error": f"invalid items: {e}"}, status=400)

    await database.update_set(sid, items=items, **fields)
    return _json({"ok": True})


@require_auth
async def api_sets_delete(request: web.Request):
    sid = int(request.match_info["id"])
    await database.delete_set(sid)
    return _json({"ok": True})


# ────────────────────── personal recommendations control ────────────────────

@require_auth
async def api_reco_on(request: web.Request):
    await database.set_reco_enabled(True)
    return _json({"ok": True, "enabled": True})


@require_auth
async def api_reco_send_now(request: web.Request):
    """Send the personalized batch to every buyer immediately (manual trigger,
    bypasses the schedule and the tips-day slip). Runs in the background —
    a full batch takes minutes and would time out the HTTP request."""
    import personal_recommend

    bot = request.app["bot"]
    state = await database.get_reco_state()
    buyers = await database.get_user_ids_with_orders()

    async def run():
        try:
            sent, failed = await personal_recommend.send_personal_batch(bot)
            await database.advance_reco()
            await personal_recommend._notify_admins(
                bot,
                f"🎁 Shaxsiy tavsiyalar yuborildi (admin panel orqali).\n"
                f"✅ {sent} ta yetkazildi, ⚠️ {failed} ta yetmadi.",
            )
        except Exception:
            logger.exception("Manual reco batch failed")

    import asyncio
    asyncio.create_task(run())
    return _json({"ok": True, "started": True,
                              "buyers": len(buyers), "cycle": state.get("cycle", 0)})


@require_auth
async def api_reco_backfill(request: web.Request):
    """Recompute and record message fingerprints for a past cycle. One-time
    maintenance: the dedupe table was added after the first batch went out, so
    that batch's messages need registering to guarantee they never repeat."""
    import hashlib
    import personal_recommend

    try:
        body = await request.json()
        cycle = int(body.get("cycle", 0))
    except Exception:
        return _json({"error": "bad request"}, status=400)

    marked = 0
    for uid in await database.get_user_ids_with_orders():
        orders = await database.get_user_orders(uid)
        lang = await database.get_user_language(uid)
        text = personal_recommend.build_personal_message(lang, orders, cycle)
        if text:
            h = hashlib.sha256(text.encode()).hexdigest()
            await database.mark_reco_sent(uid, h)
            marked += 1
    return _json({"ok": True, "cycle": cycle, "marked": marked})


# ─────────────────────────── Aksiya / Bonus ─────────────────────────────────
# The owner writes a campaign here (name, kun, shartlar + bonus rules) and
# presses Boshlash to put it live. See promotions.py for how the rules turn
# into free order lines at checkout.


def _promo_json(promo: dict) -> dict:
    """Datetime columns -> ISO strings so the panel's JS can format them."""
    out = dict(promo)
    for key in ("started_at", "ends_at", "announced_at", "created_at"):
        if out.get(key):
            out[key] = out[key].isoformat()
    for bonus in out.get("bonuses") or []:
        if bonus.get("created_at"):
            bonus["created_at"] = bonus["created_at"].isoformat()
    return out


def _bonus_stock_qty(amount: float, unit: str, product: dict) -> float:
    """promotions.to_stock_qty, va katta qadoqda (Steviya 5kg, qoldiq qadoq sonida) kg → qadoq (stock_units.py)."""
    import promotions
    p_unit = product.get("unit") or "kg"
    qty = promotions.to_stock_qty(amount, unit, p_unit, product.get("name") or "")
    base = promotions._UNIT_BASE.get(p_unit.lower())
    if base and base[0] in ("mass", "volume") and base[1] == 1.0:
        qty = stock_units.from_kg(qty, product)
    return qty


async def _parse_bonus_rules(raw) -> list[dict]:
    """Validate the submitted rule rows and pre-compute each one's stock
    quantity. The admin types a human amount ("100 gr"); products.quantity is
    kept in the bonus product's own unit ("0.1" when it is stocked in kg), so
    the conversion happens once here rather than at every checkout.

    Raises ValueError with a Uzbek message the panel shows verbatim."""
    import promotions

    if not isinstance(raw, list):
        raise ValueError("bonuslar ro'yxati noto'g'ri")
    rules = []
    for row in raw:
        try:
            trigger_id = int(row["trigger_product_id"])
            bonus_id = int(row["bonus_product_id"])
            trigger_qty = float(row.get("trigger_quantity") or 1)
            bonus_amount = float(row.get("bonus_amount") or 0)
        except (KeyError, TypeError, ValueError):
            raise ValueError("bonus qatorida mahsulot yoki miqdor to'ldirilmagan")
        if trigger_qty <= 0 or bonus_amount <= 0:
            raise ValueError("miqdorlar 0 dan katta bo'lishi kerak")

        bonus_product = await database.get_product(bonus_id)
        trigger_product = await database.get_product(trigger_id)
        if not bonus_product or not trigger_product:
            raise ValueError("tanlangan mahsulot topilmadi")

        bonus_unit = (_clean_str(row.get("bonus_unit"), 20) or "dona").lower()
        max_amount = row.get("max_bonus_amount")
        try:
            max_amount = float(max_amount) if max_amount not in (None, "", 0) else None
        except (TypeError, ValueError):
            max_amount = None

        rules.append({
            "trigger_product_id": trigger_id,
            "trigger_quantity": trigger_qty,
            "bonus_product_id": bonus_id,
            "bonus_amount": bonus_amount,
            "bonus_unit": bonus_unit,
            "bonus_stock_qty": _bonus_stock_qty(bonus_amount, bonus_unit, bonus_product),
            "max_bonus_amount": max_amount,
        })
    return rules


@require_auth
async def api_promos_list(request: web.Request):
    promos = await database.list_promotions()
    return _json({"promos": [_promo_json(p) for p in promos]})


def _promotion_days(raw) -> int:
    """Zero is permanent; fractions must never truncate into permanence."""
    days = int(raw)
    if isinstance(raw, bool) or days < 0 or float(raw) != days:
        raise ValueError("days must be a non-negative integer")
    return days


@require_auth
async def api_promos_create(request: web.Request):
    b = await request.json()
    name = _clean_str(b.get("name"), 200)
    if not name:
        return _json({"error": "aksiya nomi kiritilmagan"}, status=400)
    # Zero means until stopped; only an absent/blank days field defaults to 7.
    raw_days = b.get("days")
    try:
        days = 7 if raw_days in (None, "") else _promotion_days(raw_days)
    except (TypeError, ValueError, OverflowError):
        return _json({"error": "kunlar soni 0 yoki musbat butun son bo'lishi kerak"}, status=400)

    bonus_mode = b.get("bonus_mode", "scaled")
    if bonus_mode not in ("scaled", "tiered"):
        return _json({"error": "bonus hisoblash tartibi noto'g'ri"}, status=400)

    try:
        rules = await _parse_bonus_rules(b.get("bonuses") or [])
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)

    promo_id = await database.create_promotion(
        name=name,
        name_ru=_clean_str(b.get("name_ru"), 200),
        conditions=_clean_str(b.get("conditions"), 2000),
        conditions_ru=_clean_str(b.get("conditions_ru"), 2000),
        days=days,
        image_url=_clean_str(b.get("image_url"), 300),
        bonus_mode=bonus_mode,
    )
    await database.set_promotion_bonuses(promo_id, rules)
    return _json({"ok": True, "id": promo_id})


@require_auth
async def api_promos_update(request: web.Request):
    promo_id = int(request.match_info["id"])
    b = await request.json()

    fields = {}
    if "bonus_mode" in b:
        if b["bonus_mode"] not in ("scaled", "tiered"):
            return _json({"error": "bonus hisoblash tartibi noto'g'ri"}, status=400)
        fields["bonus_mode"] = b["bonus_mode"]
    if "name" in b:
        name = _clean_str(b.get("name"), 200)
        if not name:
            return _json({"error": "aksiya nomi kiritilmagan"}, status=400)
        fields["name"] = name
    for key, limit in (("name_ru", 200), ("conditions", 2000), ("conditions_ru", 2000), ("image_url", 300)):
        if key in b:
            fields[key] = _clean_str(b.get(key), limit)
    if "days" in b:
        try:
            days = _promotion_days(b["days"])
            fields["days"] = days
        except (TypeError, ValueError, OverflowError):
            return _json({"error": "kunlar soni 0 yoki musbat butun son bo'lishi kerak"}, status=400)

    if fields:
        await database.update_promotion(promo_id, **fields)
    if "bonuses" in b:
        try:
            rules = await _parse_bonus_rules(b.get("bonuses") or [])
        except ValueError as exc:
            return _json({"error": str(exc)}, status=400)
        await database.set_promotion_bonuses(promo_id, rules)

    import promotions
    await promotions.refresh()   # an edit to the running campaign shows up at once
    return _json({"ok": True})


@require_auth
async def api_promos_delete(request: web.Request):
    import promotions
    await database.delete_promotion(int(request.match_info["id"]))
    await promotions.refresh()
    return _json({"ok": True})


@require_auth
async def api_promos_start(request: web.Request):
    import promotions

    promo_id = int(request.match_info["id"])
    body = await request.json() if request.can_read_body else {}
    days = body.get("days")
    if days is not None:
        try:
            days = _promotion_days(days)
        except (TypeError, ValueError, OverflowError):
            return _json({"error": "kunlar soni 0 yoki musbat butun son bo'lishi kerak"}, status=400)

    promo = await database.start_promotion(promo_id, days)
    if promo is None:
        return _json({"error": "aksiya topilmadi"}, status=404)
    await promotions.refresh()
    return _json({"ok": True, "promo": _promo_json(promo)})


@require_auth
async def api_promos_stop(request: web.Request):
    import promotions
    await database.stop_promotion(int(request.match_info["id"]))
    await promotions.refresh()
    return _json({"ok": True})


@require_auth
async def api_promos_announce(request: web.Request):
    """Fire the one-time "yangi aksiya" broadcast. Runs in the background —
    fanning out to every user takes minutes at Telegram's rate limits, far
    longer than an HTTP request should hold open, so this returns straight
    away and the panel re-reads announced_at to see it landed."""
    import promotions

    promo_id = int(request.match_info["id"])
    promo = await database.get_promotion(promo_id)
    if promo is None:
        return _json({"error": "aksiya topilmadi"}, status=404)
    if not promo.get("active"):
        return _json({"error": "avval aksiyani boshlang"}, status=400)

    bot = request.app["bot"]

    async def _run():
        try:
            sent, failed = await promotions.announce(bot, promo)
            logger.info("Aksiya #%s announced: %d ok, %d failed", promo_id, sent, failed)
            for admin_id in ADMIN_IDS:
                try:
                    await bot.send_message(
                        admin_id,
                        f"📤 Aksiya e'lon qilindi: <b>{promo.get('name')}</b>\n"
                        f"✅ {sent} ta yetkazildi, ⚠️ {failed} ta yetmadi.",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
        except Exception:
            logger.exception("Aksiya announcement failed")

    asyncio.create_task(_run())
    return _json({"ok": True})


# ───────────────────────────── expenses ──────────────────────────────────────

def _expense_fields(body) -> tuple[str, float, int | None, str | None]:
    """(name, amount, category id, kind). `category_id` may be 'auto:kuryer' —
    an automatic kind entered by hand (database.EXPENSE_KINDS)."""
    if not isinstance(body, dict) or not isinstance(body.get("name"), str):
        raise ValueError
    name = body["name"].strip()
    raw_amount = body.get("amount")
    if isinstance(raw_amount, bool):
        raise ValueError
    amount = float(raw_amount)
    if not name or len(name) > 200 or not math.isfinite(amount) or amount <= 0:
        raise ValueError
    raw_cat = body.get("category_id")
    if isinstance(raw_cat, str) and raw_cat.startswith("auto:"):
        if raw_cat[5:] not in database.EXPENSE_KINDS_MANUAL:     # AI/target — faqat avtomatik
            raise ValueError
        return name, amount, None, raw_cat[5:]
    if raw_cat in (None, "", 0, "0"):
        category_id = None
    elif isinstance(raw_cat, bool):
        raise ValueError
    else:
        category_id = int(raw_cat)
        if category_id <= 0:
            raise ValueError
    return name, amount, category_id, None


def _category_name(body) -> str:
    if not isinstance(body, dict) or not isinstance(body.get("name"), str):
        raise ValueError
    name = " ".join(body["name"].split())
    if not name or len(name) > 60:
        raise ValueError
    return name


ADMIN_MESSAGE_PART = 3900      # under Telegram's 4096-character limit
ADMIN_MESSAGE_MAX_EXTRA = 10   # extra recipients besides the admins


def split_admin_message(text: str, limit: int = ADMIN_MESSAGE_PART) -> list[str]:
    """Telegram-sized parts, cut at blank lines (then line ends) so a section
    stays in one message where it fits."""
    parts, cur = [], ""
    for block in text.split("\n\n"):
        while len(block) > limit:                 # one block too long for a message
            cut = block.rfind("\n", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(block[:cut])
            block = block[cut:].lstrip("\n")
        joined = (cur + "\n\n" + block) if cur else block
        if len(joined) > limit:
            parts.append(cur)
            cur = block
        else:
            cur = joined
    if cur.strip():
        parts.append(cur)
    return [p for p in parts if p.strip()]


@require_auth
async def api_admin_message(request: web.Request):
    """POST /admin/api/admin-message {"text": "...", "user_ids": [..]} — send a
    message from the bot to every admin and to up to ADMIN_MESSAGE_MAX_EXTRA
    more Telegram ids (2026-11-05: reports for the team). HTML is allowed; a
    part Telegram cannot parse goes as plain text. Someone who never started
    the bot cannot be reached and is counted in `failed`.

    "only": true sends to the listed user_ids alone, not to every admin
    (2026-11-08: a pay calculation meant for two people, not the whole team)."""
    try:
        body = await request.json()
    except Exception:
        return _json({"error": "bad request"}, status=400)
    text = str((body or {}).get("text") or "").strip()
    if not text:
        return _json({"error": "Matn bo'sh"}, status=400)
    if len(text) > 20000:
        return _json({"error": "Matn juda uzun (20 000 belgidan ko'p)"}, status=400)
    try:
        extra = [int(x) for x in (body.get("user_ids") or [])]
    except (TypeError, ValueError):
        return _json({"error": "user_ids — Telegram ID raqamlari ro'yxati bo'lsin"}, status=400)
    if len(extra) > ADMIN_MESSAGE_MAX_EXTRA:
        return _json({"error": f"Ko'pi bilan {ADMIN_MESSAGE_MAX_EXTRA} ta qo'shimcha ID"}, status=400)
    only = (body or {}).get("only") is True
    if only and not extra:
        return _json({"error": "only: true uchun user_ids kerak"}, status=400)
    recipients = list(dict.fromkeys(extra if only else [*ADMIN_IDS, *extra]))
    parts = split_admin_message(text)
    bot = request.app["bot"]
    delivered, failed = [], []
    for chat_id in recipients:
        ok = True
        for part in parts:
            try:
                await bot.send_message(chat_id, part, parse_mode="HTML", disable_web_page_preview=True)
            except Exception as exc:
                if "parse" in str(exc).lower() or "entit" in str(exc).lower():
                    try:
                        await bot.send_message(chat_id, part, disable_web_page_preview=True)
                        continue
                    except Exception:
                        pass
                logger.warning("admin-message to %s failed: %s", chat_id, exc)
                ok = False
                break
        (delivered if ok else failed).append(chat_id)
    logger.info("admin-message: %d part(s) to %d recipient(s), %d failed", len(parts), len(recipients), len(failed))
    # Mijozga yozilgan xabar AI suhbat tarixiga (egasi, 2026-11-27: uzr xabaridan keyin mijoz
    # salom berdi, AI esa nima yozganimizni bilmay umumiy javob qaytardi). Adminlarga — yo'q.
    staff = set(ADMIN_IDS)
    for chat_id in delivered:
        if chat_id in staff:
            continue
        try:
            import ai_dialog
            await ai_dialog.record(chat_id, "bot", "[Do'kon o'zi yozdi]", text)
        except Exception:
            logger.warning("admin-message to %s not recorded in ai_dialog", chat_id, exc_info=True)
    return _json({"ok": True, "parts": len(parts), "sent": len(delivered), "failed": failed,
                  "extra_reached": [i for i in extra if i in delivered]})


@require_auth
async def api_comments(request: web.Request):
    """GET /admin/api/comments?scope=today|open|all&limit=200 — Instagram/
    Facebook izohlari va AI javoblari (meta_comments.py), tahlil uchun."""
    scope = request.query.get("scope", "today")
    if scope not in ("today", "open", "all"):
        return _json({"error": "scope: today | open | all"}, status=400)
    try:
        limit = max(1, min(1000, int(request.query.get("limit", "200"))))
    except ValueError:
        return _json({"error": "limit raqam bo'lsin"}, status=400)
    rows = await database.meta_comments_report(scope, limit)
    import meta_comments
    try:
        import comment_followup
        followup = await database.meta_comment_followup_stats(comment_followup.DAYS)
        followup.update(daily=comment_followup.DAILY, every_seconds=comment_followup.EVERY,
                        hours=list(comment_followup.HOURS))
    except Exception:
        followup = None
    return _json({"scope": scope, "count": len(rows), "comments": rows, "sync": meta_comments.sync_info(),
                  "followup": followup})


MANUAL_ORDER_BY = "🖥 Admin sayt"


@require_auth
async def api_manual_order(request: web.Request):
    """POST /admin/api/manual-order — the bot's «📝 Qo'lda buyurtma» from the
    dashboard (owner, 2026-11-09). Body: {name, phone, address, location?,
    items: [{product_id, quantity, price?}], payment, delivery, status}.
    location — a map link or "lat, lng" (2026-11-27): kept for the courier
    board and 🧭 route, and the Ketoshop courier's fee is read from it. Checked by
    manual_order.parse — the bot's rules — and saved with add_manual_order,
    so stock is untouched and the order is source='manual' like the bot's.
    Every admin gets the same «Qo'lda buyurtma» card the bot sends.

    "preview": true prices the order (UzPost fee included) without saving —
    the form's running total; with "full": true it also checks the customer
    fields, for the «Saqlansinmi?» summary shown before the real save."""
    import manual_order
    import order_admin_feed

    try:
        body = await request.json()
    except Exception:
        return _json({"error": "bad request"}, status=400)
    if not isinstance(body, dict):
        return _json({"error": "bad request"}, status=400)
    preview = body.get("preview") is True

    products: dict[int, dict] = {}
    for raw in body.get("items") or []:
        try:
            pid = int((raw or {}).get("product_id"))
        except (AttributeError, TypeError, ValueError):
            continue
        if pid not in products:
            product = await database.get_product(pid)
            if product:
                products[pid] = product
    # A short map link (yandex.uz/maps/-/…, maps.app.goo.gl/…) is followed to
    # its point first; parse() then reads plain coordinates (2026-11-27).
    if str(body.get("location") or "").strip():
        try:
            point = await manual_order.resolve_location(body["location"])
        except manual_order.Invalid as exc:
            return _json({"error": str(exc)}, status=400)
        if point:
            body = dict(body, location=f"{point[0]}, {point[1]}")
    try:
        order = manual_order.parse(body, products,
                                   need_customer=not preview or body.get("full") is True)
    except manual_order.Invalid as exc:
        return _json({"error": str(exc)}, status=400)

    summary = {"name": order["customer_name"], "phone": order["phone"], "address": order["address"],
               "items": order["items"], "subtotal": order["subtotal"],
               "uzpost_fee": order["uzpost_fee"], "uzpost_kg": order["uzpost_kg"],
               "latitude": order["latitude"], "longitude": order["longitude"],
               "courier": order["courier"], "courier_fee": order["courier_fee"],
               "total": order["total"]}
    if order["delivery_method"] == "uzpost" and (not preview or body.get("full") is True):
        summary["post_office"] = await manual_order.post_office(
            "uzpost", order["latitude"], order["longitude"], order["address"])
    if preview:
        return _json({"ok": True, "preview": True, **summary})

    order_id = await database.add_manual_order(
        admin_user_id=WEB_SELLER_ID,
        customer_name=order["customer_name"],
        phone=order["phone"],
        address=order["address"],
        items_data=order["items"],
        total=order["total"],
        payment_method=order["payment_method"],
        delivery_method=order["delivery_method"],
        status=order["status"],
        latitude=order["latitude"],
        longitude=order["longitude"],
        post_office=summary.get("post_office"),
    )
    logger.info("Manual order #%s saved from the admin site (%d line(s), %s so'm)",
                order_id, len(order["items"]), order["total"])
    order_admin_feed.manual_created(request.app.get("bot"), order_id, MANUAL_ORDER_BY)
    return _json({"ok": True, "id": order_id, **summary})


_EXPENSE_FILTER = re.compile(r"^(?:none|auto:[a-z]+|\d{1,9})$")


@require_auth
async def api_expenses_list(request: web.Request):
    """GET /admin/api/expenses?category=<id|none|auto:…> — the newest 100."""
    category = request.query.get("category") or None
    if category and not _EXPENSE_FILTER.match(category):
        return _json({"error": "Kategoriya noto'g'ri"}, status=400)
    expenses = await database.get_expenses(100, category)
    return _json({"expenses": expenses})


async def _category_problem(category_id: int | None):
    if category_id is not None and not await database.expense_category_exists(category_id):
        return _json({"error": "Kategoriya topilmadi"}, status=400)
    return None


@require_auth
async def api_expenses_add(request: web.Request):
    try:
        name, amount, category_id, kind = _expense_fields(await request.json())
    except (TypeError, ValueError, OverflowError):
        return _json({"error": "Chiqim nomi va noldan katta, to'g'ri summani kiriting"}, status=400)
    problem = await _category_problem(category_id)
    if problem is not None:      # a Response is falsy when empty (it is a MutableMapping)
        return problem
    eid = await database.add_expense(name, amount, category_id, kind)
    return _json({"ok": True, "id": eid})


@require_auth
async def api_expenses_update(request: web.Request):
    try:
        expense_id = int(request.match_info["id"])
        name, amount, category_id, kind = _expense_fields(await request.json())
    except (TypeError, ValueError, OverflowError):
        return _json({"error": "Chiqim nomi va noldan katta, to'g'ri summani kiriting"}, status=400)
    problem = await _category_problem(category_id)
    if problem is not None:      # a Response is falsy when empty (it is a MutableMapping)
        return problem
    try:
        changed = await database.update_expense(expense_id, name, amount, category_id, kind)
    except ValueError as exc:
        return _json({"error": str(exc)}, status=409)
    if not changed:
        return _json({"error": "Chiqim topilmadi"}, status=404)
    return _json({"ok": True})


# ── Chiqim kategoriyalari (owner, 2026-11-08: "xarajatlar bo'limiga
# kategoriya qo'shish imkoniyatini qo'sh, shunda xarajatlarni ham kategoriya
# bo'yicha belgilab boramiz") ──

@require_auth
async def api_expense_categories(request: web.Request):
    """GET /admin/api/expense-categories — the admins' own list."""
    return _json({"categories": await database.get_expense_categories()})


@require_auth
async def api_expense_category_add(request: web.Request):
    """POST {name} — a new category; an existing name (any case) is returned as is."""
    try:
        name = _category_name(await request.json())
    except (TypeError, ValueError):
        return _json({"error": "Kategoriya nomini yozing (60 belgigacha)"}, status=400)
    cid, created = await database.add_expense_category(name)
    return _json({"ok": True, "id": cid, "created": created})


@require_auth
async def api_expense_category_rename(request: web.Request):
    try:
        cid = int(request.match_info["id"])
        name = _category_name(await request.json())
    except (TypeError, ValueError):
        return _json({"error": "Kategoriya nomini yozing (60 belgigacha)"}, status=400)
    try:
        changed = await database.rename_expense_category(cid, name)
    except ValueError as exc:
        return _json({"error": str(exc)}, status=409)
    if not changed:
        return _json({"error": "Kategoriya topilmadi"}, status=404)
    return _json({"ok": True})


@require_auth
async def api_expense_category_delete(request: web.Request):
    """Its expenses stay, without a category."""
    try:
        cid = int(request.match_info["id"])
    except (TypeError, ValueError):
        return _json({"error": "Kategoriya raqami noto'g'ri"}, status=400)
    if not await database.delete_expense_category(cid):
        return _json({"error": "Kategoriya topilmadi"}, status=404)
    return _json({"ok": True})


@require_auth
async def api_expense_totals(request: web.Request):
    """GET /admin/api/expenses/by-category?period=7d|30d|all — where the money went."""
    period = request.query.get("period", "30d")
    if period not in ("today", "7d", "30d", "all"):
        period = "30d"
    return _json({"period": period, "totals": await database.get_expense_totals_by_category(period)})


@require_auth
async def api_expenses_delete(request: web.Request):
    try:
        expense_id = int(request.match_info["id"])
    except (TypeError, ValueError, OverflowError):
        return _json({"error": "Chiqim raqami noto'g'ri"}, status=400)
    try:
        changed = await database.delete_expense(expense_id)
    except ValueError as exc:
        return _json({"error": str(exc)}, status=409)
    if not changed:
        return _json({"error": "Chiqim topilmadi"}, status=404)
    return _json({"ok": True})


@require_auth
async def api_order_line_costs(request: web.Request):
    try:
        order_id = int(request.match_info["id"])
    except (KeyError, TypeError, ValueError):
        return _json({"error": "buyurtma raqami noto'g'ri"}, status=400)
    review = await database.get_order_line_cost_review(order_id)
    if review is None:
        return _json({"error": "buyurtma topilmadi"}, status=404)
    return _json(review)


@require_auth
async def api_order_line_cost_update(request: web.Request):
    try:
        order_id = int(request.match_info["id"])
        line_index = int(request.match_info["line"])
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
        if isinstance(body.get("unit_cost"), bool):
            raise ValueError
        unit_cost = float(body.get("unit_cost"))
        reason = body.get("reason")
        if (not math.isfinite(unit_cost) or unit_cost <= 0 or
                not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 500):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return _json({"error": "ijobiy tannarx va izoh kiriting"}, status=400)
    try:
        result = await database.set_order_line_unit_cost(
            order_id, line_index, unit_cost, reason
        )
    except LookupError as exc:
        return _json({"error": str(exc)}, status=404)
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    return _json({"ok": True, "audit": result})


# ───────────────────────────── dashboard ─────────────────────────────────────

def _b2b_sale_json(o: dict) -> dict:
    """One wholesale sale, ready for the browser.

    The date is formatted here, not in JS: orders carry naive UTC timestamps,
    and handing one to the browser unmarked would have it read as local time
    and shift every B2B sale by five hours. Units come from get_item_unit for
    the same reason the bot screen uses it — a wholesale line's quantity is a
    weight, so 0.5 kg must not render as "0.5 dona".
    """
    return {
        "id": o["id"],
        "when": database.format_local_dt(o["dt"], "%d.%m.%Y %H:%M") if o["dt"] else "",
        "customer_name": o["customer_name"],
        "phone": o["phone"],
        "total": o["total"],
        "cost": o["cost"],
        "profit": o["profit"],
        "cost_known": o["cost_known"],
        "items": [{
            "name": it.get("name") or "",
            "quantity": float(it.get("quantity") or 0),
            "unit": get_item_unit(it, "uz"),
        } for it in o["items"]],
    }


@require_auth
async def api_reviews(request: web.Request):
    """GET /admin/api/reviews — every product review, newest first, read-only
    (owner, 2026-10-16: "shu kungacha qoldirilgan barcha sharhlarni ko'rsat").
    Admin / shop accounts' reviews carry internal=true."""
    rows = await database.get_all_reviews()
    return _json({"reviews": [
        {
            "id": r["id"],
            "rating": int(r["rating"] or 0),
            "comment": (r.get("comment") or "").strip(),
            "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
            "product_id": r.get("product_id"),
            "product": r.get("product_name") or "",
            "author": (r.get("full_name") or "").strip(),
            "username": r.get("username") or "",
            "user_id": r.get("user_id"),
            "internal": bool(r.get("internal")),
        }
        for r in rows
    ]})


@require_auth
async def api_game_reminder(request: web.Request):
    """GET /admin/api/game-reminder — read-only: how the games' streak reminders do (game_reminder.report)."""
    import game_reminder
    return _json(await game_reminder.report(game_reminder._now_tk().date()))


@require_auth
async def api_ad_reanswer(request: web.Request):
    """GET /admin/api/ad-reanswer — reklama izohlariga qayta javob rejasi (faqat o'qish): soni va namunalar."""
    import ad_reanswer
    rows = await ad_reanswer.samples(int(request.query.get("limit", "20")))
    return _json({"counts": await ad_reanswer.counts(), "enabled": await ad_reanswer.enabled(),
                  "planning": {k: v for k, v in ad_reanswer._planning.items() if k != "task"},
                  "samples": [dict(r, final=ad_reanswer.final_text(r)) for r in rows]})


@require_auth
async def api_activity(request: web.Request):
    """GET /admin/api/activity — read-only: bot and Mini App engagement per
    Tashkent day since tracking began, unique users for 7/30 days and all
    time, the most-tapped bot buttons and Mini App actions, and the hour of
    day people use the bot (owner, 2026-10-18). See
    database.get_activity_report for what each number counts."""
    return _json(await database.get_activity_report())


FORECAST_CONFIG = Path(__file__).parent / "forecast_config.json"


@require_auth
async def api_forecast_history(request: web.Request):
    """GET /admin/api/forecast-history — read-only: weekly sales since the
    first order plus the simulator's starting assumptions (forecast_config.json:
    elasticities, radius, Ramazon/holiday dates, past promo weeks). The
    «🔮 Prognoz» tab runs the simulation in the browser (webapp/prognoz.js);
    nothing here writes or sends anything. Served from forecast_cache (5 min, stale-while-revalidate)."""
    import forecast_cache
    return _json(await forecast_cache.get(_build_forecast_history))


async def _build_forecast_history() -> dict:
    import forecast_data
    import market_signals
    data = await database.get_weekly_sales()
    product_rev = data.pop("product_rev", {}) or {}
    data["stock_now"] = await forecast_data.stock_now(product_rev)
    data["margin"] = await forecast_data.margin()
    data["campaigns"] = await forecast_data.campaigns()
    import channel_discovery
    data["channels"] = await channel_discovery.for_panel()
    import tg_account
    data["channels"]["tg_account"] = await tg_account.status()
    try:  # ⏱ 3 kunlik prognoz va 🧩 buyurtmalar soni × o'rtacha chek (faqat o'qiydi)
        import forecast_3d
        import forecast_split
        data["d3"] = await forecast_3d.run(store=False)
        data["split"] = forecast_split.decompose(data["weeks"])
    except Exception as exc:
        logger.warning("3d/split failed: %s", exc)
        data["d3"], data["split"] = {"error": str(exc)}, {"ready": False}
    try:  # 📣 qaysi post obunachi/faollik olib keldi (post_impact.py, faqat o'qiydi)
        import post_impact
        data["posts"] = await post_impact.for_panel()
    except Exception as exc:
        logger.warning("post impact failed: %s", exc)
        data["posts"] = {"error": str(exc)}
    try:  # 🏭 ichki tizimlar va 🎯 o'sish nuqtalari — har ochilganda yangidan (faqat o'qiydi)
        import internal_analytics
        data["internal"] = await internal_analytics.run()
    except Exception as exc:
        logger.warning("internal analytics failed: %s", exc)
        data["internal"] = {"error": str(exc)}
    try:  # 🧭 Boshqaruv markazi: sifat, risklar, zaxira, mijozlar, KPI, profil, qarorlar (decision_intel.py)
        import decision_intel
        data["bi"] = await decision_intel.run((data.get("internal") or {}).get("segments"))
    except Exception as exc:
        logger.warning("decision intel failed: %s", exc, exc_info=True)
        data["bi"] = {"error": str(exc)}
    data["config"] = json.loads(FORECAST_CONFIG.read_text(encoding="utf-8"))
    data["signals"] = await market_signals.for_forecast()
    import forecast_engine
    data["promo_plan"] = await forecast_engine.load_promo_plan()
    try:   # 💰 tizim foydasi — Asosiy bo'limdagi karta (system_value.py)
        import system_value
        data["system_value"] = await system_value.report(data.get("weeks") or [])
    except Exception as exc:
        logger.warning("system value failed: %s", exc, exc_info=True)
        data["system_value"] = None
    data["delivery_regions"] = __import__("delivery_prices").panel()["region_names"]   # aksiya yetkazish formasi uchun
    data["tuning"] = await forecast_engine.load_tuning()
    data["accuracy"] = await forecast_engine.for_panel(data["weeks"])
    return data


@require_auth
async def api_forecast_daily_run(request: web.Request):
    """POST /admin/api/forecast/daily-run — run today's check → tune → snapshot now, in the
    background (the same job runs by itself every day at 07:00). Writes only forecast_* tables."""
    __import__("forecast_cache").clear()
    import forecast_engine
    task = asyncio.get_running_loop().create_task(forecast_engine.daily_run())
    task.add_done_callback(lambda t: (not t.cancelled() and t.exception()
                                      and logging.getLogger(__name__).error("forecast daily run failed: %s", t.exception())))
    return _json({"ok": True, "started": True})


async def _promo_plan_changed() -> None:
    """Reja o'zgardi: prognoz keshlari va yetkazish narxlari (aksiya narxi bo'lsa — darhol amalda)."""
    import delivery_prices
    __import__("forecast_cache").clear()
    __import__("forecast_report")._CACHE.clear()       # 08:00 xabarining keshi ham — reja hisobga olinsin
    await delivery_prices.refresh()


@require_auth
async def api_promo_plan_add(request: web.Request):
    """POST /admin/api/forecast/promo-plan {name, start, end, pct, note?, delivery?} — 📅 rejadagi aksiya
    (promo_plan.py). pct — prognoz uchun; delivery — aksiya kunlari xaridor HAQIQATAN to'laydigan yetkazish narxi
    (delivery_prices.py). POST .../promo-plan/{id} — o'sha maydonlar bilan tahrirlash. Javob: {ok, id, plan}."""
    import forecast_engine
    import promo_plan
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    today = (_dt.now(_tz.utc) + _td(hours=database.DISPLAY_TZ_OFFSET_HOURS)).date()
    try:
        entry = promo_plan.validate(await _body(request), today)
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    plan_id = request.match_info.get("id")
    async with database.pool.acquire() as conn:
        if plan_id:
            if not await promo_plan.update(conn, int(plan_id), entry):
                return _json({"error": "topilmadi"}, status=404)
            pid = int(plan_id)
        else:
            pid = await promo_plan.add(conn, entry)
    await _promo_plan_changed()
    return _json({"ok": True, "id": pid, "plan": await forecast_engine.load_promo_plan()})


@require_auth
async def api_promo_plan_delete(request: web.Request):
    """POST /admin/api/forecast/promo-plan/{id}/delete."""
    import promo_plan
    async with database.pool.acquire() as conn:
        ok = await promo_plan.delete(conn, int(request.match_info["id"]))
    await _promo_plan_changed()
    return _json({"ok": ok}, status=200 if ok else 404)


@require_auth
async def api_gift_settings_get(request: web.Request):
    """GET /admin/api/gift-settings — 🎁 sovg'a kampaniyasi sozlamalari va holati (gift_campaign.py)."""
    import gift_campaign
    await gift_campaign.load_settings()
    return _json(await gift_campaign.panel())


@require_auth
async def api_gift_settings_save(request: web.Request):
    """POST /admin/api/gift-settings {enabled, product_id, kg, name_uz, name_ru, value, min_order, ends_on} —
    egasi 2026-12-11: «bonuslarni adminlar o'zlari o'zgartira oladigan qil». Darhol amalda (yangi buyurtmalarga);
    berilgan buyurtmalar o'zgarmaydi. O'zgarish adminlarga qisqa xabar bo'lib boradi."""
    import gift_campaign
    try:
        out = await gift_campaign.save_settings(await _body(request))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    s, prod = out["settings"], out.get("product") or {}
    note = (f"🎁 <b>Sovg'a kampaniyasi sozlandi</b> (admin panel)\n"
            f"Holat: {'✅ yoqilgan' if s['enabled'] else '⏸ o' + chr(39) + 'chirilgan'}"
            f"{' · tugash: ' + out['ends_on'] if out.get('ends_on') else ''}\n"
            f"Sovg'a: {s['name_uz']} ({prod.get('name') or '—'} dan, {s['kg']:g}) · qiymati {int(s['value']):,} so'm\n"
            f"Minimal summa: {int(s['min_order']):,} so'm").replace(",", " ")
    bot = request.app.get("bot")
    for admin_id in dict.fromkeys(ADMIN_IDS):
        try:
            await bot.send_message(admin_id, note, parse_mode="HTML")
        except Exception:
            pass
    return _json({"ok": True, **out})


@require_auth
async def api_delivery_prices_get(request: web.Request):
    """GET /admin/api/delivery-prices — doimiy narxlar, viloyatlar, standartlar, bugungi amaldagi (aksiya bilan)."""
    import delivery_prices
    await delivery_prices.refresh()
    return _json(delivery_prices.panel())


@require_auth
async def api_delivery_prices_save(request: web.Request):
    """POST /admin/api/delivery-prices {courier_fee, courier_per_km, free_from, uzpost_first_kg(_far),
    uzpost_next_kg(_far), regions: {kalit: birinchi kg}} — doimiy narxlar (egasi, 2026-12-11). Darhol amalda
    (bot, sayt, qo'lda buyurtma, AI). O'zgarish hamma adminlarga qisqa xabar bo'lib boradi."""
    import delivery_prices
    before = delivery_prices.for_client()
    try:
        out = await delivery_prices.save(await _body(request))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    changes = delivery_prices.diff_text(before, delivery_prices.for_client())
    if changes:
        bot = request.app.get("bot")
        for admin_id in dict.fromkeys(ADMIN_IDS):
            try:
                await bot.send_message(admin_id, "🚚 <b>Yetkazish narxlari o'zgartirildi</b> (admin panel)\n" + changes,
                                       parse_mode="HTML")
            except Exception:
                pass
    return _json({"ok": True, **out})


@require_auth
async def api_bi_lead_time(request: web.Request):
    """POST /admin/api/bi/lead-time {category, days} — kategoriya uchun yetkazib kelish muddati (bo'sh — o'chiradi)."""
    import decision_intel
    body = await _body(request)
    try:
        lt = await decision_intel.set_lead_time(body.get("category"), body.get("days"))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    __import__("forecast_cache").clear()
    __import__("forecast_report")._CACHE.clear()
    return _json({"ok": True, "lead_times": lt})


@require_auth
async def api_system_value(request: web.Request):
    """GET /admin/api/system-value — 💰 tizim foydasi (system_value.py): har raqam usuli va ishonchi bilan."""
    import system_value
    weeks = (await database.get_weekly_sales()).get("weeks") or []
    rep = await system_value.report(weeks)
    return _json({**rep, "text": system_value.text(rep)})


@require_auth
async def api_forecast_report_send(request: web.Request):
    """POST /admin/api/forecast/report-send — bugungi kunlik prognozni (forecast_report: bugun / 3 / 7 / 30 kun /
    3 oy) HOZIR har bir adminga yuboradi (egasi, 2026-12-11: «bugun prognozni adminlarga yubor»). 08:00 dagi
    rejali xabarga tegmaydi va hech narsa saqlamaydi — faqat qo'shimcha yuborish. Faqat ADMIN_IDS ga."""
    import forecast_report
    try:
        _, body = await forecast_report.make(store=False)
    except Exception:
        logging.getLogger(__name__).exception("forecast report on demand failed")
        return _json({"error": "Prognozni hisoblab bo'lmadi"}, status=500)
    sent = await forecast_report.send(request.app["bot"], list(dict.fromkeys(ADMIN_IDS)), body)
    return _json({"ok": True, "sent": sent})


_keto_gift_running: set[str] = set()


@require_auth
async def api_keto_gift(request: web.Request):
    """POST /admin/api/keto/gift {"segment": "risk", "amount": 5000, "campaign": "...", "send": false}
    — Keto gift to a 🧭 customer segment (owner, 2026-12-07: ketish xavfidagi mijozlarga 5000 Keto).
    Without "send": true nothing is written: the list (masked phones) and a sample message come back.
    With it, crediting + congratulation run in the background; each customer gets it once per campaign."""
    import keto_gift
    body = await _body(request)
    segment = str(body.get("segment") or "risk")
    if segment not in keto_gift.SEGMENTS:
        return _json({"error": "segment: " + ", ".join(keto_gift.SEGMENTS)}, status=400)
    try:
        amount = int(body.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if not 1 <= amount <= keto_gift.MAX_AMOUNT:
        return _json({"error": f"amount 1..{keto_gift.MAX_AMOUNT}"}, status=400)
    campaign = str(body.get("campaign") or "").strip()[:60] or f"{segment}_{amount}_{database.format_local_dt(__import__('datetime').datetime.utcnow(), '%Y-%m-%d')}"
    if body.get("send") is not True:
        r = await keto_gift.recipients(segment)
        rows = [{k: v for k, v in x.items() if k != "user_id"} for x in r["reachable"]]
        return _json({"preview": True, "campaign": campaign, "segment": segment, "segment_name": r["segment_name"],
                      "customers": r["customers"], "reachable": len(rows), "unreachable": len(r["unreachable"]),
                      "total_keto": amount * len(rows), "rows": rows, "unreachable_rows": r["unreachable"],
                      "sample": keto_gift.message("uz", rows[0]["name"] if rows else "", amount,
                                                  (rows[0]["balance"] if rows else 0) + amount)})
    try:   # nazorat guruhi ulushi (egasi 2026-12-12: ta'sir raqam bilan isbotlansin) — standart 20%, 0..50%
        holdout = max(0.0, min(0.5, float(body.get("holdout", 0.2))))
    except (TypeError, ValueError):
        holdout = 0.2
    if campaign in _keto_gift_running:
        return _json({"error": "Bu kampaniya hozir ishlayapti"}, status=409)
    _keto_gift_running.add(campaign)

    async def _run():
        try:
            await keto_gift.give(request.app["bot"], segment, amount, campaign, holdout)
        except Exception:
            logging.getLogger(__name__).exception("keto gift %s failed", campaign)
        finally:
            _keto_gift_running.discard(campaign)
    asyncio.get_running_loop().create_task(_run())
    return _json({"ok": True, "started": True, "campaign": campaign})


async def _body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


@require_auth
async def api_market_signal_status(request: web.Request):
    """POST /admin/api/market-signals/{id} {"status": "accepted"|"rejected"|"new"} — the admin
    confirms or rejects one external signal for the forecast (market_signals.py)."""
    __import__("forecast_cache").clear()
    import market_signals
    status = str((await _body(request)).get("status") or "")
    if status not in ("accepted", "rejected", "new"):
        return _json({"error": "Holat noto'g'ri"}, status=400)
    if not await market_signals.set_status(int(request.match_info["id"]), status):
        return _json({"error": "Signal topilmadi"}, status=404)
    return _json({"ok": True, "status": status})


@require_auth
async def api_bi_decision(request: web.Request):
    """POST /admin/api/bi/decision {rec_key, title, status: accepted|deferred|rejected|done, note?, expected?} —
    admin tavsiyaga qaror yozadi (🧭 Qarorlar). «Bajarildi» da oxirgi 28 kun bazasi saqlanadi, 28 kundan keyin natija."""
    __import__("forecast_cache").clear()
    import decision_intel
    b = await _body(request)
    key, title = str(b.get("rec_key") or "").strip(), str(b.get("title") or "").strip()
    if not key or not title:
        return _json({"error": "Tavsiya ko'rsatilmagan"}, status=400)
    exp = b.get("expected")
    try:
        exp = float(exp) if exp is not None else None
    except (TypeError, ValueError):
        exp = None
    try:
        return _json(await decision_intel.record_decision(key, title, str(b.get("status") or ""), str(b.get("note") or ""), exp))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)


@require_auth
async def api_bi_confirm(request: web.Request):
    """POST /admin/api/bi/confirm {key: "profile:<maydon>"|"kpi:<id>", status: approved|rejected|"", note?} —
    egasi biznes profili maydonini yoki KPI ni tasdiqlaydi / rad etadi."""
    __import__("forecast_cache").clear()
    import decision_intel
    b = await _body(request)
    key = str(b.get("key") or "")
    if not (key.startswith("profile:") or key.startswith("kpi:")):
        return _json({"error": "Kalit noto'g'ri"}, status=400)
    try:
        await decision_intel.set_confirm(key, str(b.get("status") or ""), str(b.get("note") or ""))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    return _json({"ok": True})


@require_auth
async def api_tg_account(request: web.Request):
    """GET /admin/api/tg-account — 📡 kanal qidirish uchun ulangan Telegram akkaunt holati (sirlar qaytmaydi)."""
    import tg_account
    return _json(await tg_account.status())


@require_auth
async def api_tg_account_start(request: web.Request):
    """POST /admin/api/tg-account/start {api_id, api_hash, phone} — Telegram kod yuboradi (o'sha akkaunt ilovasiga)."""
    import tg_account
    b = await _body(request)
    try:
        return _json(await tg_account.start_login(b.get("api_id"), str(b.get("api_hash") or ""), str(b.get("phone") or "")))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    except Exception as exc:
        logger.warning("tg account start failed: %s", exc)
        return _json({"error": f"Telegram javob bermadi: {type(exc).__name__}"}, status=502)


@require_auth
async def api_tg_account_code(request: web.Request):
    """POST /admin/api/tg-account/code {code, password?} — ulash; sessiya shifrlangan holda saqlanadi."""
    __import__("forecast_cache").clear()
    import tg_account
    b = await _body(request)
    try:
        return _json(await tg_account.finish_login(str(b.get("code") or ""), b.get("password") or None))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)


@require_auth
async def api_tg_account_logout(request: web.Request):
    """POST /admin/api/tg-account/logout — akkauntni uzadi va sessiyani o'chiradi."""
    __import__("forecast_cache").clear()
    import tg_account
    await tg_account.cancel_login()
    return _json({"ok": await tg_account.logout()})


@require_auth
async def api_channels_run(request: web.Request):
    """POST /admin/api/channels/run — kanal va raqobatchi qidiruvini hozir, fonda (channel_discovery.py)."""
    __import__("forecast_cache").clear()
    import channel_discovery
    started = channel_discovery.start_background()
    return _json({"ok": True, "started": started, "busy": not started})


@require_auth
async def api_channel_set(request: web.Request):
    """POST /admin/api/channels/{username} {"status": "active"|"rejected"} and/or {"competitor": true|false} —
    the admin's decision overrides the AI's."""
    __import__("forecast_cache").clear()
    import channel_discovery
    if not 4 <= len(request.match_info["username"]) <= 32:
        return _json({"error": "Kanal nomi noto'g'ri"}, status=400)
    b = await _body(request)
    status = b.get("status")
    competitor = b.get("competitor")
    if status not in (None, "active", "rejected") or competitor not in (None, True, False) or (status is None and competitor is None):
        return _json({"error": "Holat noto'g'ri"}, status=400)
    if not await channel_discovery.set_channel(request.match_info["username"], status, competitor):
        return _json({"error": "Kanal topilmadi"}, status=404)
    return _json({"ok": True})


@require_auth
async def api_market_signals_run(request: web.Request):
    """POST /admin/api/market-signals/run — fetch and score now, in the background."""
    __import__("forecast_cache").clear()
    import market_signals
    started = market_signals.start_background()
    return _json({"ok": True, "started": started, "busy": not started})


@require_auth
async def api_market_source_add(request: web.Request):
    """POST /admin/api/market-signals/sources {"kind": rss|telegram|google|youtube, "value": ...}."""
    __import__("forecast_cache").clear()
    import market_signals
    b = await _body(request)
    try:
        row = await market_signals.add_source(str(b.get("kind") or ""), str(b.get("value") or ""))
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    return _json({"ok": True, "source": row})


@require_auth
async def api_market_source_delete(request: web.Request):
    """POST /admin/api/market-signals/sources/{id}/delete — only admin-added sources."""
    __import__("forecast_cache").clear()
    import market_signals
    if not await market_signals.delete_source(int(request.match_info["id"])):
        return _json({"error": "Manba topilmadi"}, status=404)
    return _json({"ok": True})


@require_auth
async def api_district_fees(request: web.Request):
    """GET /admin/api/district-fees — kuryer narxi tumanlar bo'yicha (district_fees.py, owner 2026-12-12).
    POST {"district": "chilonzor", "fee": 30000} — bitta tuman; {"district": "*", "fee": N} — hammasi;
    {"reset": true} — boshlang'ich narxlar (30 000 / 35 000)."""
    import district_fees
    if request.method == "POST":
        body = await _body(request)
        if body.get("reset") is True:
            await district_fees.reset_all()
        else:
            key = str(body.get("district") or "")
            keys = list(district_fees.NAMES) if key == "*" else [key]
            if key != "*" and key not in district_fees.NAMES:
                return _json({"error": "district: " + ", ".join(district_fees.NAMES)}, status=400)
            fee = district_fees.parse_fee(str(body.get("fee", "")))
            if fee is None:
                return _json({"error": f"fee 0..{district_fees.MAX_FEE}"}, status=400)
            for k in keys:
                await district_fees.set_fee(k, fee)
    return _json({
        "fees": [{"district": k, "name": district_fees.name(k), "fee": district_fees.fee_of(k),
                  "default": district_fees.DEFAULT_FEES[k]} for k in district_fees.NAMES],
        "reason": district_fees.reason_text("uz"),
    })


@require_auth
async def api_order_gaps(request: web.Request):
    """GET /admin/api/order-gaps — read-only: chala buyurtmalar (owner, 2026-12-04) — open orders with a missing
    phone/address/payment/cheque/goods, cheques not sent, carts left without an order and AI chats in progress,
    one row per customer with exactly what is missing. See order_gaps.py."""
    import order_gaps
    return _json(await order_gaps.report())


@require_auth
async def api_portraits(request: web.Request):
    """GET /admin/api/portraits?q=&page=&filter=all|portrait|no_portrait|orders —
    «🧑‍🤝‍🧑 Mijozlar» (owner, 2026-11-16: "botning AI si bilan gaplashgan har
    bir foydalanuvchining mijoz portretini ko'rish"). Read-only; opted-out
    customers and staff are handled in portrait_web."""
    try:
        page = int(request.query.get("page") or 1)
    except ValueError:
        page = 1
    return _json(await portrait_web.list_page(
        request.query.get("q", ""), page, request.query.get("filter", "all")))


@require_auth
async def api_ai_dialogs(request: web.Request):
    """GET /admin/api/ai-dialogs?limit=&before_id= — the newest AI question/answer
    turns (bot, site, group), newest first, staff left out. Read-only; for
    reviewing and teaching the AI (owner, 2026-11-21)."""
    import ai_dialog
    import database
    try:
        limit = int(request.query.get("limit") or 100)
        before = int(request.query["before_id"]) if request.query.get("before_id") else None
    except ValueError:
        return _json({"error": "bad request"}, status=400)
    staff = list(set(ADMIN_IDS) | set(database.LEADERBOARD_EXCLUDED_USER_IDS))
    rows = await ai_dialog.review_page(limit, before, staff)
    return _json({"rows": rows, "next_before_id": rows[-1]["id"] if rows else None})


@require_auth
async def api_channel_comments(request: web.Request):
    """GET /admin/api/channel-comments — kanal postlari va izohlar soni;
    ?thread_id=N — shu postning hamma izohlari; ?days=N — oxirgi N kundagi
    hamma izohlar (2026-11-27, channel_comments.py). Faqat o'qiydi."""
    import channel_comments
    try:
        thread = int(request.query["thread_id"]) if request.query.get("thread_id") else None
        days = int(request.query["days"]) if request.query.get("days") else None
    except ValueError:
        return _json({"error": "bad request"}, status=400)
    if thread is None and days is None:
        return _json({"posts": await channel_comments.posts(50)})
    return _json({"comments": await channel_comments.comments(thread_id=thread, days=days)})


@require_auth
async def api_ai_totals(request: web.Request):
    """GET /admin/api/ai-totals — AI hamma joyda (bot, sayt, guruh, Direct, izohlar)
    boshidan beri nechta javob yozgani va nechta odamga. Faqat o'qiydi (ai_totals.py)."""
    import ai_totals
    import database
    staff = list(set(ADMIN_IDS) | set(database.LEADERBOARD_EXCLUDED_USER_IDS))
    return _json(await ai_totals.totals(staff))


@require_auth
async def api_ig_direct(request: web.Request):
    """GET /admin/api/ig-direct?days=7 — Instagram Direct: holatlar va javobsiz qolganlar. Faqat o'qiydi."""
    import ig_direct
    try:
        days = max(1, min(60, int(request.query.get("days") or 7)))
    except ValueError:
        return _json({"error": "days raqam bo'lsin"}, status=400)
    return _json(await ig_direct.open_report(days))


@require_auth
async def api_ig_direct_why(request: web.Request):
    """GET /admin/api/ig-direct/why?user=<instagram username>&ai=1 — bitta Direct suhbat nega javobsiz:
    qadamma-qadam (2026-12-08). Hech narsa yuborilmaydi; ai=1 da javob rejasi AI bilan tuziladi (sarf bor)."""
    import ig_direct
    user = (request.query.get("user") or "").strip().lstrip("@")
    if not user:
        return _json({"error": "user kerak"}, status=400)
    try:
        return _json(await ig_direct.diagnose(user, with_ai=request.query.get("ai") == "1"))
    except Exception as exc:
        logger.exception("ig direct diagnose failed")
        return _json({"error": f"{type(exc).__name__}: {exc}"[:500]})


@require_auth
async def api_ai_regression_start(request: web.Request):
    """POST /admin/api/ai-regression {"models": [...], "repeat": 1} — AI test to'plami (ai_regression.py),
    fonda. Mijozga hech narsa yuborilmaydi; OpenAI sarfi bor."""
    import ai_regression
    try:
        body = await request.json()
        models = [str(m) for m in (body.get("models") or ai_regression.MODELS)]
        repeat = int(body.get("repeat") or 1)
    except Exception:
        return _json({"error": "bad request"}, status=400)
    result = await ai_regression.start(models, repeat)
    return _json(result, status=400 if "error" in result else 200)


@require_auth
async def api_ai_regression(request: web.Request):
    """GET /admin/api/ai-regression?id= — oxirgi (yoki shu) sinov natijasi. Faqat o'qiydi."""
    import ai_regression
    try:
        run_id = int(request.query["id"]) if request.query.get("id") else None
    except ValueError:
        return _json({"error": "id raqam bo'lsin"}, status=400)
    return _json(await ai_regression.latest(run_id))


@require_auth
async def api_ai_usage(request: web.Request):
    """GET /admin/api/ai-usage?days=7 — AI sarfi kun va model (vazifa) bo'yicha. Faqat o'qiydi."""
    try:
        days = int(request.query.get("days") or 7)
    except ValueError:
        return _json({"error": "days raqam bo'lsin"}, status=400)
    import ai_provider
    # Kesh holati (2026-12-06): 24 soatlik saqlash API tomonidan qabul qilindimi.
    return _json({"rows": await database.get_ai_usage_days(days),
                  "cache_retention": ai_provider.CACHE_RETENTION if ai_provider._retention_ok else "default"})


@require_auth
async def api_portrait_card(request: web.Request):
    """GET /admin/api/portraits/{user_id} — one customer's full card."""
    found = await portrait_web.card(int(request.match_info["user_id"]))
    if found is None:
        return _json({"error": "mijoz topilmadi"}, status=404)
    return _json(found)


@require_auth
async def api_feedback(request: web.Request):
    """GET /admin/api/feedback — read-only: product reviews, site ratings and
    NPS answers (database.get_feedback_overview)."""
    return _json(await database.get_feedback_overview())


@require_auth
async def api_feedback_coverage(request: web.Request):
    """GET /admin/api/feedback-coverage — read-only: which customer fed back on
    which bought product, the quotes posted / waiting, and the best product to
    ask about next (feedback_coverage.py, owner 2026-12-05)."""
    import feedback_coverage
    return _json(await feedback_coverage.report())


@require_auth
async def api_fikr_blast(request: web.Request):
    """GET /admin/api/fikr-blast — read-only: who was asked about which product
    and what they answered (fikr_blast.py, owner 2026-12-05)."""
    import fikr_blast
    return _json({"asks": await fikr_blast.report()})


@require_auth
async def api_product_of_day_next(request: web.Request):
    """GET /admin/api/product-of-day/next — read-only: which product the next
    «Kun mahsuloti» would be if it were picked now (product_of_day.pick_product)."""
    import product_of_day
    import qish_mahsulot
    product, cycle = await product_of_day.pick_product()
    if not product:
        return _json({"product": None})
    return _json({"product": {"id": product["id"], "name": product.get("name"), "price": product.get("price")},
                  "cycle": cycle, "winter_line": qish_mahsulot.line(product, "uz"),
                  "send_hour": product_of_day.SEND_HOUR})


@require_auth
async def api_site_analytics(request: web.Request):
    """GET /admin/api/site-analytics?period=today|7d|30d|90d — read-only:
    how the Mini App is used (database.get_site_analytics)."""
    return _json(await database.get_site_analytics(request.query.get("period", "7d")))


@require_auth
async def api_site_user(request: web.Request):
    """GET /admin/api/site-analytics/user/{id}?period=… — one buyer's Mini App
    profile (database.get_site_user)."""
    return _json(await database.get_site_user(int(request.match_info["user_id"]),
                                              request.query.get("period", "90d")))


@require_auth
async def api_shop_links(request: web.Request):
    """GET /admin/api/shop-links?period=7|30|all — read-only: the tracked
    shop links (t.me/<bot>/shop?startapp=<kod>, shop_links.py) with who
    opened them, joined, stayed outside and bought — the same numbers as the
    bot's /sayt_havolalar (owner, 2026-11-08: "statistikani shu yerda ayt")."""
    import shop_links
    from datetime import datetime, timedelta
    period = request.query.get("period", "30")
    _, days = shop_links.PERIODS.get(period, shop_links.PERIODS["30"])
    since = datetime.utcnow() - timedelta(days=days) if days else None
    rows = await shop_links.stats(since)
    for r in rows:
        r["link"] = shop_links.link(r["code"])
        r["bot_link"] = shop_links.bot_link(r["code"])
    return _json({"period": period if period in shop_links.PERIODS else "30", "links": rows})


def _dashboard_period(request: web.Request) -> str | dict:
    """The dashboard's period switch: today / 7d / 30d / all, or two dates."""
    period = request.query.get("period", "30d")
    if period == "custom":
        return {"start": request.query.get("start"), "end": request.query.get("end")}
    return period if period in ("today", "7d", "30d", "all") else "30d"


def _period_label(period: str | dict) -> str:
    if isinstance(period, dict):
        def _d(v):
            parts = str(v or "").split("-")
            return ".".join(reversed(parts)) if len(parts) == 3 else str(v or "")
        return f"{_d(period.get('start'))} – {_d(period.get('end'))}"
    return {"today": "Bugun", "7d": "Oxirgi 7 kun", "30d": "Oxirgi 30 kun",
            "all": "Butun davr"}.get(period, period)


@require_auth
async def api_kpi_detail(request: web.Request):
    """KPI kartochkasi bosilganda — ichki tafsilot (kpi_detail.py), dashboard davri bilan."""
    import kpi_detail
    kpi = (request.query.get("kpi") or "").strip()
    period = _dashboard_period(request)
    data = await kpi_detail.detail(kpi, period)
    data["period_label"] = _period_label(period)
    return _json(data)


@require_auth
async def api_demand(request: web.Request):
    """🧭 Talab — dashboard tepasidagi bo'lim (demand.py): nimani so'rashdi,
    qaysi mavzularda, saytda nima topilmadi; dashboard davri bilan bir oyna."""
    import demand
    period = _dashboard_period(request)
    stats = await demand.collect(period)
    stats["period_label"] = _period_label(period)
    return _json(stats)


@require_auth
async def api_demand_advice(request: web.Request):
    """AI takliflari — shu davr uchun 6 soat keshlanadi."""
    import demand
    period = _dashboard_period(request)
    stats = await demand.collect(period)
    return _json({"advice": await demand.advice(demand.period_key(period), stats)})


@require_auth
async def api_product_sales(request: web.Request):
    """«📦 Mahsulot savdosi» — every product and set sold in the dashboard's
    window: quantity, money, profit, stock pace (database.get_product_sales)."""
    return _json(await database.get_product_sales(_dashboard_period(request)))


@require_auth
async def api_product_sales_xlsx(request: web.Request):
    """The same table as an Excel file."""
    import reports
    period = _dashboard_period(request)
    data = await database.get_product_sales(period)
    buf, filename = reports.product_sales_excel(data, _period_label(period))
    return web.Response(
        body=buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@require_auth
async def api_dashboard(request: web.Request):
    """Aggregated snapshot for the visual dashboard tab (2026-08-12): KPIs for
    the selected period, a 6-month revenue/orders trend, best sellers, and a
    Keto-program snapshot. One call so the tab renders without a waterfall.

    `prev_stats` is the same snapshot for the window just before (2026-10-24)
    so every KPI can say ▲/▼ against it; `daily` is the per-day chart."""
    period_arg = _dashboard_period(request)
    prev = database.previous_period(period_arg)

    async def _prev_stats():
        return await database.get_admin_stats(prev) if prev else None

    (stats, monthly, top_products, keto, abc_analysis, b2b, regions_rows,
     prev_stats, daily) = await asyncio.gather(
        database.get_admin_stats(period_arg),
        database.get_monthly_breakdown(5),
        database.get_top_products(period_arg, limit=5),
        database.get_keto_program_stats(),
        database.get_abc_analysis(period_arg),
        database.get_b2b_orders(period_arg),
        database.get_orders_by_region(period_arg),
        _prev_stats(),
        database.get_daily_sales(period_arg),
    )
    return _json({
        "stats": stats,
        "prev_stats": prev_stats,
        "daily": daily,
        "monthly": monthly,
        "top_products": top_products,
        # Where the orders come from, and what each place actually buys —
        # see database.get_orders_by_region.
        "regions": regions_rows,
        "keto": keto,
        "abc_analysis": abc_analysis,
        "b2b_sales": [_b2b_sale_json(o) for o in b2b],
    })


# ───────────────────── Keto-as-discount at checkout ──────────────────────────

@require_auth
async def api_keto_status(request: web.Request):
    """Redemption on/off + every user with any Keto, highest first — so the
    owner can see who holds what without asking (2026-07-30, built dormant:
    `redemption_enabled` defaults FALSE, see gamification.is_redemption_enabled)."""
    state = await database.get_gamification_state()
    balances = await database.get_keto_balances_list()
    return _json({
        "redemption_enabled": bool(state.get("redemption_enabled")),
        "gamification_enabled": bool(state.get("enabled")),
        "balances": balances,
    })


@require_auth
async def api_keto_redemption_toggle(request: web.Request):
    try:
        b = await request.json()
        enabled = bool(b.get("enabled"))
    except Exception:
        return _json({"error": "bad request"}, status=400)
    await database.set_redemption_enabled(enabled)
    return _json({"ok": True, "enabled": enabled})


# ────────────────────────── Reklama (Meta Ads) ───────────────────────────────
# The same numbers /reklama, /reklama_holat and /leads already answer in
# Telegram, readable in the browser. meta_ads is imported inside the handlers
# on purpose: the panel — and every other tab — must keep working even if the
# Graph integration is missing, misconfigured or down.

ADS_CACHE_TTL = 45          # seconds. Meta's own insights lag minutes anyway,
                            # so this only spares the API the period-switch
                            # clicking; it never shows meaningfully older data.
_ads_cache: dict[str, tuple[float, dict]] = {}


def _ads_cached(key: str):
    hit = _ads_cache.get(key)
    if hit and time.time() - hit[0] < ADS_CACHE_TTL:
        return hit[1]
    return None


def _ads_store(key: str, payload: dict) -> dict:
    _ads_cache[key] = (time.time(), payload)
    return payload


def _f(v):
    """Graph sends every metric as a string; JSON should carry numbers."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _insight_row(meta_ads, row: dict, name_key: str | None = None) -> dict:
    """One insights row -> flat JSON. Lead extraction stays in meta_ads
    (_leads_from knows the three action_type spellings Meta uses) so the
    browser and the bot can never disagree about what counts as a lead."""
    leads, cpl = meta_ads._leads_from(row)
    return {
        "name": (row.get(name_key) or "—") if name_key else None,
        "spend": _f(row.get("spend")) or 0.0,
        "impressions": _f(row.get("impressions")) or 0.0,
        "reach": _f(row.get("reach")),
        "frequency": _f(row.get("frequency")),
        "clicks": _f(row.get("inline_link_clicks")) or _f(row.get("clicks")) or 0.0,
        "ctr": _f(row.get("ctr")),
        "cpm": _f(row.get("cpm")),
        "cpc": _f(row.get("cpc")),
        "leads": leads,
        "cost_per_lead": cpl,
    }


def _by_spend(rows: list) -> list:
    return sorted(rows, key=lambda r: r.get("spend") or 0.0, reverse=True)


def _cents(v):
    """balance / amount_spent / spend_cap arrive in the currency's minor unit."""
    f = _f(v)
    return None if f is None else f / 100


@require_auth
async def api_ads_campaigns(request: web.Request):
    """GET /admin/api/ads/campaigns?period=… — every Meta campaign next to the
    bot's own START / shop count (ad_campaigns.collect). Fresh from Meta and the
    database on every call — no cache (owner, 2026-11-08: "har safar kirganda
    up to date raqamlar chiqishi kerak"). A Graph failure comes back as 200
    with `error`, like /admin/api/ads."""
    import ad_campaigns
    import meta_ads
    period = request.query.get("period", "today")
    if period not in meta_ads.PRESETS:
        period = "today"
    if not meta_ads.is_enabled():
        await meta_ads.load_token()
    if not meta_ads.is_enabled():
        return _json({"enabled": False, "period": period})
    try:
        data = await ad_campaigns.collect(period)
    except Exception as exc:
        logger.warning("Campaign report for the admin site failed", exc_info=True)
        return _json({"enabled": True, "period": period, "error": str(exc)})
    return _json(dict(data, enabled=True, first=data["first"].isoformat(), last=data["last"].isoformat()))


@require_auth
async def api_ads(request: web.Request):
    """KPIs plus per-ad and per-campaign breakdown for the Reklama tab.

    Never raises to the browser: a Graph failure comes back as HTTP 200 with an
    `error` string so the tab renders a red card instead of a blank screen. The
    three insight calls run with return_exceptions=True — a breakdown level the
    token may not read must not blank out the account totals."""
    try:
        import meta_ads
    except Exception:
        logger.exception("meta_ads import failed")
        return _json({"enabled": False})

    period = request.query.get("period", "today")
    if period not in meta_ads.PRESETS:
        period = "today"
    label = meta_ads.PRESETS[period][0]

    if not meta_ads.is_enabled():
        return _json({"enabled": False, "period": period, "label": label})

    # Lead counters come from our own Postgres, so they stay live — only the
    # Graph half of the payload is cached.
    leads = await database.get_meta_leads_summary()

    cached = _ads_cached("ads:" + period)
    if cached is not None:
        return _json({**cached, "leads": leads})

    base = {"enabled": True, "period": period, "label": label}
    try:
        async with aiohttp.ClientSession() as session:
            account_res, ad_res, camp_res = await asyncio.gather(
                meta_ads.fetch_insights(session, period, "account"),
                meta_ads.fetch_insights(session, period, "ad"),
                meta_ads.fetch_insights(session, period, "campaign"),
                return_exceptions=True,
            )
    except Exception:
        logger.exception("Ads insights request failed")
        return _json({**base, "error": "Meta bilan bog'lanib bo'lmadi", "leads": leads})

    if isinstance(account_res, meta_ads.GraphError):
        return _json({**base, "error": str(account_res), "leads": leads})
    if isinstance(account_res, BaseException):
        logger.error("Ads account insights failed", exc_info=account_res)
        return _json({**base, "error": "Meta bilan bog'lanib bo'lmadi", "leads": leads})

    ad_rows = ad_res if isinstance(ad_res, list) else []
    camp_rows = camp_res if isinstance(camp_res, list) else []

    payload = {
        **base,
        "account": _insight_row(meta_ads, account_res[0]) if account_res else None,
        "ads": _by_spend([_insight_row(meta_ads, r, "ad_name") for r in ad_rows]),
        "campaigns": _by_spend([_insight_row(meta_ads, r, "campaign_name") for r in camp_rows]),
    }
    _ads_store("ads:" + period, payload)
    return _json({**payload, "leads": leads})


@require_auth
async def api_ads_status(request: web.Request):
    """Diagnostic view: why delivery stopped. account_status is resolved against
    meta_ads.ACCOUNT_STATUS here rather than in the browser, so the Telegram
    report and the panel always word it the same way."""
    try:
        import meta_ads
    except Exception:
        logger.exception("meta_ads import failed")
        return _json({"enabled": False})

    if not meta_ads.is_enabled():
        return _json({"enabled": False})

    cached = _ads_cached("status")
    if cached is not None:
        return _json(cached)

    try:
        async with aiohttp.ClientSession() as session:
            account_res, ads_res = await asyncio.gather(
                meta_ads.fetch_account(session),
                meta_ads.fetch_ads_status(session),
                return_exceptions=True,
            )
    except Exception:
        logger.exception("Ads status request failed")
        return _json({"enabled": True, "error": "Meta bilan bog'lanib bo'lmadi"})

    if isinstance(account_res, meta_ads.GraphError):
        return _json({"enabled": True, "error": str(account_res)})
    if isinstance(account_res, BaseException):
        logger.error("Ad account status failed", exc_info=account_res)
        return _json({"enabled": True, "error": "Meta bilan bog'lanib bo'lmadi"})

    code = account_res.get("account_status")
    emoji, status_label = meta_ads.ACCOUNT_STATUS.get(code, ("❔", "Noma'lum (%s)" % code))
    account = {
        "name": account_res.get("name"),
        "status_code": code,
        "status_emoji": emoji,
        "status_label": status_label,
        "disable_reason": account_res.get("disable_reason"),
        "currency": account_res.get("currency") or "USD",
        "balance": _cents(account_res.get("balance")),
        "amount_spent": _cents(account_res.get("amount_spent")),
        "spend_cap": _cents(account_res.get("spend_cap")),
    }

    ads = []
    for a in (ads_res if isinstance(ads_res, list) else []):
        ads.append({
            "name": a.get("name") or "—",
            "effective_status": a.get("effective_status") or "?",
            "configured_status": a.get("configured_status"),
            "issues": [
                (i.get("error_summary") or i.get("error_message") or "").strip()
                for i in (a.get("issues_info") or [])
                if (i.get("error_summary") or i.get("error_message"))
            ],
        })

    return _json(_ads_store("status", {"enabled": True, "account": account, "ads": ads}))


def _lead_json(row: dict) -> dict:
    """`raw` is the whole Graph payload — kept in Postgres for forensics, never
    shipped to the browser."""
    out = {k: v for k, v in row.items() if k != "raw"}
    for k in ("created_time", "received_at", "handled_at"):
        if out.get(k) is not None:
            out[k] = out[k].isoformat()
    return out


@require_auth
async def api_ads_leads(request: web.Request):
    try:
        limit = int(request.query.get("limit", "50"))
    except ValueError:
        limit = 50
    limit = max(1, min(limit, 200))
    rows, total = await asyncio.gather(
        database.get_recent_meta_leads(limit),
        database.count_meta_leads(),
    )
    return _json({"leads": [_lead_json(r) for r in rows], "total": total})


@require_auth
async def api_ads_lead_handled(request: web.Request):
    """Claim a lead from the browser exactly like the "✅ Bog'landim" button in
    Telegram does. ok=false means another admin got there first — the UPDATE's
    WHERE handled_by IS NULL settles that race in Postgres, not here."""
    lead_id = request.match_info["lead_id"]
    ok = await database.mark_meta_lead_handled(lead_id, WEB_SELLER_ID)
    return _json({"ok": bool(ok), "handled_by": WEB_SELLER_ID if ok else None})


# ───────────────────────────── blogerlar ────────────────────────────────────
# Influencer partner programme — see bloggers.py for the rules. The panel is
# the only place a blogger is created: everything downstream (their link, the
# cashback, their own in-bot cabinet) keys off the row written here.

def _blogger_json(b: dict) -> dict:
    import bloggers
    return {
        "id": b["id"],
        "name": b["name"],
        "code": b["code"],
        "link": bloggers.link(b["code"]),
        "user_id": b.get("user_id"),
        "tg_name": b.get("tg_name"),
        "tg_username": b.get("tg_username"),
        "contact": b.get("contact"),
        "note": b.get("note"),
        "percent": float(b.get("percent") or 0),
        "max_orders": int(b.get("max_orders") or 0),
        "active": bool(b.get("active")),
        "created_at": b.get("created_at"),
        "referred_count": int(b.get("referred_count") or 0),
        "orders_count": int(b.get("orders_count") or 0),
        "revenue": float(b.get("revenue") or 0),
        "earned": int(b.get("earned") or 0),
        "pending": int(b.get("pending") or 0),
        "balance": int(b.get("balance") or 0),
    }


def _parse_tg_id(raw):
    """'' / None -> None (no Telegram id yet), '@name' -> error. Bloggers are
    often registered before they've ever opened the bot, so blank is a valid
    answer here — but a half-typed id must not silently become None."""
    if raw in (None, "", "-"):
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        raise ValueError("Telegram ID faqat raqamlardan iborat bo'lishi kerak (masalan: 123456789)")
    if value <= 0:
        raise ValueError("Telegram ID noto'g'ri")
    return value


def _parse_percent(raw, default=None):
    if raw in (None, ""):
        if default is None:
            raise ValueError("foiz kiritilmagan")
        return default
    try:
        value = float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("foiz noto'g'ri kiritilgan")
    if not 0 < value <= 100:
        raise ValueError("foiz 0 dan katta va 100 dan kichik bo'lishi kerak")
    return value


def _parse_max_orders(raw, default=None):
    if raw in (None, ""):
        if default is None:
            raise ValueError("buyurtmalar soni kiritilmagan")
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError("buyurtmalar soni butun son bo'lishi kerak")
    if value <= 0:
        raise ValueError("buyurtmalar soni musbat bo'lishi kerak")
    return value


@require_auth
async def api_bloggers_list(request: web.Request):
    rows = await database.get_bloggers_with_stats()
    return _json({"bloggers": [_blogger_json(b) for b in rows]})


@require_auth
async def api_bloggers_create(request: web.Request):
    import bloggers

    b = await request.json()
    name = _clean_str(b.get("name"), 120)
    if not name:
        return _json({"error": "bloger ismi kiritilmagan"}, status=400)

    # The link carries the blogger's own name: the code defaults to a slug of
    # it ("Aziza Blog" -> aziza_blog -> t.me/<bot>?start=aziza_blog). A clash
    # on an auto-derived code just gets a number appended ("aziza2"); a code
    # the admin typed out themselves is refused instead, so nobody hands a
    # blogger a link that quietly isn't the one they asked for.
    raw_code = _clean_str(b.get("code"), 48)
    if raw_code:
        code = bloggers.normalize_code(raw_code)
        if not code:
            return _json(
                {"error": "havola nomi faqat lotin harflari, raqam va _ dan iborat bo'lsin"}, status=400)
        if await database.get_blogger_by_code(code):
            return _json({"error": "bu havola nomi band, boshqasini tanlang"}, status=400)
    else:
        code = await bloggers.suggest_code(name)

    try:
        user_id = _parse_tg_id(b.get("user_id"))
        percent = _parse_percent(b.get("percent"), bloggers.DEFAULT_PERCENT)
        max_orders = _parse_max_orders(b.get("max_orders"), bloggers.DEFAULT_MAX_ORDERS)
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)

    if user_id is not None and await database.get_blogger_by_user_id(user_id):
        return _json({"error": "bu Telegram ID boshqa blogerga biriktirilgan"}, status=400)

    blogger_id = await database.create_blogger(
        name=name, code=code, user_id=user_id,
        contact=_clean_str(b.get("contact"), 120),
        note=_clean_str(b.get("note"), 500),
        percent=percent, max_orders=max_orders,
    )
    blogger = await database.get_blogger(blogger_id)
    if user_id:
        asyncio.create_task(_blogger_welcome(request.app["bot"], blogger))
    return _json({"ok": True, "id": blogger_id, "code": code,
                              "link": bloggers.link(code)})


@require_auth
async def api_bloggers_update(request: web.Request):
    import bloggers

    blogger_id = int(request.match_info["id"])
    existing = await database.get_blogger(blogger_id)
    if existing is None:
        return _json({"error": "bloger topilmadi"}, status=404)
    b = await request.json()

    fields = {}
    if "name" in b:
        name = _clean_str(b.get("name"), 120)
        if not name:
            return _json({"error": "bloger ismi kiritilmagan"}, status=400)
        fields["name"] = name
    if "code" in b:
        code = bloggers.normalize_code(_clean_str(b.get("code"), 48) or "")
        if not code:
            return _json(
                {"error": "havola nomi faqat lotin harflari, raqam va _ dan iborat bo'lsin"}, status=400)
        if code.lower() != (existing["code"] or "").lower():
            clash = await database.get_blogger_by_code(code)
            if clash and clash["id"] != blogger_id:
                return _json({"error": "bu havola nomi band, boshqasini tanlang"}, status=400)
        fields["code"] = code
    for key, limit in (("contact", 120), ("note", 500)):
        if key in b:
            fields[key] = _clean_str(b.get(key), limit)
    try:
        if "percent" in b:
            fields["percent"] = _parse_percent(b.get("percent"))
        if "max_orders" in b:
            fields["max_orders"] = _parse_max_orders(b.get("max_orders"))
        if "user_id" in b:
            user_id = _parse_tg_id(b.get("user_id"))
            if user_id is not None and user_id != existing.get("user_id"):
                clash = await database.get_blogger_by_user_id(user_id)
                if clash and clash["id"] != blogger_id:
                    return _json({"error": "bu Telegram ID boshqa blogerga biriktirilgan"}, status=400)
            fields["user_id"] = user_id
    except ValueError as exc:
        return _json({"error": str(exc)}, status=400)
    if "active" in b:
        fields["active"] = bool(b.get("active"))

    if fields:
        await database.update_blogger(blogger_id, **fields)

    # A Telegram id that was just filled in turns a "banked" blogger into a
    # payable one: greet them and settle everything they earned while we
    # didn't know who they were (see bloggers.settle_pending).
    new_user_id = fields.get("user_id")
    if new_user_id and new_user_id != existing.get("user_id"):
        blogger = await database.get_blogger(blogger_id)
        asyncio.create_task(_blogger_welcome(request.app["bot"], blogger))
    return _json({"ok": True})


async def _blogger_welcome(bot, blogger: dict) -> None:
    """Greeting + settle-up, in the background: both hit Telegram, which has
    no business holding the admin's save request open."""
    import bloggers
    try:
        await bloggers.notify_registered(blogger, bot)
        settled = await bloggers.settle_pending(blogger, bot)
        if settled:
            logger.info("Blogger %s settled %s so'm on registration", blogger["id"], settled)
    except Exception:
        logger.exception("Blogger welcome failed for %s", blogger.get("id"))


@require_auth
async def api_bloggers_delete(request: web.Request):
    """Full delete — their referral links and earning history go with them.
    Cashback already paid stays in the person's Keto balance."""
    await database.delete_blogger(int(request.match_info["id"]))
    return _json({"ok": True})


@require_auth
async def api_bloggers_detail(request: web.Request):
    """Everything behind one blogger: who they brought in, every order those
    people placed, and what each one paid the blogger."""
    import bloggers

    blogger_id = int(request.match_info["id"])
    blogger = await database.get_blogger(blogger_id)
    if blogger is None:
        return _json({"error": "bloger topilmadi"}, status=404)

    buyers = await database.get_blogger_referred_buyers(blogger_id)
    orders = await database.get_blogger_orders(blogger_id, limit=300)
    summary = await database.get_blogger_summary(blogger_id)
    return _json({
        "blogger": {**blogger, "link": bloggers.link(blogger["code"])},
        "summary": summary,
        "buyers": [dict(x) for x in buyers],
        "orders": [dict(x) for x in orders],
    })


@require_auth
async def api_bloggers_suggest(request: web.Request):
    """Live "this is what the link will look like" for the create form."""
    import bloggers
    name = request.query.get("name", "")
    code = await bloggers.suggest_code(name) if name.strip() else ""
    return _json({"code": code, "link": bloggers.link(code) if code else ""})


# ─────────────────────────── image upload / serve ───────────────────────────

@require_auth
async def api_upload(request: web.Request):
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "file":
        return _json({"error": "send multipart field named 'file'"}, status=400)

    content_type = (field.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        return _json({"error": f"unsupported image type: {content_type or 'unknown'} (jpeg/png/webp only)"}, status=400)

    data = bytearray()
    while True:
        chunk = await field.read_chunk(64 * 1024)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > MAX_UPLOAD_BYTES:
            return _json({"error": "image too large (max 5 MB)"}, status=413)

    if not data:
        return _json({"error": "empty file"}, status=400)

    image_id = await database.save_web_image(bytes(data), content_type)
    return _json({"ok": True, "url": f"/img/{image_id}"})


# ─────────────────────── 📲 push + 📦 ilova versiyasi ───────────────────────
# push.py / app_release.py. The owner sends pushes and uploads a new APK
# from the panel; nothing here needs a new APK.

_push_tasks: set = set()


@require_auth
async def api_push_state(request: web.Request):
    import app_release
    import push
    data = await push.stats()
    rel = await app_release.latest()
    data["release"] = ({k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in rel.items()}
                       if rel else None)
    return _json(data)


@require_auth
async def api_push_key(request: web.Request):
    """The Firebase service-account JSON (file upload or raw body)."""
    import push
    if (request.content_type or "").startswith("multipart/"):
        reader = await request.multipart()
        field = await reader.next()
        raw = (await field.read(decode=False)).decode("utf-8", "replace") if field else ""
    else:
        raw = await request.text()
    try:
        info = await push.save_service_account(raw)
    except ValueError as e:
        return _json({"error": f"Kalit qabul qilinmadi: {e}"}, status=400)
    return _json({"ok": True, **info})


def _push_texts(body: dict):
    import push
    title = {k: str(body.get(f"title_{k}") or "").strip() for k in ("uz", "ru")}
    text = {k: str(body.get(f"body_{k}") or "").strip() for k in ("uz", "ru")}
    if not (title["uz"] or title["ru"]):
        raise ValueError("Sarlavha yozing")
    return push.Texts({k: v for k, v in title.items() if v}, {k: v for k, v in text.items() if v})


@require_auth
async def api_push_send(request: web.Request):
    """{kind, title_uz, body_uz, title_ru, body_ru, url, image, audience: test|all}.
    «test» goes to the admins' own phones and waits; «all» runs in the
    background and shows up in the log."""
    import asyncio as _asyncio
    import push
    body = await request.json()
    try:
        texts = _push_texts(body)
    except ValueError as e:
        return _json({"error": str(e)}, status=400)
    kind = str(body.get("kind") or push.DEFAULT_KIND)
    if kind not in push.CATEGORIES:
        return _json({"error": "noma'lum tur"}, status=400)
    if not await push.configured():
        return _json({"error": "Firebase kaliti hali yuklanmagan"}, status=400)
    url, image = str(body.get("url") or ""), str(body.get("image") or "")
    if body.get("audience") == "all":
        users = sorted(await push.app_user_ids())
        task = _asyncio.create_task(push.broadcast(users, kind, texts, url, image,
                                                   audience=f"hammasi ({len(users)})", created_by="admin panel"))
        _push_tasks.add(task)
        task.add_done_callback(_push_tasks.discard)
        return _json({"ok": True, "queued": len(users)})
    result = await push.broadcast(list(ADMIN_IDS), kind, texts, url, image, audience="sinov (adminlar)",
                                  created_by="admin panel")
    return _json({"ok": True, "users": result["users"], "sent": result["sent"], "failed": result["failed"]})


@require_auth
async def api_push_product_template(request: web.Request):
    """A ready push for one product: «Yangi mahsulot: …», its picture, a tap
    opens its card."""
    product = await database.get_product(int(request.match_info["id"]))
    if not product:
        return _json({"error": "not found"}, status=404)
    price = f"{int(product.get('price') or 0):,}".replace(",", " ")
    image = product.get("image_url") or ""
    return _json({
        "kind": "yangi_mahsulot",
        "title_uz": f"🆕 Yangi mahsulot: {product['name']}",
        "body_uz": f"{price} so'm. Ko'rish uchun bosing.",
        "title_ru": f"🆕 Новинка: {product.get('name_ru') or product['name']}",
        "body_ru": f"{price} сум. Нажмите, чтобы посмотреть.",
        "url": f"/?product={product['id']}",
        "image": image if str(image).startswith("/img/") else "",
    })


@require_auth
async def api_app_release(request: web.Request):
    """Multipart: apk (file), version, build, notes_uz, notes_ru, min_build."""
    import app_release
    reader = await request.multipart()
    fields, data = {}, b""
    while True:
        field = await reader.next()
        if field is None:
            break
        if field.name == "apk":
            buf = bytearray()
            while True:
                chunk = await field.read_chunk(256 * 1024)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > app_release.MAX_APK:
                    return _json({"error": "APK juda katta"}, status=413)
            data = bytes(buf)
        else:
            fields[field.name] = (await field.text()).strip()
    try:
        build = int(fields.get("build") or 0)
        min_build = int(fields["min_build"]) if fields.get("min_build") else None
        info = await app_release.save(data, fields.get("version") or "", build, fields.get("notes_uz", ""),
                                      fields.get("notes_ru", ""), min_build, "admin panel")
    except ValueError as e:
        return _json({"error": str(e)}, status=400)
    return _json({"ok": True, **info})


async def serve_image(request: web.Request):
    """Public image endpoint — used by the admin panel now and available to the
    Mini App later (image_url on products/sets points here)."""
    try:
        image_id = int(request.match_info["id"])
    except ValueError:
        raise web.HTTPNotFound
    img = await database.get_web_image(image_id)
    if not img:
        raise web.HTTPNotFound
    return web.Response(
        body=img["data"], content_type=img["content_type"],
        headers={"Cache-Control": "public, max-age=86400"},  # images are immutable
    )


# ──────────────────── qayta sotuv + referal statistikasi ─────────────────────
# Bot paneli (retention_stats.py / referral_stats.py) bilan bir xil
# funksiyalarni chaqiradi — sayt va bot bir xil raqamni ko'rsatishi uchun.

def _retention_since(period: str):
    from datetime import datetime, timedelta
    days = {"30d": 30, "90d": 90, "365d": 365}.get(period)
    return datetime.utcnow() - timedelta(days=days) if days else None


@require_auth
async def api_retention(request: web.Request):
    """Qayta sotuv tabi uchun hamma narsa bitta chaqiruvda: umumiy manzara,
    qaytib kelgan mijozlar ro'yxati, ular nima olishi va referal kanallari."""
    period = request.query.get("period", "all")
    sort = request.query.get("sort", "revenue")
    if sort not in ("revenue", "orders", "recent"):
        sort = "revenue"
    since = _retention_since(period)

    summary, (customers, total), products, channels = await asyncio.gather(
        database.get_retention_summary(since),
        database.get_repeat_customers(since, limit=100, sort=sort, min_orders=1),
        database.get_repeat_top_products(since, limit=10),
        database.get_referral_channel_stats(since),
    )
    return _json({
        "summary": summary,
        "customers": customers,
        "total": total,
        "products": products,
        "channels": channels,
        "period": period,
        "sort": sort,
    })


@require_auth
async def api_retention_customer(request: web.Request):
    """Bitta mijozning savdo profili — jadvaldagi qatorni bosganda ochiladi."""
    user_id = int(request.match_info["user_id"])
    return _json({"profile": await database.get_customer_purchase_profile(user_id)})


# ─────────────────────────────── wiring ─────────────────────────────────────

# ───────────────────────────── courier board ─────────────────────────────────

# 🔑 Kuryer paneliga brauzerdan qaytish (egasi, 2026-12-17: "Yandex xaritadan ortga tugmasi botga
# chiqib ketyapti — kuryer paneliga qaytsin"). Telegram'dagi panel /nav sahifasini tashqi brauzerda
# ochadi; u yerda Telegram login yo'q. Shuning uchun panel o'z kuryeriga qisqa muddatli imzolangan
# kalit oladi va /nav dagi «⬅️ Kuryer paneliga qaytish» /kuryer?k=<kalit> ni ochadi. Kalit faqat
# kuryer doskasini ochadi (require_courier_auth), admin parolini bermaydi.
COURIER_LINK_TTL = 24 * 3600


def courier_link_token(uid: int, now: float | None = None) -> str:
    exp = int((now if now is not None else time.time()) + COURIER_LINK_TTL)
    payload = f"{int(uid)}.{exp}"
    sig = hmac.new(f"kuryer:{BOT_TOKEN}".encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{sig}"


def courier_link_uid(token: str, now: float | None = None) -> int | None:
    try:
        uid_s, exp_s, sig = str(token or "").split(".")
        uid, exp = int(uid_s), int(exp_s)
    except ValueError:
        return None
    good = hmac.new(f"kuryer:{BOT_TOKEN}".encode(), f"{uid}.{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(good, sig):
        return None
    if exp < (now if now is not None else time.time()):
        return None
    return uid


def require_courier_auth(handler):
    """Courier-board endpoints only: the admin password session OR a Telegram
    Mini App login (Authorization: tma <initData>) from an admin or a
    registered courier (owner request 2026-10-01 — the board opens as its own
    window from the bot, so couriers never get the admin password and never
    see the dashboard). Everything else in this file keeps require_auth.

    Sets request["courier_actor"] to the Telegram user id for a Mini App login,
    None for a password session."""
    async def wrapped(request: web.Request):
        if _authed(request):
            request["courier_actor"] = None
            return await handler(request)
        header = request.headers.get("Authorization", "")
        if header.startswith("kuryer "):
            uid = courier_link_uid(header[7:].strip())
            if uid is not None and (uid in ADMIN_IDS or uid in await database.get_courier_ids()):
                request["courier_actor"] = uid
                return await handler(request)
            return _json({"error": "unauthorized"}, status=401)
        if header.startswith("tma "):
            from webapp_server import _validate_init_data
            parsed = _validate_init_data(header[4:], BOT_TOKEN)
            user = (parsed or {}).get("user")
            uid = user.get("id") if isinstance(user, dict) else None
            if isinstance(uid, int) and not isinstance(uid, bool):
                if uid in ADMIN_IDS or uid in await database.get_courier_ids():
                    request["courier_actor"] = uid
                    return await handler(request)
                return _json({"error": "forbidden"}, status=403)
        return _json({"error": "unauthorized"}, status=401)
    return wrapped


async def terish_page(request: web.Request):
    """/terish — 🧺 terish paneli (picking.py): buyurtmalar mahsulot bo'yicha.
    Botdan Telegram oynasi bo'lib ochiladi (kuryer paneli kabi) yoki admin sessiyasi bilan.
    ?embed=1 — /admin «🧺 Terish» bo'limi va kuryer panelining ichidagi oyna: Telegram
    skripti yuklanmaydi (sahifa ota oynaning Telegram.WebApp'idan foydalanadi)."""
    import site_music
    html = (Path(__file__).parent / "webapp" / "terish.html").read_text(encoding="utf-8")
    html = html.replace("{{MUSIC_PLAYLIST}}", json.dumps(site_music.playlist("terish"), ensure_ascii=False)
                        .replace("</", "<\\/"))
    if request.query.get("embed") == "1":
        html = html.replace('<script src="https://telegram.org/js/telegram-web-app.js"></script>', "", 1)
    return web.Response(text=html, content_type="text/html",
                        headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


@require_courier_auth
async def api_picking(request: web.Request):
    """GET /admin/api/picking[?new=1] — qadoqlanadigan buyurtmalar mahsulot bo'yicha."""
    import picking
    data = await picking.load(include_new=request.query.get("new") == "1")
    data["marks"] = await picking.marks()
    return _json(data)


@require_courier_auth
async def api_picking_marks(request: web.Request):
    """Umumiy «terildi»/«qutiga solindi» belgilari — bir necha kishi birga terganda
    hamma telefon bir xil ko'radi. GET — hozirgi belgilar (panel 3 soniyada so'raydi);
    POST {kind: pick|pack, pairs: [{key, order_id}], on: bool} yoki {kind, clear: true}."""
    import picking
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = {}
        kind = body.get("kind")
        if kind not in picking.MARK_KINDS:
            return _json({"error": "kind: pick yoki pack"}, status=400)
        if body.get("clear"):
            await picking.clear_marks(kind)
        else:
            await picking.set_marks(kind, body.get("pairs") or [], bool(body.get("on")),
                                    request.get("courier_actor"))
    return _json({"marks": await picking.marks()})


async def kuryer_page(request: web.Request):
    """/kuryer — the same admin.html, booted in courier mode: only the Kanban
    board, no tabs, no dashboard, Telegram login instead of the password."""
    html_path = Path(__file__).parent / "webapp" / "admin.html"
    html = html_path.read_text(encoding="utf-8")
    inject = ('<script src="https://telegram.org/js/telegram-web-app.js"></script>\n'
              '<script>window.KURYER_MODE=true;</script>\n</head>')
    html = html.replace("</head>", inject, 1)
    import alphabet
    html = html.replace("{{NEW_ALPHABET}}", "1" if alphabet.is_on() else "0")
    return web.Response(
        text=html, content_type="text/html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@require_auth
async def api_courier_test_order(request: web.Request):
    """🧪 Test buyurtma from the admin site's Kuryer tab (sinov_buyurtma.py):
    {"action": "create"} puts one on the board (replacing an earlier one),
    {"action": "delete"} removes every test order. The admin password only —
    never the couriers' Telegram login."""
    import sinov_buyurtma
    try:
        body = await request.json()
    except Exception:
        body = {}
    if (body or {}).get("action") == "delete":
        return _json({"ok": True, "deleted": await sinov_buyurtma.delete_all()})
    buyer = await sinov_buyurtma.pick_buyer()
    if not buyer:
        return _json({"error": "Bot bazasida admin hisobi topilmadi"}, status=400)
    order_id, removed = await sinov_buyurtma.create(buyer)
    return _json({"ok": True, "id": order_id, "removed": removed})


async def nav_page(request: web.Request):
    """/nav?p=lat,lon~lat,lon — the courier panel's way into the Yandex apps
    on a phone (webapp/nav.html). Public: it holds no data of its own, only
    the coordinates already in its URL."""
    html_path = Path(__file__).parent / "webapp" / "nav.html"
    from config import BOT_USERNAME
    html = html_path.read_text(encoding="utf-8").replace("{{BOT_USERNAME}}", BOT_USERNAME or "ketoshopbot")
    return web.Response(
        text=html, content_type="text/html",
        headers={"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"},
    )


@require_courier_auth
async def api_courier_board(request: web.Request):
    """Whole Kanban board in one payload — see courier_board.board_snapshot.
    The tab polls this every few seconds so two admins watching the same board
    see each other's moves without a websocket."""
    try:
        hours = int(request.query.get("hours", courier_board.DELIVERED_WINDOW_HOURS))
    except ValueError:
        hours = courier_board.DELIVERED_WINDOW_HOURS
    hours = max(1, min(hours, 24 * 14))
    scope = "active" if request.query.get("scope") == "active" else "all"
    snapshot = await courier_board.board_snapshot(hours, scope)
    return _json(snapshot)


@require_courier_auth
async def api_courier_backlink(request: web.Request):
    """The way back from /nav: the admin site for a password session,
    /kuryer?k=<kalit> for a courier signed in through Telegram."""
    actor = request.get("courier_actor")
    if actor is None:
        return _json({"url": "/admin#courier"})
    return _json({"url": "/kuryer?k=" + courier_link_token(actor)})


def _km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def stop_info(card: dict) -> dict:
    """Kuryerga manzilda kerak bo'ladigani: raqam, ism, telefon, manzil, olinadigan summa."""
    method = card.get("payment_method") or "cash"
    card_wait = card.get("card_state")                  # 'unpaid' / 'cheque' — karta, hali tasdiqlanmagan
    cash = method == "cash" and card_wait is None
    return {"id": card["id"], "name": card.get("customer_name") or "—", "phone": card.get("phone"),
            "phone2": card.get("secondary_phone"), "address": card.get("address") or "",
            "note": card.get("address_note") or "", "status": card.get("status"),
            "collect": int(card.get("total") or 0) if cash else 0,
            "paid": method != "cash" and not card_wait, "card_wait": card_wait}


@require_courier_auth
async def api_courier_near(request: web.Request):
    """Kuryer panelidan joylashuv (har 30 s): manzilga yaqin bo'lsa — botdan kuryerga xabar
    (courier_near.py). Parol bilan kirgan admin sessiyasida Telegram id yo'q — xabar yo'q."""
    actor = request.get("courier_actor")
    bot = request.app.get("bot")
    try:
        body = await request.json()
        lat, lon = float(body.get("lat")), float(body.get("lon"))
    except Exception:
        return _json({"error": "lat/lon"}, status=400)
    if actor is None or bot is None:
        return _json({"sent": []})
    import courier_near
    return _json({"sent": await courier_near.check(bot, actor, lat, lon)})


@require_courier_auth
async def api_courier_stops(request: web.Request):
    """/nav sahifasi uchun (egasi, 2026-12-17: "kuryer manzilga keldi, lekin qaysi buyurtma, kim,
    telefoni — qidirib vaqt yo'qotyapti"): ?p=lat,lon~lat,lon — har nuqtaga eng yaqin faol
    buyurtma (150 m ichida). Faqat kuryer doskasi huquqi bilan."""
    pts = []
    for raw in (request.query.get("p") or "").split("~")[:12]:
        try:
            lat, lon = (float(x) for x in raw.split(","))
            pts.append((lat, lon))
        except ValueError:
            continue
    snap = await courier_board.board_snapshot(24, "active")
    cards = [c for col in snap.get("columns", []) for c in col.get("cards", [])
             if c.get("latitude") and c.get("longitude") and c.get("status") not in ("delivered", "cancelled")]
    stops = []
    for pt in pts:
        best = min(cards, key=lambda c: _km(pt, (c["latitude"], c["longitude"])), default=None)
        if best and _km(pt, (best["latitude"], best["longitude"])) <= 0.15:
            stops.append(stop_info(best))
        else:
            stops.append(None)
    return _json({"stops": stops})


@require_courier_auth
async def api_courier_order(request: web.Request):
    """One card by order number, whatever its status — the board's 🔎 search
    for an order that is not on the board (egasi, 2026-12-07)."""
    order_id = int(request.match_info["id"])
    rows = await database.get_courier_board_orders(order_id=order_id)
    if not rows:
        return _json({"error": f"#{order_id} topilmadi"}, status=404)
    return _json({"order": courier_board._card(rows[0])})


@require_courier_auth
async def api_courier_move(request: web.Request):
    """Move a card. Body: {status, from?, notify?}.

    `from` is the status the board was showing — when it no longer matches,
    the move is rejected as stale instead of silently overwriting whatever a
    second admin just did.
    """
    order_id = int(request.match_info["id"])
    try:
        body = await request.json()
    except Exception:
        body = {}
    target = str(body.get("status") or "").strip()
    expected = body.get("from") or None
    notify = body.get("notify", True) is not False

    result = await courier_board.move_order(
        order_id, target,
        expected_from=str(expected) if expected else None,
        notify=notify, bot=request.app.get("bot"),
    )
    if not result.get("ok"):
        return _json(result, status=409 if result.get("stale") else 400)
    return _json(result)


@require_courier_auth
async def api_courier_assign(request: web.Request):
    """Claim or release a card for a courier. Body: {courier_id} (null clears)."""
    order_id = int(request.match_info["id"])
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw = body.get("courier_id")
    courier_id = None
    if raw not in (None, "", "null"):
        try:
            courier_id = int(raw)
        except (TypeError, ValueError):
            return _json({"error": "noto'g'ri kuryer"}, status=400)
    assigned = await courier_board.assign_courier(order_id, courier_id)
    if not assigned:
        return _json({"error": "Olib ketish buyurtmasiga kuryer tayinlab bo'lmaydi"}, status=409)
    order = await database.get_order(order_id)
    return _json({"ok": True, "order": courier_board._card(order) if order else None})


@require_courier_auth
async def api_courier_couriers(request: web.Request):
    return _json({"couriers": await courier_board.courier_options()})


@require_courier_auth
async def api_courier_location(request: web.Request):
    """Send the buyer's Telegram pin for this order to the admins' chats, so
    it opens in a navigation app instead of only as a maps link in a browser."""
    order_id = int(request.match_info["id"])
    bot = request.app.get("bot")
    if bot is None:
        return _json({"error": "bot ulanmagan"}, status=503)
    # A courier in the Telegram window gets the pin in their own chat; the
    # password panel can't tell which admin pressed it, so all admins get it.
    actor = request.get("courier_actor")
    result = await courier_board.send_pin_to_telegram(
        order_id, bot, chat_ids=[actor] if actor else None)
    return _json(result, status=200 if result.get("ok") else 400)


def setup_admin_routes(app: web.Application):
    app.router.add_get("/admin", admin_page)
    app.router.add_get("/kuryer", kuryer_page)
    app.router.add_get("/terish", terish_page)
    app.router.add_get("/admin/api/picking", api_picking)
    app.router.add_get("/admin/api/picking/marks", api_picking_marks)
    app.router.add_post("/admin/api/picking/marks", api_picking_marks)
    app.router.add_get("/nav", nav_page)
    app.router.add_post("/admin/api/login", api_login)
    app.router.add_post("/admin/api/logout", api_logout)
    app.router.add_get("/admin/api/session", api_session)
    app.router.add_get("/admin/api/pickup", api_pickup_settings)
    app.router.add_post("/admin/api/pickup", api_pickup_settings_update)
    app.router.add_post("/admin/api/categories", api_categories_create)
    app.router.add_get("/admin/api/categories", api_categories_list)
    app.router.add_post("/admin/api/categories/{key}", api_categories_update)
    app.router.add_post("/admin/api/categories/{key}/delete", api_categories_delete)
    app.router.add_get("/admin/api/products", api_products_list)
    app.router.add_post("/admin/api/translit", api_translit)
    app.router.add_get("/admin/api/products/descriptions", api_descriptions_export)
    app.router.add_post("/admin/api/products/descriptions", api_descriptions_import)
    app.router.add_post("/admin/api/products/descriptions/autofill", api_descriptions_autofill)
    app.router.add_post("/admin/api/products", api_products_create)
    app.router.add_post("/admin/api/products/{id:\\d+}", api_products_update)
    app.router.add_post("/admin/api/products/{id:\\d+}/delete", api_products_delete)
    app.router.add_get("/admin/api/sets", api_sets_list)
    app.router.add_post("/admin/api/sets", api_sets_create)
    app.router.add_post("/admin/api/sets/{id:\\d+}", api_sets_update)
    app.router.add_post("/admin/api/sets/{id:\\d+}/delete", api_sets_delete)
    app.router.add_post("/admin/api/upload", api_upload)
    app.router.add_get("/admin/api/push", api_push_state)
    app.router.add_post("/admin/api/push/key", api_push_key)
    app.router.add_post("/admin/api/push/send", api_push_send)
    app.router.add_get(r"/admin/api/push/product/{id:\d+}", api_push_product_template)
    app.router.add_post("/admin/api/app/release", api_app_release)
    app.router.add_post("/admin/api/reco/on", api_reco_on)
    app.router.add_post("/admin/api/reco/now", api_reco_send_now)
    app.router.add_post("/admin/api/reco/backfill", api_reco_backfill)
    app.router.add_get("/admin/api/expenses", api_expenses_list)
    app.router.add_get("/admin/api/expenses/by-category", api_expense_totals)
    app.router.add_get("/admin/api/expense-categories", api_expense_categories)
    app.router.add_post("/admin/api/expense-categories", api_expense_category_add)
    app.router.add_post("/admin/api/expense-categories/{id:\\d+}", api_expense_category_rename)
    app.router.add_post("/admin/api/expense-categories/{id:\\d+}/delete", api_expense_category_delete)
    app.router.add_post("/admin/api/expenses", api_expenses_add)
    app.router.add_post("/admin/api/admin-message", api_admin_message)
    app.router.add_post("/admin/api/manual-order", api_manual_order)
    app.router.add_get("/admin/api/comments", api_comments)
    app.router.add_post("/admin/api/expenses/{id:\\d+}", api_expenses_update)
    app.router.add_post("/admin/api/expenses/{id:\\d+}/delete", api_expenses_delete)
    app.router.add_get("/admin/api/orders/{id:\\d+}/costs", api_order_line_costs)
    app.router.add_post("/admin/api/orders/{id:\\d+}/lines/{line:\\d+}/cost", api_order_line_cost_update)
    app.router.add_get("/admin/api/dashboard", api_dashboard)
    app.router.add_get("/admin/api/demand", api_demand)
    app.router.add_get("/admin/api/kpi-detail", api_kpi_detail)
    app.router.add_post("/admin/api/demand/advice", api_demand_advice)
    app.router.add_get("/admin/api/product-sales", api_product_sales)
    app.router.add_get("/admin/api/product-sales.xlsx", api_product_sales_xlsx)
    app.router.add_get("/admin/api/reviews", api_reviews)
    app.router.add_get("/admin/api/activity", api_activity)
    app.router.add_get("/admin/api/order-gaps", api_order_gaps)
    app.router.add_get("/admin/api/district-fees", api_district_fees)
    app.router.add_post("/admin/api/district-fees", api_district_fees)
    app.router.add_get("/admin/api/forecast-history", api_forecast_history)
    app.router.add_post("/admin/api/forecast/daily-run", api_forecast_daily_run)
    app.router.add_post("/admin/api/forecast/report-send", api_forecast_report_send)
    app.router.add_get("/admin/api/system-value", api_system_value)
    app.router.add_post("/admin/api/bi/lead-time", api_bi_lead_time)
    app.router.add_post("/admin/api/forecast/promo-plan", api_promo_plan_add)
    app.router.add_post("/admin/api/forecast/promo-plan/{id:\\d+}/delete", api_promo_plan_delete)
    app.router.add_post("/admin/api/forecast/promo-plan/{id:\\d+}", api_promo_plan_add)
    app.router.add_get("/admin/api/delivery-prices", api_delivery_prices_get)
    app.router.add_get("/admin/api/gift-settings", api_gift_settings_get)
    app.router.add_post("/admin/api/gift-settings", api_gift_settings_save)
    app.router.add_post("/admin/api/delivery-prices", api_delivery_prices_save)
    app.router.add_post("/admin/api/bi/decision", api_bi_decision)
    app.router.add_post("/admin/api/bi/confirm", api_bi_confirm)
    app.router.add_get("/admin/api/tg-account", api_tg_account)
    app.router.add_post("/admin/api/tg-account/start", api_tg_account_start)
    app.router.add_post("/admin/api/tg-account/code", api_tg_account_code)
    app.router.add_post("/admin/api/tg-account/logout", api_tg_account_logout)
    app.router.add_post("/admin/api/channels/run", api_channels_run)
    app.router.add_post(r"/admin/api/channels/{username:[A-Za-z0-9_]+}", api_channel_set)
    app.router.add_post("/admin/api/market-signals/run", api_market_signals_run)
    app.router.add_post("/admin/api/market-signals/sources", api_market_source_add)
    app.router.add_post(r"/admin/api/market-signals/sources/{id:\d+}/delete", api_market_source_delete)
    app.router.add_post(r"/admin/api/market-signals/{id:\d+}", api_market_signal_status)
    app.router.add_get("/admin/api/ad-reanswer", api_ad_reanswer)
    app.router.add_get("/admin/api/game-reminder", api_game_reminder)
    app.router.add_get("/admin/api/site-analytics", api_site_analytics)
    app.router.add_get("/admin/api/shop-links", api_shop_links)
    app.router.add_get("/admin/api/feedback", api_feedback)
    app.router.add_get("/admin/api/feedback-coverage", api_feedback_coverage)
    app.router.add_get("/admin/api/product-of-day/next", api_product_of_day_next)
    app.router.add_get("/admin/api/fikr-blast", api_fikr_blast)
    app.router.add_get("/admin/api/portraits", api_portraits)
    app.router.add_get("/admin/api/ai-dialogs", api_ai_dialogs)
    app.router.add_get("/admin/api/channel-comments", api_channel_comments)
    app.router.add_get("/admin/api/ai-totals", api_ai_totals)
    app.router.add_get("/admin/api/ai-usage", api_ai_usage)
    app.router.add_post("/admin/api/ai-regression", api_ai_regression_start)
    app.router.add_get("/admin/api/ai-regression", api_ai_regression)
    app.router.add_get("/admin/api/ig-direct", api_ig_direct)
    app.router.add_get("/admin/api/ig-direct/why", api_ig_direct_why)
    app.router.add_get("/admin/api/portraits/{user_id:\\d+}", api_portrait_card)
    app.router.add_get("/admin/api/site-analytics/user/{user_id:\\d+}", api_site_user)
    app.router.add_get("/admin/api/promos", api_promos_list)
    app.router.add_post("/admin/api/promos", api_promos_create)
    app.router.add_post("/admin/api/promos/{id:\\d+}", api_promos_update)
    app.router.add_post("/admin/api/promos/{id:\\d+}/delete", api_promos_delete)
    app.router.add_post("/admin/api/promos/{id:\\d+}/start", api_promos_start)
    app.router.add_post("/admin/api/promos/{id:\\d+}/stop", api_promos_stop)
    app.router.add_post("/admin/api/promos/{id:\\d+}/announce", api_promos_announce)
    app.router.add_get("/admin/api/keto/status", api_keto_status)
    app.router.add_post("/admin/api/keto/redemption", api_keto_redemption_toggle)
    app.router.add_post("/admin/api/keto/gift", api_keto_gift)
    app.router.add_get("/admin/api/ads", api_ads)
    app.router.add_get("/admin/api/ads/campaigns", api_ads_campaigns)
    app.router.add_get("/admin/api/ads/status", api_ads_status)
    app.router.add_get("/admin/api/ads/leads", api_ads_leads)
    app.router.add_post("/admin/api/ads/leads/{lead_id}/handled", api_ads_lead_handled)
    app.router.add_get("/admin/api/retention", api_retention)
    app.router.add_get("/admin/api/retention/customer/{user_id:\\d+}", api_retention_customer)
    app.router.add_get("/admin/api/bloggers", api_bloggers_list)
    app.router.add_post("/admin/api/bloggers", api_bloggers_create)
    app.router.add_get("/admin/api/bloggers/suggest", api_bloggers_suggest)
    app.router.add_post("/admin/api/bloggers/{id:[0-9]+}", api_bloggers_update)
    app.router.add_post("/admin/api/bloggers/{id:[0-9]+}/delete", api_bloggers_delete)
    app.router.add_get("/admin/api/bloggers/{id:[0-9]+}/detail", api_bloggers_detail)
    app.router.add_get("/admin/api/courier/board", api_courier_board)
    app.router.add_get("/admin/api/courier/backlink", api_courier_backlink)
    app.router.add_get("/admin/api/courier/stops", api_courier_stops)
    app.router.add_post("/admin/api/courier/near", api_courier_near)
    app.router.add_get("/admin/api/courier/couriers", api_courier_couriers)
    app.router.add_get("/admin/api/courier/orders/{id:\\d+}", api_courier_order)
    app.router.add_post("/admin/api/courier/orders/{id:\\d+}/move", api_courier_move)
    app.router.add_post("/admin/api/courier/orders/{id:\\d+}/courier", api_courier_assign)
    app.router.add_post("/admin/api/courier/orders/{id:\\d+}/location", api_courier_location)
    app.router.add_post("/admin/api/courier/test-order", api_courier_test_order)
    app.router.add_get("/img/{id:\\d+}", serve_image)
