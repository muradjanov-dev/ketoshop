"""🔔 Brauzer orqali telefonga bildirishnoma (Web Push) — egasi, 2026-12-18: "bizni saytdan telefonga
notification bo'lib boradigan qilishimiz kerak telefon ruxsatini olib", "Ikkalasi" (Android ilova va
brauzer).

Telegram ichidagi Mini App'da brauzer bildirishnomasi ishlamaydi, shuning uchun alohida sahifa:
/bildirishnoma (webapp/bildirishnoma.html). Mijoz uni telefon brauzerida ochadi:
  1. «🔔 Yoqish» → brauzer ruxsat so'raydi → obuna (endpoint + kalitlar) POST /wpush/subscribe;
  2. sahifa 2 xonali kod va botga havola ko'rsatadi: t.me/<bot>?start=wpush_<id>;
  3. bot uchta raqam ko'rsatadi, mijoz sahifadagisini bosadi — obuna shu Telegram akkauntiga
     bog'lanadi (begona yuborgan havolani adashib tasdiqlab bo'lmaydi: kod faqat o'sha ekranda).
Keyin deliver(user_id, …) shu odamning hamma brauzerlariga yuboradi (phone_push.py chaqiradi).

Shifrlash RFC 8291 (aes128gcm) va VAPID (RFC 8292) — cryptography bilan, qo'shimcha kutubxonasiz.
VAPID kaliti birinchi ishga tushishda yaratiladi va app_settings da saqlanadi.
iPhone: faqat iOS 16.4+ va sahifa «Bosh ekranga qo'shish» qilingan bo'lsa (sahifa buni tushuntiradi).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import struct
import time
from urllib.parse import urlparse

import aiohttp
from aiohttp import web
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import database

logger = logging.getLogger(__name__)

SETTING = "web_push_vapid"
TTL = 24 * 3600
CODE_TRIES = 1
PENDING_HOURS = 24
MAX_PER_USER = 5
RS = 4096

_ready = False
_key: ec.EllipticCurvePrivateKey | None = None
_http: aiohttp.ClientSession | None = None


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _pub_raw(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ─────────────────────────────── shifrlash ─────────────────────────────────

def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            server_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """RFC 8291 aes128gcm: salt(16) | rs(4) | idlen(1) | as_public(65) | shifrlangan matn."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _pub_raw(server_key)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh = server_key.exchange(ec.ECDH(), ua_key)
    ikm = _hkdf(auth_secret, ecdh, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!L", RS) + bytes([len(as_public)]) + as_public + body


def vapid_header(endpoint: str, key: ec.EllipticCurvePrivateKey, subject: str, now: float | None = None) -> str:
    """Authorization: vapid t=<JWT ES256>, k=<ochiq kalit>."""
    u = urlparse(endpoint)
    claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    der = key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={b64u(_pub_raw(key))}"


# ─────────────────────────────── baza ───────────────────────────────────────

async def ensure() -> None:
    global _ready
    if _ready:
        return
    async with database.pool.acquire() as conn:
        await conn.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS web_push_subs (
                id TEXT PRIMARY KEY,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                code TEXT NOT NULL,
                user_id BIGINT,
                lang TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
                linked_at TIMESTAMP,
                last_ok TIMESTAMP,
                last_error TEXT
            )""")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_web_push_user ON web_push_subs(user_id)")
    _ready = True


async def server_key() -> ec.EllipticCurvePrivateKey:
    global _key
    if _key is not None:
        return _key
    await ensure()
    async with database.pool.acquire() as conn:
        raw = await conn.fetchval("SELECT value FROM app_settings WHERE key = $1", SETTING)
        if not raw:
            key = ec.generate_private_key(ec.SECP256R1())
            pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()
            await conn.execute("INSERT INTO app_settings (key, value) VALUES ($1, $2) ON CONFLICT (key) DO NOTHING",
                               SETTING, pem)
            raw = await conn.fetchval("SELECT value FROM app_settings WHERE key = $1", SETTING)
    _key = serialization.load_pem_private_key(raw.encode(), password=None)
    return _key


async def public_key() -> str:
    return b64u(_pub_raw(await server_key()))


def _subject() -> str:
    from config import WEBAPP_URL
    return WEBAPP_URL.rstrip("/") if WEBAPP_URL.startswith("https://") else "mailto:support@ketoshop.uz"


def valid_subscription(sub) -> tuple[str, str, str] | None:
    if not isinstance(sub, dict):
        return None
    endpoint = str(sub.get("endpoint") or "")
    keys = sub.get("keys") if isinstance(sub.get("keys"), dict) else {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    if not endpoint.startswith("https://") or len(endpoint) > 2048:
        return None
    try:
        if len(unb64u(p256dh)) != 65 or len(unb64u(auth)) != 16:
            return None
    except Exception:
        return None
    return endpoint, p256dh, auth


async def subscribe(sub) -> dict | None:
    """Yangi (yoki yangilangan) obuna — {id, code}; hali hech kimga bog'lanmagan."""
    parsed = valid_subscription(sub)
    if not parsed:
        return None
    endpoint, p256dh, auth = parsed
    await ensure()
    sid, code = secrets.token_urlsafe(12), f"{secrets.randbelow(90) + 10}"
    async with database.pool.acquire() as conn:
        await conn.execute("DELETE FROM web_push_subs WHERE user_id IS NULL AND created_at < "
                           "(NOW() AT TIME ZONE 'UTC') - make_interval(hours => $1)", PENDING_HOURS)
        row = await conn.fetchrow(
            """INSERT INTO web_push_subs (id, endpoint, p256dh, auth, code) VALUES ($1, $2, $3, $4, $5)
               ON CONFLICT (endpoint) DO UPDATE SET p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth,
                   id = EXCLUDED.id, code = EXCLUDED.code, user_id = NULL, linked_at = NULL,
                   created_at = NOW() AT TIME ZONE 'UTC'
               RETURNING id, code""", sid, endpoint, p256dh, auth, code)
    return {"id": row["id"], "code": row["code"]}


async def pending(sid: str) -> dict | None:
    await ensure()
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow("SELECT id, code, user_id FROM web_push_subs WHERE id = $1", sid)
    return dict(row) if row else None


async def link(sid: str, user_id: int, code: str, lang: str) -> bool:
    """Bot: mijoz to'g'ri kodni bosdi — obuna shu odamniki. Noto'g'ri kod obunani o'chiradi."""
    await ensure()
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow("SELECT code, user_id FROM web_push_subs WHERE id = $1", sid)
        if not row or row["user_id"] is not None:
            return False
        if row["code"] != code:
            await conn.execute("DELETE FROM web_push_subs WHERE id = $1", sid)
            return False
        await conn.execute(
            """UPDATE web_push_subs SET user_id = $2, lang = $3, linked_at = NOW() AT TIME ZONE 'UTC'
               WHERE id = $1""", sid, user_id, lang)
        # Bir odamda ko'pi bilan MAX_PER_USER ta brauzer — eng eskilari o'chadi.
        await conn.execute(
            """DELETE FROM web_push_subs WHERE user_id = $1 AND id NOT IN (
                   SELECT id FROM web_push_subs WHERE user_id = $1 ORDER BY linked_at DESC LIMIT $2)""",
            user_id, MAX_PER_USER)
    return True


async def has_subscription(user_id: int) -> bool:
    try:
        await ensure()
        async with database.pool.acquire() as conn:
            return bool(await conn.fetchval("SELECT 1 FROM web_push_subs WHERE user_id = $1 LIMIT 1", user_id))
    except Exception:
        return False


# ─────────────────────────────── yuborish ───────────────────────────────────

async def _session() -> aiohttp.ClientSession:
    global _http
    if _http is None or _http.closed:
        _http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
    return _http


async def send_one(row: dict, payload: dict) -> str:
    """'ok' | 'gone' (obuna o'chgan — o'chiramiz) | 'error'."""
    key = await server_key()
    body = encrypt(json.dumps(payload, ensure_ascii=False).encode(), row["p256dh"], row["auth"])
    headers = {"Authorization": vapid_header(row["endpoint"], key, _subject()), "Content-Encoding": "aes128gcm",
               "Content-Type": "application/octet-stream", "TTL": str(TTL), "Urgency": "high"}
    try:
        session = await _session()
        async with session.post(row["endpoint"], data=body, headers=headers) as resp:
            if resp.status in (200, 201, 202):
                return "ok"
            if resp.status in (404, 410):
                return "gone"
            logger.info("web push %s: %s %s", row["id"], resp.status, (await resp.text())[:200])
            return "error"
    except Exception as exc:
        logger.info("web push %s failed: %s", row["id"], exc)
        return "error"


async def deliver(user_id: int, title: str, body: str, url: str = "/", tag: str = "") -> int:
    """Shu odamning hamma brauzerlariga. Nechtasiga yetdi."""
    try:
        await ensure()
        async with database.pool.acquire() as conn:
            rows = [dict(r) for r in await conn.fetch(
                "SELECT id, endpoint, p256dh, auth FROM web_push_subs WHERE user_id = $1", user_id)]
        if not rows:
            return 0
        payload = {"title": title[:120], "body": body[:600], "url": url or "/", "tag": tag or ""}
        results = await asyncio.gather(*(send_one(r, payload) for r in rows))
        async with database.pool.acquire() as conn:
            for r, res in zip(rows, results):
                if res == "gone":
                    await conn.execute("DELETE FROM web_push_subs WHERE id = $1", r["id"])
                elif res == "ok":
                    await conn.execute("UPDATE web_push_subs SET last_ok = NOW() AT TIME ZONE 'UTC', "
                                       "last_error = NULL WHERE id = $1", r["id"])
                else:
                    await conn.execute("UPDATE web_push_subs SET last_error = $2 WHERE id = $1", r["id"], res)
        return sum(1 for r in results if r == "ok")
    except Exception:
        logger.exception("web push deliver to %s failed", user_id)
        return 0


# ─────────────────────────────── sahifa va yo'llar ──────────────────────────

SW_JS = """
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = { title: 'Keto Shop', body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'Keto Shop', {
    body: d.body || '', icon: '/static/icon-192.png', badge: '/static/icon-192.png',
    tag: d.tag || undefined, renotify: !!d.tag, data: { url: d.url || '/' }
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/';
  e.waitUntil(self.clients.openWindow(url));
});
"""


def manifest() -> dict:
    return {"name": "Keto Shop", "short_name": "Keto Shop", "start_url": "/bildirishnoma",
            "scope": "/", "display": "standalone", "background_color": "#FFF8EC", "theme_color": "#2E7D32",
            "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}]}


async def page(request: web.Request) -> web.Response:
    from pathlib import Path
    html = (Path(__file__).parent / "webapp" / "bildirishnoma.html").read_text(encoding="utf-8")
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})


