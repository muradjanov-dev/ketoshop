"""
📡 Kanallarni Telegram'ning o'z API'si bilan topish (owner, 2026-12-06: tgstat/telemetr 403 bilan yopiq —
"shuni yo'lini topaylik" → rasmiy yo'l: alohida Telegram akkaunt orqali Telegram API).

Bot API kanal qidira olmaydi, shuning uchun bitta ALOHIDA foydalanuvchi akkaunti (egasining shaxsiy raqami emas)
admin panelda bir marta ulanadi (api_id + api_hash — my.telegram.org; raqam; Telegram yuborgan kod; 2 bosqichli
parol bo'lsa u ham). Kod botga yozilmaydi — Telegram ichida yuborilgan kodni Telegram bekor qiladi.
Sessiya va api_hash bazada shifrlangan (Fernet, kalit BOT_TOKEN dan) va hech qachon panelga qaytmaydi.

Nima qiladi (channel_discovery.run_once, kuniga bir marta — oddiy foydalanuvchi darajasida):
  * contacts.search — kalit so'zlar bo'yicha ochiq kanallar (discovery.search_queries);
  * channels.getChannelRecommendations — faol kanallar va raqobatchilarga "o'xshash kanallar" (tgstat aynan
    shuni ko'rsatadi);
  topilganlar market_channels ga nomzod bo'lib tushadi, keyin odatdagi saralash: kalit so'z → AI → ulash.
Telegram "kuting" (FloodWait) desa — shu kun to'xtaydi. Hech kimga xabar yubormaydi, hech qayerga a'zo bo'lmaydi.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import re
import time
from datetime import datetime, timezone

import database

logger = logging.getLogger(__name__)

_pending: dict = {}           # login jarayonidagi mijoz: {"client", "phone", "hash", "api_id", "api_hash", "at"}
_tables_ready = False
LOGIN_TTL = 600


def _fernet():
    from cryptography.fernet import Fernet
    from config import BOT_TOKEN
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"tg-user-session|{BOT_TOKEN}".encode()).digest()))


def _enc(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def _dec(token: str | None) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except Exception:
        logger.warning("tg account: stored secret can't be decrypted (BOT_TOKEN changed?)")
        return ""


def mask_phone(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return f"+{d[:3]} ** *** {d[-4:-2]} {d[-2:]}" if len(d) >= 7 else ""


async def ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    async with database.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS tg_user_account (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                api_id BIGINT,
                api_hash_enc TEXT,
                phone TEXT,
                session_enc TEXT,
                me TEXT,
                connected_at TIMESTAMP,
                last_run_at TIMESTAMP,
                last_error TEXT
            )""")
    _tables_ready = True


async def _row() -> dict | None:
    await ensure_tables()
    async with database.pool.acquire() as conn:
        r = await conn.fetchrow("SELECT * FROM tg_user_account WHERE id = 1")
    return dict(r) if r else None


async def status() -> dict:
    try:
        r = await _row()
    except Exception as exc:
        return {"connected": False, "error": str(exc)}
    try:
        import telethon  # noqa: F401
        lib = True
    except ImportError:
        lib = False
    return {"connected": bool(r and r.get("session_enc")), "phone": mask_phone((r or {}).get("phone") or ""),
            "me": (r or {}).get("me"), "connected_at": (r or {}).get("connected_at") and r["connected_at"].isoformat(),
            "last_run_at": (r or {}).get("last_run_at") and r["last_run_at"].isoformat(),
            "last_error": (r or {}).get("last_error"), "pending": _pending.get("phone") is not None and time.time() - _pending.get("at", 0) < LOGIN_TTL,
            "library": lib}


