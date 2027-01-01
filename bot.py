"""
Ketoshop
Telegram Marketplace Bot for organic & natural products in Uzbekistan
"""
import asyncio
import logging
import os

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import MenuButtonWebApp, WebAppInfo

from config import BOT_TOKEN, ADMIN_IDS
from database import init_db, close_db, get_extra_admin_ids
from pg_storage import PostgresStorage
from activity import ActivityMiddleware
from subscription_gate import SubscriptionGateMiddleware
from state_guard import StateResetOnCommandMiddleware
import tg_safety
import admin_mood

# Handlers
from handlers.webapp_data import router as webapp_data_router
from handlers.start import router as start_router
from handlers.catalog import router as catalog_router
from handlers.cart import router as cart_router
from handlers.seller import router as seller_router
from handlers.search import router as search_router
from handlers.reviews import router as reviews_router
from review_blast import router as review_blast_router
from handlers.nps import router as nps_router
from handlers.delivery import router as delivery_router
from handlers.admin import router as admin_router
from handlers.order_edit import router as order_edit_router
from handlers.broadcast_admin import router as broadcast_admin_router
from handlers.support_relay import router as support_relay_router
from link_guard import router as link_guard_router
import channel_comments
from handlers.courier import router as courier_router
from bloggers import router as bloggers_router
from meta_leads import router as meta_leads_router
from meta_ads import router as meta_ads_router
from ad_campaigns import router as ad_campaigns_router
from admin_ads_menu import router as admin_ads_menu_router
from ads_impact import router as ads_impact_router
from ad_sources import router as ad_sources_router
from shop_links import router as shop_links_router
from ai_sales import router as ai_sales_router
from abandoned_cart import router as abandoned_cart_router
from daily_quiz import router as daily_quiz_router
from cart_reservations import router as cart_reservations_router
from retention import router as retention_router
from keto_explainer import router as keto_explainer_router
from bot_discount import router as bot_discount_router
from onboarding_video import router as onboarding_video_router
from welcome_recipe import router as welcome_recipe_router
from bot_discount_campaign import router as bot_discount_campaign_router
from stock_alerts import router as stock_alerts_router
from recipe_channel import router as recipe_channel_router
from keto_fakt import router as keto_fakt_router
from restock_notify import router as restock_notify_router
from referral_stats import router as referral_stats_router
from referral_program import router as referral_program_router
from retention_stats import router as retention_stats_router
from review_stats import router as review_stats_router
from jar_stats import router as jar_stats_router
from sinov_buyurtma import router as sinov_buyurtma_router
from customer_portrait import router as customer_portrait_router

from webapp_server import create_webapp