async def sw(request: web.Request) -> web.Response:
    return web.Response(text=SW_JS, content_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


async def manifest_route(request: web.Request) -> web.Response:
    return web.json_response(manifest(), content_type="application/manifest+json")


async def key_route(request: web.Request) -> web.Response:
    from config import BOT_USERNAME
    return web.json_response({"key": await public_key(), "bot": BOT_USERNAME})


async def subscribe_route(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "bad_json"}, status=400)
    res = await subscribe(body.get("subscription") if isinstance(body, dict) else None)
    if not res:
        return web.json_response({"error": "bad_subscription"}, status=400)
    uid = verify_user(body.get("t")) if isinstance(body, dict) else None
    if uid:  # bot havolasidan — raqamsiz, darrov bog'laymiz
        lang = await database.get_user_language(uid) or "uz"
        if await link(res["id"], uid, res["code"], lang):
            try:
                await deliver(uid, tx("test_title", lang), tx("test_body", lang), bot_url())
            except Exception:
                logger.info("web push test to %s failed", uid, exc_info=True)
            return web.json_response({"id": res["id"], "linked": True})
    from config import BOT_USERNAME
    return web.json_response({**res, "link": f"https://t.me/{BOT_USERNAME}?start=wpush_{res['id']}"})


async def status_route(request: web.Request) -> web.Response:
    row = await pending(request.query.get("id", "")[:40])
    return web.json_response({"linked": bool(row and row["user_id"]), "exists": bool(row)})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/bildirishnoma", page)
    app.router.add_get("/sw.js", sw)
    app.router.add_get("/manifest.webmanifest", manifest_route)
    app.router.add_get("/wpush/key", key_route)
    app.router.add_post("/wpush/subscribe", subscribe_route)
    app.router.add_get("/wpush/status", status_route)


