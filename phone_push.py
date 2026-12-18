"""📲 Telefonga bildirishnoma — ikki yo'l birga (egasi, 2026-12-18: "Ikkalasi"):
  * Android ilova (push.py, FCM) — ilovasi borlarga;
  * brauzer (web_push.py, Web Push) — /bildirishnoma sahifasida yoqqanlarga.
Bot xabari o'z joyida qoladi (tugmalari bor); bu — qo'shimcha, Telegram yopiq bo'lsa ham telefon
aytsin. Hammasi jim xato: bildirishnoma ketmasa buyurtma ishiga ta'sir qilmaydi. Chaqiruvchi
kutmaydi (fon vazifasi).
"""
from __future__ import annotations

import asyncio
import logging
import re

import database

logger = logging.getLogger(__name__)

STATUS = {
    "confirmed": ({"uz": "✅ #{oid} buyurtma qabul qilindi", "ru": "✅ Заказ #{oid} принят"},
                  {"uz": "Tez orada tayyorlab, yo'lga chiqaramiz.", "ru": "Скоро соберём и отправим."}),
    "preparing": ({"uz": "🧺 #{oid} buyurtma tayyorlanmoqda", "ru": "🧺 Заказ #{oid} собирается"},
                  {"uz": "Mahsulotlaringizni yig'yapmiz.", "ru": "Собираем ваши продукты."}),
    "ready": ({"uz": "📦 #{oid} buyurtma tayyor", "ru": "📦 Заказ #{oid} готов"},
              {"uz": "Tez orada yo'lga chiqadi.", "ru": "Скоро отправится в путь."}),
    "shipped": ({"uz": "🚚 #{oid} buyurtma yo'lda", "ru": "🚚 Заказ #{oid} в пути"},
                {"uz": "Kuryer yo'lga chiqdi — yaqinlashgan sari xabar beramiz.",
                 "ru": "Курьер выехал — сообщим, когда будет рядом."}),
    "delivered": ({"uz": "🎉 #{oid} buyurtma yetkazildi", "ru": "🎉 Заказ #{oid} доставлен"},
                  {"uz": "Yoqimli ishtaha! Fikringizni botda qoldiring.",
                   "ru": "Приятного аппетита! Оставьте отзыв в боте."}),
    "cancelled": ({"uz": "#{oid} buyurtma bekor qilindi", "ru": "Заказ #{oid} отменён"},
                  {"uz": "Savol bo'lsa, botga yozing.", "ru": "Если есть вопросы — напишите в бот."}),
}


def plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


async def send(user_id: int, kind: str, title: dict, body: dict, tag: str = "") -> None:
    """Ikkala kanalga. title/body — {uz, ru}."""
    if not user_id:
        return
    try:
        import push
        texts = push.Texts({k: plain(v) for k, v in title.items()}, {k: plain(v) for k, v in body.items()})
        try:
            await push.deliver(user_id, kind, texts, "/")
        except Exception:
            logger.info("app push to %s failed", user_id, exc_info=True)
        import web_push
        lang = await database.get_user_language(user_id) or "uz"
        t, b = texts.for_lang(lang)
        await web_push.deliver(user_id, push._alphabet(t, lang), push._alphabet(b, lang), web_push.bot_url(), tag)
    except Exception:
        logger.warning("phone push to %s failed", user_id, exc_info=True)


def fire(user_id: int, kind: str, title: dict, body: dict, tag: str = "") -> None:
    """Fon vazifasi — chaqiruvchi kutmaydi."""
    try:
        task = asyncio.get_running_loop().create_task(send(user_id, kind, title, body, tag))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
    except RuntimeError:
        pass


def order_status(order: dict, status: str) -> None:
    """Buyurtma holati o'zgardi (bot xabari bilan birga)."""
    pair = STATUS.get(status)
    if not pair or not order or not order.get("user_id"):
        return
    oid = order.get("id")
    title = {k: v.format(oid=oid) for k, v in pair[0].items()}
    fire(int(order["user_id"]), "buyurtma", title, pair[1], tag=f"order-{oid}")
