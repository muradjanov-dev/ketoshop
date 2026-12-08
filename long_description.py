"""Uzun mahsulot tavsifi (egasi, 2026-12-08).

  * Admin saytida tavsif 10 000 belgigacha (DESCRIPTION_MAX) — avval 2000 edi.
  * Kanalga chiqqanda 5000 dan uzun tavsifning "asosiy qismini quote ichida
    berkitilgan qilib chiqarish kerak": kartochkada tavsifning boshi (LEAD_MAX)
    qoladi, qolgani rasmga javob bo'lib Telegram'ning yig'iladigan iqtibosida
    (<blockquote expandable>) chiqadi — kanal lentasi qisqa, o'qimoqchi bo'lgan
    bosib ochadi. Telegram xabari 4096 belgidan oshmaydi, shuning uchun 10 000
    belgilik tavsif 2–3 ta shunday xabarga bo'linadi; imzo va «savolingiz
    bo'lsa» qatori ularga qo'shilmaydi (kartochkaning o'zida bor).
"""
from __future__ import annotations

import html
import re

from aiogram.types import ReplyParameters

DESCRIPTION_MAX = 10_000
CHANNEL_FOLD_FROM = 5000
LEAD_MAX = 500
CHUNK = 3800                    # bitta xabardagi iqtibos — 4096 dan zaxira bilan

HEADER = {
    "uz_cyr": "📖 <b>Тўлиқ тавсиф</b> — боссангиз очилади 👇",
    "uz": "📖 <b>To'liq tavsif</b> — bossangiz ochiladi 👇",
    "ru": "📖 <b>Полное описание</b> — нажмите, чтобы раскрыть 👇",
}

_PARA = re.compile(r"\n\s*\n")
_LINE = re.compile(r"\n")
_SENTENCE = re.compile(r"[.!?…](?=\s)")
_SPACE = re.compile(r"\s")


def tg_len(text: str) -> int:
    """What Telegram counts: UTF-16 units."""
    return len((text or "").encode("utf-16-le")) // 2


def needs_fold(desc: str | None) -> bool:
    return tg_len(desc or "") > CHANNEL_FOLD_FROM


def _fit(text: str, size: int) -> int:
    """The longest prefix (in characters) that is at most `size` UTF-16 units."""
    units = 0
    for i, ch in enumerate(text):
        units += 2 if ord(ch) > 0xFFFF else 1
        if units > size:
            return i
    return len(text)


def _cut(text: str, size: int, min_keep: int | None = None) -> tuple[int, bool]:
    """Where to cut `text` to stay within `size`: the last paragraph break, else
    line break, sentence end, space — never mid-word unless there is no space.
    Returns (index, clean) — clean is False for a cut inside a paragraph."""
    limit = _fit(text, size)
    if limit >= len(text):
        return len(text), True
    window = text[:limit + 1]
    floor = limit // 3 if min_keep is None else min_keep
    for pattern, clean in ((_PARA, True), (_LINE, True), (_SENTENCE, False), (_SPACE, False)):
        hits = [m.end() for m in pattern.finditer(window) if m.end() > floor]
        if hits:
            return min(hits[-1], limit), clean
    return limit, False


def split_lead(desc: str, limit: int = LEAD_MAX) -> tuple[str, str]:
    """(the beginning the card keeps, the rest for the folded quote)."""
    text = (desc or "").strip()
    if tg_len(text) <= limit:
        return text, ""
    at, clean = _cut(text, limit, min_keep=1)       # a short first paragraph is a fine lead
    lead, rest = text[:at].rstrip(), text[at:].strip()
    return (lead if clean else lead + " …"), rest


def chunks(text: str, size: int = CHUNK) -> list[str]:
    out, rest = [], (text or "").strip()
    while rest:
        at, _ = _cut(rest, size)
        at = max(at, 1)
        out.append(rest[:at].strip())
        rest = rest[at:].strip()
    return [c for c in out if c]


def folded_messages(rest: str, lang: str = "uz_cyr") -> list[str]:
    """HTML messages: a header on the first, each part in an expandable quote."""
    header = HEADER.get(lang, HEADER["uz"])
    text, size, parts = (rest or "").strip(), CHUNK - tg_len(re.sub(r"<[^>]+>", "", header)) - 2, []
    while text:
        at, _ = _cut(text, size)
        at = max(at, 1)
        parts.append(text[:at].strip())
        text, size = text[at:].strip(), CHUNK          # later parts have no header
    parts = [p for p in parts if p]
    out = []
    for i, part in enumerate(parts):
        quote = f"<blockquote expandable>{html.escape(part, quote=False)}</blockquote>"
        out.append(f"{header}\n{quote}" if i == 0 else quote)
    return out


async def post_folded(bot, chat_id, rest: str, lang: str, reply_to: int | None) -> int:
    """Send the folded rest of a description as replies to the card. Returns how
    many messages went out."""
    import channel_signature
    import product_card
    reply = ({"reply_parameters": ReplyParameters(message_id=reply_to, allow_sending_without_reply=True)}
             if reply_to else {})
    sent = 0
    with channel_signature.plain_posts():
        for text in folded_messages(rest, lang):
            await product_card._send_with_retry(bot.send_message, chat_id, text, parse_mode="HTML",
                                                disable_web_page_preview=True, **reply)
            sent += 1
    return sent