# ─────────────────────────────── bot: tasdiqlash ────────────────────────────

from aiogram import F, Router  # noqa: E402
from aiogram.filters import Command  # noqa: E402
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message  # noqa: E402

router = Router(name="web_push")
PAYLOAD = "wpush_"

TEXTS = {
    "uz": {
        "ask": ("🔔 <b>Telefoningizga bildirishnoma</b>\n\nBrauzerda ochilgan sahifadagi <b>raqamni</b> bosing — "
                "shunda buyurtma xabarlari shu telefonga ham keladi.\n\n"
                "Agar bu sahifani o'zingiz ochmagan bo'lsangiz — hech narsani bosmang."),
        "ok": "✅ Tayyor! Endi buyurtma xabarlari telefoningizga bildirishnoma bo'lib ham keladi.",
        "bad": "❌ Raqam mos kelmadi. Sahifada «Yoqish» ni qaytadan bosing.",
        "gone": "Bu havola eskirgan. Sahifada «Yoqish» ni qaytadan bosing.",
        "test_title": "🔔 Keto Shop",
        "test_body": "Bildirishnomalar yoqildi! Buyurtmangiz holati endi shu yerda ko'rinadi.",
        "cmd": ("🔔 <b>Telefonga bildirishnoma</b>\n\nTelegram yopiq bo'lsa ham buyurtmangiz holati — «qabul qilindi», "
                "«yo'lda, 3 km qoldi», «yetkazildi» — telefoningizga keladi.\n\nPastdagi tugmani bosing, sahifa "
                "brauzerda ochiladi — «Yoqish» ni bosing. (iPhone'da avval «Bosh ekranga qo'shish».)"),
        "btn": "🔔 Bildirishnomalarni yoqish",
    },
    "ru": {
        "ask": ("🔔 <b>Уведомления на телефон</b>\n\nНажмите <b>число</b>, которое видите на странице в браузере — "
                "тогда уведомления о заказах будут приходить и на этот телефон.\n\n"
                "Если вы не открывали эту страницу сами — ничего не нажимайте."),
        "ok": "✅ Готово! Теперь уведомления о заказах будут приходить и на телефон.",
        "bad": "❌ Число не совпало. Нажмите «Включить» на странице ещё раз.",
        "gone": "Ссылка устарела. Нажмите «Включить» на странице ещё раз.",
        "test_title": "🔔 Keto Shop",
        "test_body": "Уведомления включены! Статус заказа теперь будет здесь.",
        "cmd": ("🔔 <b>Уведомления на телефон</b>\n\nДаже когда Telegram закрыт, статус заказа — «принят», "
                "«в пути, осталось 3 км», «доставлен» — придёт на телефон.\n\nНажмите кнопку ниже, страница "
                "откроется в браузере — нажмите «Включить». (На iPhone сначала «На экран Домой».)"),
        "btn": "🔔 Включить уведомления",
    },
}


