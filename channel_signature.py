"""
Every channel post ends with «💚 @ketoshop_uz — Сизнинг Кето дўконингиз»
(owner, 2026-11-03: "… shunday tugasin").

A bot.session middleware, so the rule holds for every post the bot puts in
the channel — scheduled (daily content, recipe, spotlight, TOP lists,
«Keto fakt», announcements) or sent by an admin command, today's modules and
future ones — instead of each module remembering it:

  • SendMessage → the text gets the line at the end;
  • SendPhoto / SendVideo / SendAnimation / SendDocument → the caption does,
    but only a caption that exists — a photo sent bare (its text follows as
    the next message) is not signed twice;
  • never twice (already there), and never past Telegram's limits (4096 text,
    1024 caption, counted as Telegram does) — then the post goes as written;
  • edits and everything else pass through untouched.

Registered after alphabet.NewAlphabetMiddleware, so it signs the final text.

Above the signature every post asks to share it (owner, 2026-12-02: "kanalga
yuboriladigan xar bir postda yaqinlarga ham ulashish cta sini qo'shgin"): the
words open Telegram's share sheet with the channel's link. When both lines do
not fit, the signature alone goes; never twice.
"""
import logging
from urllib.parse import quote

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import SendAnimation, SendDocument, SendMessage, SendPhoto, SendVideo

from config import REQUIRED_CHANNEL_ID, REQUIRED_CHANNEL_USERNAME

import contextlib
import contextvars

# Continuation messages of one post (long_description.py — the folded full
# description under a product card) carry no signature and no «savolingiz
# bo'lsa» line: the card itself has them, once.
_PLAIN: contextvars.ContextVar[bool] = contextvars.ContextVar("channel_plain", default=False)


@contextlib.contextmanager
def plain_posts():
    token = _PLAIN.set(True)
    try:
        yield
    finally:
        _PLAIN.reset(token)


def is_plain() -> bool:
    return _PLAIN.get()

logger = logging.getLogger(__name__)

SIGNATURE = f"💚 @{REQUIRED_CHANNEL_USERNAME} — Сизнинг Кето дўконингиз"
_MARK = "Сизнинг Кето дўконингиз"
SHARE_URL = "https://t.me/share/url?url=" + quote(f"https://t.me/{REQUIRED_CHANNEL_USERNAME}", safe="")
SHARE = f'📤 Фойдали бўлса, <a href="{SHARE_URL}">яқинларингизга ҳам улашинг</a> 🤍'
_SHARE_MARK = "яқинларингизга ҳам улашинг"
TEXT_LIMIT, CAPTION_LIMIT = 4096, 1024
_CAPTIONED = (SendPhoto, SendVideo, SendAnimation, SendDocument)


def is_channel(chat_id) -> bool:
    if not REQUIRED_CHANNEL_ID or chat_id is None:
        return False
    if isinstance(chat_id, str):
        name = chat_id.lstrip("@").lower()
        return name == str(REQUIRED_CHANNEL_ID) or name == (REQUIRED_CHANNEL_USERNAME or "").lower()
    return chat_id == REQUIRED_CHANNEL_ID


def _visible_length(text: str) -> int:
    """What Telegram counts: the text after HTML parsing, in UTF-16 units."""
    from tg_safety import strip_markup
    return len(strip_markup(text).encode("utf-16-le")) // 2


def signed(text: str, limit: int) -> str:
    """`text` ending with the share line and the signature — or with the
    signature alone when both do not fit, or `text` itself when it is signed
    already or nothing fits."""
    if not text or _MARK in text:
        return text
    if _SHARE_MARK not in text:
        out = f"{text.rstrip()}\n\n{SHARE}\n{SIGNATURE}"
        if _visible_length(out) <= limit:
            return out
    out = f"{text.rstrip()}\n\n{SIGNATURE}"
    return out if _visible_length(out) <= limit else text


def sign_method(method):
    """The same Telegram call, signed if it is a post in the channel — and its
    links never sell (channel_words.py, owner 2026-12-02)."""
    import channel_words
    if isinstance(method, SendMessage) and is_channel(method.chat_id):
        if is_plain():
            text = channel_words.clean(method.text)
            return method if text == method.text else method.model_copy(update={"text": text})
        text = signed(channel_words.clean(method.text), TEXT_LIMIT)
        return method if text == method.text else method.model_copy(update={"text": text})
    if isinstance(method, _CAPTIONED) and is_channel(method.chat_id) and method.caption:
        caption = signed(channel_words.clean(method.caption), CAPTION_LIMIT)
        return method if caption == method.caption else method.model_copy(update={"caption": caption})
    return method


class ChannelSignatureMiddleware(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        try:
            method = sign_method(method)
        except Exception:
            logger.exception("Channel signature failed — sending as written")
        return await make_request(bot, method)
