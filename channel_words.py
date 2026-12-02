"""Kanal postlarida savdo so'zlari yo'q (egasi, 2026-12-02: "kanaldagi
postlarda botda sotib olish yoki sotib olish kabi so'zlarni ishlatma";
o'rniga: "Sog'lom mahsulotlar dunyosini kashf eting: link").

* INVITE — havola yozuvi o'rniga ishlatiladigan ibora (kirill, kanal kirillda).
* find(text) — matndagi taqiqlangan iboralar (kirill va lotin, ruscha ham).
* clean(text) — kanalga ketayotgan postdagi havola yozuvi taqiqlangan bo'lsa,
  uni INVITE ga almashtiradi; matn ichidagi gapga tegmaydi, faqat jurnalga
  yozadi. channel_signature middleware'i har kanal postida chaqiradi, shuning
  uchun ertangi yangi modul ham bu qoidadan chetda qolmaydi.
"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

INVITE = "🛍 Соғлом маҳсулотлар дунёсини кашф этинг"
INVITE_LAT = "🛍 Sog'lom mahsulotlar dunyosini kashf eting"
INVITE_RU = "🛍 Откройте мир полезных продуктов"

_A = r"['ʻʼ‘’]?"
BANNED = re.compile(
    r"сотиб\s*ол|харид|буюртма\s*(?:бер|қил)|саватга\s*қўш"
    rf"|sotib\s*ol|xarid|buyurtma\s*(?:ber|qil)|savatga\s*qo{_A}sh"
    r"|купи|покуп|заказ(?:ать|ывай|ыва)|оформ\w*\s+заказ",
    re.IGNORECASE)
_LINK = re.compile(r'(<a\s[^>]*href="[^"]*"[^>]*>)(.*?)(</a>)', re.IGNORECASE | re.DOTALL)


def find(text: str | None) -> list[str]:
    plain = re.sub(r"<[^>]+>", " ", text or "")
    return [m.group(0) for m in BANNED.finditer(plain)]


def _invite_for(label: str) -> str:
    plain = re.sub(r"<[^>]+>", "", label)
    if re.search(r"[а-яё]", plain, re.IGNORECASE) and not re.search(r"[ўқғҳ]", plain, re.IGNORECASE) \
            and re.search(r"купи|заказ|покуп", plain, re.IGNORECASE):
        return INVITE_RU
    return INVITE if re.search(r"[а-яўқғҳ]", plain, re.IGNORECASE) else INVITE_LAT


def clean(text: str | None) -> str | None:
    """A link's own words never sell; the rest of the text is only reported."""
    if not text:
        return text
    out = _LINK.sub(lambda m: m.group(1) + (_invite_for(m.group(2)) if find(m.group(2)) else m.group(2)) + m.group(3), text)
    left = find(out)
    if left:
        logger.warning("Channel post still has selling words: %s", ", ".join(sorted(set(left)))[:200])
    return out