def tx(key: str, lang: str) -> str:
    text = TEXTS["ru" if lang == "ru" else "uz"][key]
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


TOKEN_DAYS = 30


def _token_key() -> bytes:
    from config import BOT_TOKEN
    return hashlib.sha256(b"web-push-link:" + (BOT_TOKEN or "").encode()).digest()


def sign_user(user_id: int, now: float | None = None) -> str:
    """Bot xabaridagi havola uchun: «shu odam» — raqam tasdig'isiz bir bosishda bog'lash
    (egasi, 2026-12-18: "bir tugma bilan"). Havola faqat o'sha odamning shaxsiy chatiga boradi."""
    exp = int((now or time.time()) + TOKEN_DAYS * 86400)
    msg = f"{int(user_id)}.{exp}"
    sig = b64u(hmac.new(_token_key(), msg.encode(), hashlib.sha256).digest()[:16])
    return f"{msg}.{sig}"


def verify_user(token: str, now: float | None = None) -> int | None:
    try:
        uid, exp, sig = str(token or "").split(".")
        msg = f"{int(uid)}.{int(exp)}"
    except (ValueError, TypeError):
        return None
    good = b64u(hmac.new(_token_key(), msg.encode(), hashlib.sha256).digest()[:16])
    if not hmac.compare_digest(good, sig) or int(exp) < (now or time.time()):
        return None
    return int(uid)