async def _register_commands(bot: Bot, logger) -> None:
    """Publish the "/" menu. Per-chat scopes are best-effort: a chat the bot
    has never seen (an admin who never messaged it, a blogger who hasn't
    started it yet) makes Telegram reject that one scope, which must not stop
    the others — the default list is what matters most."""
    from aiogram.types import (BotCommandScopeAllChatAdministrators, BotCommandScopeAllGroupChats,
                               BotCommandScopeAllPrivateChats, BotCommandScopeChat,
                               BotCommandScopeDefault)
    from keyboards import BUYER_COMMANDS, ADMIN_COMMANDS, BLOGGER_COMMAND

    # Private chats only (owner, 2026-10-04): a "/" menu in a group put the
    # shop's buttons in front of every member. The default scope is emptied
    # too, because groups fall back to it when they have no list of their own.
    try:
        await bot.set_my_commands(BUYER_COMMANDS, scope=BotCommandScopeAllPrivateChats())
        for scope in (BotCommandScopeDefault(), BotCommandScopeAllGroupChats(),
                      BotCommandScopeAllChatAdministrators()):
            await bot.delete_my_commands(scope=scope)
        logger.info("Bot commands registered (%d for private chats, none in groups)", len(BUYER_COMMANDS))
    except Exception:
        logger.exception("Failed to set default bot commands")

    for admin_id in ADMIN_IDS:
        try:
            await bot.set_my_commands(BUYER_COMMANDS + ADMIN_COMMANDS,
                                      scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception:
            logger.warning("Could not set admin commands for %s", admin_id, exc_info=True)

    from config import OPERATOR_IDS
    from keyboards import OPERATOR_COMMAND
    import roles
    from config import STAFF_SECTIONS
    for staff_id in list(STAFF_SECTIONS):
        try:
            await bot.set_my_commands(BUYER_COMMANDS + roles.commands_for(roles.sections_of(staff_id)),
                                      scope=BotCommandScopeChat(chat_id=staff_id))
        except Exception:
            logger.warning("Could not set staff commands for %s", staff_id, exc_info=True)
    for operator_id in OPERATOR_IDS:
        if operator_id in ADMIN_IDS or operator_id in STAFF_SECTIONS:
            continue
        try:
            await bot.set_my_commands(BUYER_COMMANDS + [OPERATOR_COMMAND],
                                      scope=BotCommandScopeChat(chat_id=operator_id))
        except Exception:
            logger.warning("Could not set operator commands for %s", operator_id, exc_info=True)

    try:
        from database import get_blogger_user_ids
        for blogger_id in await get_blogger_user_ids():
            if blogger_id in ADMIN_IDS or blogger_id in STAFF_SECTIONS:
                continue
            try:
                await bot.set_my_commands(BUYER_COMMANDS + [BLOGGER_COMMAND],
                                          scope=BotCommandScopeChat(chat_id=blogger_id))
            except Exception:
                logger.warning("Could not set blogger commands for %s", blogger_id, exc_info=True)
    except Exception:
        logger.exception("Failed to set blogger command scopes")


async def main():
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    logger = logging.getLogger(__name__)

    # Initialize database
    await init_db()
    # Qayta sotuv tables (retention.py) — before any handler can read an offer.
    import retention
    await retention.ensure_schema()
    # Android app sessions (app_auth.py).
    import app_auth
    await app_auth.ensure_schema()
    # Katta qadoqlar (Steviya 5kg) qoldig'i kg'da kiritilgan edi — bir marta qadoq soniga (stock_units.py).
    import stock_units
    import database as _db
    try:
        async with _db.pool.acquire() as _conn:
            stock_kg_migrated = await stock_units.migrate(_conn)
    except Exception:
        logger.exception("stock_units migration failed")
        stock_kg_migrated = []
    # 🚚 Yetkazish narxlari (delivery_prices.py): admin sozlamasi + faol aksiya — checkout'dan oldin xotiraga.
    import delivery_prices
    await delivery_prices.refresh()
    asyncio.create_task(delivery_prices.scheduler_loop())
    logger.info("Database initialized")

    # Categories used to be a hardcoded list (locales.py); now admins can add
    # their own from either admin panel. Registers every DB category into
    # locales.CATEGORIES/get_category_name so the many existing call sites
    # (bot keyboards, webapp category tabs, admin.html dropdown) keep working
    # unchanged — create_category() keeps this in sync live after startup.
    from database import sync_categories_to_locales
    await sync_categories_to_locales()

    # Merge admins added at runtime (via the bot's "Add admin" flow) into the
    # hardcoded/env ADMIN_IDS list. Mutated in place (not reassigned) so
    # every module that already did `from config import ADMIN_IDS` sees the
    # update immediately — they all hold a reference to this same list.
    extra_admins = await get_extra_admin_ids()
    for admin_id in extra_admins:
        if admin_id not in ADMIN_IDS:
            ADMIN_IDS.append(admin_id)
    if extra_admins:
        logger.info("Loaded %d extra admin(s) from DB", len(extra_admins))
    # 📞 Call Centre: jadvallar + operatorlar ro'yxati (call_centre.py).
    import call_centre
    await call_centre.ensure_schema()
    await call_centre.load_operators()
    # 👥 Cheklangan xodimlar va ularning rollari (roles.py).
    import roles
    await roles.load()
    # 🏙 Kuryer narxi tumanga qarab — adminlar qo'ygan narxlar xotiraga (district_fees.py).
    import district_fees
    await district_fees.load()

    from config import WEBAPP_URL
    logger.info("WEBAPP_URL = '%s'", WEBAPP_URL)

    # Initialize bot and dispatcher — Postgres-backed FSM so checkout state
    # survives bot restarts (users mid-cheque don't get wedged).
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    # Guarantees a message still arrives when a name/address/note interpolated
    # into an HTML template contains a bare "<" or "&" — see tg_safety.py.
    tg_safety.install(bot)
    # A mood-lifting line under every admin notification — see admin_mood.py.
    bot.session.middleware(admin_mood.AdminCheerMiddleware(ADMIN_IDS))
    # Yangi alifbo (Ö Ğ Ş Ç) for Latin-Uzbek readers — registered after the
    # cheer line so it converts the final text; /alifbo flips it (alphabet.py).
    import alphabet
    await alphabet.load()
    # «Savolingiz bo'lsa — botga yozing» on every post (post_ask.py) — before the
    # alphabet (it converts this line too) and the channel signature (last line).
    import post_ask
    bot.session.middleware(post_ask.PostAskMiddleware())
    bot.session.middleware(alphabet.NewAlphabetMiddleware())
    # «💚 @ketoshop_uz — Сизнинг Кето дўконингиз» at the end of every channel
    # post — registered last, so it signs the final text (channel_signature.py).
    import channel_signature
    bot.session.middleware(channel_signature.ChannelSignatureMiddleware())
    # Kanalga kuniga ko'pi bilan 2 ta post (channel_cap.py): qo'lda chiqqani ham hisobda.
    import channel_cap
    bot.session.middleware(channel_cap.ChannelCapMiddleware())
    storage = PostgresStorage()
    dp = Dispatcher(storage=storage)
    dp.update.outer_middleware(admin_mood.CurrentUserMiddleware())
    # Every message in the channel's discussion group is kept (owner, 2026-11-27:
    # "kanal postlaridagi hamma izohlarni saqlaydigan qil") — first, so even a
    # comment link_guard deletes or a later middleware stops is recorded.
    dp.message.outer_middleware(channel_comments.ChannelCommentsMiddleware())
    # Buyers' own text back to old Latin before any handler matches it:
    # reply buttons are sent in the new alphabet («🏠 Boş menyu»), handlers
    # know the old labels (owner, 2026-11-06). First, so everything after sees it.
    dp.message.outer_middleware(alphabet.IncomingOldLatinMiddleware())
    # 👥 Rollar: xodimning roliga kirgan bitta harakatni ochadi (roles.py) —
    # quyidagi hamma `in ADMIN_IDS` tekshiruvlaridan oldin.
    role_mw = roles.GrantMiddleware()
    dp.message.outer_middleware(role_mw)
    dp.callback_query.outer_middleware(role_mw)

    # In groups the bot is not a menu: members' commands get no reply and
    # its buttons answer only admins (owner, 2026-10-04) — see group_quiet.py.
    from group_quiet import GroupQuietMiddleware
    quiet_mw = GroupQuietMiddleware()
    dp.message.outer_middleware(quiet_mw)
    dp.callback_query.outer_middleware(quiet_mw)

    # Channel-subscription gate — must run before activity logging so a
    # blocked (not-yet-subscribed) attempt never counts as real engagement.
    gate_mw = SubscriptionGateMiddleware()
    dp.message.outer_middleware(gate_mw)
    dp.callback_query.outer_middleware(gate_mw)

    # Activity logging for the admin dashboard (daily active users + top
    # buttons/sections) — registered before routers so every update is seen.
    activity_mw = ActivityMiddleware()
    dp.message.outer_middleware(activity_mw)
    dp.callback_query.outer_middleware(activity_mw)

    # 🗣 Answers to the product feedback ask go to the admins as «Mijoz fikri»
    # and are kept under the product (fikr_blast.py, owner 2026-12-05).
    import fikr_blast
    dp.message.outer_middleware(fikr_blast.ReplyMiddleware())
    # 🧭 CustDev — guruhlar bo'yicha «nega?» so'rovi (custdev.py, egasi 2027-01-01).
    import custdev
    dp.message.outer_middleware(custdev.ReplyMiddleware())
    dp.include_router(custdev.router)
    # 💵 /foyda — sof foyda tarkibi (foyda_tarkibi.py, egasi 2027-01-01).
    import foyda_tarkibi
    dp.include_router(foyda_tarkibi.router)

    # A slash command always wins over whatever "waiting for X" state a
    # stale flow left behind — see state_guard.py.
    dp.message.outer_middleware(StateResetOnCommandMiddleware())

    # Register the slash commands so typing "/" offers them — a real table of
    # contents for the bot (owner request 2026-09-01: "shu yerda tayyor
    # shortcutlar bo'lsin"). Three scopes, because the useful list differs per
    # audience: everyone gets the shop, admins additionally get the panel and
    # the operational commands, and each partner blogger gets /bloger. The
    # chat's menu button is taken by the Mini App, so this typed list plus the
    # persistent reply keyboard (keyboards.persistent_menu_keyboard) are the
    # two ways around.
    await _register_commands(bot, logger)

    # Warm the aksiya cache before the first update is handled — the synchronous
    # keyboard builders read it without awaiting (promotions.cached_active), so
    # a cold cache would hide the aksiya button until something else refreshed it.
    import promotions
    try:
        await promotions.get_active(force=True)
    except Exception:
        logger.exception("Failed to warm the promotion cache")

    # Point the persistent chat menu button at THIS deployment's Mini App.
    # Without this the button keeps whatever URL was set via BotFather, which
    # can silently point at a different deployment (the app shell loads but
    # every /api/* call hits the wrong server and fails initData auth).
    if WEBAPP_URL:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="🌿 Do'kon",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            )
            logger.info("Chat menu button set to Mini App: %s", WEBAPP_URL)
        except Exception:
            logger.exception("Failed to set chat menu button")

    # Register routers (order matters! webapp_data first to catch web_app_data
    # messages; broadcast_admin right after start so its admin-only slash
    # commands (/nps_now, /tips_now, …) always win even if the admin happens
    # to be stuck mid-FSM in some other flow — e.g. search's "waiting_query"
    # state has no text filter, so without this a stray "/nps_test" typed
    # while mid-search gets swallowed as a search query instead of a command)
    # Group link guard first — a non-admin's link in a group is deleted
    # before any other handler can react to it (see link_guard.py).
    # 📍 Kuryerning jonli lokatsiyasi — boshqa lokatsiya handlerlaridan oldin (courier_near.py).
    import courier_near
    dp.include_router(courier_near.router)
    # 📮 Trek raqam javobi umumiy matn handlerlaridan (AI) oldin ushlansin.
    import pochta_kuzatuv
    dp.include_router(pochta_kuzatuv.router)
    import yolda_km
    dp.include_router(yolda_km.router)
    import web_push
    dp.include_router(web_push.router)
    import order_1500_gift
    dp.include_router(order_1500_gift.router)
    import growth_report
    dp.include_router(growth_report.router)
    import portret_karta
    dp.include_router(portret_karta.router)
    dp.include_router(link_guard_router)
    # 💬 «Peshqadam mijozlarimiz fikri» — admin-approved quotes to the channel (mijozlar_fikri.py).
    import mijozlar_fikri
    dp.include_router(mijozlar_fikri.router)
    # 🔥 Steviya/Eritritol aksiyasi — hammaga xabar, admin tugmasi bilan (aksiya_xabar.py).
    import aksiya_xabar
    dp.include_router(aksiya_xabar.router)
    dp.include_router(channel_comments.router)
    # 📦 Oylik savat — obuna konstruktori; 2026-12-16 dan hamma uchun (oylik_savat.py),
    # va uning progrevi: har 2 kunda bitta rakurs (oylik_progrev.py).
    import oylik_savat
    dp.include_router(oylik_savat.router)
    import oylik_progrev
    dp.include_router(oylik_progrev.router)
    import forecast_progress
    dp.include_router(forecast_progress.router)
    # 📱 /start applogin_… — the Android app's login confirmation (app_auth.py),
    # before every private-chat router so the payload is never read as a
    # blogger/ad code or swallowed by another flow.
    import app_auth
    dp.include_router(app_auth.router)
    # ⚖️ Yurist-agent: every message in its group topic is a question (yurist.py).
    from yurist import router as yurist_router
    dp.include_router(yurist_router)
    # 💬 Instagram/Facebook izohlari: admin kartochkaga reply qilsa — izohga
    # javob. Filtri faqat izoh kartochkasiga reply'ni ushlaydi, shuning uchun
    # erta turadi (admin boshqa FSM holatida bo'lsa ham javob ketadi).
    from meta_comments import router as meta_comments_router
    dp.include_router(meta_comments_router)
    from channel_voice import router as channel_voice_router
    dp.include_router(channel_voice_router)
    from comment_followup import router as comment_followup_router
    dp.include_router(comment_followup_router)
    # /oyinlar — the games centre's numbers for admins (games.py).
    from games import router as games_router
    dp.include_router(games_router)
    # 🔥 Morning reminder of the daily games' streak + its 🔕 button (game_reminder.py).
    from game_reminder import router as game_reminder_router
    dp.include_router(game_reminder_router)
    # 📩 Instagram Direct AI javoblari: /ig_direct (holat, on/off, test).
    from ig_direct import router as ig_direct_router
    dp.include_router(ig_direct_router)
    from push_cap import router as push_cap_router
    dp.include_router(push_cap_router)
    from feedback_ask import router as feedback_ask_router
    dp.include_router(feedback_ask_router)
    from gemini_compare import router as gemini_compare_router
    dp.include_router(gemini_compare_router)
    from forecast_report import router as forecast_report_router
    dp.include_router(forecast_report_router)
    from ai_balance import router as ai_balance_router
    dp.include_router(ai_balance_router)
    from ig_guard import router as ig_guard_router
    dp.include_router(ig_guard_router)
    from ai_review import router as ai_review_router
    dp.include_router(ai_review_router)
    from ad_reanswer import router as ad_reanswer_router
    dp.include_router(ad_reanswer_router)
    from ai_examples import router as ai_examples_router
    dp.include_router(ai_examples_router)
    from example_ask import router as example_ask_router
    dp.include_router(example_ask_router)
    from unpaid_cases import router as unpaid_cases_router
    dp.include_router(unpaid_cases_router)
    from ai_eval import router as ai_eval_router
    dp.include_router(ai_eval_router)
    from ig_milestones import router as ig_milestones_router
    dp.include_router(ig_milestones_router)
    dp.include_router(webapp_data_router)
    # 📞 /callcentre — operator va adminlar uchun CRM eshigi (call_centre_bot.py).
    from call_centre_bot import router as call_centre_router
    dp.include_router(call_centre_router)
    dp.include_router(start_router)
    # 🎤 Qo'lda buyurtma ovoz bilan (voice_order.py) — admin routeridan oldin,
    # 🏠/🛒 tugmalaridan (start_router) keyin.
    # 🔗 Istalgan mahsulotga havola (product_links.py) — admin routeridan oldin.
    import product_links
    dp.include_router(product_links.router)
    import voice_order
    dp.include_router(voice_order.router)
    import voice_log
    dp.include_router(voice_log.router)
    import voice_expense
    dp.include_router(voice_expense.router)
    # 🔐 /malumotlarim — mijoz o'zi haqida saqlanganini ko'radi va o'chiradi.
    dp.include_router(customer_portrait_router)
    dp.include_router(onboarding_video_router)
    dp.include_router(welcome_recipe_router)
    dp.include_router(broadcast_admin_router)
    # 10% chegirma — admin-only /chegirma* commands, high for the same reason
    # as broadcast_admin: they must win over any FSM state an admin is in.
    dp.include_router(bot_discount_router)
    dp.include_router(bot_discount_campaign_router)
    # State-filtered text steps (qty / product search) must beat the catalog
    # search and support-relay catch-alls below.
    dp.include_router(order_edit_router)
    # 🔎 Buyurtmani raqami bo'yicha qidirish — admin va kuryer (state-filtered text).
    from handlers.order_search import router as order_search_router
    dp.include_router(order_search_router)
    # 🏙 Tuman narxlari: /tuman_narx — adminlar kuryer narxini tumanlar bo'yicha qo'yadi.
    from handlers.district_fees_admin import router as district_fees_router
    dp.include_router(district_fees_router)
    dp.include_router(admin_mood.router)
    dp.include_router(alphabet.router)
    # Meta lead inbox — admin-only /leads, /leads_test and the
    # "Bog'landim" callback. Registered high so its slash commands beat
    # any FSM state an admin happens to be stuck in, same reasoning as
    # broadcast_admin above.
    dp.include_router(meta_leads_router)
    # Reklama statistikasi — /reklama, /reklama_holat. Ads Manager
    # brauzerdagi FB profiliga bog'liq; bu esa token bilan ishlaydi,
    # shuning uchun statistika har doim qo'l ostida bo'ladi.
    dp.include_router(meta_ads_router)
    # /reklama_bog — Meta kampaniyasi ↔ bot start kodi (ad_campaigns.py).
    dp.include_router(ad_campaigns_router)
    # Admin panel → «📣 Reklama va havolalar» buttons (admin_ads_menu.py).
    dp.include_router(admin_ads_menu_router)
    # /reklama ichidagi 🎬 Videolar / 📦 Mahsulotlar / 📈 Bog'liqlik tugmalari.
    dp.include_router(ads_impact_router)
    dp.include_router(ad_sources_router)
    # /sayt_havola, /sayt_havolalar — tracked Mini App links (shop_links.py).
    dp.include_router(shop_links_router)
    # /buyurtma_manba — orders by where they came from (order_origin.py).
    from order_origin import router as order_origin_router
    dp.include_router(order_origin_router)
    dp.include_router(referral_stats_router)
    dp.include_router(referral_program_router)
    dp.include_router(retention_stats_router)
    dp.include_router(review_stats_router)
    dp.include_router(jar_stats_router)
    dp.include_router(sinov_buyurtma_router)
    dp.include_router(search_router)
    dp.include_router(catalog_router)
    dp.include_router(reviews_router)
    dp.include_router(review_blast_router)
    dp.include_router(nps_router)
    dp.include_router(cart_router)
    dp.include_router(delivery_router)
    dp.include_router(seller_router)
    dp.include_router(admin_router)
    dp.include_router(courier_router)
    # Bloger kabineti — /bloger and the partner's own stats screens.
    dp.include_router(bloggers_router)
    # /savat_eslatma and /sovga admin stats — before the AI/relay catch-alls.
    dp.include_router(abandoned_cart_router)
    dp.include_router(daily_quiz_router)
    dp.include_router(cart_reservations_router)
    dp.include_router(retention_router)
    dp.include_router(keto_explainer_router)
    # /ombor — current low / out-of-stock list.
    dp.include_router(stock_alerts_router)
    dp.include_router(recipe_channel_router)
    dp.include_router(keto_fakt_router)
    # 📱 «Saytda nima bor?» — the site's games and features in the channel (channel_features.py).
    from channel_features import router as channel_features_router
    dp.include_router(channel_features_router)
    dp.include_router(restock_notify_router)
    # /chala — chala buyurtmalar: har birida nima yetishmaydi (order_gaps.py, 2026-12-04).
    from order_gaps import router as order_gaps_router
    dp.include_router(order_gaps_router)
    # Catch-all for free text that no state/handler above claimed — must stay
    # last so it never steals a message a real flow was waiting on.
    # AI sotuvchi support_relay dan oldin: hech kim ushlamagan matnni avval
    # AI ko'radi (suhbat yoqilgan bo'lsa), yoqilmagan bo'lsa relay oladi.
    from customer_orders import router as customer_orders_router
    dp.include_router(customer_orders_router)      # buyurtmasini so'ragan mijozning tasdiqlangan raqami
    dp.include_router(ai_sales_router)
    dp.include_router(support_relay_router)

    # Start aiohttp web server for Mini App
    runner = None
    port = int(os.getenv("PORT", 8080))
    try:
        app = create_webapp(bot, storage=storage)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", port)
        await site.start()
        logger.info("WebApp server started on port %d", port)
    except Exception:
        logger.exception("Failed to start WebApp server")

    # Background scheduler for the 2-day tips broadcast.
    from broadcast import scheduler_loop
    broadcast_task = asyncio.create_task(scheduler_loop(bot))

    # Background scheduler for personalized recommendations (order-history based).
    from personal_recommend import scheduler_loop as reco_scheduler_loop
    reco_task = asyncio.create_task(reco_scheduler_loop(bot))

    # Daily full-DB backup, sent to every admin on Telegram.
    from db_backup import scheduler_loop as backup_scheduler_loop
    backup_task = asyncio.create_task(backup_scheduler_loop(bot))

    # Keto gamification — daily refresh of every user's pinned Keto card.
    from gamification import scheduler_loop as keto_scheduler_loop
    keto_task = asyncio.create_task(keto_scheduler_loop(bot))

    # Meta (Facebook/Instagram) Lead Ads -> Telegram. Polls the Graph API and
    # pushes every new Instant Form lead to all admins. Dormant no-op unless
    # META_PAGE_TOKEN is set, so this is safe to deploy before the token is.
    from meta_leads import scheduler_loop as meta_leads_scheduler_loop
    meta_leads_task = asyncio.create_task(meta_leads_scheduler_loop(bot))

    # Kunlik reklama xulosasi + "sarf yo'q" qorovuli.
    from meta_ads import scheduler_loop as meta_ads_scheduler_loop
    meta_ads_task = asyncio.create_task(meta_ads_scheduler_loop(bot))

    # Instagram/Facebook izohlari: reklama nusxalari va postlar tekshiruvi
    # (webhook sozlanmagan bo'lsa ham) — /izoh_token berilmaguncha jim.
    from meta_comments import scheduler_loop as meta_comments_loop
    asyncio.create_task(meta_comments_loop(bot))
    # 💸 AI sarfi: 3 soatlik xabarlar o'chirildi (egasi, 2026-12-16: "ai sarfi bo'yicha
    # bir kunda bir marotaba yetadi") — kun yakunidagi hisobot ai_sales.usage_report_loop da.
    # 📌 Tasdiqlanmagan buyurtmalar adminlarda pin; tasdiqlangani olinadi.
    from order_pins import loop as order_pins_loop
    asyncio.create_task(order_pins_loop(bot))
    # 🔁 Bir oy oldin izoh qoldirganlarga qayta, samimiy yozish (kuniga 25 tagacha).
    from comment_followup import loop as comment_followup_loop
    asyncio.create_task(comment_followup_loop(bot))
    # 📩 Instagram Direct: har daqiqada suhbatlar, javobsiz xabarga AI javob
    # (24 soat ichida); izohlar tokeni bo'lmasa jim. /ig_direct off — to'xtatish.
    from ig_direct import loop as ig_direct_loop
    asyncio.create_task(ig_direct_loop(bot))
    from price_order import loop as price_order_loop          # chegirmalar keshi: AI javobida avval asl narx
    asyncio.create_task(price_order_loop())
    from ig_direct import fast_loop as ig_direct_fast_loop      # davom etayotgan suhbatlarga darhol javob
    asyncio.create_task(ig_direct_fast_loop(bot))
    # 🔁 AI ishlamay qolgan paytdagi javobsiz bot/guruh savollariga — AI qaytgach
    # kechikkan javob (08–23, missed_replies.py).
    from missed_replies import loop as missed_replies_loop
    asyncio.create_task(missed_replies_loop(bot))
    # 🗣 2 kunda bir AI xaridorlardan oldingi mahsuloti haqida qisqa fikr so'raydi.
    from feedback_ask import scheduler_loop as feedback_ask_loop
    asyncio.create_task(feedback_ask_loop(bot))
    # A one-off message to one buyer, approved by the owner (customer_notice.py).
    from customer_notice import scheduler_loop as customer_notice_loop
    asyncio.create_task(customer_notice_loop(bot))
    # 📈 Yil boshidan o'sish — bir marta adminlarga (growth_report.py; /osish istalgan payt).
    import growth_report as _growth
    asyncio.create_task(_growth.send_once(bot))
    # Avval yuborilib adminlarga yetmagan mijoz rasmlari — bir marta (recover_photos.py).
    from recover_photos import scheduler_loop as recover_photos_loop
    asyncio.create_task(recover_photos_loop(bot))
    # To'langan, lekin buyurtmasi topilmagan mijozlar — yopilguncha adminlarga eslatma.
    from unpaid_cases import scheduler_loop as unpaid_cases_loop
    asyncio.create_task(unpaid_cases_loop(bot))
    from ai_review import scheduler_loop as ai_review_loop
    asyncio.create_task(ai_review_loop(bot))
    # Instagram: har 50 ta AI javobida adminlarga hisobot (izohlar va Direct alohida).
    from ig_milestones import scheduler_loop as ig_milestones_loop
    asyncio.create_task(ig_milestones_loop(bot))
    # 🔥 07:30 — the daily games' streak reminder (game_reminder.py).
    # 🗣 Kun davomida adminlarga bir tugmalik savollar: qaysi javob odamdek (example_ask.py).
    from example_ask import scheduler_loop as example_ask_loop
    asyncio.create_task(example_ask_loop(bot))
    # 🔁 Reklama izohlariga qayta to'g'ri javob — faqat egasi /reklama_qayta da boshlasa (ad_reanswer.py).
    from ad_reanswer import loop as ad_reanswer_loop
    asyncio.create_task(ad_reanswer_loop(bot))
    # 🌍 Prognoz uchun tashqi signallar: yangilik, qonun, Telegram, Google News (market_signals.py).
    from market_signals import scheduler_loop as market_signals_loop
    asyncio.create_task(market_signals_loop(bot))
    # 🔁 Prognoz har kuni 07:00: o'tgan prognozlarni tekshiradi, o'zini sozlaydi, yangi surat (forecast_engine.py).
    from forecast_engine import scheduler_loop as forecast_daily_loop
    # 📦 Ombor tarixi har 30 daqiqada (forecast_data.py) — tovar tugashi prognozga kiradi.
    from forecast_data import stock_loop as stock_history_loop
    # 📣 Kanal obunachilari (soatlik), kanal va Instagram postlari — postlar ta'siri (post_impact.py).
    from post_impact import scheduler_loop as post_impact_loop
    asyncio.create_task(post_impact_loop(bot))
    # 🔎 Kanallar va raqobatchilar: o'zi topadi, saralaydi, kuzatadi (channel_discovery.py).
    from channel_discovery import scheduler_loop as channel_discovery_loop
    asyncio.create_task(channel_discovery_loop(bot))
    asyncio.create_task(stock_history_loop(bot))
    asyncio.create_task(forecast_daily_loop(bot))
    # 📈 Har kuni 08:00 — barcha adminlarga bugun / 7 / 30 / 90 kun prognozi, o'zini tekshirib boradi (forecast_report.py).
    from forecast_report import scheduler_loop as forecast_report_loop
    asyncio.create_task(forecast_report_loop(bot))
    from game_reminder import scheduler_loop as game_reminder_loop
    asyncio.create_task(game_reminder_loop(bot))
    # 💬 Every 2 days the best customer quote goes to the admins for ✅ (mijozlar_fikri.py).
    from mijozlar_fikri import scheduler_loop as quotes_loop
    asyncio.create_task(quotes_loop(bot))
    # 🔥 Aksiya: xabarning qolganlari, yangi kirganlar, qoldiq tugasa chegirma o'chadi.
    from aksiya_xabar import scheduler_loop as aksiya_loop
    asyncio.create_task(aksiya_loop(bot))
    # 🖼 Shop photos made light and ready before buyers open them (photo_thumbs.py).
    from photo_thumbs import warm_loop as photo_warm_loop
    asyncio.create_task(photo_warm_loop(bot))
    # 📦 Oylik savat: kelish kunidan 2 kun oldin eslatma (oylik_savat.py).
    from oylik_savat import scheduler_loop as oylik_savat_loop
    asyncio.create_task(oylik_savat_loop(bot))
    from oylik_progrev import scheduler_loop as oylik_progrev_loop
    asyncio.create_task(oylik_progrev_loop(bot))
    # 📞 09:00 — Call Centre operatorlariga ish kuni boshlanishi (faqat xodimlar).
    from call_centre_bot import morning_loop as call_centre_morning_loop
    asyncio.create_task(call_centre_morning_loop(bot))

    # Aksiya / Bonus — closes a campaign out the moment its window ends (so
    # bonuses stop being granted without anyone touching the admin panel) and
    # keeps the shared campaign cache warm. No-op tick when nothing is running.
    from promotions import scheduler_loop as promo_scheduler_loop
    promo_task = asyncio.create_task(promo_scheduler_loop(bot))

    # Kunlik qiziqish eslatmasi — one nudge a day about the product each
    # person keeps looking at, with the aksiya offer attached when that
    # product is part of it. Stands down on days another broadcast already
    # went out (see daily_interest.py).
    from daily_interest import scheduler_loop as interest_scheduler_loop
    interest_task = asyncio.create_task(interest_scheduler_loop(bot))

    # Maqsadlar — the daily-sales and monthly-profit targets. Records the
    # day's figures on every tick and pushes the standing to the ADMINS twice
    # a day; nothing here ever reaches a buyer.
    from targets import scheduler_loop as targets_scheduler_loop
    targets_task = asyncio.create_task(targets_scheduler_loop(bot))

    # Sovg'a kampaniyasi — 100 gr Eritritol on every 111 000 so'm+ order for
    # 30 days, starting with the 09:00 announcement. Books every delivered
    # gift into Chiqimlar.
    from gift_campaign import scheduler_loop as gift_scheduler_loop
    gift_task = asyncio.create_task(gift_scheduler_loop(bot))

    # Kuryer xarajati — 25 000 (Toshkent) / 5 000 (viloyat pochtasi) booked
    # into Chiqimlar for every delivered order, see delivery_costs.py.
    from delivery_costs import scheduler_loop as delivery_cost_loop
    delivery_cost_task = asyncio.create_task(delivery_cost_loop(bot))

    # Tashlab ketilgan savat — the 3 h reminder (warns before the hold ends) with one-tap checkout.
    from abandoned_cart import scheduler_loop as cart_reminder_loop
    cart_reminder_task = asyncio.create_task(cart_reminder_loop(bot))

    # Keto savol: every 2 days at 20:00 one question from the site's games to
    # every buyer, answer + "continue on the site" (daily_quiz.py).
    from daily_quiz import scheduler_loop as daily_quiz_loop
    daily_quiz_task = asyncio.create_task(daily_quiz_loop(bot))
    # YANGI5: new members' 8-hour 5% — timer message, 2/4/6 h reminders (welcome_promo.py).
    from welcome_promo import scheduler_loop as welcome_promo_loop
    welcome_promo_task = asyncio.create_task(welcome_promo_loop(bot))
    # Savat broni: a cart line's 6 h hold ends → back on sale + a note to the
    # buyer, and whoever waited for it hears (cart_reservations.py, restock_notify.py).
    from cart_reservations import scheduler_loop as cart_hold_loop
    cart_hold_task = asyncio.create_task(cart_hold_loop(bot))

    # A new order watcher gets every undelivered order once, as a test.
    from order_watchers import scheduler_loop as order_watchers_loop
    asyncio.create_task(order_watchers_loop(bot))

    # One-off stock corrections (stock_corrections.py) — each applied once.
    from stock_corrections import run_once as stock_corrections_once
    asyncio.create_task(stock_corrections_once(bot))
    # One-off category name fixes (category_corrections.py) — each applied once.
    from category_corrections import run_once as category_corrections_once
    asyncio.create_task(category_corrections_once())

    # Qayta sotuv — one personal message a week at most: "tugab qolmadimi?",
    # 2nd-order gift, win-back. Daily at 09:30, see retention.py.
    from retention import scheduler_loop as retention_loop
    retention_task = asyncio.create_task(retention_loop(bot))

    # One-off, 18.09.2026 17:30: explain Keto coins to everyone in plain words
    # and switch spending on (keto_explainer.py).
    from keto_explainer import scheduler_loop as keto_explainer_loop
    keto_explainer_task = asyncio.create_task(keto_explainer_loop(bot))

    # One-off, from the deploy on: two warm teasers 2 h apart, then the 10%
    # bot-order discount is switched on and announced (bot_discount_campaign.py).
    from bot_discount_campaign import scheduler_loop as bot_discount_campaign_loop
    bot_discount_campaign_task = asyncio.create_task(bot_discount_campaign_loop(bot))
    # The 10% ends 14.10 23:59 (owner, 2026-10-12): "2 kun qoldi" the day
    # before, "oxirgi kun" on the day, then one note to the admins.
    from bot_discount_campaign import countdown_loop as bot_discount_countdown_loop
    bot_discount_countdown_task = asyncio.create_task(bot_discount_countdown_loop(bot))
    # Once, by day: which products the 10% can't fully apply to without
    # selling under cost, and which have no cost price at all (bot_discount.py).
    from bot_discount import margin_report_once
    bot_discount_margin_task = asyncio.create_task(margin_report_once(bot))

    # Ombor ogohlantirishlari — every admin hears when a product runs low (<5)
    # or out, each time it reaches that level, from any code path.
    from stock_alerts import scheduler_loop as stock_alerts_loop
    stock_alerts_task = asyncio.create_task(stock_alerts_loop(bot))
    # …and the full stock status to the staff group every night at 23:59.
    from stock_alerts import night_report_loop as stock_night_loop
    stock_night_task = asyncio.create_task(stock_night_loop(bot))
    # New site recipe → the channel, with a button into the Mini App
    # (recipe_channel.py), 11:00 on the days a new recipe opens.
    from recipe_channel import scheduler_loop as recipe_channel_loop
    recipe_channel_task = asyncio.create_task(recipe_channel_loop(bot))
    # 🔎 «Keto fakt» — every 2 days at 16:00, on the recipe-free days.
    from keto_fakt import scheduler_loop as keto_fakt_loop
    keto_fakt_task = asyncio.create_task(keto_fakt_loop(bot))
    from channel_features import scheduler_loop as channel_features_loop
    asyncio.create_task(channel_features_loop(bot))
    # "Siz qiziqqan mahsulot qaytdi" — buyers who asked on a sold-out product
    # hear when it's restocked, 09:00–21:00 (restock_notify.py).
    from restock_notify import scheduler_loop as restock_notify_loop
    restock_notify_task = asyncio.create_task(restock_notify_loop(bot))
    # 1–2★ with no comment: a polite "what went wrong?" to the buyer, 10:00–
    # 20:00, once per review; the answer comes back through the support relay
    # (review_followup.py). REVIEW_FOLLOWUP=0 switches it off.
    from review_followup import scheduler_loop as review_followup_loop
    review_followup_task = asyncio.create_task(review_followup_loop(bot))
    # 🧾 Tarkibi: products nobody has written one for get the library's, at
    # startup and every hour after (product_composition.py).
    from product_composition import scheduler_loop as composition_loop
    composition_task = asyncio.create_task(composition_loop())
    # Fikr so'rovi (owner, 2026-10-24): every buyer asked once about what
    # they bought, 09:00–21:00 until LAST_DAY (review_blast.py).
    # REVIEW_BLAST=0 switches it off.
    from review_blast import scheduler_loop as review_blast_loop
    review_blast_task = asyncio.create_task(review_blast_loop(bot))
    # 🗣 One product feedback ask to every buyer (owner, 2026-12-05: "hoziroq yubor").
    from fikr_blast import scheduler_loop as fikr_blast_loop
    asyncio.create_task(fikr_blast_loop(bot))
    from custdev import scheduler_loop as custdev_loop
    asyncio.create_task(custdev_loop(bot))
    # 🎁 5000 Keto to «Xavf ostida» customers, once, in daytime (owner, 2026-12-07; keto_gift.py).
    # 💰 Tizim foydasi — har oyning 1-kuni 10:00 adminlarga (system_value.py, egasi 2026-12-12).
    from system_value import scheduler_loop as system_value_loop
    asyncio.create_task(system_value_loop(bot))
    from keto_gift import scheduler_loop as keto_gift_loop
    asyncio.create_task(keto_gift_loop(bot))
    # 📨 #1471: BTS + naqd xato bilan qabul qilingan — mijozga uzr va karta orqali to'lov (bir marta).
    import order_1471_notice
    asyncio.create_task(order_1471_notice.start(bot))
    # 🎉 1 500 ta buyurtma (keyin har 500) — kanalga raqamlar bilan bitta e'lon (order_milestone.py).
    from order_milestone import scheduler_loop as order_milestone_loop
    asyncio.create_task(order_milestone_loop(bot))
    # 🎁 1 500-buyurtma egasiga 100 000 Keto — admin tanlaydi, keyin mijoz + kanal (order_1500_gift.py).
    import order_1500_gift as _o1500
    asyncio.create_task(_o1500.scheduler_loop(bot))
    # 🧑‍🤝‍🧑 Yetkazilgandan keyin portret kartasi — faqat tugmalar, 100 Keto (portret_karta.py).
    import portret_karta as _pk
    asyncio.create_task(_pk.scheduler_loop(bot))
    # 📮 Pochta jo'natmalari: mijozdan «oldingizmi?», uzoq qolganlar adminlarga (pochta_kuzatuv.py).
    import pochta_kuzatuv as _pkz
    asyncio.create_task(_pkz.scheduler_loop(bot))
    # 📦 Oylik savat — kanalda ham progrev, 2 kunda bitta post (oylik_kanal.py).
    from oylik_kanal import scheduler_loop as oylik_kanal_loop
    asyncio.create_task(oylik_kanal_loop(bot))
    # 🔮 Prognoz aniqligi boshidan hozirgacha — adminlarga bir marta (forecast_progress.py).
    import forecast_progress
    asyncio.create_task(forecast_progress.start(bot))
    if stock_kg_migrated:
        asyncio.create_task(stock_units.notify_admins(bot, stock_kg_migrated))

    # "Nima yangi" — this release's notes to every admin, once, in daytime.
    # Daily "Kun mahsuloti": one product to every buyer and to the channel.
    from product_of_day import scheduler_loop as product_of_day_loop
    product_of_day_task = asyncio.create_task(product_of_day_loop(bot))

    # Kunlik kanal posti: 19:47 da bitta kontent posti @ketoshop_uz ga.
    from channel_posts import scheduler_loop as channel_posts_loop
    channel_posts_task = asyncio.create_task(channel_posts_loop(bot))

    # Every third day: the last 30 days' TOP-10, with no sales quantities.
    from channel_bestsellers import scheduler_loop as channel_bestsellers_loop
    channel_bestsellers_task = asyncio.create_task(channel_bestsellers_loop(bot))

    # «Siz ham tatib ko'rganmisiz?» — eng ko'p tanlangan mahsulot, kanalda poll (tanlov_poll.py).
    from tanlov_poll import scheduler_loop as tanlov_poll_loop
    tanlov_poll_task = asyncio.create_task(tanlov_poll_loop(bot))

    from release_notes import scheduler_loop as release_notes_loop
    release_notes_task = asyncio.create_task(release_notes_loop(bot))

    # One-off: admins get the list of orders that came in with half packs
    # (the 2026-11-06 fix), once, in daytime — pack_audit.py.
    from pack_audit import scheduler_loop as pack_audit_loop
    asyncio.create_task(pack_audit_loop(bot))
    # 🧪 One test order on the courier board after this deploy (sinov_buyurtma.py).
    from sinov_buyurtma import ensure_once as test_order_once
    asyncio.create_task(test_order_once(bot))
    # 📦 All products and sets, 15 / 30 days — once to every admin.
    from jar_stats import scheduler_loop as jar_stats_loop
    jar_stats_task = asyncio.create_task(jar_stats_loop(bot))

    # AI sotuvchi: har kuni 23:58 da adminlarga o'sha kungi token va $ sarfi.
    from ai_sales import usage_report_loop as ai_usage_report_loop
    ai_usage_report_task = asyncio.create_task(ai_usage_report_loop(bot))
    asyncio.create_task(roles.seed(bot))
    # ⚠️ OpenAI/ElevenLabs qoldig'i kamayganda, oylik budjet 80%/100% bo'lganda — hamma adminlarga (ai_balance.py).
    from ai_balance import loop as ai_balance_loop
    asyncio.create_task(ai_balance_loop(bot))
    # 🤖📣 AI va target reklama sarfi har kuni «Chiqimlar»ga avtomatik (auto_costs.py).
    import auto_costs
    asyncio.create_task(auto_costs.loop(bot))
    # 🧑‍🤝‍🧑 Mijoz portreti: har kuni 23:30 da adminlarga qaysi ma'lumot nechta
    # mijozdan yig'ilgani (customer_portrait.py). PORTRAIT_REPORT=0 — o'chiq.
    from customer_portrait import report_loop as portrait_report_loop
    portrait_report_task = asyncio.create_task(portrait_report_loop(bot))

    # One-off channel post: the all-time top 20 (owner, 2026-10-04), sent
    # once right after this deploy — see top20_post.py.
    from top20_post import scheduler_loop as top20_loop
    top20_task = asyncio.create_task(top20_loop(bot))

    # Start polling
    logger.info("Bot started! Press Ctrl+C to stop.")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        broadcast_task.cancel()
        reco_task.cancel()
        backup_task.cancel()
        keto_task.cancel()
        promo_task.cancel()
        interest_task.cancel()
        targets_task.cancel()
        gift_task.cancel()
        delivery_cost_task.cancel()
        cart_reminder_task.cancel()
        daily_quiz_task.cancel()
        retention_task.cancel()
        keto_explainer_task.cancel()
        bot_discount_campaign_task.cancel()
        bot_discount_countdown_task.cancel()
        bot_discount_margin_task.cancel()
        stock_alerts_task.cancel()
        stock_night_task.cancel()
        recipe_channel_task.cancel()
        keto_fakt_task.cancel()
        restock_notify_task.cancel()
        review_followup_task.cancel()
        composition_task.cancel()
        review_blast_task.cancel()
        product_of_day_task.cancel()
        channel_posts_task.cancel()
        channel_bestsellers_task.cancel()
        tanlov_poll_task.cancel()
        release_notes_task.cancel()
        jar_stats_task.cancel()
        ai_usage_report_task.cancel()
        portrait_report_task.cancel()
        meta_leads_task.cancel()
        meta_ads_task.cancel()
        if runner:
            await runner.cleanup()
        await close_db()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
