"""
Bot configuration settings
"""
import os
from contextvars import ContextVar

# Bot token from @BotFather
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")

# Payment provider token (from @BotFather -> Payments)
PAYMENT_PROVIDER_TOKEN = os.getenv("PAYMENT_PROVIDER_TOKEN", "YOUR_PAYMENT_TOKEN_HERE")

# Database — required. No fallback: a missing/typo'd DATABASE_URL used to
# silently fall back to a hardcoded string, masking env-wiring issues as
# opaque asyncpg TCP timeouts (lost ~half a day debugging once). Fail loud
# at import so the next time the wiring breaks, the log says exactly that.
# On Railway, set this as a reference: DATABASE_URL=${{Postgres.DATABASE_URL}}
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. On Railway, set the bot service's "
        "DATABASE_URL variable to the reference ${{Postgres.DATABASE_URL}} "
        "so it auto-tracks the Postgres add-on across recreations."
    )

# Admin user IDs (Telegram user IDs who can manage the bot)
_HARDCODED_ADMINS = {917456291, 1035429145}
_env_admins = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

# Rollar (roles.py): shu bitta harakat uchun ruxsat berilgan xodim. Hech qachon
# ro'yxatning o'ziga qo'shilmaydi — `for a in ADMIN_IDS` (xabarlar) uni ko'rmaydi.
STAFF_GRANT: ContextVar[int | None] = ContextVar("staff_grant", default=None)


class AdminIds(list):
    def __contains__(self, user_id) -> bool:
        return list.__contains__(self, user_id) or (user_id is not None and user_id == STAFF_GRANT.get())


ADMIN_IDS = AdminIds(_HARDCODED_ADMINS | _env_admins)
# Kod/env adminlari — botdan rolini o'zgartirib ham, olib tashlab ham bo'lmaydi.
PERMANENT_ADMIN_IDS = frozenset(_HARDCODED_ADMINS | _env_admins)

# Call Centre operatorlari (egasi, 2026-11-22): faqat /callcentre CRM ni
# ko'radi, admin emas. Bazadagi admins.role='operator' qatorlaridan startda
# to'ldiriladi (bot.py) va ADMIN_IDS kabi joyida o'zgartiriladi.
OPERATOR_IDS: list[int] = []
# Cheklangan xodimlar: {user_id: rollari} — roles.py (egasi, 2026-12-01).
STAFF_SECTIONS: dict[int, frozenset] = {}
# /addcourier bilan qo'shilgan kuryerlar (couriers jadvali) — botda faqat kuryer menyusi
# (egasi, 2026-12-17). roles.load() to'ldiradi, /addcourier va /rmcourier yangilaydi.
COURIER_TABLE_IDS: set[int] = set()

# Buyurtma kuzatuvchilari (owner, 2026-11-06): these accounts get only the
# new-order card and every order status card (order_admin_feed.recipients,
# handlers/cart._notify_sellers) — read-only, without the admin buttons. They
# are NOT admins: is_admin() and every other ADMIN_IDS notification leave
# them out. ORDER_WATCHER_IDS (comma-separated) adds more without a release.
_HARDCODED_ORDER_WATCHERS = {7112339935}
_env_watchers = {int(x) for x in os.getenv("ORDER_WATCHER_IDS", "").split(",") if x.strip()}
ORDER_WATCHER_IDS = sorted(_HARDCODED_ORDER_WATCHERS | _env_watchers)

# ── Buyurtma chegaralari ────────────────────────────────────────────────────
# Two standing promises the whole shop advertises, so they are defined once
# here rather than in whichever module happened to need them first.
#
# Sirli sovg'a (owner, 2026-09-19): every order at or above this goods
# subtotal gets a surprise pack from the team. Deliberately NOT a catalogue
# line — what goes in the box is the team's choice and the buyer is told only
# that something is coming (see mystery_gift.py).
MYSTERY_GIFT_FROM = 400_000
# Free Ketoshop-courier delivery across Tashkent from this goods subtotal
# (owner, 2026-09-17). Measured on products after discounts, before any Keto
# redemption and without the fee itself.
FREE_DELIVERY_FROM = 800_000

# Currency
CURRENCY = "UZS"  # Uzbek So'm

# Bot settings
ITEMS_PER_PAGE = 5
MAX_PRODUCT_PHOTOS = 5

# Support username shown in the help section (without @)
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "keto_market")

# Channel/group for order notifications (optional)
ORDER_NOTIFICATION_CHAT = os.getenv("ORDER_NOTIFICATION_CHAT", "")

# WebApp (Mini App) URL. No fallback on purpose: the old default pointed at a
# Railway deployment that no longer exists, so a missing WEBAPP_URL used to hand
# every user a button that opened "Application failed to respond" instead of the
# shop. Empty is the safe failure — bot.py then skips setting the chat menu
# button and main_menu_keyboard() leaves the store button out entirely.
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()

# Online payment destination — shown to buyers in the cheque prompt.
# Override via env so rotating the card doesn't require a redeploy.
PAYMENT_CARD_NUMBER = os.getenv("PAYMENT_CARD_NUMBER", "9860 1701 0488 8293")
PAYMENT_RECIPIENT_NAME = os.getenv("PAYMENT_RECIPIENT_NAME", "Jamshid Raupov")

# Mijozga beriladigan aloqa raqamlari. Vergul bilan bir nechtasini yozsa ham
# bo'ladi — AI sotuvchi (ai_sales.py) noqulay vaziyatda shularni yuboradi va
# suhbatni tirik odamga topshiradi.
SUPPORT_PHONES = os.getenv("SUPPORT_PHONES", "+998993641343")

# Push admin alerts when a product's stock drops to or below this number
# after an order. Fires only on the *crossing* — not on every subsequent order.
LOW_STOCK_THRESHOLD = int(os.getenv("LOW_STOCK_THRESHOLD", "5"))

# Ombor guruhi (owner, 2026-10-12): the low / out-of-stock list also goes to
# this staff group — once a day and whenever a product runs low or out — with
# everyone the bot can tag mentioned. Empty or 0 switches it off.
STOCK_GROUP_ID = int(os.getenv("STOCK_GROUP_ID", "-1004478720239").strip() or 0)

# Admin website (/admin) password. REQUIRED for the panel to work: when unset,
# /admin returns 503 instead of falling back to a guessable default.
ADMIN_WEB_PASSWORD = os.getenv("ADMIN_WEB_PASSWORD", "")

# Channel buyers must be subscribed to before using the bot (owner request
# 2026-07-27) — see subscription_gate.py. Override via env if the channel
# ever changes.
REQUIRED_CHANNEL_ID = int(os.getenv("REQUIRED_CHANNEL_ID", "-1002132040345"))
REQUIRED_CHANNEL_USERNAME = os.getenv("REQUIRED_CHANNEL_USERNAME", "ketoshop_uz")

# Bot's own @username (without @), used to build referral deep links
# (t.me/<username>?start=ref<id>) for the Keto musobaqasi contest.
BOT_USERNAME = os.getenv("BOT_USERNAME", "ketoshopbot")