def page_link(lang: str, user_id: int | None = None) -> str | None:
    from config import WEBAPP_URL
    if not WEBAPP_URL:
        return None
    q = []
    if lang == "ru":
        q.append("lang=ru")
    if user_id:
        q.append("t=" + sign_user(user_id))
    return WEBAPP_URL.rstrip("/") + "/bildirishnoma" + ("?" + "&".join(q) if q else "")


def page_button(lang: str, user_id: int | None = None) -> InlineKeyboardButton | None:
    url = page_link(lang, user_id)
    return InlineKeyboardButton(text=tx("btn", lang), url=url) if url else None


async def offer_keyboard(user_id: int, lang: str) -> InlineKeyboardMarkup | None:
    """Buyurtma xabari ostiga: brauzer bildirishnomasi hali yoqilmagan bo'lsa — bitta tugma."""
    try:
        if await has_subscription(user_id):
            return None
        btn = page_button(lang, user_id)
        return InlineKeyboardMarkup(inline_keyboard=[[btn]]) if btn else None
    except Exception:
        return None


def code_choices(code: str, rng=None) -> list[str]:
    import random
    rng = rng or random.SystemRandom()
    out = {code}
    while len(out) < 3:
        out.add(str(rng.randrange(10, 100)))
    out = list(out)
    rng.shuffle(out)
    return out


async def start_link(message: Message, sid: str) -> None:
    """/start wpush_<id> — uchta raqam; sahifadagisini bosadi."""
    lang = await database.get_user_language(message.from_user.id) or "uz"
    row = await pending(sid)
    if not row or row["user_id"] is not None:
        await message.answer(tx("gone", lang))
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=c, callback_data=f"wpush:{sid}:{c}") for c in code_choices(row["code"])]])
    await message.answer(tx("ask", lang), parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("wpush:"))
async def cb_code(cb: CallbackQuery):
    _, sid, code = (cb.data.split(":") + ["", ""])[:3]
    lang = await database.get_user_language(cb.from_user.id) or "uz"
    ok = await link(sid, cb.from_user.id, code, lang)
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await cb.message.answer(tx("ok" if ok else "bad", lang))
    if ok:
        await deliver(cb.from_user.id, tx("test_title", lang), tx("test_body", lang), bot_url())


def bot_url() -> str:
    from config import BOT_USERNAME
    return f"https://t.me/{BOT_USERNAME}"


@router.message(Command("bildirishnoma"))
async def cmd_page(message: Message):
    if message.chat.type != "private":
        return
    lang = await database.get_user_language(message.from_user.id) or "uz"
    btn = page_button(lang, message.from_user.id)
    await message.answer(tx("cmd", lang), parse_mode="HTML",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn]]) if btn else None)


# ─────────────────────────────── 🧪 sinov: buyurtma yo'li ───────────────────

SIM_OID = 9999
SIM_KM = (10, 7, 5, 3, 2, 1, "near")


