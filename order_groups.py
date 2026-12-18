"""
🛒 Buyurtma kartasida mahsulotlar — raqamlangan va kategoriyaga ajratilgan (egasi, 2026-12-18:
"shu yerda mahsulotlarni raqamlab va kategoriyaga ajratib ko'rsatish kerak har doim yangi
buyurtmalarni").

Kartalar sinxron yig'iladi (order_admin_feed.build_card), shuning uchun mahsulot → kategoriya
xaritasi xotirada turadi: `await refresh()` kartadan oldin chaqiriladi (TTL bilan, arzon).
Xarita bo'sh bo'lsa (baza javob bermadi) — ro'yxat baribir raqamlanadi, faqat guruhsiz.
Sovg'a/bonus qatorlari oxirida alohida guruh — qadoqlovchi unutmasin.
"""
from __future__ import annotations

import html
import logging
import time
from typing import Callable

import database

logger = logging.getLogger(__name__)

TTL = 600
_prod_cat: dict[int, str] = {}
_cats: dict[str, tuple[str, str, int]] = {}   # key -> (name_uz, name_ru, sort)
_at = 0.0

OTHER = ("📦 Boshqa", "📦 Другое")
GIFTS = ("🎁 Sovg'a / bonus", "🎁 Подарок / бонус")


async def refresh(force: bool = False) -> None:
    global _at, _prod_cat, _cats
    if not force and _prod_cat and time.monotonic() - _at < TTL:
        return
    try:
        async with database.pool.acquire() as conn:
            prods = await conn.fetch("SELECT id, category FROM products")
            cats = await conn.fetch("SELECT key, name_uz, name_ru, sort_order FROM categories ORDER BY sort_order, id")
        _prod_cat = {int(r["id"]): r["category"] for r in prods if r["category"]}
        _cats = {r["key"]: (r["name_uz"], r["name_ru"] or r["name_uz"], int(r["sort_order"] or 0)) for r in cats}
        _at = time.monotonic()
    except Exception:
        logger.info("order_groups refresh failed", exc_info=True)


def _label(pair: tuple[str, str], lang: str) -> str:
    if lang == "ru":
        return pair[1]
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        return lat_to_cyr(pair[0])
    return pair[0]


def _is_gift(it: dict) -> bool:
    return bool(it.get("is_bonus") or it.get("is_gift"))


def groups(items: list[dict], lang: str) -> list[tuple[str | None, list[dict]]]:
    """[(sarlavha yoki None, qatorlar)] — kategoriya tartibida; sovg'alar oxirida."""
    plain = [i for i in items if not _is_gift(i)]
    gifts = [i for i in items if _is_gift(i)]
    out: list[tuple[str | None, list[dict]]] = []
    if not _prod_cat:
        if plain:
            out.append((None, plain))
    else:
        buckets: dict[str, list[dict]] = {}
        for it in plain:
            try:
                key = _prod_cat.get(int(it.get("product_id") or it.get("id") or 0))
            except (TypeError, ValueError):
                key = None
            buckets.setdefault(key if key in _cats else "", []).append(it)
        order = sorted(buckets, key=lambda k: (k == "", _cats.get(k, ("", "", 10**6))[2], k))
        for key in order:
            title = _label(_cats[key][:2], lang) if key else _label(OTHER, lang)
            out.append((title, buckets[key]))
        if len(out) == 1 and not gifts:   # bitta kategoriya — sarlavha ortiqcha
            out = [(None, out[0][1])]
    if gifts:
        out.append((_label(GIFTS, lang), gifts))
    return out


def render(items: list[dict], lang: str, row: Callable[[dict], str], limit: int | None = None) -> list[str]:
    """Raqamlangan qatorlar, kategoriya sarlavhalari bilan. `row(item)` — raqamsiz qator matni."""
    lines: list[str] = []
    n = 0
    for title, its in groups(items, lang):
        if limit is not None and n >= limit:
            return lines
        if title:
            if lines:
                lines.append("")
            lines.append(f"<b>{html.escape(title, quote=False)}</b> ({len(its)})")
        for it in its:
            n += 1
            if limit is not None and n > limit:
                return lines
            lines.append(f"{n}. {row(it)}")
    return lines