def _normalize_phone(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    if len(d) == 9:
        d = "998" + d
    if not 10 <= len(d) <= 15:
        raise ValueError("Telefon raqami noto'g'ri — masalan +998 90 123 45 67")
    return "+" + d


async def start_login(api_id, api_hash: str, phone: str) -> dict:
    """1-qadam: kod so'rash. Telegram kodni o'sha akkauntning Telegram ilovasiga yuboradi."""
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    try:
        api_id = int(str(api_id).strip())
    except ValueError:
        raise ValueError("api_id — raqam (my.telegram.org → API development tools)")
    api_hash = (api_hash or "").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", api_hash):
        raise ValueError("api_hash — 32 belgili kod (my.telegram.org)")
    phone = _normalize_phone(phone)
    await cancel_login()
    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.connect()
    sent = await client.send_code_request(phone)
    _pending.update({"client": client, "phone": phone, "hash": sent.phone_code_hash, "api_id": api_id, "api_hash": api_hash, "at": time.time()})
    return {"ok": True, "phone": mask_phone(phone)}


async def finish_login(code: str, password: str | None = None) -> dict:
    """2-qadam: kod (va 2 bosqichli parol bo'lsa) → sessiya shifrlab saqlanadi."""
    from telethon.errors import SessionPasswordNeededError
    if not _pending.get("client") or time.time() - _pending.get("at", 0) > LOGIN_TTL:
        await cancel_login()
        raise ValueError("Avval «Kod yuborish» bosing (kod 10 daqiqa amal qiladi)")
    client = _pending["client"]
    code = re.sub(r"\D", "", code or "")
    try:
        if code:
            try:
                await client.sign_in(phone=_pending["phone"], code=code, phone_code_hash=_pending["hash"])
            except SessionPasswordNeededError:
                if not password:
                    return {"ok": False, "need_password": True}
                await client.sign_in(password=password)
        elif password:
            await client.sign_in(password=password)
        else:
            raise ValueError("Kodni kiriting")
        me = await client.get_me()
        session = client.session.save()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Telegram rad etdi: {type(exc).__name__}") from exc
    who = " ".join(filter(None, [getattr(me, "first_name", ""), f"@{me.username}" if getattr(me, "username", None) else ""]))
    await ensure_tables()
    async with database.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO tg_user_account (id, api_id, api_hash_enc, phone, session_enc, me, connected_at, last_error)
               VALUES (1, $1, $2, $3, $4, $5, NOW() AT TIME ZONE 'UTC', NULL)
               ON CONFLICT (id) DO UPDATE SET api_id = $1, api_hash_enc = $2, phone = $3, session_enc = $4, me = $5,
                                              connected_at = NOW() AT TIME ZONE 'UTC', last_error = NULL""",
            _pending["api_id"], _enc(_pending["api_hash"]), _pending["phone"], _enc(session), who[:120])
    await cancel_login()
    return {"ok": True, "me": who}


async def cancel_login() -> None:
    c = _pending.get("client")
    _pending.clear()
    if c:
        try:
            await c.disconnect()
        except Exception:
            pass


async def logout() -> bool:
    """Bazadagi sessiyani o'chiradi (Telegram'dagi sessiyani ham yopishga urinadi)."""
    r = await _row()
    if not r:
        return False
    client = await _client(r)
    if client:
        try:
            await client.log_out()
        except Exception:
            pass
    async with database.pool.acquire() as conn:
        await conn.execute("DELETE FROM tg_user_account WHERE id = 1")
    return True


async def _client(r: dict | None = None):
    r = r or await _row()
    if not r or not r.get("session_enc"):
        return None
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    session, api_hash = _dec(r["session_enc"]), _dec(r["api_hash_enc"])
    if not session or not api_hash:
        return None
    client = TelegramClient(StringSession(session), int(r["api_id"]), api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        raise RuntimeError("Telegram sessiyasi bekor qilingan — panelda qayta ulang")
    return client


def _channels(chats) -> list[dict]:
    """Telegram javobidagi chatlardan faqat ochiq kanallar (guruh, bot, odam emas)."""
    out = []
    for c in chats or []:
        if not getattr(c, "broadcast", False) or not getattr(c, "username", None):
            continue
        out.append({"username": c.username.lower(), "title": getattr(c, "title", "") or c.username,
                    "subscribers": getattr(c, "participants_count", None)})
    return out


async def discover(queries: list[str], similar_to: list[str], max_similar: int = 60) -> dict:
    """Qidiruv + o'xshash kanallar → nomzodlar. Ulanmagan bo'lsa — jim o'tadi."""
    from telethon import functions
    from telethon.errors import FloodWaitError
    rep = {"connected": False, "searched": 0, "similar_checked": 0, "found": [], "flood_wait": None, "error": None}
    try:
        client = await _client()
    except Exception as exc:
        rep["error"] = str(exc)
        await _note(str(exc))
        return rep
    if not client:
        return rep
    rep["connected"] = True
    found: dict[str, dict] = {}
    try:
        for q in queries:
            res = await client(functions.contacts.SearchRequest(q=q, limit=100))
            for ch in _channels(getattr(res, "chats", [])):
                found.setdefault(ch["username"], {**ch, "from": f"Telegram qidiruvi: {q}"})
            rep["searched"] += 1
            await asyncio.sleep(1.5)
        for name in similar_to[:max_similar]:
            try:
                ent = await client.get_input_entity(name)
                res = await client(functions.channels.GetChannelRecommendationsRequest(channel=ent))
            except FloodWaitError:
                raise
            except Exception as exc:  # yopiq yoki o'chirilgan kanal — keyingisi
                logger.debug("recommendations for %s failed: %s", name, exc)
                continue
            for ch in _channels(getattr(res, "chats", [])):
                found.setdefault(ch["username"], {**ch, "from": f"o'xshash: @{name}"})
            rep["similar_checked"] += 1
            await asyncio.sleep(1.5)
    except FloodWaitError as exc:
        rep["flood_wait"] = getattr(exc, "seconds", None)
        logger.warning("tg account: FloodWait %s s — stopping for today", rep["flood_wait"])
    except Exception as exc:
        rep["error"] = f"{type(exc).__name__}: {exc}"
        logger.warning("tg account discovery failed: %s", exc)
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
    rep["found"] = list(found.values())
    await _note(rep["error"] or (f"FloodWait {rep['flood_wait']} s" if rep["flood_wait"] else None), ran=True)
    return rep


async def _note(error: str | None, ran: bool = False) -> None:
    try:
        async with database.pool.acquire() as conn:
            await conn.execute(
                f"""UPDATE tg_user_account SET last_error = $1{", last_run_at = NOW() AT TIME ZONE 'UTC'" if ran else ""} WHERE id = 1""",
                (error or None) and str(error)[:300])
    except Exception:
        pass


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