def sim_steps(lang: str) -> list[tuple[str, str, str]]:
    """(bot matni, push sarlavha, push matn) — haqiqiy xabarlar bilan bir xil matnlar."""
    import phone_push
    import yolda_km
    lg = "ru" if lang == "ru" else "uz"
    out = []
    for st in ("confirmed", "shipped"):
        t, b = phone_push.STATUS[st]
        title = t[lg].format(oid=SIM_OID)
        out.append((f"<b>{title}</b>\n{b[lg]}", title, b[lg]))
    for km in SIM_KM:
        text = yolda_km.pick(SIM_OID, km, lang)
        lead, _, tail = text.partition("\n\n")
        out.append((text, phone_push.plain(lead), phone_push.plain(tail)))
    t, b = phone_push.STATUS["delivered"]
    title = t[lg].format(oid=SIM_OID)
    out.append((f"<b>{title}</b>\n{b[lg]}", title, b[lg]))
    return out


async def run_sim(bot, user_id: int, lang: str, delay: float = 6) -> tuple[int, int]:
    """Admin o'ziga: buyurtma yo'lini bot xabari + telefon bildirishnomasi bilan ko'rsatadi."""
    import push
    app_ok, web_n = 0, 0
    for i, (text, title, body) in enumerate(sim_steps(lang)):
        if i:
            await asyncio.sleep(delay)
        try:
            await bot.send_message(user_id, "🧪 " + text, parse_mode="HTML")
        except Exception:
            logger.info("sim bot msg failed", exc_info=True)
        t, b = push._alphabet(title, lang), push._alphabet(body, lang)
        try:
            app_ok += bool(await push.deliver(user_id, "buyurtma", push.Texts({"uz": t, "ru": t}, {"uz": b, "ru": b}), "/"))
        except Exception:
            logger.info("sim app push failed", exc_info=True)
        try:
            web_n += await deliver(user_id, "🧪 " + t, b, bot_url(), tag=f"order-{SIM_OID}")
        except Exception:
            logger.info("sim web push failed", exc_info=True)
    return app_ok, web_n


SIM_TEXTS = {
    "start": ("🧪 <b>Sinov boshlandi</b> — #{oid} soxta buyurtma yo'li: qabul qilindi → yo'lda → 10, 7, 5, 3, 2, 1 km → "
              "yaqinda → yetkazildi. Har {d} soniyada bitta xabar (~{t} soniya).\n\nTelegram'ni yopib qo'ying — "
              "telefon bildirishnomalarini ko'rasiz."),
    "done": ("🧪 <b>Sinov tugadi</b>\n\n📱 Android ilova: {app} ta yetdi\n🌐 Brauzer: {web} ta yetdi\n\n"
             "{hint}"),
    "hint_none": "Telefonga hech narsa bormadi — pastdagi tugma bilan brauzer bildirishnomasini yoqing va qayta /push_sinov yuboring.",
    "hint_ok": "Hammasi ishlayapti ✅",
}


@router.message(Command("push_sinov"))
async def cmd_sim(message: Message):
    from handlers.admin import is_admin
    if message.chat.type != "private" or not is_admin(message.from_user.id):
        return
    lang = await database.get_user_language(message.from_user.id) or "uz"
    arg = (message.text or "").split()[1:]
    delay = max(2, min(60, int(arg[0]))) if arg and arg[0].isdigit() else 6
    steps = len(sim_steps(lang))
    await message.answer(SIM_TEXTS["start"].format(oid=SIM_OID, d=delay, t=delay * (steps - 1)), parse_mode="HTML")
    bot, uid = message.bot, message.from_user.id

    async def go():
        app_ok, web_n = await run_sim(bot, uid, lang, delay)
        hint = SIM_TEXTS["hint_ok"] if (app_ok or web_n) else SIM_TEXTS["hint_none"]
        kb = await offer_keyboard(uid, lang)
        await bot.send_message(uid, SIM_TEXTS["done"].format(app=app_ok, web=web_n, hint=hint),
                               parse_mode="HTML", reply_markup=kb)
    task = asyncio.get_running_loop().create_task(go())
    task.add_done_callback(lambda t: t.cancelled() or t.exception())
