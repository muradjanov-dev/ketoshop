"""
Database layer using asyncpg (PostgreSQL)
"""
import asyncpg
import json
import math
import os
from datetime import datetime, timedelta
from config import DATABASE_URL, ADMIN_IDS

pool: asyncpg.Pool | None = None


async def init_db():
    """Initialize connection pool and database tables"""
    global pool
    pool = await asyncpg.create_pool(DATABASE_URL)

    async with pool.acquire() as conn:
        # Typo-tolerant product search. pg_trgm is a trusted extension the
        # non-superuser Railway role can create. If it's unavailable, search
        # falls back to plain ILIKE (see search_products).
        try:
            await conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        except Exception:
            pass
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS couriers (
                user_id BIGINT PRIMARY KEY,
                added_by BIGINT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                phone TEXT,
                address TEXT,
                language TEXT DEFAULT 'uz',
                is_seller INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id SERIAL PRIMARY KEY,
                seller_id BIGINT NOT NULL REFERENCES users(user_id),
                name TEXT NOT NULL,
                description TEXT,
                price DOUBLE PRECISION NOT NULL,
                unit TEXT DEFAULT 'kg',
                quantity DOUBLE PRECISION DEFAULT 0,
                category TEXT NOT NULL,
                photo_id TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS cart (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                product_id INTEGER REFERENCES products(id),
                set_id INTEGER REFERENCES product_sets(id),
                quantity DOUBLE PRECISION NOT NULL DEFAULT 1,
                CHECK ((product_id IS NOT NULL AND set_id IS NULL) OR (product_id IS NULL AND set_id IS NOT NULL))
            )
        """)
        try:
            await conn.execute("ALTER TABLE cart ALTER COLUMN product_id DROP NOT NULL")
            await conn.execute("ALTER TABLE cart ADD COLUMN IF NOT EXISTS set_id INTEGER REFERENCES product_sets(id)")
        except Exception:
            pass
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                seller_id BIGINT,
                customer_name TEXT,
                phone TEXT,
                address TEXT,
                items TEXT,
                total DOUBLE PRECISION NOT NULL,
                status TEXT DEFAULT 'pending',
                payment_method TEXT DEFAULT 'cash',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Pickup instructions are configured by an authenticated admin. The
        # single checked row makes startup idempotent and keeps it disabled
        # until a real shop address is entered.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS pickup_settings (
                id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                address TEXT NOT NULL DEFAULT '',
                map_url TEXT NOT NULL DEFAULT ''
            )
        """)
        await conn.execute("INSERT INTO pickup_settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
        await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS pickup_map_url TEXT")
        # 📮 UzPost «Bir Qadam» office the parcel goes to (uzpost.office_line).
        await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS post_office TEXT")
        # 🔗 Shu manzilga hali yo'lga chiqmagan buyurtma bilan birga yetkaziladi (joint_delivery.py).
        await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS delivery_joined_with INTEGER")
        # ♻️ Bekor qilishdan oldingi holat — admin buyurtmani qayta faollashtirsa,
        # aynan shu holatga qaytadi (reactivate_order).
        await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS cancelled_from TEXT")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS order_line_cost_audit (
                id BIGSERIAL PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
                line_index INTEGER NOT NULL CHECK (line_index >= 0),
                old_unit_cost DOUBLE PRECISION,
                new_unit_cost DOUBLE PRECISION NOT NULL CHECK (new_unit_cost > 0),
                reason TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 3 AND 500),
                changed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS order_line_cost_audit_order_idx "
            "ON order_line_cost_audit (order_id, id DESC)"
        )
        await conn.execute("""
            CREATE OR REPLACE FUNCTION reject_order_line_cost_audit_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'order line cost audit records are immutable';
                RETURN OLD;
            END;
            $$ LANGUAGE plpgsql
        """)
        await conn.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_trigger
                     WHERE tgname = 'order_line_cost_audit_immutable'
                       AND tgrelid = 'order_line_cost_audit'::regclass
                       AND NOT tgisinternal
                ) THEN
                    EXECUTE 'CREATE TRIGGER order_line_cost_audit_immutable
                             BEFORE UPDATE OR DELETE ON order_line_cost_audit
                             FOR EACH ROW EXECUTE FUNCTION reject_order_line_cost_audit_mutation()';
                END IF;
            END;
            $$
        """)
        try:
            await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS courier_id BIGINT")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_courier_id ON orders(courier_id)")
        except Exception:
            pass
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                product_id INTEGER NOT NULL REFERENCES products(id),
                order_id INTEGER,
                rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
                comment TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, product_id)
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS delivery_zones (
                id SERIAL PRIMARY KEY,
                city_name_uz TEXT NOT NULL,
                city_name_ru TEXT NOT NULL,
                price DOUBLE PRECISION NOT NULL DEFAULT 0,
                min_free_delivery DOUBLE PRECISION DEFAULT 0,
                estimated_days TEXT DEFAULT '1-2',
                is_active INTEGER DEFAULT 1
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS banned_users (
                user_id BIGINT PRIMARY KEY,
                reason TEXT,
                banned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Admins added at runtime via the bot's "Add admin" flow, on top of
        # the always-present hardcoded/env set in config.ADMIN_IDS.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                user_id BIGINT PRIMARY KEY,
                added_by BIGINT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Rol (egasi, 2026-11-22): 'admin' — to'liq admin panel; 'operator' —
        # faqat Call Centre CRM (call_centre.py). Eski qatorlar 'admin' bo'lib
        # qoladi, shuning uchun hech kimning huquqi o'zgarmaydi.
        await conn.execute(
            "ALTER TABLE admins ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'admin'")
        # role='staff' uchun rollari, vergul bilan (roles.SECTIONS) — 2026-12-01.
        await conn.execute(
            "ALTER TABLE admins ADD COLUMN IF NOT EXISTS sections TEXT NOT NULL DEFAULT ''")

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_media (
                id SERIAL PRIMARY KEY,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                file_id TEXT NOT NULL,
                media_type TEXT DEFAULT 'photo',
                sort_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_views (
                id SERIAL PRIMARY KEY,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                user_id BIGINT,
                viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # One-time NPS (1-10) satisfaction survey. `comment` is filled in
        # separately, after the score, once the buyer replies with a reason
        # (or /skip) — see nps_survey.py / handlers/nps.py.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS nps_responses (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                score INTEGER NOT NULL CHECK (score >= 1 AND score <= 10),
                comment TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # General interaction log for the admin activity dashboard — how many
        # distinct users touched the bot in a period, and which buttons/
        # sections get used the most. 'kind' separates real button taps
        # ('callback') from free-text messages ('message'), so the "top
        # buttons" ranking doesn't get diluted by typed text/phone numbers.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_activity (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                kind TEXT NOT NULL,
                action TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Mini App analytics (2026-10-18) — see insert_site_events.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS site_events (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                session_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                screen TEXT,
                ref TEXT,
                src TEXT,
                ms INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # The Mini App's «sayt qulaymi?» sheet (site_feedback.py) — stored
        # from 2026-10-18; before that it only reached the admins' Telegram.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS site_feedback (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                rating INTEGER CHECK (rating >= 1 AND rating <= 5),   -- NULL: comment only
                comment TEXT,
                lang TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # When the «sayt qulaymi?» sheet was last shown to whom (2026-10-24) —
        # site_feedback.ask_due decides from it; before, only the phone knew.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS site_feedback_asks (
                user_id BIGINT PRIMARY KEY,
                asks INTEGER NOT NULL DEFAULT 0,
                last_asked_at TIMESTAMP
            )
        """)

        # The Mini App's counterpart (2026-10-18): one row per thing a buyer
        # did in the shop — opened it, opened a product, added to cart,
        # ordered… (activity._SITE_ACTIONS). Before this the site left no
        # trace except product_views, which it shares with the bot.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS site_activity (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                action TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Scheduled tips broadcast — single-row state table tracking which tip
        # goes out next and when the last one was sent. Survives restarts so the
        # 2-day cadence isn't reset every deploy.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS broadcast_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                next_index INTEGER NOT NULL DEFAULT 0,
                last_sent_at TIMESTAMP,
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                last_warn_date DATE,
                CONSTRAINT broadcast_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO broadcast_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )

        # Personalized recommendation broadcaster — its own single-row state,
        # independent from the generic tips above. `cycle` advances each send so
        # returning buyers get rotated recipe/benefit content.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS personal_reco_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                cycle INTEGER NOT NULL DEFAULT 0,
                last_sent_at TIMESTAMP,
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                CONSTRAINT personal_reco_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO personal_reco_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )

        # Fingerprints of every personalized message actually delivered, so a
        # buyer is never sent a byte-identical message twice: if all content
        # variants for their profile are exhausted, we skip them that round
        # instead of repeating.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS personal_reco_sent (
                user_id BIGINT NOT NULL,
                msg_hash TEXT NOT NULL,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, msg_hash)
            )
        """)

        # Daily full-DB backup scheduler — single-row state tracking the last
        # successful backup date, so a redeploy mid-day doesn't re-send it.
        # Added 2026-07-13 after the products table was found wiped with no
        # recent backup anywhere; this guarantees admins always have a copy
        # of the full DB from Telegram itself, independent of Railway.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS db_backup_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                last_backup_date DATE,
                CONSTRAINT db_backup_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO db_backup_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )

        # Meta (Facebook/Instagram) Lead Ads inbox. Every lead pulled from the
        # Graph API is stored here before it's pushed to Telegram: the row is
        # what makes the poll idempotent (a restart mid-sweep can't re-notify),
        # and it outlives Meta's own 90-day retention, so the contact history
        # survives even after Meta deletes it upstream. handled_by/handled_at
        # record which admin tapped "Bog'landim" so two people don't call the
        # same buyer.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS meta_leads (
                lead_id TEXT PRIMARY KEY,
                form_id TEXT,
                form_name TEXT,
                full_name TEXT,
                phone TEXT,
                email TEXT,
                campaign_name TEXT,
                ad_name TEXT,
                raw JSONB,
                created_time TIMESTAMPTZ,
                received_at TIMESTAMPTZ DEFAULT NOW(),
                handled_by BIGINT,
                handled_at TIMESTAMPTZ
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS meta_leads_created_idx ON meta_leads (created_time DESC)"
        )

        # Product "sets" (bundles) managed from the admin website. The bundle is
        # sold at set_price; the individual combined price is computed on the fly
        # from the member products so the UI can show it struck-through.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_sets (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                name_ru TEXT,
                description TEXT,
                description_ru TEXT,
                set_price DOUBLE PRECISION NOT NULL DEFAULT 0,
                image_url TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_set_items (
                id SERIAL PRIMARY KEY,
                set_id INTEGER NOT NULL REFERENCES product_sets(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id),
                quantity DOUBLE PRECISION NOT NULL DEFAULT 1
            )
        """)

        # Images uploaded through the admin website. Stored in Postgres (not on
        # disk) because Railway's filesystem is ephemeral — a redeploy would
        # otherwise wipe every product photo. Served via GET /img/{id}.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS web_images (
                id SERIAL PRIMARY KEY,
                data BYTEA NOT NULL,
                content_type TEXT NOT NULL DEFAULT 'image/jpeg',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Add translation columns if they don't exist
        for col in ("name_ru", "description_ru"):
            try:
                await conn.execute(f"ALTER TABLE products ADD COLUMN {col} TEXT")
            except Exception:
                pass  # Column already exists

        # Per-product discount (percent off, 0-100) and optional expiry
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN discount_percent INTEGER DEFAULT 0")
        except Exception:
            pass
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN discount_until TIMESTAMP")
        except Exception:
            pass

        # Per-product low-stock threshold (NULL = use global LOW_STOCK_THRESHOLD)
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN low_stock_threshold INTEGER")
        except Exception:
            pass

        # Cost price (what we paid to acquire one unit). Admin-only — never
        # exposed to buyers. Used for accounting / profit reports.
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN cost_price DOUBLE PRECISION DEFAULT 0")
        except Exception:
            pass

        # Wholesale price, PER KILOGRAM (owner request 2026-09-02). Retail and
        # wholesale are two different prices for the same goods: retail is per
        # package ("1 dona Eritritol 100gr"), wholesale is per kg and sold in
        # whatever amount the buyer asks for — 500 gr is entered as 0.5.
        # Keeping it in its own column rather than deriving it from `price`
        # means the two move independently, which is the point.
        # Admin-only, like cost_price: the buyer serializers in
        # webapp_server.py and the bot's catalog both build explicit field
        # lists, so this never reaches a buyer.
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN b2b_price DOUBLE PRECISION DEFAULT 0")
        except Exception:
            pass

        # Website-hosted product image (URL/path served by our own server).
        # Separate from photo_id (a Telegram file_id) so images uploaded via the
        # admin website work on a plain browser page, not only inside Telegram.
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN image_url TEXT")
        except Exception:
            pass

        # b2b_only: products hidden from retail buyers (Mini App, bot catalog)
        # and only sold wholesale (B2B) by admins.
        try:
            await conn.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS b2b_only BOOLEAN DEFAULT FALSE")
        except Exception:
            pass
        # «🧾 Tarkibi» (product_composition.py, 2026-10-28). NULL = never set
        # (the library may fill it); "" = an admin cleared it on purpose.
        await conn.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS composition TEXT")
        await conn.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS composition_ru TEXT")

        # Add payment_method column to users
        try:
            await conn.execute("ALTER TABLE users ADD COLUMN payment_method TEXT DEFAULT 'cash'")
        except Exception:
            pass

        # Add location columns to orders
        for col, col_type in [("latitude", "DOUBLE PRECISION"), ("longitude", "DOUBLE PRECISION")]:
            try:
                await conn.execute(f"ALTER TABLE orders ADD COLUMN {col} {col_type}")
            except Exception:
                pass

        # Delivery method chosen by buyer (self / yandex_taxi / yandex_market / bts / emu)
        try:
            await conn.execute("ALTER TABLE orders ADD COLUMN delivery_method TEXT")
        except Exception:
            pass

        # Free-form note for the courier (apartment number, floor, landmark, etc.)
        try:
            await conn.execute("ALTER TABLE orders ADD COLUMN address_note TEXT")
        except Exception:
            pass

        # Optional backup contact — courier dials this if primary is unreachable.
        try:
            await conn.execute("ALTER TABLE orders ADD COLUMN secondary_phone TEXT")
        except Exception:
            pass

        # Where the order came from. NULL/'bot'/'webapp' = buyer self-service;
        # 'manual' = admin entered an offline (phone/in-person) order so all
        # orders live in one table for stats/accounting.
        try:
            await conn.execute("ALTER TABLE orders ADD COLUMN source TEXT")
        except Exception:
            pass

        # Lifecycle timestamps — set the first time the order enters each state.
        # preparing_at/ready_at came with the courier Kanban board (2026-09-18),
        # which split the old confirmed → shipped jump into
        # confirmed → preparing → ready → shipped.
        for col in ("confirmed_at", "shipped_at", "delivered_at",
                    "preparing_at", "ready_at"):
            try:
                await conn.execute(f"ALTER TABLE orders ADD COLUMN {col} TIMESTAMP")
            except Exception:
                pass

        # Payment cheque (online orders) — file_id + kind ('photo'/'document')
        # so the admin can re-view the proof later from the order card.
        for col in ("cheque_file_id", "cheque_type"):
            try:
                await conn.execute(f"ALTER TABLE orders ADD COLUMN {col} TEXT")
            except Exception:
                pass

        # Keto-as-discount redemption (2026-07-30, built dormant — see
        # gamification_state.redemption_enabled below). How much of this
        # order's total was covered by spending Keto balance (1 Keto = 1 so'm),
        # recorded for the buyer's order history / admin accounting even
        # though the feature isn't live for real users yet.
        try:
            await conn.execute("ALTER TABLE orders ADD COLUMN keto_redeemed INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass

        # Keto gamification (added 2026-07-26, test rollout — earning only,
        # no spending yet). keto_balance == keto_lifetime for now since
        # nothing is ever deducted; kept as two columns so a future "spend"
        # feature can drain balance without retroactively lowering levels/
        # achievements, which key off keto_lifetime. keto_pin_message_id
        # tracks the per-user pinned "Keto card" so it gets edited in place
        # instead of re-pinned (and re-notified) every refresh.
        for col, col_type in [
            ("keto_balance", "INTEGER NOT NULL DEFAULT 0"),
            ("keto_lifetime", "INTEGER NOT NULL DEFAULT 0"),
            ("keto_pin_message_id", "BIGINT"),
        ]:
            try:
                await conn.execute(f"ALTER TABLE users ADD COLUMN {col} {col_type}")
            except Exception:
                pass

        # One-time Kabinetim onboarding — a short explainer shown the very
        # first time a user opens the section (owner request 2026-07-27),
        # never again after.
        try:
            await conn.execute("ALTER TABLE users ADD COLUMN kabinetim_intro_seen BOOLEAN NOT NULL DEFAULT FALSE")
        except Exception:
            pass

        # The persistent 🏠/🛒 reply keyboard is sent once per chat and then
        # stays put on Telegram's side (2026-08-31) — this records that it has
        # been, so /start doesn't re-send the explainer message every time.
        try:
            await conn.execute("ALTER TABLE users ADD COLUMN menu_keyboard_sent BOOLEAN NOT NULL DEFAULT FALSE")
        except Exception:
            pass

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS keto_ledger (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                order_id INTEGER,
                amount INTEGER NOT NULL,
                kind TEXT NOT NULL,
                note TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # One order can only ever pay out Keto once, no matter how many times
        # its status gets bounced around (partial index only applies to
        # kind='order' rows, so achievement-kind rows with order_id NULL
        # aren't constrained by this).
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_keto_ledger_order_once "
            "ON keto_ledger(order_id) WHERE kind = 'order'"
        )
        # Mirrors the above for the opposite direction: an order's Keto
        # redemption (spend) can also only ever be debited once.
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_keto_ledger_redeem_once "
            "ON keto_ledger(order_id) WHERE kind = 'redeem'"
        )

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS user_achievements (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                code TEXT NOT NULL,
                unlocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, code)
            )
        """)

        # Single-row on/off switch (owner: "fikrimdan qaytsam olib tashlaymiz"
        # — needs an instant kill switch without a redeploy) + the daily
        # pin-card refresh watermark, same single-row pattern as
        # broadcast_state/db_backup_state.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS gamification_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                last_pin_refresh_date DATE,
                CONSTRAINT gamification_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO gamification_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )

        # Keto-as-discount at checkout (2026-07-30): opt-in, buyer picks how
        # much of their own balance to apply (1 Keto = 1 so'm off the total).
        # Built dormant on purpose — owner wants it ready but NOT available to
        # real users yet, separate from the earn-side kill switch above so
        # earning and spending can be toggled independently.
        try:
            await conn.execute(
                "ALTER TABLE gamification_state ADD COLUMN redemption_enabled BOOLEAN NOT NULL DEFAULT FALSE"
            )
        except Exception:
            pass

        # Referral tracking (2026-07-30, "Keto musobaqasi" contest). One row per
        # successful invite — UNIQUE on referred_user_id means the first link a
        # new user clicks is the only one that ever counts (no re-crediting a
        # later inviter for the same person).
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                id SERIAL PRIMARY KEY,
                referred_user_id BIGINT NOT NULL UNIQUE REFERENCES users(user_id),
                referrer_user_id BIGINT NOT NULL REFERENCES users(user_id),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer_user_id)")
        # "Bepul xarid" referal keshbegi (2026-10-02, referral_program.py):
        # taklif qilingan odamning birinchi yetkazilgan xaridining 3% i
        # taklif qiluvchiga. cashback_order_id to'lgach qayta to'lanmaydi.
        await conn.execute("ALTER TABLE referrals ADD COLUMN IF NOT EXISTS cashback_order_id INTEGER")
        await conn.execute("ALTER TABLE referrals ADD COLUMN IF NOT EXISTS cashback_amount INTEGER")
        await conn.execute("ALTER TABLE referrals ADD COLUMN IF NOT EXISTS cashback_at TIMESTAMP")
        # Faqat shu dastur ishga tushgandan keyingi takliflar keshbek beradi:
        # ustun qo'shilganda mavjud (eski musobaqa) qatorlar FALSE oladi,
        # keyin default TRUE — yangi qatorlar avtomatik loyiq bo'ladi.
        await conn.execute(
            "ALTER TABLE referrals ADD COLUMN IF NOT EXISTS cashback_eligible BOOLEAN NOT NULL DEFAULT FALSE"
        )
        await conn.execute("ALTER TABLE referrals ALTER COLUMN cashback_eligible SET DEFAULT TRUE")
        # Har bir yangi foydalanuvchiga bir martalik 10 Keto start bonusi.
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_keto_ledger_welcome_once "
            "ON keto_ledger(user_id) WHERE kind = 'welcome'"
        )

        # Saytda faol vaqt uchun Keto (owner, 2026-11-15; site_time.py). One
        # row per buyer: the active seconds the server credited (lifetime and
        # today's share), the last beat's time, the "still there?" check and
        # the same-pattern watch. Each rung of site_time.LADDER pays once:
        # its key is the ledger note, unique per buyer for this kind.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS site_time (
                user_id BIGINT PRIMARY KEY,
                active_seconds INTEGER NOT NULL DEFAULT 0,
                paid_through INTEGER NOT NULL DEFAULT -1,
                last_beat_at TIMESTAMP,
                day_date DATE,
                day_seconds INTEGER NOT NULL DEFAULT 0,
                check_at INTEGER,
                check_token TEXT,
                check_issued_at TIMESTAMP,
                pattern TEXT,
                pattern_seconds INTEGER NOT NULL DEFAULT 0,
                flagged_sid TEXT,
                flags INTEGER NOT NULL DEFAULT 0,
                flagged_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_keto_ledger_site_time_once "
            "ON keto_ledger(user_id, note) WHERE kind = 'site_time'"
        )
        # Its own switch (/sayt_keto_on|off), under the program's /keto_off.
        await conn.execute(
            "ALTER TABLE gamification_state ADD COLUMN IF NOT EXISTS "
            "site_time_enabled BOOLEAN NOT NULL DEFAULT TRUE"
        )

        # Single-row contest state, same pattern as gamification_state/
        # broadcast_state. image_url points at a web_images row uploaded
        # through the admin panel. prize_1/2/3 are free-form text (can list
        # more than one gift per place) set by the admin at launch.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS referral_contest_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                active BOOLEAN NOT NULL DEFAULT FALSE,
                started_at TIMESTAMP,
                ends_at TIMESTAMP,
                image_url TEXT,
                prize_1 TEXT,
                prize_2 TEXT,
                prize_3 TEXT,
                last_reminder_date DATE,
                winners_announced BOOLEAN NOT NULL DEFAULT FALSE,
                CONSTRAINT referral_contest_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO referral_contest_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )
        # Optional contest video — stores a Telegram file_id, NOT our own
        # hosted URL: the admin's upload gets relayed through the bot once
        # (see admin_web.py's api_contest_upload_video) purely to obtain a
        # file_id, and the bytes are never persisted in Postgres. Telegram's
        # own CDN hosts the video from then on; the bot prefers video over
        # photo when both are set (see referral_contest.py).
        try:
            await conn.execute("ALTER TABLE referral_contest_state ADD COLUMN video_file_id TEXT")
        except Exception:
            pass

        # Same idea for a photo, but uploaded from the bot's own in-chat
        # admin panel (owner request 2026-07-30) — there the bot already has
        # the file_id directly from the sent photo, no relay-upload trick
        # needed (that trick exists only for the website, which has no bot
        # connection of its own). Kept separate from image_url (a webapp-
        # hosted URL string from the website's upload) since the two aren't
        # interchangeable inputs to send_photo.
        try:
            await conn.execute("ALTER TABLE referral_contest_state ADD COLUMN image_file_id TEXT")
        except Exception:
            pass

        # A separate, ADDITIONAL "how to participate" video (owner request
        # 2026-07-31) — coexists with the main promo photo/video above rather
        # than replacing it. Sent as its own extra message after the main
        # contest post, when set.
        try:
            await conn.execute("ALTER TABLE referral_contest_state ADD COLUMN guide_video_file_id TEXT")
        except Exception:
            pass

        # Indexes
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_product_media_product ON product_media(product_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_product_views_product ON product_views(product_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_product_views_time ON product_views(viewed_at)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_activity_time ON bot_activity(created_at)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_activity_kind_time ON bot_activity(kind, created_at)")
        # Rejali xabarlar chegarasi (push_cap.py, 2026-11-15): kim oxirgi kunlarda faol.
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_activity_user_time ON bot_activity(user_id, created_at)")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS user_push_day (
                user_id BIGINT NOT NULL,
                day DATE NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                kinds TEXT[] NOT NULL DEFAULT '{}',
                PRIMARY KEY (user_id, day)
            )
        """)
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_site_activity_time ON site_activity(created_at)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_site_events_time ON site_events(created_at)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_site_events_user ON site_events(user_id, created_at)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_site_events_session ON site_events(session_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_nps_responses_user ON nps_responses(user_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_products_category ON products(category)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_products_seller ON products(seller_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_cart_user ON cart(user_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_seller ON orders(seller_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_reviews_product ON reviews(product_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_products_name ON products(LOWER(name))")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_set_items_set ON product_set_items(set_id)")
        # Trigram index speeds up fuzzy (word_similarity) search.
        try:
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_products_name_trgm ON products USING gin (name gin_trgm_ops)")
        except Exception:
            pass

        # Product categories (2026-07-30) — used to be a hardcoded list in
        # locales.py; now admin-extensible from either admin panel (website
        # or the bot's own). `key` is the same slug products.category stores
        # (plain TEXT, no FK — matches how products already reference it).
        # Seeded once from the original hardcoded set so existing products
        # keep working; new ones the admin adds go straight in here.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS categories (
                id SERIAL PRIMARY KEY,
                key TEXT UNIQUE NOT NULL,
                name_uz TEXT NOT NULL,
                name_ru TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        count = await conn.fetchval("SELECT COUNT(*) FROM categories")
        if count == 0:
            await _seed_categories(conn)

        # Seed delivery zones if empty
        count = await conn.fetchval("SELECT COUNT(*) FROM delivery_zones")
        if count == 0:
            await _seed_delivery_zones(conn)

        # Expenses (Chiqimlar) table
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                amount DOUBLE PRECISION NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Gift giveaways are booked here automatically, one row per delivered
        # order (gift_campaign.py). The unique order id is what makes that
        # booking idempotent: the reconcile loop can run every few minutes and
        # an order can never be charged twice.
        await conn.execute("ALTER TABLE expenses ADD COLUMN IF NOT EXISTS bonus_order_id INTEGER")
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_expenses_bonus_order "
            "ON expenses(bonus_order_id) WHERE bonus_order_id IS NOT NULL"
        )
        await conn.execute("ALTER TABLE expenses ADD COLUMN IF NOT EXISTS gift_order_id INTEGER")
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_expenses_gift_order "
            "ON expenses(gift_order_id) WHERE gift_order_id IS NOT NULL"
        )

        # The courier fee Ketoshop itself pays on a delivered order — 25 000
        # inside Tashkent, 5 000 to hand a regional parcel to the post office
        # (delivery_costs.py). Booked the same idempotent way as the gift: one
        # row per order, the unique index is what makes the sweep safe to
        # repeat. Separate column from gift_order_id so an order that carries
        # a gift *and* a courier fee gets both rows.
        await conn.execute("ALTER TABLE expenses ADD COLUMN IF NOT EXISTS delivery_order_id INTEGER")
        # Kunlik avtomatik sarf (auto_costs.py): 'ai:2026-12-10', 'target:2026-12-10' — kuniga bitta qator,
        # qayta hisoblansa yangilanadi, ikki marta yozilmaydi (egasi, 2026-12-11).
        await conn.execute("ALTER TABLE expenses ADD COLUMN IF NOT EXISTS auto_key TEXT")
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_expenses_auto_key "
            "ON expenses(auto_key) WHERE auto_key IS NOT NULL"
        )
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_expenses_delivery_order "
            "ON expenses(delivery_order_id) WHERE delivery_order_id IS NOT NULL"
        )

        # Chiqim kategoriyalari (owner, 2026-11-08: "xarajatlar bo'limiga
        # kategoriya qo'shish imkoniyatini qo'sh"). Admins make their own
        # list; a manual expense may carry one. Order-linked expenses are
        # labelled by their kind instead (EXPENSE_AUTO_CATEGORIES).
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS expense_categories (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "ALTER TABLE expenses ADD COLUMN IF NOT EXISTS category_id INTEGER "
            "REFERENCES expense_categories(id) ON DELETE SET NULL")
        # Avtomatik turlar qo'lda ham (owner, 2026-12-02: "chiqimlarga avtomatik
        # kiritilayotgan qismini qo'lda ham kiritish imkonini qo'sh"): 'kuryer' |
        # 'sovga' | 'aksiya' on a manual row puts it with the automatic ones.
        await conn.execute("ALTER TABLE expenses ADD COLUMN IF NOT EXISTS kind TEXT")

        # ===== Sovg'a kampaniyasi (2026-09-17) =====
        # One row per campaign key. started_at is stamped the first time the
        # bot boots with the campaign in the code, so a restart or redeploy
        # never restarts the 30-day clock; ends_at is set when the 09:00
        # announcement goes out, giving buyers a full 30 days from the moment
        # they're told about it.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS gift_campaigns (
                key TEXT PRIMARY KEY,
                started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                announced_at TIMESTAMP,
                ends_at TIMESTAMP,
                ended_notified_at TIMESTAMP,
                out_of_stock_alerted_on DATE
            )
        """)

        # One row per release whose "nima yangi" notes went to the admins
        # (release_notes.py) — claimed before sending, so it goes out once.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS release_notes_sent (
                key TEXT PRIMARY KEY,
                sent_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Owner, 2026-10-02: "Keto muzqaymoqlarini eng pastga tushurib qo'y".
        # The category had sort_order -1, so it led every list (shop home,
        # catalogue tabs, the bot's category keyboard). There is no reorder
        # screen, so it is moved to the end ONCE — claimed by key, so a later
        # manual reorder in the database is never undone by a restart.
        claimed = await conn.fetchval(
            "INSERT INTO release_notes_sent (key) VALUES ('category-icecream-last-2026-10-02') "
            "ON CONFLICT (key) DO NOTHING RETURNING key")
        if claimed:
            await conn.execute(
                """UPDATE categories
                      SET sort_order = (SELECT COALESCE(MAX(sort_order), 0) + 1 FROM categories)
                    WHERE key = 'keto_muzqaymoqlari'""")

        # ===== Ombor ogohlantirishlari (stock_alerts.py, 2026-09-17) =====
        # Last level each product was alerted at (ok / low / out). An alert fires
        # only when a product gets worse than this; restocking resets it.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_alert_levels (
                product_id INTEGER PRIMARY KEY,
                level TEXT NOT NULL,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_alert_meta (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                initialized_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                summary_pending BOOLEAN NOT NULL DEFAULT TRUE
            )
        """)

        # ===== Keto savol / question every 2 days (2026-10-16) =====
        # daily_quiz.py. One row per send; `day` is UNIQUE so a restart can't
        # send the same day twice (an admin's test send has day NULL). Answers
        # are one per buyer per send.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_quiz_state (
                id INTEGER PRIMARY KEY,
                enabled BOOLEAN NOT NULL DEFAULT TRUE
            )
        """)
        await conn.execute(
            "INSERT INTO daily_quiz_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_quiz_sends (
                id SERIAL PRIMARY KEY,
                day DATE UNIQUE,
                item_key TEXT NOT NULL,
                is_test BOOLEAN NOT NULL DEFAULT FALSE,
                sent INTEGER NOT NULL DEFAULT 0,
                failed INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_quiz_answers (
                send_id INTEGER NOT NULL,
                user_id BIGINT NOT NULL,
                choice INTEGER NOT NULL,
                correct BOOLEAN NOT NULL,
                answered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (send_id, user_id)
            )
        """)

        # ===== Tashlab ketilgan savat (2026-09-17) =====
        # updated_at is added WITHOUT back-filling existing rows: carts that
        # were already sitting in the table at deploy time stay NULL and are
        # never reminded about, so switching the feature on can't blast every
        # months-old abandoned cart at once. Only activity after the deploy
        # counts.
        await conn.execute("ALTER TABLE cart ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP")
        await conn.execute("ALTER TABLE cart ALTER COLUMN updated_at SET DEFAULT CURRENT_TIMESTAMP")
        # ===== Savat broni (2026-10-13) — see "Savat broni" below. =====
        # NULL for every line already in a cart at deploy: those reserve
        # nothing and are never auto-removed, so switching this on can't
        # suddenly lock stock in months-old carts or message their owners.
        await conn.execute("ALTER TABLE cart ADD COLUMN IF NOT EXISTS reserved_until TIMESTAMP")
        # Half packs already sitting in carts (2026-11-06 fix) become whole ones,
        # so no checkout charges half a pack. Idempotent: whole numbers stay.
        fixed = await conn.execute("UPDATE cart SET quantity = CEIL(quantity) WHERE quantity <> FLOOR(quantity)")
        if fixed and fixed != "UPDATE 0":
            import logging
            logging.getLogger(__name__).info("Half-pack cart lines rounded up: %s", fixed)
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_cart_reserved_until ON cart(reserved_until)")
        # Karta checkout'i chek kutayotganda nusxa (save_pending_checkout).
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS pending_checkouts (
                user_id BIGINT PRIMARY KEY,
                data JSONB NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS cart_release_notices (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                items JSONB NOT NULL,
                released_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
                sent_at TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS cart_reminders (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                stage INTEGER NOT NULL,
                cart_updated_at TIMESTAMP NOT NULL,
                cart_total DOUBLE PRECISION NOT NULL DEFAULT 0,
                sent_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                converted_order_id INTEGER,
                converted_total DOUBLE PRECISION,
                UNIQUE (user_id, stage, cart_updated_at)
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cart_reminders_sent ON cart_reminders(sent_at)"
        )

        # ===== Qaytdi eslatmasi / restock waitlist (2026-10-14) =====
        # A buyer taps "🔔 Kelganda xabar bering" on a sold-out product; once
        # it is back in stock they get one message (restock_notify.py). The
        # unique index covers only open rows, so after being told once the
        # same buyer can ask again the next time the product sells out.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS restock_waitlist (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                product_id INTEGER NOT NULL,
                lang TEXT NOT NULL DEFAULT 'uz',
                source TEXT NOT NULL DEFAULT 'bot',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                notified_at TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_restock_waitlist_open "
            "ON restock_waitlist(user_id, product_id) WHERE notified_at IS NULL"
        )

        # Past baho sababi (review_followup.py, 2026-10-17): one row per 1–2★
        # review we politely asked about — claimed before sending, so never
        # twice. delivered stays NULL while the send is in flight.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS review_followups (
                review_id INTEGER PRIMARY KEY,
                user_id BIGINT NOT NULL,
                sent_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                delivered BOOLEAN
            )
        """)

        # ===== Maqsadlar / targets (2026-09-02) =====
        # Owner's two numbers: 10 sales a day, $2 000 net profit a month.
        # The single settings row keeps them editable without a deploy — the
        # dollar rate especially, since the profit is earned in so'm and the
        # target is set in dollars.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS targets_state (
                id INTEGER PRIMARY KEY,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                daily_orders INTEGER NOT NULL DEFAULT 10,
                monthly_profit_usd DOUBLE PRECISION NOT NULL DEFAULT 2000,
                usd_rate DOUBLE PRECISION NOT NULL DEFAULT 12800,
                last_sent_date DATE,
                last_sent_slot INTEGER
            )
        """)
        # One row per day, rewritten on every scheduler tick rather than
        # written once at a cut-off time — so the row for today is always
        # current, and by midnight it holds the day's final numbers without
        # anything having to run at midnight. This is the "statistikaga ham
        # yozilib borsin" half of the request: the history survives even
        # though get_admin_stats can only ever answer about right now.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS target_days (
                day DATE PRIMARY KEY,
                orders INTEGER NOT NULL DEFAULT 0,
                daily_target INTEGER NOT NULL DEFAULT 10,
                revenue DOUBLE PRECISION NOT NULL DEFAULT 0,
                profit DOUBLE PRECISION NOT NULL DEFAULT 0,
                month_profit DOUBLE PRECISION NOT NULL DEFAULT 0,
                monthly_target_usd DOUBLE PRECISION NOT NULL DEFAULT 2000,
                usd_rate DOUBLE PRECISION NOT NULL DEFAULT 12800,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "ALTER TABLE target_days ADD COLUMN IF NOT EXISTS booked_value DOUBLE PRECISION NOT NULL DEFAULT 0"
        )
        # Unlike target_days, which is a live, recalculated history, this is
        # the immutable evidence of the figures and text sent to admins at a
        # scheduled slot. Recalculation after a cancellation/cost correction
        # must not rewrite what the earlier message said.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS target_report_snapshots (
                report_date DATE NOT NULL,
                slot INTEGER NOT NULL,
                sent_at TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'prepared',
                attempted_count INTEGER NOT NULL DEFAULT 0,
                delivered_count INTEGER NOT NULL DEFAULT 0,
                snapshot JSONB NOT NULL,
                message TEXT NOT NULL,
                PRIMARY KEY (report_date, slot)
            )
        """)

        # ===== Aksiya / Bonus (2026-08-31) =====
        # An "aksiya" is a named, time-boxed campaign the owner writes up in
        # the admin panel and then explicitly starts. Only ONE can run at a
        # time — starting one deactivates the rest (see start_promotion) —
        # because the bot and Mini App both surface "the current aksiya" in a
        # single banner slot rather than a list.
        #
        # Nothing here changes anything for buyers until an admin presses
        # "Boshlash": rows are created inactive, so this table is safe to
        # deploy ahead of the first campaign.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS promotions (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                name_ru TEXT,
                conditions TEXT,
                conditions_ru TEXT,
                days INTEGER NOT NULL DEFAULT 7,
                image_url TEXT,
                active BOOLEAN NOT NULL DEFAULT FALSE,
                started_at TIMESTAMP,
                ends_at TIMESTAMP,
                announced_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Existing campaigns retain their repeating bonus behavior.
        await conn.execute(
            "ALTER TABLE promotions ADD COLUMN IF NOT EXISTS bonus_mode TEXT NOT NULL DEFAULT 'scaled'"
        )

        # One row per bonus rule: "buy `trigger_quantity` of trigger_product
        # -> get `bonus_amount bonus_unit` of bonus_product free".
        #
        # Two quantity columns on purpose, because the display unit and the
        # stock unit are usually different: the owner writes "100 gr" but
        # Eritritol is stocked in kg, so bonus_amount/bonus_unit are what the
        # buyer reads ("100 gr") while bonus_stock_qty (0.1) is what actually
        # comes off products.quantity. See promotions.py::to_stock_qty for
        # the conversion — it's computed once at save time so a later unit
        # change on the product can't silently rewrite past orders.
        #
        # max_bonus_amount caps the multiplier ("3 kg -> 300 gr, but never
        # more than 500 gr"); NULL means uncapped.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS promotion_bonuses (
                id SERIAL PRIMARY KEY,
                promo_id INTEGER NOT NULL REFERENCES promotions(id) ON DELETE CASCADE,
                trigger_product_id INTEGER NOT NULL REFERENCES products(id),
                trigger_quantity DOUBLE PRECISION NOT NULL DEFAULT 1,
                bonus_product_id INTEGER NOT NULL REFERENCES products(id),
                bonus_amount DOUBLE PRECISION NOT NULL DEFAULT 1,
                bonus_unit TEXT NOT NULL DEFAULT 'gr',
                bonus_stock_qty DOUBLE PRECISION NOT NULL DEFAULT 0,
                max_bonus_amount DOUBLE PRECISION,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Daily "bugungi sovg'alar" showcase (owner request 2026-08-31): 3 bonus
        # rules a day, announced with a link straight to each product. The
        # cursor walks the rule list so every rule gets its turn instead of the
        # first three being announced forever; last_showcase_date is the
        # once-a-day guard (Tashkent date, so a restart can't double-send).
        for ddl in (
            "ALTER TABLE promotions ADD COLUMN showcase_enabled BOOLEAN NOT NULL DEFAULT TRUE",
            "ALTER TABLE promotions ADD COLUMN showcase_cursor INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE promotions ADD COLUMN last_showcase_date DATE",
            # How the last fan-out actually went. Until these existed the only
            # record was a log line that rolls off within hours, so "did
            # today's reminder go out?" was unanswerable the next morning —
            # which is exactly when it gets asked.
            "ALTER TABLE promotions ADD COLUMN last_showcase_sent INTEGER",
            "ALTER TABLE promotions ADD COLUMN last_showcase_failed INTEGER",
            "ALTER TABLE promotions ADD COLUMN last_showcase_at TIMESTAMP",
        ):
            try:
                await conn.execute(ddl)
            except Exception:
                pass

        await conn.execute("CREATE INDEX IF NOT EXISTS idx_promo_bonuses_promo ON promotion_bonuses(promo_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_promo_bonuses_trigger ON promotion_bonuses(trigger_product_id)")
        # Partial unique index — the "only one active aksiya" rule enforced by
        # the database itself, not just by start_promotion's UPDATE order.
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_promotions_single_active ON promotions((active)) WHERE active"
        )

        # ===== Blogerlar (influencer partner programme, 2026-09-01) =====
        # Each blogger gets a personal deep link — t.me/<bot>?start=<code> —
        # where `code` is a slug built from their own name, so the link they
        # publish reads as "ketoshop + their name" (owner request). Everyone
        # who first reaches the bot through that link is tied to them
        # permanently (blogger_referrals.user_id is UNIQUE: the first link a
        # person opens is the only one that ever counts).
        #
        # Payout: `percent` of the PROFIT (revenue - cost_price of the goods)
        # of each referred buyer's first `max_orders` delivered orders, paid
        # into the blogger's Keto balance so they can spend it on our own
        # products at checkout (1 Keto = 1 so'm; see bloggers.py).
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bloggers (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                code TEXT UNIQUE NOT NULL,
                user_id BIGINT UNIQUE,
                contact TEXT,
                note TEXT,
                percent DOUBLE PRECISION NOT NULL DEFAULT 10,
                max_orders INTEGER NOT NULL DEFAULT 10,
                active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # No FK to users(user_id) on purpose: a blogger is usually registered
        # in the panel before they have ever opened the bot themselves, so
        # their row must be allowed to exist without a users row.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS blogger_referrals (
                id SERIAL PRIMARY KEY,
                blogger_id INTEGER NOT NULL REFERENCES bloggers(id) ON DELETE CASCADE,
                user_id BIGINT NOT NULL UNIQUE REFERENCES users(user_id),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_blogger_referrals_blogger ON blogger_referrals(blogger_id)"
        )
        # Reklama manbasi (ad_sources.py) — who walked in through which
        # Facebook/Instagram ad. One row per user, written once at
        # registration: PRIMARY KEY(user_id) means the first ad link a person
        # opens is the one they're attributed to, exactly like a blogger
        # referral. `source` is the /start payload ('fb_eritritol1'), `payload`
        # keeps the raw text in case a link was mistyped and we want to see how.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ad_referrals (
                user_id BIGINT PRIMARY KEY REFERENCES users(user_id),
                source TEXT NOT NULL,
                payload TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ad_referrals_source ON ad_referrals(source, created_at)"
        )
        # Meta reklama statistikasi tokeni (meta_ads.py, /reklama_token). Env
        # serverda turadi va uni faqat SSH bilan o'zgartirsa bo'ladi; ega esa
        # tokenni botning o'ziga yuboradi — shu yerda saqlanadi.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS meta_ads_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                ads_token TEXT,
                updated_by BIGINT,
                updated_at TIMESTAMP,
                CONSTRAINT meta_ads_state_single CHECK (id = 1)
            )
        """)
        # Instagram/Facebook izohlari botda (meta_comments.py, 2026-11-09).
        # Bitta izoh — bitta qator: kim yozdi, qaysi reklama, kim/qachon/nima
        # deb javob berdi, va har admindagi kartochka (tg_messages) — biri
        # javob bersa, hammasida yangilanadi.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS meta_comments (
                id BIGSERIAL UNIQUE,
                comment_id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                parent_id TEXT,
                media_id TEXT,
                post_link TEXT,
                ad_id TEXT,
                ad_name TEXT,
                from_id TEXT,
                username TEXT,
                text TEXT,
                created_at TIMESTAMP,
                received_at TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
                source TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                category TEXT,
                ai_draft TEXT,
                ai_model TEXT,
                note TEXT,
                reply_text TEXT,
                reply_kind TEXT,
                replied_by BIGINT,
                replied_at TIMESTAMP,
                private_sent BOOLEAN NOT NULL DEFAULT FALSE,
                hidden BOOLEAN NOT NULL DEFAULT FALSE,
                tg_messages JSONB NOT NULL DEFAULT '[]'::jsonb
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_meta_comments_status ON meta_comments(status, received_at)")
        # 2026-11-11: AI hammasiga o'zi javob beradi — ai_confident NULL = AI
        # hali ko'rmagan; Direct'dagi rahmat matni va vaqti (bir odamga 7 kunda bitta).
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS ai_confident BOOLEAN")
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS ai_dm TEXT")
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS dm_sent_at TIMESTAMP")
        # 2026-11-13: bir oy oldingi izoh egalariga qayta yozish (comment_followup.py) —
        # bir odamga bir marta; followup_text '' — AI yozmaslikni tanlagan yoki yuborilmagan.
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS followup_at TIMESTAMP")
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS followup_text TEXT")
        # 2026-11-24: ikkinchi qayta yozish — do'konga yangi yo'l bilan (comment_followup.py).
        # Birinchisi (followup_*) o'zgarmaydi — hammasi saqlanadi.
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS followup2_at TIMESTAMP")
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS followup2_text TEXT")
        # 2026-11-26: uchinchi — «Bilasizmi?» + aksiyalar + kanal; umuman javob olmaganlarga ham.
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS followup3_at TIMESTAMP")
        await conn.execute("ALTER TABLE meta_comments ADD COLUMN IF NOT EXISTS followup3_text TEXT")
        # Izohlar tokeni (ads_read tokenidan ALOHIDA), AI rejimi, bilim bazasi.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS meta_comments_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                token TEXT,
                token_by BIGINT,
                token_at TIMESTAMP,
                ai_mode TEXT NOT NULL DEFAULT 'avto',
                backfilled BOOLEAN NOT NULL DEFAULT FALSE,
                last_webhook_at TIMESTAMP,
                last_sync_at TIMESTAMP,
                kb JSONB NOT NULL DEFAULT '{}'::jsonb,
                CONSTRAINT meta_comments_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO meta_comments_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
        await conn.execute(
            "ALTER TABLE meta_comments_state ADD COLUMN IF NOT EXISTS followup_on BOOLEAN NOT NULL DEFAULT TRUE")
        # Adminlar chatida pin qilingan yangi buyurtma kartochkalari
        # (order_pins.py, 2026-11-11) — buyurtma tasdiqlansa olinadi.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS order_pins (
                chat_id BIGINT NOT NULL,
                message_id BIGINT NOT NULL,
                order_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
                PRIMARY KEY (chat_id, message_id)
            )
        """)
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_order_pins_order ON order_pins(order_id)")
        # Har admin (va kuzatuvchi) chatidagi buyurtma kartochkasi — holat
        # o'zgarsa yangi xabar emas, shu xabar tahrirlanadi (egasi, 2026-11-13:
        # "qayta yubormagin huddi o'shani edit qil").
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS b2b_customers (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                phone TEXT,
                address TEXT,
                created_by BIGINT,
                created_at TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
                last_order_at TIMESTAMP,
                orders_count INTEGER NOT NULL DEFAULT 0
            )
        """)
        # Optom mijozlar (egasi, 2026-11-15: "b2b mijozlarni kiritib saqlab qolish
        # va keyingi safar barcha mijozlar ismi va Yangi mijoz + belgisi") — bir ism
        # bir marta; B2B buyurtma qaysi mijozniki — orders.b2b_customer_id.
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_b2b_customers_name ON b2b_customers (lower(name))")
        await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS b2b_customer_id INTEGER")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS order_cards (
                order_id BIGINT NOT NULL,
                chat_id BIGINT NOT NULL,
                message_id BIGINT NOT NULL,
                updated_at TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
                PRIMARY KEY (order_id, chat_id)
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_order_cards_message ON order_cards(chat_id, message_id)")
        # AI sotuvchi (ai_sales.py): kunlik token/$ sarfi — kun+model bo'yicha
        # bitta qator, kunlik hisobot (targets.py) shundan o'qiydi.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_usage (
                day DATE NOT NULL,
                model TEXT NOT NULL,
                provider TEXT,
                requests INTEGER NOT NULL DEFAULT 0,
                input_tokens BIGINT NOT NULL DEFAULT 0,
                cached_tokens BIGINT NOT NULL DEFAULT 0,
                output_tokens BIGINT NOT NULL DEFAULT 0,
                cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0,
                PRIMARY KEY (day, model)
            )
        """)
        # AI bilimlari: kind='fact' — admin o'rgatgan narsa, har suhbatda
        # promptga tushadi; kind='question' — AI javobini bilmagan savol,
        # admin ko'rib o'rgatishi uchun.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_knowledge (
                id SERIAL PRIMARY KEY,
                kind TEXT NOT NULL,
                text TEXT NOT NULL,
                created_by BIGINT,
                times INTEGER NOT NULL DEFAULT 1,
                handled BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # One row per paying order. UNIQUE(order_id) is what makes crediting
        # idempotent — an order bounced back and forth through 'delivered'
        # can never pay the blogger twice. order_no is the buyer's 1..N
        # counter, frozen at credit time, so changing max_orders later never
        # rewrites history. `credited` is FALSE while the blogger has no
        # Telegram id yet: the earning is still recorded and gets paid into
        # their balance the moment an admin fills the id in (see
        # database.settle_blogger_earnings).
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS blogger_earnings (
                id SERIAL PRIMARY KEY,
                blogger_id INTEGER NOT NULL REFERENCES bloggers(id) ON DELETE CASCADE,
                order_id INTEGER NOT NULL UNIQUE,
                user_id BIGINT NOT NULL,
                order_no INTEGER NOT NULL DEFAULT 1,
                order_total DOUBLE PRECISION NOT NULL DEFAULT 0,
                profit DOUBLE PRECISION NOT NULL DEFAULT 0,
                percent DOUBLE PRECISION NOT NULL DEFAULT 0,
                amount INTEGER NOT NULL DEFAULT 0,
                credited BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_blogger_earnings_blogger ON blogger_earnings(blogger_id)"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_blogger_earnings_user ON blogger_earnings(user_id)"
        )

        # ===== Kunlik qiziqish eslatmasi (2026-09-01) =====
        # One nudge a day about the product each person keeps looking at (see
        # daily_interest.py). Single-row state, same shape as broadcast_state
        # / personal_reco_state: `cycle` rotates the intro + benefit copy so a
        # daily message about the same product never reads identically, and
        # last_sent_date is the once-a-day guard (Tashkent date, so a restart
        # can't double-send).
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS interest_nudge_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                cycle INTEGER NOT NULL DEFAULT 0,
                last_sent_date DATE,
                CONSTRAINT interest_nudge_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO interest_nudge_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )

        # ===== Support yozishmalari (2026-09-01) =====
        # Free text typed into the bot used to be relayed to the admins and
        # then vanish — nobody could see afterwards whether anyone answered,
        # or what they said (owner request: "kim va qanday javob berganini
        # ko'rib tura olishimiz kerak"). Every inbound message and every
        # reply sent back through the bot is now recorded here.
        #
        # direction: 'in' = buyer -> shop, 'out' = shop -> buyer.
        # admin_id is who sent an 'out' row; answered_at is stamped on the
        # buyer's open 'in' rows when a reply finally goes out, which is what
        # makes "javob kutilmoqda" answerable with one query.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS support_messages (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                direction TEXT NOT NULL,
                text TEXT NOT NULL,
                admin_id BIGINT,
                order_id INTEGER,
                answered_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_support_messages_user ON support_messages(user_id, created_at DESC)"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_support_messages_open "
            "ON support_messages(created_at DESC) WHERE direction = 'in' AND answered_at IS NULL"
        )
        # Every admin gets their own copy of a buyer's question pushed into
        # their chat. Remembering where those copies landed is what lets a
        # reply by one admin rewrite ALL of them — "javob berildi, mana javob"
        # — instead of leaving the rest looking at a live reply button for a
        # question that is already handled (owner request 2026-09-02).
        # `body` is the rendered card in that admin's own language, kept so
        # the edit can append a footer without rebuilding the text.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS support_relay_copies (
                id SERIAL PRIMARY KEY,
                buyer_id BIGINT NOT NULL,
                admin_id BIGINT NOT NULL,
                chat_id BIGINT NOT NULL,
                message_id BIGINT NOT NULL,
                body TEXT NOT NULL,
                closed_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_support_relay_open "
            "ON support_relay_copies(buyer_id) WHERE closed_at IS NULL"
        )
        # Whoever taps "Javob berish" first owns the conversation until they
        # send or cancel. One row per buyer, so the PRIMARY KEY itself is the
        # lock — two admins tapping at the same moment cannot both win.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS support_claims (
                buyer_id BIGINT PRIMARY KEY,
                admin_id BIGINT NOT NULL,
                claimed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # "Kun mahsuloti" — one product a day to every buyer and to the
        # channel. The single state row keeps the cadence across restarts;
        # `cycle` counts full passes over the catalogue, so the log below can
        # answer "has this product already had its turn this pass?".
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_of_day_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                cycle INTEGER NOT NULL DEFAULT 0,
                last_sent_date DATE,
                last_product_id INTEGER,
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                CONSTRAINT product_of_day_state_single CHECK (id = 1)
            )
        """)
        # Armed once, by the first bot that boots with the feature: the owner
        # asked for a product every day, not for a switch to remember to
        # press. A later /kun_off is respected — `armed` stays TRUE, so
        # nothing turns it back on behind their back.
        await conn.execute(
            "ALTER TABLE product_of_day_state ADD COLUMN IF NOT EXISTS armed BOOLEAN NOT NULL DEFAULT FALSE")
        await conn.execute(
            "INSERT INTO product_of_day_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS product_of_day_log (
                product_id INTEGER NOT NULL,
                cycle INTEGER NOT NULL,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                sent INTEGER DEFAULT 0,
                failed INTEGER DEFAULT 0,
                channel_ok BOOLEAN DEFAULT FALSE,
                PRIMARY KEY (product_id, cycle)
            )
        """)

        # "Kanal postlari" — one content post a day to the channel. The order
        # lives in channel_posts_content.ORDER; `position` is the cursor into
        # it and `cycle` counts full passes, so a restart can neither repeat a
        # day nor lose the reader's place mid-course.
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS channel_post_state (
                id INTEGER PRIMARY KEY DEFAULT 1,
                position INTEGER NOT NULL DEFAULT 0,
                cycle INTEGER NOT NULL DEFAULT 0,
                last_sent_date DATE,
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                armed BOOLEAN NOT NULL DEFAULT FALSE,
                CONSTRAINT channel_post_state_single CHECK (id = 1)
            )
        """)
        await conn.execute(
            "INSERT INTO channel_post_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS channel_post_log (
                id SERIAL PRIMARY KEY,
                slug TEXT NOT NULL,
                position INTEGER NOT NULL,
                cycle INTEGER NOT NULL,
                message_id BIGINT,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)



async def close_db():
    """Close the connection pool"""
    global pool
    if pool:
        await pool.close()
        pool = None


# ===== USER OPERATIONS =====

async def get_user(user_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM users WHERE user_id = $1", user_id)
        return dict(row) if row else None


async def create_user(user_id: int, username: str = None, full_name: str = None, language: str = "uz") -> bool:
    """True when this call created the row — the bot's /start and the Mini
    App can register the same person at the same moment, and only the side
    that really inserted runs the new-joiner steps."""
    async with pool.acquire() as conn:
        inserted = await conn.fetchval(
            "INSERT INTO users (user_id, username, full_name, language) VALUES ($1, $2, $3, $4) "
            "ON CONFLICT DO NOTHING RETURNING user_id",
            user_id, username, full_name, language
        )
    return inserted is not None


async def update_user_language(user_id: int, language: str):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE users SET language = $1 WHERE user_id = $2", language, user_id)


async def update_user_info(user_id: int, **kwargs):
    allowed_columns = {"username", "full_name", "phone", "address", "language", "is_seller", "payment_method"}
    async with pool.acquire() as conn:
        for key, value in kwargs.items():
            if key not in allowed_columns:
                raise ValueError(f"Invalid column for users: {key}")
            await conn.execute(f"UPDATE users SET {key} = $1 WHERE user_id = $2", value, user_id)


async def get_user_language(user_id: int) -> str:
    user = await get_user(user_id)
    return user["language"] if user else "uz"


async def get_user_languages(user_ids) -> dict[int, str]:
    """{user_id: language} for a whole audience in one query.

    Every fan-out used to call get_user_language once per recipient, and that
    helper does a SELECT * to read a single column — so a broadcast to the
    current 844 users meant 844 sequential round trips, each pulling a full
    user row, several times a day. Missing rows are simply absent here;
    callers default to "uz" the same way get_user_language does.
    """
    ids = list(user_ids)
    if not ids:
        return {}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT user_id, COALESCE(language, 'uz') AS language"
            "  FROM users WHERE user_id = ANY($1::bigint[])",
            ids,
        )
        return {int(r["user_id"]): r["language"] for r in rows}


async def set_user_as_seller(user_id: int):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE users SET is_seller = 1 WHERE user_id = $1", user_id)


# ===== PRODUCT OPERATIONS =====

async def add_product(seller_id: int, name: str, description: str, price: float,
                      unit: str, quantity: float, category: str, photo_id: str = None,
                      name_ru: str = None, description_ru: str = None,
                      cost_price: float = 0, b2b_only: bool = False) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO products (seller_id, name, description, price, unit, quantity, category, photo_id, name_ru, description_ru, cost_price, b2b_only)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12) RETURNING id""",
            seller_id, name, description, price, unit, quantity, category, photo_id, name_ru, description_ru, cost_price, b2b_only
        )


async def get_products_by_category(category: str, page: int = 0, per_page: int = 5,
                                  include_b2b_only: bool = False) -> tuple[list[dict], int]:
    b2b_filter = "" if include_b2b_only else " AND (p.b2b_only IS NOT TRUE)"
    b2b_count_filter = "" if include_b2b_only else " AND (b2b_only IS NOT TRUE)"
    async with pool.acquire() as conn:
        total = await conn.fetchval(
            f"SELECT COUNT(*) FROM products WHERE category = $1 AND is_active = 1{b2b_count_filter}",
            category
        )
        rows = await conn.fetch(
            f"""SELECT p.*, u.full_name as seller_name, u.username as seller_username
               FROM products p
               JOIN users u ON p.seller_id = u.user_id
               WHERE p.category = $1 AND p.is_active = 1{b2b_filter}""",
            category
        )
    # Same-named packs side by side, smallest first (catalog_order.py) — a
    # category holds a few dozen products, so the page is cut here.
    from catalog_order import sort_key
    ordered = sorted((dict(r) for r in rows), key=lambda r: sort_key(r.get("name"), r.get("id") or 0))
    return ordered[page * per_page:(page + 1) * per_page], total


async def get_category_tiles() -> dict:
    """What the Mini App's category tiles show (2026-11-04): per category the
    shop's products (active, not B2B-only) and the photo on its tile — an
    in-stock product with a picture, the most opened in the last 60 days, so
    the buyer recognises the shelf; and the same for the discounts shelf.
    Photo values are the raw image_url / photo_id (webapp_server.photo_url
    turns them into addresses)."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    pic = "COALESCE(NULLIF(p.image_url, ''), NULLIF(p.photo_id, ''))"
    async with pool.acquire() as conn:
        counts = await conn.fetch(
            """SELECT category, COUNT(*) AS n FROM products
                WHERE is_active = 1 AND (b2b_only IS NOT TRUE) GROUP BY category""")
        pics = await conn.fetch(f"""
            SELECT DISTINCT ON (p.category) p.category, {pic} AS ref
              FROM products p
              LEFT JOIN (SELECT product_id, COUNT(*) AS n FROM product_views
                          WHERE viewed_at >= $1 GROUP BY product_id) v ON v.product_id = p.id
             WHERE p.is_active = 1 AND (p.b2b_only IS NOT TRUE) AND {pic} IS NOT NULL
             ORDER BY p.category, (COALESCE(p.quantity, 0) > 0) DESC, COALESCE(v.n, 0) DESC, p.id""",
            now - timedelta(days=60))
        disc = await conn.fetchrow(f"""
            SELECT COUNT(*) AS n,
                   (ARRAY_AGG({pic} ORDER BY (COALESCE(p.quantity, 0) > 0) DESC, p.discount_percent DESC, p.id)
                      FILTER (WHERE {pic} IS NOT NULL))[1] AS ref
              FROM products p
             WHERE p.is_active = 1 AND (p.b2b_only IS NOT TRUE) AND COALESCE(p.discount_percent, 0) > 0
               AND (p.discount_until IS NULL OR p.discount_until > $1)""", now)
    photos = {r["category"]: r["ref"] for r in pics}
    return {
        "categories": {r["category"]: {"count": int(r["n"]), "photo": photos.get(r["category"])} for r in counts},
        "discounts": {"count": int(disc["n"] or 0), "photo": disc["ref"]},
    }


async def get_discounted_products(page: int = 0, per_page: int = 5) -> tuple[list[dict], int]:
    """Active-discount products across all categories, for the bot's Discounts
    section. 'Active' mirrors active_discount(): percent > 0 and not expired
    (NULL discount_until = no expiry). Compared against naive UTC, same as the
    Python helper, so a parameter is passed rather than relying on NOW()."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    where = ("WHERE p.is_active = 1 AND (p.b2b_only IS NOT TRUE) AND COALESCE(p.discount_percent, 0) > 0 "
             "AND (p.discount_until IS NULL OR p.discount_until > $1)")
    async with pool.acquire() as conn:
        total = await conn.fetchval(f"SELECT COUNT(*) FROM products p {where}", now)
        rows = await conn.fetch(
            f"""SELECT p.*, u.full_name as seller_name, u.username as seller_username
                FROM products p
                JOIN users u ON p.seller_id = u.user_id
                {where}
                ORDER BY LOWER(p.name) ASC, p.id ASC
                LIMIT $2 OFFSET $3""",
            now, per_page, page * per_page
        )
        return [dict(r) for r in rows], total


async def get_all_products_paginated(page: int = 0, per_page: int = 20) -> tuple[list[dict], int]:
    """Active products across every category, genuinely paginated (used by
    the catalog's "Hammasi/All" tab) — unlike get_top_ordered_products or
    the old ad-hoc per-category slice, this actually walks the whole table."""
    async with pool.acquire() as conn:
        total = await conn.fetchval("SELECT COUNT(*) FROM products WHERE is_active = 1 AND (b2b_only IS NOT TRUE)")
        rows = await conn.fetch(
            """SELECT p.*, u.full_name as seller_name, u.username as seller_username
               FROM products p
               JOIN users u ON p.seller_id = u.user_id
               WHERE p.is_active = 1 AND (p.b2b_only IS NOT TRUE)
               ORDER BY LOWER(p.name) ASC, p.id ASC
               LIMIT $1 OFFSET $2""",
            per_page, page * per_page
        )
        return [dict(r) for r in rows], total


async def get_all_active_products() -> list[dict]:
    """All active products (lightweight) for the admin list-to-quote matcher.
    Not paginated — the catalog is small enough to match against in memory."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, name, name_ru, price, unit, quantity,
                      discount_percent, discount_until, seller_id
               FROM products WHERE is_active = 1"""
        )
        return [dict(r) for r in rows]


async def get_product(product_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT p.*, u.full_name as seller_name, u.username as seller_username
               FROM products p
               JOIN users u ON p.seller_id = u.user_id
               WHERE p.id = $1""",
            product_id
        )
        return dict(row) if row else None


async def get_seller_products(seller_id: int, all_products: bool = False) -> list[dict]:
    async with pool.acquire() as conn:
        if all_products:
            rows = await conn.fetch(
                "SELECT * FROM products WHERE is_active = 1 ORDER BY created_at DESC"
            )
        else:
            rows = await conn.fetch(
                "SELECT * FROM products WHERE seller_id = $1 AND is_active = 1 ORDER BY created_at DESC",
                seller_id
            )
        return [dict(r) for r in rows]


def active_discount(discount_percent: int | None, discount_until=None) -> int:
    """Return the discount percent if still in effect, else 0.
    discount_until is a naive UTC datetime or None (None = no expiry)."""
    if not discount_percent:
        return 0
    if discount_until is not None:
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if discount_until < now:
            return 0
    return discount_percent


def effective_price(price: float, discount_percent: int | None, discount_until=None) -> float:
    """Apply percentage discount to a price (respecting expiry). Returns price the buyer pays."""
    d = active_discount(discount_percent, discount_until)
    if not d:
        return price
    return price * (100 - d) / 100


async def count_active_products_in_category(category: str) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM products WHERE category = $1 AND is_active = 1",
            category,
        )


async def bulk_set_category_discount(category: str, discount_percent: int,
                                     discount_until=None) -> int:
    """Apply (or clear) a discount to every active product in a category.
    Single SQL UPDATE — atomic and fast. Returns the number of rows updated.
    Pass discount_percent=0 to clear (also clears discount_until)."""
    if discount_percent < 0 or discount_percent > 100:
        raise ValueError("discount_percent must be between 0 and 100")
    async with pool.acquire() as conn:
        if discount_percent == 0:
            result = await conn.execute(
                """UPDATE products
                   SET discount_percent = 0, discount_until = NULL
                   WHERE category = $1 AND is_active = 1""",
                category,
            )
        else:
            result = await conn.execute(
                """UPDATE products
                   SET discount_percent = $1, discount_until = $2
                   WHERE category = $3 AND is_active = 1""",
                discount_percent, discount_until, category,
            )
        # asyncpg returns "UPDATE <n>"
        try:
            return int(result.split()[-1])
        except (ValueError, IndexError):
            return 0


async def update_product(product_id: int, **kwargs):
    allowed_columns = {"name", "description", "price", "unit", "quantity", "category", "photo_id", "is_active", "name_ru", "description_ru", "discount_percent", "discount_until", "low_stock_threshold", "cost_price", "b2b_price", "image_url", "b2b_only", "composition", "composition_ru"}
    async with pool.acquire() as conn:
        for key, value in kwargs.items():
            if key not in allowed_columns:
                raise ValueError(f"Invalid column for products: {key}")
            await conn.execute(f"UPDATE products SET {key} = $1 WHERE id = $2", value, product_id)


async def add_product_media(product_id: int, file_id: str, media_type: str = "photo") -> int:
    async with pool.acquire() as conn:
        sort_order = await conn.fetchval(
            "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM product_media WHERE product_id = $1",
            product_id
        )
        return await conn.fetchval(
            "INSERT INTO product_media (product_id, file_id, media_type, sort_order) VALUES ($1, $2, $3, $4) RETURNING id",
            product_id, file_id, media_type, sort_order
        )


async def get_product_media(product_id: int) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM product_media WHERE product_id = $1 ORDER BY sort_order",
            product_id
        )
        return [dict(r) for r in rows]


async def delete_product_media(media_id: int):
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM product_media WHERE id = $1", media_id)


async def delete_product(product_id: int):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE products SET is_active = 0 WHERE id = $1", product_id)


async def reduce_product_quantity(product_id: int, amount: float):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE products SET quantity = GREATEST(0, quantity - $1) WHERE id = $2",
            amount, product_id
        )



# ===== CART OPERATIONS =====

# ───────────────────────────── Savat broni ─────────────────────────────
# Owner, 2026-10-13: "savatga solinishi bilan olindi desin, agar savatda 24
# soat turib qolsa unda mijozni ogohlantirib sotuvga qaytariladi u savatdan
# olib, bir vaqtda 2 ta yoki ko'p odamlar qolgan narsani talashib qolishmasin".
#
# Whoever puts a product in the cart first holds it until cart.reserved_until
# (RESERVE_HOURS after they last touched the cart). The shelf count products.quantity
# is NOT moved: a hold is derived from live cart rows, so no code path can
# leak stock by forgetting to give it back. Three places enforce it:
#   * putting into / changing a cart line is capped at the shelf stock minus
#     every other live hold (_line_cap), under a row lock on the product, so
#     two buyers racing for the last pieces are served one after the other;
#   * create_order never takes what other buyers hold;
#   * cart_reservations.py deletes lines whose hold ran out and tells the
#     buyer (abandoned_cart.py warns them ~4 h before).
# Lines already in carts when this shipped have reserved_until NULL: they
# hold nothing until their owner touches the cart.
#
# 12 h (owner, 2026-12-05: "12 soat band qil 6 soat emas, va har 4 soatda eslatib tur"; before that
# 6 h from 2026-10-16). CART_HOLD_HOURS changes it without a code change; abandoned_cart.py and
# every buyer text follow this number.
RESERVE_HOURS = max(1, int(os.getenv("CART_HOLD_HOURS", "12")))
_NOW_UTC = "(NOW() AT TIME ZONE 'UTC')"
_HOLD_UNTIL = f"({_NOW_UTC} + interval '{RESERVE_HOURS} hours')"
SET_WITHOUT_ITEMS_STOCK = 999.0   # an empty set never ran out (get_cart's old 999)

_LIVE_HOLDS = f"""
    SELECT c.id AS cart_id, c.user_id, c.product_id AS pid, c.quantity::float AS qty
      FROM cart c
     WHERE c.product_id IS NOT NULL AND c.reserved_until > {_NOW_UTC}
    UNION ALL
    SELECT c.id, c.user_id, si.product_id, (c.quantity * si.quantity)::float
      FROM cart c JOIN product_set_items si ON si.set_id = c.set_id
     WHERE c.set_id IS NOT NULL AND c.reserved_until > {_NOW_UTC}
"""


async def _held(conn, product_ids, *, exclude_user: int | None = None,
                exclude_cart_id: int | None = None) -> dict[int, float]:
    """{product_id: quantity held by live cart lines} — a set line holds its
    components. `exclude_user` leaves out one buyer's own lines (what that
    buyer may still take), `exclude_cart_id` one line (what it may hold)."""
    ids = sorted({int(p) for p in product_ids if p})
    if not ids:
        return {}
    rows = await conn.fetch(
        f"""SELECT pid, SUM(qty) AS held FROM ({_LIVE_HOLDS}) h
             WHERE pid = ANY($1::int[])
               AND ($2::bigint IS NULL OR user_id <> $2)
               AND ($3::int IS NULL OR cart_id <> $3)
             GROUP BY pid""",
        ids, exclude_user, exclude_cart_id)
    return {int(r["pid"]): float(r["held"] or 0) for r in rows}


async def _set_components(conn, set_id: int) -> list[tuple[int, float]]:
    rows = await conn.fetch("SELECT product_id, quantity FROM product_set_items WHERE set_id = $1", set_id)
    return [(int(r["product_id"]), float(r["quantity"] or 0)) for r in rows if float(r["quantity"] or 0) > 0]


async def _line_cap(conn, product_id: int | None, set_id: int | None, cart_id: int | None) -> float:
    """The most one cart line may hold right now: shelf stock minus every
    other live hold (other buyers' lines and this buyer's other lines).
    Locks the product rows for the rest of the transaction."""
    if set_id is not None:
        comps = await _set_components(conn, set_id)
        if not comps:
            return SET_WITHOUT_ITEMS_STOCK
        pids = sorted({p for p, _ in comps})
    else:
        comps, pids = [], [int(product_id)]
    shelf = {int(r["id"]): float(r["quantity"] or 0) for r in await conn.fetch(
        "SELECT id, quantity FROM products WHERE id = ANY($1::int[]) ORDER BY id FOR UPDATE", pids)}
    held = await _held(conn, pids, exclude_cart_id=cart_id)
    free = {p: max(0.0, shelf.get(p, 0.0) - held.get(p, 0.0)) for p in pids}
    if set_id is None:
        return free[pids[0]]
    return float(min(math.floor(free[p] / q + 1e-9) for p, q in comps))


def whole_packs(quantity: float) -> float:
    """A cart quantity as whole packs: 0.5 → 1, 2 → 2, 1.5 → 2."""
    return float(max(0, math.ceil(float(quantity or 0) - 1e-9)))


async def _put_cart_line(conn, user_id: int, product_id: int | None, set_id: int | None,
                         quantity: float, *, add: bool) -> float:
    """Add to (`add`) or set a cart line, capped at what is free, and hold it
    for RESERVE_HOURS. Returns the line's quantity afterwards; 0 = nothing was free
    (an existing line is then removed)."""
    col, ref = ("set_id", set_id) if set_id is not None else ("product_id", product_id)
    existing = await conn.fetchrow(
        f"SELECT id, quantity FROM cart WHERE user_id = $1 AND {col} = $2 FOR UPDATE", user_id, ref)
    cart_id = existing["id"] if existing else None
    want = float(quantity) + (float(existing["quantity"]) if existing and add else 0.0)
    # Whole packs only, whichever path wrote it (owner, 2026-11-06: half a 500 g
    # pack was carted at half price). A fraction rounds up to the next pack.
    want = whole_packs(want)
    new = min(want, float(math.floor(await _line_cap(conn, product_id, set_id, cart_id) + 1e-9)))
    if new <= 0:
        if existing:
            await conn.execute("DELETE FROM cart WHERE id = $1", cart_id)
        return 0.0
    if existing:
        await conn.execute(
            f"""UPDATE cart SET quantity = $1, updated_at = CURRENT_TIMESTAMP,
                       reserved_until = {_HOLD_UNTIL} WHERE id = $2""", new, cart_id)
    else:
        await conn.execute(
            f"""INSERT INTO cart (user_id, {col}, quantity, reserved_until)
                VALUES ($1, $2, $3, {_HOLD_UNTIL})""", user_id, ref, new)
    # Touching the cart restarts the hold for everything this buyer holds —
    # only for lines still held: an expired one must be put back to be held.
    await conn.execute(
        f"UPDATE cart SET reserved_until = {_HOLD_UNTIL} WHERE user_id = $1 AND reserved_until > {_NOW_UTC}",
        user_id)
    return new


async def add_to_cart(user_id: int, product_id: int = None, quantity: float = 1, set_id: int = None) -> float:
    """Put `quantity` more into the cart, as much of it as is free. Returns the
    line's quantity afterwards — compare with what was there before to see
    what actually went in."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            return await _put_cart_line(conn, user_id, product_id, set_id, quantity, add=True)


async def extend_cart_hold(user_id: int) -> None:
    """Restart the hold on a buyer's held lines — at checkout, so a hold can't
    run out while they are paying. Best effort: never stops a checkout."""
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                f"UPDATE cart SET reserved_until = {_HOLD_UNTIL} WHERE user_id = $1 AND reserved_until > {_NOW_UTC}",
                user_id)
    except Exception:
        import logging
        logging.getLogger(__name__).warning("extend_cart_hold(%s) failed", user_id, exc_info=True)


async def stock_view(product_ids, user_id: int | None = None) -> dict[int, dict]:
    """{pid: {"shelf", "held", "free"}} for showing a product to `user_id`:
    held = what OTHER buyers' carts hold, free = what this viewer can take."""
    ids = sorted({int(p) for p in product_ids if p})
    if not ids:
        return {}
    async with pool.acquire() as conn:
        shelf = {int(r["id"]): float(r["quantity"] or 0) for r in await conn.fetch(
            "SELECT id, quantity FROM products WHERE id = ANY($1::int[])", ids)}
        held = await _held(conn, ids, exclude_user=user_id)
    return {p: {"shelf": shelf.get(p, 0.0), "held": held.get(p, 0.0),
                "free": max(0.0, shelf.get(p, 0.0) - held.get(p, 0.0))} for p in ids}


def _num(v: float):
    return int(v) if float(v).is_integer() else v


async def apply_holds(products: list[dict], user_id: int | None = None) -> list[dict]:
    """Product dicts as `user_id` should see them: `quantity` becomes what
    they can still take, `shelf_quantity` keeps the shelf count, and
    `held_out` marks "in stock, but all of it sits in other buyers' carts"
    (shown as ⏳ band, not as sold out). Display only — never raises."""
    ids = [p.get("id") for p in products if p.get("id")]
    if not ids:
        return products
    try:
        async with pool.acquire() as conn:
            held = await _held(conn, ids, exclude_user=user_id)
    except Exception:
        import logging
        logging.getLogger(__name__).warning("cart holds lookup failed", exc_info=True)
        return products
    out = []
    for p in products:
        h = held.get(p.get("id"), 0.0)
        if not h:
            out.append(p)
            continue
        shelf = float(p.get("quantity") or 0)
        free = max(0.0, shelf - h)
        out.append(dict(p, quantity=_num(free), shelf_quantity=_num(shelf),
                        held_out=shelf > 0 and free <= 0))
    return out


async def cart_hold_until(user_id: int):
    """When this buyer's cart stops being held (UTC), or None."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            f"SELECT MIN(reserved_until) FROM cart WHERE user_id = $1 AND reserved_until > {_NOW_UTC}",
            user_id)


PENDING_CHECKOUT_HOURS = 24


async def save_pending_checkout(user_id: int, data: dict) -> None:
    """Karta checkout'i chek kutyapti — savat, summa, manzil nusxasi (FSM dan
    tashqari). Chek keyin chatga kelsa yoki holat yo'qolsa ham, admin shu
    ma'lumotdan buyurtma yaratadi (2026-11-26, 229 900 so'm to'lagan mijoz)."""
    async with pool.acquire() as conn:
        await conn.execute(
            f"""INSERT INTO pending_checkouts (user_id, data, created_at)
                VALUES ($1, $2::jsonb, {_NOW_UTC})
                ON CONFLICT (user_id) DO UPDATE SET data = EXCLUDED.data, created_at = EXCLUDED.created_at""",
            user_id, json.dumps(data, ensure_ascii=False, default=str))


async def get_pending_checkout(user_id: int, max_age_hours: int = 72) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""SELECT data, created_at FROM pending_checkouts
                 WHERE user_id = $1 AND created_at > {_NOW_UTC} - make_interval(hours => $2)""",
            user_id, int(max_age_hours))
    if row is None:
        return None
    data = row["data"]
    return {"data": json.loads(data) if isinstance(data, str) else dict(data), "created_at": row["created_at"]}


async def clear_pending_checkout(user_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM pending_checkouts WHERE user_id = $1", user_id)


async def release_expired_holds() -> list[dict]:
    """Take lines whose hold ran out out of the carts — back on sale — and
    queue one notice per buyer (cart_reservations.py sends them in daytime).
    Returns the queued notices."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(f"""
                WITH gone AS (
                    DELETE FROM cart
                     WHERE reserved_until IS NOT NULL AND reserved_until <= {_NOW_UTC}
                       -- To'lov qadamida chek kutilayotgan mijozning savati bo'shatilmaydi
                       -- (2026-11-26: "товары вернулись в продажу" xabari to'lagan mijozni chalg'itdi).
                       AND user_id NOT IN (SELECT user_id FROM pending_checkouts
                                            WHERE created_at > {_NOW_UTC} - INTERVAL '{PENDING_CHECKOUT_HOURS} hours')
                     RETURNING user_id, product_id, set_id, quantity)
                SELECT g.user_id, g.quantity::float AS quantity, g.set_id IS NOT NULL AS is_set,
                       g.product_id, g.set_id,
                       COALESCE(p.name, s.name) AS name, COALESCE(p.name_ru, s.name_ru) AS name_ru,
                       COALESCE(p.unit, 'piece') AS unit
                  FROM gone g
                  LEFT JOIN products p ON p.id = g.product_id
                  LEFT JOIN product_sets s ON s.id = g.set_id""")
            by_user: dict[int, list[dict]] = {}
            for r in rows:
                by_user.setdefault(int(r["user_id"]), []).append(
                    {k: r[k] for k in ("name", "name_ru", "quantity", "unit", "is_set", "product_id", "set_id")})
            notices = []
            for uid, items in by_user.items():
                nid = await conn.fetchval(
                    "INSERT INTO cart_release_notices (user_id, items) VALUES ($1, $2::jsonb) RETURNING id",
                    uid, json.dumps(items, ensure_ascii=False))
                notices.append({"id": nid, "user_id": uid, "items": items})
    return notices


async def pending_release_notices(max_age_hours: int = 48) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT id, user_id, items FROM cart_release_notices
                 WHERE sent_at IS NULL AND released_at > {_NOW_UTC} - ($1 || ' hours')::interval
                 ORDER BY id""", str(int(max_age_hours)))
    return [{"id": r["id"], "user_id": r["user_id"],
             "items": json.loads(r["items"]) if isinstance(r["items"], str) else r["items"]} for r in rows]


async def get_release_notice(notice_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT id, user_id, items FROM cart_release_notices WHERE id = $1", notice_id)
    if not row:
        return None
    return {"id": row["id"], "user_id": row["user_id"],
            "items": json.loads(row["items"]) if isinstance(row["items"], str) else row["items"]}


async def mark_release_notice_sent(notice_id: int) -> bool:
    """Claim a notice before sending — False if another pass already did."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            f"UPDATE cart_release_notices SET sent_at = {_NOW_UTC} WHERE id = $1 AND sent_at IS NULL RETURNING id",
            notice_id) is not None


async def shorten_live_holds(hours: int) -> int:
    """Every hold that ends later than `hours` from now ends in `hours`
    instead (owner's one-off "6 soatni 1 soatga tushir"). New and renewed
    holds still get RESERVE_HOURS. Returns how many cart lines changed."""
    hours = max(1, int(hours))
    async with pool.acquire() as conn:
        status = await conn.execute(
            f"""UPDATE cart SET reserved_until = {_NOW_UTC} + make_interval(hours => $1)
                 WHERE reserved_until > {_NOW_UTC} + make_interval(hours => $1)""",
            hours,
        )
    return int(status.split()[-1]) if status else 0


async def live_holds() -> list[dict]:
    """Every live hold for the admins' /bron screen."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(f"""
            SELECT c.user_id, c.quantity::float AS quantity, c.reserved_until,
                   c.set_id IS NOT NULL AS is_set, COALESCE(p.name, s.name) AS name,
                   COALESCE(p.unit, 'piece') AS unit, p.quantity::float AS shelf,
                   u.full_name, u.username
              FROM cart c
              LEFT JOIN products p ON p.id = c.product_id
              LEFT JOIN product_sets s ON s.id = c.set_id
              LEFT JOIN users u ON u.user_id = c.user_id
             WHERE c.reserved_until > {_NOW_UTC}
             ORDER BY COALESCE(p.name, s.name), c.reserved_until""")
    return [dict(r) for r in rows]


async def get_cart_line_for_product(user_id: int, product_id: int) -> tuple[int | None, float]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT id, quantity FROM cart WHERE user_id = $1 AND product_id = $2", user_id, product_id)
        return (row["id"], row["quantity"]) if row else (None, 0.0)

async def get_cart_line_for_set(user_id: int, set_id: int) -> tuple[int | None, float]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT id, quantity FROM cart WHERE user_id = $1 AND set_id = $2", user_id, set_id)
        return (row["id"], row["quantity"]) if row else (None, 0.0)

async def set_cart_product_quantity(user_id: int, product_id: int = None, quantity: float = 1,
                                    set_id: int = None) -> float:
    """Set a product's/set's cart line to `quantity`, capped at what is free
    (see "Savat broni"). Returns the quantity it ended up with."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            return await _put_cart_line(conn, user_id, product_id, set_id, quantity, add=False)

def item_cost_qty(item: dict) -> float:
    """How many stock units of an order line to charge as COST OF GOODS.

    The one rule every profit calculation shares (admin stats, blogger payout,
    both Excel sheets), so they can't drift apart:
      * gift lines (gift_campaign.py) cost 0 here — the owner books them in
        Chiqimlar instead (2026-09-17), and charging them in both places would
        take the same Eritritol off the profit twice;
      * a line marked `cost_in_expenses` is the same story for aksiya bonuses
        (2026-09-19): it is booked into Chiqimlar on delivery, so it costs 0
        here. Only lines created after that change carry the flag, which is
        what keeps older orders — already costed as goods and never booked —
        reading exactly as they always did;
      * aksiya bonus lines without the flag are charged by stock_quantity,
        what actually left the shelf. Their `quantity` is the DISPLAY amount
        ("100" for 100 gr), so costing by it overstated a 100 gr bonus a
        hundred- or thousand-fold;
      * everything else by its quantity."""
    if item.get("is_gift") or item.get("cost_in_expenses"):
        return 0.0
    if item.get("is_bonus"):
        return float(item.get("stock_quantity") or item.get("quantity") or 0)
    return float(item.get("quantity") or 0)


def _valid_unit_cost(value) -> tuple[float, bool]:
    if isinstance(value, bool):
        return 0.0, False
    try:
        cost = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0, False
    if not math.isfinite(cost) or cost <= 0:
        return 0.0, False
    return cost, True


def _line_product_id(item: dict) -> int | None:
    raw_id = item.get("product_id") or item.get("id")
    if not raw_id:
        return None
    try:
        product_id = int(raw_id)
    except (TypeError, ValueError, OverflowError):
        return None
    return product_id if product_id > 0 else None


def _line_set_id(item: dict) -> int | None:
    raw_id = item.get("set_id") or item.get("product_id") or item.get("id")
    if not raw_id:
        return None
    try:
        set_id = int(raw_id)
    except (TypeError, ValueError, OverflowError):
        return None
    return set_id if set_id > 0 else None


async def _order_cost_maps(conn, items: list[dict]) -> tuple[dict[int, tuple[float, bool]], dict[int, tuple[float, bool]]]:
    """Read current per-product and per-set costs for the given order lines."""
    product_ids = set()
    set_ids = set()
    for item in items:
        if item.get("is_set"):
            if set_id := _line_set_id(item):
                set_ids.add(set_id)
        elif product_id := _line_product_id(item):
            product_ids.add(product_id)

    product_costs: dict[int, tuple[float, bool]] = {}
    if product_ids:
        rows = await conn.fetch(
            "SELECT id, cost_price FROM products WHERE id = ANY($1::int[])",
            list(product_ids),
        )
        for row in rows:
            product_costs[int(row["id"])] = _valid_unit_cost(row["cost_price"])

    set_costs: dict[int, tuple[float, bool]] = {}
    if set_ids:
        rows = await conn.fetch(
            """SELECT i.set_id, i.quantity, p.cost_price
                 FROM product_set_items i
                 JOIN products p ON p.id = i.product_id
                WHERE i.set_id = ANY($1::int[])""",
            list(set_ids),
        )
        totals: dict[int, float] = {}
        known: dict[int, bool] = {}
        counts: dict[int, int] = {}
        for row in rows:
            set_id = int(row["set_id"])
            component_cost, component_known = _valid_unit_cost(row["cost_price"])
            try:
                component_quantity = float(row["quantity"])
            except (TypeError, ValueError, OverflowError):
                component_quantity = 0
            if not math.isfinite(component_quantity) or component_quantity <= 0:
                component_known = False
                component_quantity = 0
            totals[set_id] = totals.get(set_id, 0.0) + component_cost * component_quantity
            known[set_id] = known.get(set_id, True) and component_known
            counts[set_id] = counts.get(set_id, 0) + 1
        for set_id in set_ids:
            total = totals.get(set_id, 0.0)
            set_costs[set_id] = (total, bool(counts.get(set_id)) and known.get(set_id, False) and
                                 math.isfinite(total) and total > 0)
    return product_costs, set_costs


async def _snapshot_order_costs(conn, items: list[dict]) -> list[dict]:
    """Freeze unit costs on product/set lines without altering the input list.

    The explicit known flag matters: a zero snapshot means the cost was
    missing at sale time and must stay missing even after the catalog is fixed.
    Gifts and bonuses already charged to expenses are deliberately left alone.
    """
    product_costs, set_costs = await _order_cost_maps(conn, items)
    snapshots = []
    for original in items:
        item = dict(original)
        if (item.get("is_gift") or item.get("cost_in_expenses") or
                "unit_cost_snapshot" in item or
                _valid_unit_cost(item.get("cost_price"))[1]):
            snapshots.append(item)
            continue
        if item.get("is_set"):
            set_id = _line_set_id(item)
            cost, known = set_costs.get(set_id, (0.0, False)) if set_id else (0.0, False)
        else:
            product_id = _line_product_id(item)
            cost, known = product_costs.get(product_id, (0.0, False)) if product_id else (0.0, False)
        item["unit_cost_snapshot"] = cost
        item["unit_cost_known"] = known
        snapshots.append(item)
    return snapshots


def _line_unit_cost(item: dict, cost_map: dict, set_costs: dict) -> tuple[float, bool]:
    """Return per-line-unit cost and whether its amount is known."""
    def _mapped_cost(mapping, key):
        value = mapping.get(key, 0) if key is not None else 0
        if isinstance(value, tuple) and len(value) == 2:
            raw_cost, known = value
            try:
                cost = float(raw_cost)
            except (TypeError, ValueError, OverflowError):
                return 0.0, False
            if not math.isfinite(cost) or cost < 0:
                return 0.0, False
            return cost, bool(known) and cost > 0
        cost, known = _valid_unit_cost(value)
        return cost, known

    if item.get("is_gift") or item.get("cost_in_expenses"):
        return 0.0, True
    if "unit_cost_snapshot" in item:
        cost, valid = _valid_unit_cost(item.get("unit_cost_snapshot"))
        if not valid:
            return 0.0, bool(item.get("unit_cost_known", False)) and valid
        return cost, bool(item.get("unit_cost_known", True))
    own_cost, own_cost_known = _valid_unit_cost(item.get("cost_price"))
    if own_cost_known:
        return own_cost, True
    if item.get("is_set"):
        set_id = _line_set_id(item)
        cost, known = _mapped_cost(set_costs, set_id)
        return cost, known
    product_id = _line_product_id(item)
    cost, known = _mapped_cost(cost_map, product_id)
    return (cost if known else 0.0), known


def line_cost(item: dict, cost_map: dict, set_costs: dict) -> tuple[float, bool]:
    """(cost of goods for one order line, whether that cost is actually known).

    The one costing rule for every profit figure (Statistika, Maqsadlar, the
    Excel report). A set line carries no product id — its cost is the sum of
    its components (get_set_costs); before 2026-09-17 the dashboards costed
    sets at 0 and overstated profit on every set sold. `known` is False when
    a paid line's product has no cost_price filled in, so the reports can say
    how much of the profit is guesswork.

    A line carrying `unit_cost_snapshot` or its own `cost_price` is costed by
    that and nothing else. Wholesale Eritritol (add_b2b_eritritol_order) is
    weighed by the kilogram out of a sack while the catalog only sells it in
    100gr/500gr packs, so no product row's per-package cost describes that
    line — and the stored per-kg cost survives later catalog edits."""
    unit_cost, known = _line_unit_cost(item, cost_map, set_costs)
    return unit_cost * item_cost_qty(item), known


async def get_order_line_cost_review(order_id: int) -> dict | None:
    """Return order-line costs and append-only corrections, without buyer PII."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, created_at, status, items FROM orders WHERE id = $1",
            int(order_id),
        )
        if not row:
            return None
        raw_items = row["items"]
        items = json.loads(raw_items) if isinstance(raw_items, str) else (raw_items or [])
        cost_map, set_costs = await _order_cost_maps(conn, items)
        lines = []
        for index, item in enumerate(items):
            unit_cost, known = _line_unit_cost(item, cost_map, set_costs)
            if "unit_cost_snapshot" in item:
                cost_source = "snapshot"
            elif _valid_unit_cost(item.get("cost_price"))[1]:
                cost_source = "line"
            elif item.get("is_set"):
                cost_source = "catalog_set" if known else "missing"
            else:
                cost_source = "catalog_product" if known else "missing"
            lines.append({
                "line_index": index,
                "name": item.get("name") or "",
                "quantity": float(item.get("quantity") or 0),
                "cost_quantity": item_cost_qty(item),
                "unit": item.get("unit") or "",
                "unit_price": float(item.get("price") or 0),
                "unit_cost": unit_cost if known else None,
                "cost_known": known,
                "cost_source": cost_source,
                "editable": not item.get("is_gift") and not item.get("cost_in_expenses"),
                "is_bonus": bool(item.get("is_bonus")),
                "is_set": bool(item.get("is_set")),
            })
        audit_rows = await conn.fetch(
            """SELECT line_index, old_unit_cost, new_unit_cost, reason, changed_at
                 FROM order_line_cost_audit
                WHERE order_id = $1 ORDER BY id DESC""",
            int(order_id),
        )
    return {
        "order_id": int(row["id"]),
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "status": row["status"],
        "lines": lines,
        "audit": [{
            "line_index": int(a["line_index"]),
            "old_unit_cost": float(a["old_unit_cost"]) if a["old_unit_cost"] is not None else None,
            "new_unit_cost": float(a["new_unit_cost"]),
            "reason": a["reason"],
            "changed_at": a["changed_at"].isoformat() if a["changed_at"] else None,
        } for a in audit_rows],
    }


async def set_order_line_unit_cost(order_id: int, line_index: int,
                                   unit_cost: float, reason: str) -> dict:
    """Correct one historical order-line cost and append an audit event."""
    new_cost, valid = _valid_unit_cost(unit_cost)
    clean_reason = (reason or "").strip()
    if not valid:
        raise ValueError("unit_cost must be a positive finite number")
    if not 3 <= len(clean_reason) <= 500:
        raise ValueError("reason must contain 3 to 500 characters")
    try:
        line_index = int(line_index)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("line_index is invalid") from None
    if line_index < 0:
        raise ValueError("line_index is invalid")

    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT items FROM orders WHERE id = $1 FOR UPDATE", int(order_id)
            )
            if not row:
                raise LookupError("order not found")
            raw_items = row["items"]
            items = json.loads(raw_items) if isinstance(raw_items, str) else (raw_items or [])
            if line_index >= len(items):
                raise LookupError("order line not found")
            item = dict(items[line_index])
            if item.get("is_gift") or item.get("cost_in_expenses"):
                raise ValueError("gift or expense-booked lines cannot be edited here")
            cost_map, set_costs = await _order_cost_maps(conn, [item])
            old_cost, old_known = _line_unit_cost(item, cost_map, set_costs)
            item["unit_cost_snapshot"] = new_cost
            item["unit_cost_known"] = True
            items[line_index] = item
            await conn.execute(
                "UPDATE orders SET items = $2 WHERE id = $1",
                int(order_id), json.dumps(items, ensure_ascii=False),
            )
            audit_id = await conn.fetchval(
                """INSERT INTO order_line_cost_audit
                       (order_id, line_index, old_unit_cost, new_unit_cost, reason)
                   VALUES ($1, $2, $3, $4, $5) RETURNING id""",
                int(order_id), line_index, old_cost if old_known else None,
                new_cost, clean_reason,
            )
    return {"id": int(audit_id), "old_unit_cost": old_cost if old_known else None,
            "new_unit_cost": new_cost, "reason": clean_reason}


async def get_cart(user_id: int) -> list[dict]:
    async with pool.acquire() as conn:
        # fetch products
        prod_rows = await conn.fetch(
            """SELECT c.id as cart_id, c.quantity as cart_quantity, c.set_id,
                      p.id as product_id, p.name, p.name_ru, p.price, p.unit, p.seller_id, p.photo_id,
                      COALESCE(p.quantity, 0) as stock,
                      COALESCE(p.discount_percent, 0) as discount_percent,
                      p.discount_until as discount_until
               FROM cart c
               JOIN products p ON c.product_id = p.id
               WHERE c.user_id = $1 AND p.is_active = 1""", user_id)
        
        # fetch sets
        set_rows = await conn.fetch(
            """SELECT c.id as cart_id, c.quantity as cart_quantity, c.set_id,
                      s.name, s.name_ru, s.set_price as price, s.image_url as photo_id
               FROM cart c
               JOIN product_sets s ON c.set_id = s.id
               WHERE c.user_id = $1 AND s.is_active = 1""", user_id)
               
        result = [dict(r) for r in prod_rows]
        # "stock" is what this buyer can have: the shelf minus what OTHER
        # buyers' carts hold (Savat broni) — their own lines aren't taken
        # away from them.
        held = await _held(conn, [r["product_id"] for r in result], exclude_user=user_id)
        for r in result:
            r["stock"] = max(0.0, float(r["stock"] or 0) - held.get(r["product_id"], 0.0))
        for r in set_rows:
            d = dict(r)
            d["is_set"] = True
            d["unit"] = "piece" # sets are treated as piece
            d["stock"] = 999 # Sets are assumed available as long as items are, actual check is on order
            d["discount_percent"] = 0
            d["discount_until"] = None
            d["seller_id"] = None
            result.append(d)
        
        return sorted(result, key=lambda x: x["cart_id"])

async def clear_cart(user_id: int):
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM cart WHERE user_id = $1", user_id)

async def remove_from_cart(cart_id: int):
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM cart WHERE id = $1", cart_id)

async def set_cart_quantity(cart_id: int, quantity: float) -> float:
    """Set one cart line to `quantity`, capped at what is free (see "Savat
    broni"). Returns the quantity it ended up with (0 = line removed)."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            line = await conn.fetchrow("SELECT user_id, product_id, set_id FROM cart WHERE id = $1", cart_id)
            if not line:
                return 0.0
            return await _put_cart_line(conn, line["user_id"], line["product_id"], line["set_id"],
                                        quantity, add=False)

async def get_cart_item(cart_id: int) -> dict | None:
    async with pool.acquire() as conn:
        prod = await conn.fetchrow(
            """SELECT c.id as cart_id, c.user_id, c.quantity as cart_quantity,
                      p.id as product_id, p.unit, COALESCE(p.quantity, 0) as stock
               FROM cart c JOIN products p ON c.product_id = p.id WHERE c.id = $1""", cart_id)
        if prod:
            d = dict(prod)
            held = await _held(conn, [d["product_id"]], exclude_user=d["user_id"])
            d["stock"] = max(0.0, float(d["stock"] or 0) - held.get(d["product_id"], 0.0))
            return d
        
        st = await conn.fetchrow(
            """SELECT c.id as cart_id, c.user_id, c.quantity as cart_quantity, c.set_id,
                      'piece' as unit, 999 as stock
               FROM cart c JOIN product_sets s ON c.set_id = s.id WHERE c.id = $1""", cart_id)
        if st:
            d = dict(st)
            d["is_set"] = True
            return d
        return None

async def get_user_delivered_order_count(user_id: int) -> int:
    async with pool.acquire() as conn:
        count = await conn.fetchval(
            """SELECT COUNT(*) FROM orders
               WHERE user_id = $1 AND status = 'delivered'
                 AND COALESCE(source, 'bot') <> 'manual'""", user_id)
        return count or 0

async def get_cart_count(user_id: int) -> int:
    async with pool.acquire() as conn:
        # count products + sets
        pc = await conn.fetchval("SELECT COUNT(*) FROM cart c JOIN products p ON c.product_id = p.id WHERE c.user_id = $1 AND p.is_active = 1", user_id)
        sc = await conn.fetchval("SELECT COUNT(*) FROM cart c JOIN product_sets s ON c.set_id = s.id WHERE c.user_id = $1 AND s.is_active = 1", user_id)
        return (pc or 0) + (sc or 0)

async def get_cart_total(user_id: int) -> float:
    cart = await get_cart(user_id)
    def price(item):
        if item.get("is_set"): return float(item["price"])
        from database import effective_price
        return effective_price(item["price"], item.get("discount_percent"), item.get("discount_until"))
    return sum(price(item) * item["cart_quantity"] for item in cart)


async def get_cart_badge(user_id: int) -> tuple[int, float]:
    """(line count, total so'm) for the cart in ONE query — feeds the "🛒 Savat
    · 3 ta · 245 000 so'm" shortcut label. Replaces the get_cart_count +
    get_cart_total pair at the browsing call sites, which cost three queries
    between them for the same numbers."""
    cart = await get_cart(user_id)
    total = 0.0
    for item in cart:
        if item.get("is_set"):
            unit_price = float(item["price"])
        else:
            unit_price = effective_price(item["price"], item.get("discount_percent"),
                                         item.get("discount_until"))
        total += unit_price * item["cart_quantity"]
    return len(cart), total


async def get_last_order_prefs(user_id: int) -> dict | None:
    """Delivery/payment choices from the buyer's most recent bot order — what
    the ⚡ Tezkor buyurtma button replays so a repeat buyer never re-answers
    questions they've already answered. None when they've never ordered."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT payment_method, delivery_method, address_note, secondary_phone,
                      address, latitude, longitude
               FROM orders
               WHERE user_id = $1 AND COALESCE(source, 'bot') <> 'manual'
               ORDER BY created_at DESC LIMIT 1""",
            user_id,
        )
        return dict(row) if row else None


async def get_checkout_phone(user_id: int) -> str | None:
    """The buyer's number for the Mini App's checkout field (2026-11-11):
    the one on their latest own order, else the one they shared in the bot's
    checkout (users.phone) — '+998XXXXXXXXX', or None. The field used to
    open empty every time, so a returning buyer typed it again or pressed
    «Buyurtmani tasdiqlash» on an empty field. Orders an admin typed in
    (manual, b2b) or a test order carry someone else's number and are
    skipped; a number that isn't Uzbek is too (the checkout would refuse it)."""
    from phone_utils import normalize_uz_phone
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT phone FROM orders
               WHERE user_id = $1 AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b', 'test')
                 AND COALESCE(phone, '') <> ''
               ORDER BY created_at DESC LIMIT 3""",
            user_id,
        )
        own = await conn.fetchval("SELECT phone FROM users WHERE user_id = $1", user_id)
    for raw in [r["phone"] for r in rows] + [own]:
        phone = normalize_uz_phone(raw)
        if phone:
            return phone
    return None


# ===== ORDER OPERATIONS =====

class InsufficientStockError(Exception):
    """Raised when an order can't be placed because a product's stock dropped
    below the requested quantity between cart view and checkout."""
    def __init__(self, product_id: int, requested: float, available: float):
        self.product_id = product_id
        self.requested = requested
        self.available = available
        super().__init__(
            f"Insufficient stock for product {product_id}: "
            f"requested {requested}, available {available}"
        )


class InsufficientKetoError(Exception):
    """Raised when a checkout requests more Keto-as-discount than the buyer's
    current balance actually covers (balance can shift between the buyer
    opening the confirm screen and tapping "place order")."""
    def __init__(self, requested: int, available: int):
        self.requested = requested
        self.available = available
        super().__init__(f"Insufficient Keto balance: requested {requested}, available {available}")



async def _take_stock(conn, product_id: int, qty: float, buyer_id: int):
    """Take `qty` off the shelf for `buyer_id`'s order — never what other
    buyers' carts hold (Savat broni); the buyer's own held lines are theirs.
    Raises InsufficientStockError with what this buyer could have had."""
    shelf = await conn.fetchval("SELECT quantity FROM products WHERE id = $1 FOR UPDATE", product_id)
    others = (await _held(conn, [product_id], exclude_user=buyer_id)).get(int(product_id), 0.0)
    free = float(shelf or 0) - others
    if shelf is None or free < float(qty):
        raise InsufficientStockError(product_id, qty, max(0.0, free))
    return await conn.fetchrow(
        """UPDATE products SET quantity = quantity - $1 WHERE id = $2
           RETURNING quantity, name, low_stock_threshold""",
        qty, product_id,
    )


async def create_order(user_id: int, customer_name: str, phone: str, address: str,
                       items: list[dict], total: float, payment_method: str = "cash",
                       latitude: float = None, longitude: float = None,
                       delivery_method: str | None = None,
                       address_note: str | None = None,
                       secondary_phone: str | None = None,
                       keto_redeem: int = 0,
                       pickup_map_url: str | None = None,
                       post_office: str | None = None,
                       clear_cart: bool = True) -> tuple[int, list[dict]]:
    """clear_cart=False: an order that did not come from the cart (📦 Oylik savat,
    oylik_savat.py) leaves the buyer's cart as it is."""
    if not items:
        raise ValueError("Cannot create order with empty items")
    seller_id = items[0].get("seller_id")
    keto_redeem = int(keto_redeem or 0)
    if keto_redeem < 0:
        raise ValueError("keto_redeem cannot be negative")

    from config import LOW_STOCK_THRESHOLD
    global_threshold = LOW_STOCK_THRESHOLD
    low_stock: list[dict] = []

    async with pool.acquire() as conn:
        async with conn.transaction():
            items = await _snapshot_order_costs(conn, items)
            for item in items:
                qty = item["quantity"]
                if item.get("is_bonus"):
                    # Free aksiya bonus (see promotions.py) — decrement stock
                    # best-effort and NEVER block the order on it. A paid
                    # order must not fail because the giveaway item ran out;
                    # the admin sees the bonus line in the order notification
                    # either way and can substitute or drop it while packing.
                    await conn.execute(
                        "UPDATE products SET quantity = GREATEST(quantity - $1, 0) WHERE id = $2",
                        float(item.get("stock_quantity") or 0), item.get("product_id"),
                    )
                    continue
                if item.get("is_set"):
                    set_id = item.get("set_id") or item.get("product_id") or item.get("id")
                    set_items = await conn.fetch("SELECT product_id, quantity FROM product_set_items WHERE set_id = $1", set_id)
                    for si in set_items:
                        spid = si["product_id"]
                        sqty = float(si["quantity"]) * float(qty)
                        row = await _take_stock(conn, spid, sqty, user_id)

                        new_qty = float(row["quantity"])
                        old_qty = new_qty + float(sqty)
                        threshold = row["low_stock_threshold"] if row["low_stock_threshold"] is not None else global_threshold
                        if old_qty > threshold >= new_qty:
                            low_stock.append({"product_id": spid, "name": row["name"], "quantity": new_qty})
                else:
                    pid = item.get("product_id") or item.get("id")
                    row = await _take_stock(conn, pid, qty, user_id)

                    new_qty = float(row["quantity"])
                    old_qty = new_qty + float(qty)
                    threshold = row["low_stock_threshold"] if row["low_stock_threshold"] is not None else global_threshold
                    if old_qty > threshold >= new_qty:
                        low_stock.append({"product_id": pid, "name": row["name"], "quantity": new_qty})

            if keto_redeem > 0:
                balance = await conn.fetchval("SELECT keto_balance FROM users WHERE user_id = $1 FOR UPDATE", user_id)
                if balance is None or balance < keto_redeem:
                    raise InsufficientKetoError(keto_redeem, int(balance or 0))

            import json
            order_id = await conn.fetchval(
                """INSERT INTO orders (user_id, seller_id, customer_name, phone, address, items, total, payment_method, latitude, longitude, delivery_method, address_note, secondary_phone, keto_redeemed, pickup_map_url, post_office)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16) RETURNING id""",
                user_id, seller_id, customer_name, phone, address, json.dumps(items, ensure_ascii=False), total, payment_method,
                latitude, longitude, delivery_method, address_note, secondary_phone, keto_redeem,
                pickup_map_url, post_office
            )
            # Bitta manzilga bitta yetkazish (joint_delivery.py): narx olinmagan bo'lsa belgilanadi.
            import joint_delivery
            await joint_delivery.mark_created(conn, order_id, user_id, delivery_method, latitude, longitude,
                                              address, total, keto_redeem, items)

            if keto_redeem > 0:
                await conn.execute("INSERT INTO keto_ledger (user_id, order_id, amount, kind, note) VALUES ($1, $2, $3, 'redeem', $4)", user_id, order_id, -keto_redeem, f"Buyurtma #{order_id} uchun chegirma")
                await conn.execute("UPDATE users SET keto_balance = keto_balance - $1 WHERE user_id = $2", keto_redeem, user_id)

            if clear_cart:
                await conn.execute("DELETE FROM cart WHERE user_id = $1", user_id)

    return order_id, low_stock


async def get_pickup_settings() -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT enabled, address, map_url FROM pickup_settings WHERE id = 1")
    return dict(row) if row else {"enabled": False, "address": "", "map_url": ""}


async def save_pickup_settings(settings: dict) -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO pickup_settings (id, enabled, address, map_url)
               VALUES (1, $1, $2, $3)
               ON CONFLICT (id) DO UPDATE SET enabled = EXCLUDED.enabled,
                 address = EXCLUDED.address, map_url = EXCLUDED.map_url
               RETURNING enabled, address, map_url""",
            bool(settings.get("enabled")), str(settings.get("address") or "").strip(),
            str(settings.get("map_url") or "").strip(),
        )
    return dict(row)


async def get_order_history_position(user_id: int, order_id: int) -> dict:
    """Where this order sits in the buyer's own history, for the admins' new-
    order card (owner request 2026-09-17: "nechanchi marotaba buyurtma
    qilayotganini ko'rsat"). Counts only the buyer's own bot/Mini App orders —
    manual/B2B rows carry the admin's user_id, not the buyer's.

    nth       — this order's number among the buyer's non-cancelled orders
    delivered — earlier orders that were delivered
    cancelled — earlier orders that were cancelled"""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) FILTER (WHERE status <> 'cancelled' AND id <= $2) AS nth,
                      COUNT(*) FILTER (WHERE status = 'delivered' AND id < $2)  AS delivered,
                      COUNT(*) FILTER (WHERE status = 'cancelled' AND id < $2)  AS cancelled
                 FROM orders
                WHERE user_id = $1 AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b')""",
            user_id, order_id,
        )
    return {k: int(row[k] or 0) for k in ("nth", "delivered", "cancelled")} if row else \
        {"nth": 1, "delivered": 0, "cancelled": 0}


async def get_user_orders(user_id: int) -> list[dict]:
    """Buyer's own order history. Excludes manual entries — those are rows
    that the admin keyed in for offline orders, attached to the admin's
    user_id but representing someone else's purchase."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM orders
               WHERE user_id = $1 AND COALESCE(source, 'bot') <> 'manual'
               ORDER BY created_at DESC LIMIT 20""",
            user_id
        )
        return [dict(r) for r in rows]


async def add_manual_order(admin_user_id: int, customer_name: str, phone: str,
                            address: str, items_data: list[dict], total: float,
                            payment_method: str, delivery_method: str | None,
                            status: str, address_note: str | None = None,
                            latitude: float | None = None, longitude: float | None = None,
                            post_office: str | None = None) -> int:
    """Insert an admin-entered offline order.

    post_office: UzPost «indeks — bo'lim, manzil» (2026-11-27), as bot orders keep it.

    latitude/longitude: when the admin gave the address as a Telegram location
    (2026-11-06) — the courier board's map and 🧭 navigation read them.

    items_data is a list of {product_id, name, quantity, price, unit} dicts —
    same shape as bot/Mini App orders, so per-product analytics (top
    products, items-per-buyer, etc.) include manual sales too.

    Stock is *not* decremented: the admin already fulfilled it physically and
    presumably reflected that in their inventory. If they want stock to drop,
    they can edit the product quantity manually.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            items_data = await _snapshot_order_costs(conn, items_data)
            order_id = await conn.fetchval(
                """INSERT INTO orders (user_id, customer_name, phone, address, items, total,
                                        payment_method, delivery_method, address_note, status,
                                        source, confirmed_at, shipped_at, delivered_at,
                                        latitude, longitude, post_office)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, 'manual',
                           CASE WHEN $10 IN ('confirmed','shipped','delivered') THEN CURRENT_TIMESTAMP END,
                           CASE WHEN $10 IN ('shipped','delivered')             THEN CURRENT_TIMESTAMP END,
                           CASE WHEN $10 = 'delivered'                          THEN CURRENT_TIMESTAMP END,
                           $11, $12, $13)
                   RETURNING id""",
                admin_user_id, customer_name, phone, address,
                json.dumps(items_data, ensure_ascii=False), total,
                payment_method, delivery_method, address_note, status,
                latitude, longitude, post_office,
            )
            return order_id


async def add_b2b_order(admin_user_id: int, company_name: str,
                         items_data: list[dict], total: float,
                         phone: str | None = None, b2b_customer_id: int | None = None) -> int:
    """Insert an admin-entered B2B (wholesale/company) sale.

    Lives in the same orders table as manual orders (source='b2b') so it
    feeds the same items-based analytics, but has no phone/address/delivery —
    a B2B sale is a company-to-company transaction the admin is just logging
    for the books. Since 2026-11-26 (owner: "yangi ulgurji buyurtmalar
    kiritilganda ularni statusi darxol yetkazildi bo'lib qolyapti, ularni ham
    statusi boshqalari kabi bo'lsin") it starts as 'confirmed' and moves on
    through Yo'lda → Yetkazildi like any other order. Excluded from top-products /
    top-active-customer analytics the same way manual test orders are, since
    `user_id` here is the admin who logged it, not the buyer (see
    LEADERBOARD_EXCLUDED_USER_IDS) — but counted in get_admin_stats' revenue
    and broken out separately as b2b_revenue/b2b_orders.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            items_data = await _snapshot_order_costs(conn, items_data)
            order_id = await conn.fetchval(
                """INSERT INTO orders (user_id, customer_name, phone, items, total, status,
                                        source, confirmed_at, b2b_customer_id)
                   VALUES ($1, $2, $3, $4, $5, 'confirmed', 'b2b', CURRENT_TIMESTAMP, $6)
                   RETURNING id""",
                admin_user_id, company_name, phone,
                json.dumps(items_data, ensure_ascii=False), total, b2b_customer_id,
            )
            await _touch_b2b_customer(conn, b2b_customer_id)
            return order_id

async def add_b2b_eritritol_order(admin_user_id: int, address: str, phone: str,
                                 quantity: float, total: float,
                                 cost_per_kg: float = 0, customer_name: str | None = None,
                                 b2b_customer_id: int | None = None) -> int:
    """Insert an admin-entered B2B Eritritol wholesale sale.

    The line carries its own cost_price (per kg) rather than pointing at a
    catalog product. Until 2026-09-18 it was written with a dummy "id": -1
    that matched no product at all, so line_cost costed every wholesale
    Eritritol sale at 0: the Maqsadlar report overstated monthly profit by
    the entire batch and listed "Eritritol (B2B)" as tannarxi kiritilmagan
    forever — no admin-panel field can fill in a product that doesn't exist.
    """
    async with pool.acquire() as conn:
        items_data = [{
            # No product id on purpose: a kilogram off the wholesale sack is
            # not any of the 100gr/500gr catalog rows, and borrowing one of
            # their ids would cost this line by a pack price (see line_cost).
            "name": "Eritritol (B2B)",
            "quantity": quantity,
            "price": round(total / quantity, 2) if quantity else 0,
            "cost_price": float(cost_per_kg or 0),
            "unit": "kg",
            # Quantity here IS a weight (0.5 means half a kilo), so the line
            # must keep its real unit — without this locales.get_item_unit
            # rewrites kg to "dona" and 0.5 kg reads as "0.5 dona".
            "bulk": True,
        }]
        
        order_id = await conn.fetchval(
            """INSERT INTO orders (user_id, customer_name, address, phone, items, total, status,
                                    source, confirmed_at, b2b_customer_id)
               VALUES ($1, $2, $3, $4, $5, $6, 'confirmed', 'b2b', CURRENT_TIMESTAMP, $7)
               RETURNING id""",
            admin_user_id, customer_name or 'B2B Eritritol', address, phone,
            json.dumps(items_data, ensure_ascii=False), total, b2b_customer_id,
        )
        await _touch_b2b_customer(conn, b2b_customer_id)
        return order_id


# ===== B2B mijozlar (handlers/admin.py — B2B buyurtma kiritish) =====

async def _touch_b2b_customer(conn, customer_id: int | None) -> None:
    if customer_id:
        await conn.execute(
            "UPDATE b2b_customers SET orders_count = orders_count + 1, "
            "last_order_at = NOW() AT TIME ZONE 'UTC' WHERE id = $1", customer_id)


async def list_b2b_customers() -> list[dict]:
    """Hamma optom mijozlar — oxirgi buyurtma bergani birinchi, keyin ism bo'yicha."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM b2b_customers ORDER BY last_order_at DESC NULLS LAST, lower(name)")
    return [dict(r) for r in rows]


async def get_b2b_customer(customer_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM b2b_customers WHERE id = $1", customer_id)
    return dict(row) if row else None


async def save_b2b_customer(name: str, phone: str | None, address: str | None = None,
                            by: int | None = None) -> dict:
    """Yangi mijoz; shu ism bilan bor bo'lsa — o'sha (raqami va manzili yangilanadi)."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO b2b_customers (name, phone, address, created_by) VALUES ($1, $2, $3, $4)
               ON CONFLICT ((lower(name))) DO UPDATE
                   SET phone = COALESCE(EXCLUDED.phone, b2b_customers.phone),
                       address = COALESCE(EXCLUDED.address, b2b_customers.address)
               RETURNING *""", name.strip(), phone, address, by)
    return dict(row)


async def set_b2b_customer_address(customer_id: int, address: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE b2b_customers SET address = $2 WHERE id = $1", customer_id, address)


async def get_b2b_orders(period: str | dict = "all", limit: int = 200) -> list[dict]:
    """Every wholesale sale in the window, newest first, already costed.

    B2B revenue is inside the ordinary revenue figure (get_admin_stats sums
    every delivered order and only breaks b2b out with a FILTER), so the
    dashboards say "12 mln, 5 ta savdo" and nothing anywhere said WHICH five.
    Until now the only place the detail existed was the Excel export.

    Windowed on created_at under SALE_SQL — the same money basis
    get_admin_stats uses — so a period picked on the dashboard lists exactly
    the sales behind the b2b_revenue tile next to it. (B2B rows are stamped
    delivered at insert, so in practice this window did not move; it is
    spelled the same way as the tile's so it cannot drift from it later.)

    `cost` / `profit` follow the one shared rule (line_cost), and
    `cost_known` is False when some line still has no tannarx behind it — the
    same condition the Maqsadlar warning reports, so a sale whose profit is
    guesswork can be labelled as such instead of being quietly trusted.
    """
    start_time, end_time = _period_range(period)
    conds, args = ["source = 'b2b'", SALE_SQL], []
    if start_time:
        args.append(start_time)
        conds.append(f"created_at >= ${len(args)}")
    if end_time:
        args.append(end_time)
        conds.append(f"created_at <= ${len(args)}")
    args.append(limit)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT id, customer_name, phone, address, items, total, status,
                       created_at AS dt
                  FROM orders
                 WHERE {' AND '.join(conds)}
                 ORDER BY created_at DESC, id DESC
                 LIMIT ${len(args)}""",
            *args,
        )
        cost_map = {
            r["id"]: r["cost_price"] or 0
            for r in await conn.fetch("SELECT id, cost_price FROM products")
        }
    set_costs = await get_set_costs()

    out = []
    for r in rows:
        try:
            items = json.loads(r["items"] or "[]")
        except Exception:
            items = []
        cost, known = 0.0, True
        for it in items:
            c, k = line_cost(it, cost_map, set_costs)
            cost += c
            known = known and k
        total = float(r["total"] or 0)
        out.append({
            "id": int(r["id"]),
            "customer_name": r["customer_name"] or "",
            "phone": r["phone"] or "",
            "address": r["address"] or "",
            "dt": r["dt"],
            "status": r["status"],
            "items": items,
            "total": total,
            "cost": cost,
            "profit": total - cost,
            "cost_known": known and bool(items),
        })
    return out


async def get_seller_orders(seller_id: int, all_orders: bool = False) -> list[dict]:
    async with pool.acquire() as conn:
        if all_orders:
            rows = await conn.fetch(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT 20"
            )
        else:
            rows = await conn.fetch(
                "SELECT * FROM orders WHERE seller_id = $1 ORDER BY created_at DESC LIMIT 20",
                seller_id
            )
        return [dict(r) for r in rows]


async def get_order(order_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM orders WHERE id = $1", order_id)
        return dict(row) if row else None


async def find_orders_by_phone(tail: str, limit: int = 10) -> list[dict]:
    """Orders whose phone (or second phone) ends with these digits, newest
    first — the bot's 🔎 search (handlers/order_search.py)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            r"""SELECT id, status, total, created_at, customer_name, phone FROM orders
               WHERE regexp_replace(COALESCE(phone, ''), '\D', '', 'g') LIKE '%' || $1
                  OR regexp_replace(COALESCE(secondary_phone, ''), '\D', '', 'g') LIKE '%' || $1
               ORDER BY id DESC LIMIT $2""",
            tail, int(limit))
        return [dict(r) for r in rows]


# ===== Buyurtma kartochkalari (order_admin_feed.py) =====

async def set_order_card(order_id: int, chat_id: int, message_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO order_cards (order_id, chat_id, message_id) VALUES ($1, $2, $3) "
            "ON CONFLICT (order_id, chat_id) DO UPDATE SET message_id = EXCLUDED.message_id, "
            "updated_at = NOW() AT TIME ZONE 'UTC'", order_id, chat_id, message_id)


async def get_order_cards(order_id: int) -> dict[int, int]:
    """{chat_id: message_id} — shu buyurtmaning har chatdagi kartochkasi."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT chat_id, message_id FROM order_cards WHERE order_id = $1", order_id)
    return {int(r["chat_id"]): int(r["message_id"]) for r in rows}


async def order_card_order(chat_id: int, message_id: int) -> int | None:
    """Bu xabar qaysi buyurtmaning kartochkasi (yoki None)."""
    async with pool.acquire() as conn:
        value = await conn.fetchval(
            "SELECT order_id FROM order_cards WHERE chat_id = $1 AND message_id = $2", chat_id, message_id)
    return int(value) if value is not None else None


async def delete_order_cards(order_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM order_cards WHERE order_id = $1", order_id)


# ===== Yangi buyurtmalar pini (order_pins.py) =====

async def add_order_pin(order_id: int, chat_id: int, message_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO order_pins (chat_id, message_id, order_id) VALUES ($1, $2, $3) "
            "ON CONFLICT (chat_id, message_id) DO NOTHING", chat_id, message_id, order_id)


async def take_order_pins(order_id: int) -> list[dict]:
    """Shu buyurtmaning pinlari — o'qib, o'chiradi (ikki marta olinmaydi)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "DELETE FROM order_pins WHERE order_id = $1 RETURNING chat_id, message_id", order_id)
    return [dict(r) for r in rows]


async def order_pins_to_release() -> list[int]:
    """Pin qilingan, lekin endi 'pending' bo'lmagan yoki o'chirilgan buyurtmalar."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT DISTINCT p.order_id FROM order_pins p
                 LEFT JOIN orders o ON o.id = p.order_id
                WHERE o.id IS NULL OR o.status <> 'pending'""")
    return [r["order_id"] for r in rows]


async def pending_orders_without_pins(limit: int = 30) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM orders o
                WHERE o.status = 'pending' AND COALESCE(o.source, '') NOT IN ('test', 'b2b')
                  AND NOT EXISTS (SELECT 1 FROM order_pins p WHERE p.order_id = o.id)
                ORDER BY o.created_at LIMIT $1""", limit)
    return [dict(r) for r in rows]


# Which lifecycle column each status stamps the first time it is reached.
# A status missing from the map (e.g. 'pending') just flips `status`.
_STATUS_STAMP = {
    "confirmed": "confirmed_at",
    "preparing": "preparing_at",
    "ready":     "ready_at",
    "shipped":   "shipped_at",
    "delivered": "delivered_at",
}


async def update_order_status(order_id: int, status: str):
    """Update order status and stamp the matching lifecycle timestamp the first
    time the order reaches that state (idempotent — won't overwrite an existing
    stamp, so e.g. confirmed → cancelled → confirmed keeps the original time)."""
    col = _STATUS_STAMP.get(status)
    async with pool.acquire() as conn:
        if status == "cancelled":
            await conn.execute(
                "UPDATE orders SET cancelled_from = status, status = $1 WHERE id = $2 AND status <> 'cancelled'",
                status, order_id,
            )
        elif col:
            await conn.execute(
                f"UPDATE orders SET status = $1, {col} = COALESCE({col}, CURRENT_TIMESTAMP) WHERE id = $2",
                status, order_id,
            )
        else:
            await conn.execute("UPDATE orders SET status = $1 WHERE id = $2", status, order_id)
    if status == "cancelled":
        await drop_order_expenses(order_id)


async def transition_order_status(order_id: int, expected_from, new_status: str) -> bool:
    """Atomic state transition guarded by the current status. Returns True if
    the row was at `expected_from` and got updated, False otherwise. Used to
    stop two admins from each running the full confirm/ship/deliver flow when
    they tap at the same time — only one transition wins; the loser sees a
    'already done' toast.

    `expected_from` is a status string, or a list of acceptable ones — the
    courier board (2026-09-18) inserted preparing/ready between confirmed and
    shipped, so the bot's "Yo'lda" button has to accept an order coming from
    any of those three without breaking older flows.
    """
    if isinstance(expected_from, str):
        expected = [expected_from]
    else:
        expected = list(expected_from or [])
    if not expected:
        return False
    col = _STATUS_STAMP.get(new_status)
    set_clause = f"status=$1, {col}=COALESCE({col}, CURRENT_TIMESTAMP)" if col else "status=$1"
    if new_status == "cancelled":
        set_clause = "cancelled_from=status, status=$1"
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"UPDATE orders SET {set_clause} WHERE id=$2 AND status = ANY($3::text[]) RETURNING id",
            new_status, order_id, expected,
        )
    if row is not None and new_status == "cancelled":
        await drop_order_expenses(order_id)
    return row is not None


async def set_order_post_office(order_id: int, line: str) -> None:
    """UzPost bo'limi kechikib aniqlandi (courier_board.fill_post_offices) — faqat bo'sh bo'lsa yoziladi."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE orders SET post_office = $2 WHERE id = $1 AND COALESCE(post_office, '') = ''",
            order_id, line)


async def set_order_cheque(order_id: int, file_id: str, cheque_type: str = "photo"):
    """Persist the payment cheque file_id so the order card can show it later."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE orders SET cheque_file_id = $1, cheque_type = $2 WHERE id = $3",
            file_id, cheque_type, order_id,
        )


async def _seed_delivery_zones(conn):
    """Seed delivery zones with major Uzbekistan cities"""
    cities = [
        ("Toshkent", "Ташкент", 15000, 500000, "1"),
        ("Toshkent viloyati", "Ташкентская область", 25000, 500000, "1-2"),
        ("Samarqand", "Самарканд", 35000, 700000, "2-3"),
        ("Buxoro", "Бухара", 40000, 700000, "2-3"),
        ("Namangan", "Наманган", 35000, 700000, "2-3"),
        ("Andijon", "Андижан", 35000, 700000, "2-3"),
        ("Farg'ona", "Фергана", 35000, 700000, "2-3"),
        ("Navoiy", "Навои", 40000, 800000, "2-3"),
        ("Qarshi", "Карши", 40000, 800000, "2-3"),
        ("Nukus", "Нукус", 50000, 1000000, "3-4"),
        ("Urganch", "Ургенч", 45000, 900000, "3-4"),
        ("Xiva", "Хива", 45000, 900000, "3-4"),
        ("Termiz", "Термез", 45000, 900000, "3-4"),
        ("Jizzax", "Джизак", 30000, 600000, "2"),
        ("Guliston", "Гулистан", 30000, 600000, "2"),
        ("Chirchiq", "Чирчик", 20000, 500000, "1"),
        ("Olmaliq", "Алмалык", 25000, 500000, "1-2"),
        ("Angren", "Ангрен", 25000, 500000, "1-2"),
        ("Kokand", "Коканд", 35000, 700000, "2-3"),
        ("Marg'ilon", "Маргилан", 35000, 700000, "2-3"),
    ]
    for city in cities:
        await conn.execute(
            """INSERT INTO delivery_zones (city_name_uz, city_name_ru, price, min_free_delivery, estimated_days)
               VALUES ($1, $2, $3, $4, $5)""",
            *city
        )


async def _seed_categories(conn):
    """One-time copy of the original hardcoded category list (locales.py) into
    the new admin-manageable table, so existing products' category values
    keep resolving to the same labels they always have."""
    import locales
    for i, key in enumerate(locales.CATEGORIES):
        entry = locales.TEXTS.get(f"cat_{key}", {})
        name_uz = entry.get("uz", key)
        name_ru = entry.get("ru", name_uz)
        await conn.execute(
            "INSERT INTO categories (key, name_uz, name_ru, sort_order) VALUES ($1, $2, $3, $4) "
            "ON CONFLICT (key) DO NOTHING",
            key, name_uz, name_ru, i,
        )


# ===== CATEGORIES =====

async def get_categories(active_only: bool = True) -> list[dict]:
    async with pool.acquire() as conn:
        where = "WHERE is_active = 1" if active_only else ""
        rows = await conn.fetch(f"SELECT * FROM categories {where} ORDER BY sort_order, id")
        return [dict(r) for r in rows]


def _slugify_category_key(text: str) -> str:
    """'🥩 Go'sht mahsulotlari' -> 'gosht_mahsulotlari' — strips emoji/
    punctuation, lowercases, spaces to underscores. Falls back to a generic
    stem if the name is emoji-only or otherwise has no ASCII letters."""
    import re
    ascii_only = re.sub(r"[^a-zA-Z0-9\s]", "", text).strip().lower()
    slug = re.sub(r"\s+", "_", ascii_only)
    return slug or "category"


async def create_category(name_uz: str, name_ru: str | None = None, key: str | None = None) -> dict:
    """Auto-slugs `key` from name_uz when not given, retrying with a numeric
    suffix on collision — callers never need to think about uniqueness."""
    async with pool.acquire() as conn:
        base_key = key or _slugify_category_key(name_uz)
        candidate = base_key
        suffix = 2
        while await conn.fetchval("SELECT 1 FROM categories WHERE key = $1", candidate):
            candidate = f"{base_key}_{suffix}"
            suffix += 1

        max_sort = await conn.fetchval("SELECT COALESCE(MAX(sort_order), -1) FROM categories")
        row = await conn.fetchrow(
            "INSERT INTO categories (key, name_uz, name_ru, sort_order) VALUES ($1, $2, $3, $4) RETURNING *",
            candidate, name_uz, name_ru or name_uz, max_sort + 1,
        )
    import locales
    locales.register_category(row["key"], row["name_uz"], row["name_ru"])
    return dict(row)


async def sync_categories_to_locales() -> None:
    """Called at startup (after init_db) so locales.CATEGORIES/TEXTS — which
    every category_name/keyboard call site reads synchronously — reflect
    the DB: names (including ones an admin added in a previous run) AND
    ordering (sort_order), every time this runs. create_category() keeps
    names in sync live after that; move_category_to_top() re-runs this
    fully so a reorder also takes effect without a restart."""
    import locales
    cats = await get_categories(active_only=True)
    for cat in cats:
        locales.register_category(cat["key"], cat["name_uz"], cat["name_ru"])
    locales.reorder_categories([c["key"] for c in cats])
    # Faqat bazadagi faol bo'limlar: yashirilgan yoki o'chirilgan bo'lim
    # (hatto boshlang'ich ro'yxatdagisi ham) bot va sayt tugmalarida qolmasin.
    if cats:
        locales.keep_only_categories([c["key"] for c in cats])


async def move_category_to_top(key: str) -> None:
    """Bumps `key` above every other category (owner request 2026-07-30 —
    a newly-added category showed up at the bottom of the homepage tabs)."""
    async with pool.acquire() as conn:
        min_sort = await conn.fetchval("SELECT COALESCE(MIN(sort_order), 0) FROM categories")
        await conn.execute("UPDATE categories SET sort_order = $1 WHERE key = $2", min_sort - 1, key)
    await sync_categories_to_locales()


async def category_product_counts() -> dict:
    """{key: {"total": n, "active": m}} — bo'limlar oynasida ko'rsatish uchun."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT category, COUNT(*) AS total, COUNT(*) FILTER (WHERE is_active = 1) AS active "
            "FROM products GROUP BY category")
    return {r["category"]: {"total": int(r["total"]), "active": int(r["active"])} for r in rows}


async def update_category(key: str, *, name_uz: str | None = None, name_ru: str | None = None,
                          is_active: bool | None = None) -> dict | None:
    """Admin saytida bo'limni tahrirlash (egasi, 2026-11-12): nomlar va
    ko'rinishi. Bot va sayt darhol yangilanadi."""
    sets, args = [], []
    for col, val in (("name_uz", name_uz), ("name_ru", name_ru)):
        if val is not None:
            args.append(val)
            sets.append(f"{col} = ${len(args)}")
    if is_active is not None:
        args.append(1 if is_active else 0)
        sets.append(f"is_active = ${len(args)}")
    if not sets:
        return None
    args.append(key)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"UPDATE categories SET {', '.join(sets)} WHERE key = ${len(args)} RETURNING *", *args)
    if row is None:
        return None
    import locales
    locales.register_category(row["key"], row["name_uz"], row["name_ru"])
    await sync_categories_to_locales()
    return dict(row)


async def delete_category(key: str, move_to: str | None = None) -> dict:
    """Bo'limni o'chiradi. Ichida mahsulot bo'lsa — faqat `move_to` berilganda
    (mahsulotlar o'sha bo'limga ko'chiriladi), aks holda o'chirilmaydi.
    {"deleted": bool, "moved": n, "products": n, "error": str|None}."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            exists = await conn.fetchval("SELECT 1 FROM categories WHERE key = $1", key)
            if not exists:
                return {"deleted": False, "moved": 0, "products": 0, "error": "not_found"}
            n = int(await conn.fetchval("SELECT COUNT(*) FROM products WHERE category = $1", key) or 0)
            moved = 0
            if n:
                if not move_to or move_to == key or not await conn.fetchval(
                        "SELECT 1 FROM categories WHERE key = $1", move_to):
                    return {"deleted": False, "moved": 0, "products": n, "error": "has_products"}
                moved = int((await conn.execute(
                    "UPDATE products SET category = $1 WHERE category = $2", move_to, key)).split()[-1])
            await conn.execute("DELETE FROM categories WHERE key = $1", key)
    import locales
    locales.unregister_category(key)
    await sync_categories_to_locales()
    return {"deleted": True, "moved": moved, "products": n, "error": None}


# ===== SEARCH =====

async def _searchable_products() -> list[dict]:
    """Every product a buyer can find, alphabetical — the shop's ~120 rows,
    matched in Python by search_text (Latin and Cyrillic alike)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT p.*, u.full_name as seller_name, u.username as seller_username
               FROM products p
               JOIN users u ON p.seller_id = u.user_id
               WHERE p.is_active = 1 AND (p.b2b_only IS NOT TRUE)
               ORDER BY LOWER(p.name) ASC, p.id ASC"""
        )
        return [dict(r) for r in rows]


async def search_products(query: str, page: int = 0, per_page: int = 5) -> tuple[list[dict], int]:
    """Product search for the bot's 🔍 and the Mini App: (this page, total).

    Script-insensitive since 2026-11-11 (search_text.py): «кепак» finds
    «Kepakli bug'doy uni», «жадвар» finds «Javdar uni», «şokolad» (2026
    alphabet) finds «Shokolad», «kakos» finds «Kokos». It used to be ILIKE
    plus pg_trgm on the name as typed, so a Cyrillic query found nothing.
    An empty query lists every product, alphabetically.
    """
    import search_text
    found = search_text.find(query or "", await _searchable_products())
    start = max(0, page) * per_page
    return found[start:start + per_page], len(found)


async def search_suggestions(query: str, limit: int = 4) -> list[dict]:
    """The closest names when search_products found nothing — «balki
    shulardir?» under an empty result (search_text.near)."""
    import search_text
    return search_text.near(query or "", await _searchable_products(), limit)


# ===== REVIEWS =====

async def add_review(user_id: int, product_id: int, rating: int, comment: str = None, order_id: int = None):
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO reviews (user_id, product_id, order_id, rating, comment)
               VALUES ($1, $2, $3, $4, $5)
               ON CONFLICT (user_id, product_id) DO UPDATE SET rating = $4, comment = $5, order_id = $3""",
            user_id, product_id, order_id, rating, comment
        )


async def get_product_reviews(product_id: int) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.*, u.full_name, u.username
               FROM reviews r
               JOIN users u ON r.user_id = u.user_id
               WHERE r.product_id = $1
               ORDER BY r.created_at DESC LIMIT 20""",
            product_id
        )
        return [dict(r) for r in rows]


async def get_product_rating(product_id: int) -> tuple[float, int]:
    """Returns (average_rating, review_count). Cast to float — asyncpg
    returns Decimal for NUMERIC, which json.dumps can't serialize, and
    the Mini App's /api/product/{id} response goes through json.dumps."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COALESCE(AVG(rating), 0) as avg_r, COUNT(*) as cnt FROM reviews WHERE product_id = $1",
            product_id
        )
        return round(float(row["avg_r"]), 1), int(row["cnt"])


async def delete_review(review_id: int) -> bool:
    """Admin moderation (owner request 2026-07-30, website reviews). Returns
    False if the review was already gone."""
    async with pool.acquire() as conn:
        result = await conn.execute("DELETE FROM reviews WHERE id = $1", review_id)
        return result != "DELETE 0"


async def get_user_review(user_id: int, product_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM reviews WHERE user_id = $1 AND product_id = $2", user_id, product_id
        )
        return dict(row) if row else None


async def has_user_reviewed(user_id: int, product_id: int) -> bool:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM reviews WHERE user_id = $1 AND product_id = $2",
            user_id, product_id
        )
        return row is not None


async def has_user_purchased(user_id: int, product_id: int) -> bool:
    """Check if user has a delivered order containing this product"""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT items FROM orders WHERE user_id = $1 AND status = 'delivered'",
            user_id
        )
        for row in rows:
            items = json.loads(row["items"]) if isinstance(row["items"], str) else row["items"]
            for item in items:
                if item.get("product_id") == product_id:
                    return True
        return False


# ===== DELIVERY ZONES =====

async def get_delivery_zones(active_only: bool = True) -> list[dict]:
    async with pool.acquire() as conn:
        query = "SELECT * FROM delivery_zones"
        if active_only:
            query += " WHERE is_active = 1"
        query += " ORDER BY price ASC"
        rows = await conn.fetch(query)
        return [dict(r) for r in rows]


async def get_delivery_zone(zone_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM delivery_zones WHERE id = $1", zone_id)
        return dict(row) if row else None


async def update_delivery_zone(zone_id: int, **kwargs):
    allowed_columns = {"city_name_uz", "city_name_ru", "price", "min_free_delivery", "estimated_days", "is_active"}
    async with pool.acquire() as conn:
        for key, value in kwargs.items():
            if key not in allowed_columns:
                raise ValueError(f"Invalid column for delivery_zones: {key}")
            await conn.execute(f"UPDATE delivery_zones SET {key} = $1 WHERE id = $2", value, zone_id)


async def add_delivery_zone(city_uz: str, city_ru: str, price: float, min_free: float = 0, days: str = "2-3") -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO delivery_zones (city_name_uz, city_name_ru, price, min_free_delivery, estimated_days)
               VALUES ($1, $2, $3, $4, $5) RETURNING id""",
            city_uz, city_ru, price, min_free, days
        )


# ===== ADMIN =====

async def get_all_users(page: int = 0, per_page: int = 20) -> tuple[list[dict], int]:
    async with pool.acquire() as conn:
        total = await conn.fetchval("SELECT COUNT(*) FROM users")
        rows = await conn.fetch(
            "SELECT * FROM users ORDER BY created_at DESC LIMIT $1 OFFSET $2",
            per_page, page * per_page
        )
        return [dict(r) for r in rows], total


async def get_order_counts_by_status() -> dict[str, int]:
    """Return a {status: count} map for all orders. Used to badge the
    admin filter menu so the operator can see workload at a glance
    without having to open each filter."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT status, COUNT(*) AS n FROM orders GROUP BY status"
        )
        counts = {r["status"]: int(r["n"]) for r in rows}
        counts["all"] = sum(counts.values())
        return counts


async def get_all_orders(page: int = 0, per_page: int = 20, status: str = None) -> tuple[list[dict], int]:
    async with pool.acquire() as conn:
        if status:
            total = await conn.fetchval("SELECT COUNT(*) FROM orders WHERE status = $1", status)
            rows = await conn.fetch(
                "SELECT * FROM orders WHERE status = $1 ORDER BY created_at DESC LIMIT $2 OFFSET $3",
                status, per_page, page * per_page
            )
        else:
            total = await conn.fetchval("SELECT COUNT(*) FROM orders")
            rows = await conn.fetch(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT $1 OFFSET $2",
                per_page, page * per_page
            )
        return [dict(r) for r in rows], total


# Statuses the courier Kanban board (2026-09-18) shows as live work, in
# pipeline order. Finished orders are on the board too, but bounded — see
# get_courier_board_orders.
COURIER_BOARD_STATUSES = ("pending", "confirmed", "preparing", "ready", "shipped")
COURIER_DONE_STATUSES = ("delivered", "cancelled")


async def get_open_order_ids() -> list[int]:
    """Every order not yet delivered or cancelled — the courier board's live
    columns — oldest first, without the 🧪 test orders (sinov_buyurtma)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id FROM orders WHERE status = ANY($1::text[])
                 AND COALESCE(source, '') <> 'test' ORDER BY id""",
            list(COURIER_BOARD_STATUSES))
    return [r["id"] for r in rows]


async def get_courier_board_orders(delivered_hours: int = 24, scope: str = "active",
                                   done_limit: int = 400, order_id: int | None = None) -> list[dict]:
    """Every order the courier board needs, in one query.

    Live orders are always returned in full — the board must never hide work
    in progress. What changes with `scope` is how much finished history rides
    along:

      "active" — only orders delivered in the last `delivered_hours`, so the
                 last column shows today's work rather than the whole archive.
      "all"    — the most recent `done_limit` delivered *and* cancelled
                 orders, for the admin who wants to look further back.

    Joins the buyer for the username/full_name a contact link needs, and the
    courier for the name shown on a claimed card.
    """
    live = list(COURIER_BOARD_STATUSES)
    if scope == "all":
        done_clause = """SELECT id FROM orders WHERE status = ANY($2::text[])
                         ORDER BY COALESCE(delivered_at, created_at) DESC LIMIT $3"""
        args = (live, list(COURIER_DONE_STATUSES), int(done_limit))
    else:
        done_clause = """SELECT id FROM orders WHERE status = ANY($2::text[])
                         AND COALESCE(delivered_at, created_at)
                             >= CURRENT_TIMESTAMP - ($3 || ' hours')::interval"""
        args = (live, ["delivered"], str(int(delivered_hours)))
    picked = f"""SELECT id FROM orders WHERE status = ANY($1::text[])
                    UNION
                    ({done_clause})"""
    if order_id is not None:
        # One order, any status — the board's 🔎 search for an order off the board.
        picked, args = "SELECT id FROM orders WHERE id = $1", (int(order_id),)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""WITH picked AS (
                    {picked}
                )
                SELECT o.*,
                       u.username     AS buyer_username,
                       u.full_name    AS buyer_full_name,
                       u.language     AS buyer_language,
                       c.full_name    AS courier_name,
                       c.username     AS courier_username,
                       h.hist_nth, h.hist_delivered, h.hist_cancelled
                FROM orders o
                JOIN picked p ON p.id = o.id
                LEFT JOIN users u ON u.user_id = o.user_id
                LEFT JOIN users c ON c.user_id = o.courier_id
                -- "🔁 2-buyurtmasi (oldingi 1 tasi yetkazilgan)" on every card,
                -- the get_order_history_position rule in one pass. Manual/B2B
                -- rows carry the admin's user_id, so they get no history.
                LEFT JOIN LATERAL (
                    SELECT COUNT(*) FILTER (WHERE x.status <> 'cancelled' AND x.id <= o.id) AS hist_nth,
                           COUNT(*) FILTER (WHERE x.status = 'delivered' AND x.id < o.id)  AS hist_delivered,
                           COUNT(*) FILTER (WHERE x.status = 'cancelled' AND x.id < o.id)  AS hist_cancelled
                      FROM orders x
                     WHERE x.user_id = o.user_id
                       AND COALESCE(x.source, 'bot') NOT IN ('manual', 'b2b')
                ) h ON COALESCE(o.source, 'bot') NOT IN ('manual', 'b2b')
                ORDER BY o.created_at ASC""",
            *args,
        )
        return [dict(r) for r in rows]


async def get_all_products(page: int = 0, per_page: int = 20) -> tuple[list[dict], int]:
    async with pool.acquire() as conn:
        total = await conn.fetchval("SELECT COUNT(*) FROM products WHERE is_active = 1")
        rows = await conn.fetch(
            """SELECT p.*, u.full_name as seller_name
               FROM products p JOIN users u ON p.seller_id = u.user_id
               WHERE p.is_active = 1
               ORDER BY p.created_at DESC LIMIT $1 OFFSET $2""",
            per_page, page * per_page
        )
        return [dict(r) for r in rows], total


# Which orders count as money, and on which day (owner, 2026-09-25: "yangi
# savdo qo'shilishi bilan uni kunlik va umumiy statistikaga shu zahoti
# qo'shgin"). A sale belongs to the day it was MADE, and every order that was
# not cancelled is a sale.
#
# The 20:00 report for 24.09 read "5 ta sotuv · 561 000 so'm" on a day that
# took more than a million, because the two halves of that line came from two
# different sets of orders: the count from orders created that day, the money
# from orders *delivered* that day. Anything still waiting for a courier —
# which, in the evening, is most of what was sold since lunch — showed up as a
# sale with no money behind it.
#
# The delivered-only basis was introduced on 2026-09-17 to fix the opposite
# complaint ("bugungi foyda" was ~0, because only orders both placed and
# delivered today counted while the whole day's expenses were subtracted). It
# moved the lag rather than removing it. Counting the order itself removes it
# in both directions, and it is self-correcting: an order that falls through
# gets cancelled and leaves the totals again on its own.
SALE_SQL = "status <> 'cancelled'"


def sale_sql(alias: str = "") -> str:
    """SALE_SQL for a query that aliases the orders table (`o.status <> ...`).

    Money that is actually PAID OUT on the strength of an order — blogger
    cashback, gift/bonus/courier expenses, Keto coins — deliberately does not
    use this: those wait for `status = 'delivered'`, because an order that
    never arrives must not cost the shop anything. The same goes for the
    retention nudges, which have nothing to offer a buyer whose first parcel
    is still on its way. This rule is for the figures the shop READS.
    """
    return f"{alias}.{SALE_SQL}" if alias else SALE_SQL


def _period_start(period: str):
    """Translate a period label into a UTC-naive cutoff datetime, or None for all-time.

    created_at columns are naive UTC, but "today" must mean the local
    (Asia/Tashkent, DISPLAY_TZ_OFFSET_HOURS) calendar day — not the UTC one.
    Flooring in UTC directly would, for the first DISPLAY_TZ_OFFSET_HOURS
    hours of each local day, count almost all of the previous local day too.
    """
    from datetime import datetime, timedelta, timezone
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    if period == "today":
        now_local = now_utc + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
        local_midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        return local_midnight - timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
    if period == "7d":
        return now_utc - timedelta(days=7)
    if period == "30d":
        return now_utc - timedelta(days=30)
    return None  # all-time



def _period_range(period: str | dict):
    from datetime import datetime, timedelta, timezone
    if isinstance(period, dict) and "start_utc" in period:
        # An exact naive-UTC window (previous_period's comparison windows).
        return period["start_utc"], period.get("end_utc")
    if isinstance(period, dict):
        try:
            start = datetime.fromisoformat(period["start"])
            end = datetime.fromisoformat(period["end"]) + timedelta(days=1) - timedelta(microseconds=1)
            # user provides local time, convert to naive UTC for DB
            start = start - timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
            end = end - timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
            return start, end
        except Exception:
            pass
    return _period_start(period), None


def previous_period(period: str | dict, now_utc=None) -> dict | None:
    """The window just before `period`, of the same length — what the
    dashboard's ▲/▼ compares against (2026-10-24). "today" is compared with
    yesterday up to the same hour, not with all of yesterday, or every
    morning would read as a collapse. All-time has nothing before it."""
    from datetime import datetime, timedelta, timezone
    now = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    if period == "today":
        start = _period_start("today")
        if now_utc is not None:
            local = now + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
            start = local.replace(hour=0, minute=0, second=0, microsecond=0) \
                - timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
        return {"start_utc": start - timedelta(days=1), "end_utc": now - timedelta(days=1)}
    if period in ("7d", "30d"):
        days = 7 if period == "7d" else 30
        return {"start_utc": now - timedelta(days=2 * days), "end_utc": now - timedelta(days=days)}
    if isinstance(period, dict) and "start" in period:
        start, end = _period_range(period)
        if start is None or end is None or end <= start:
            return None
        length = end - start + timedelta(microseconds=1)
        return {"start_utc": start - length, "end_utc": start - timedelta(microseconds=1)}
    return None


def _window_days(start, end, now_utc=None) -> float:
    """How many days a window covers, for per-day rates; never below one."""
    from datetime import datetime, timezone
    now = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    return max(1.0, ((end or now) - start).total_seconds() / 86400) if start else 1.0


async def get_product_sales(period: str | dict = "30d") -> dict:
    """Every product and set sold in the window — the full table behind the
    dashboard's «📦 Mahsulot savdosi» card and its Excel file (owner,
    2026-10-24: "oxirgi 15 kun ichida sotilgan barcha mahsulotlar soni va
    narxi kerak ro'yxat").

    The same orders as «Buyurtma qiymati» and the ABC card: SALE_SQL on
    created_at, so the table and the KPI above it describe one set of
    orders. Wholesale is in the totals and shown in its own columns. Gift and
    aksiya bonus lines were never sold: their quantity is counted apart (so
    stock movement still adds up) and they carry no money. Cost follows
    line_cost, the one costing rule every profit figure uses; a product with
    no cost_price is flagged, because its profit is then overstated.

    `per_day` / `days_left` say how fast a product leaves the shelf and how
    long the current stock lasts at that pace — sets have no stock of their
    own, so they get neither.
    """
    start_time, end_time = _period_range(period)
    conds, args = [SALE_SQL], []
    if start_time:
        args.append(start_time)
        conds.append(f"created_at >= ${len(args)}")
    if end_time:
        args.append(end_time)
        conds.append(f"created_at <= ${len(args)}")

    async with pool.acquire() as conn:
        orders = await conn.fetch(
            f"SELECT id, source, created_at, items, total, keto_redeemed, delivery_method "
            f"FROM orders WHERE {' AND '.join(conds)}", *args)
        products = {r["id"]: dict(r) for r in await conn.fetch(
            "SELECT id, name, unit, quantity, cost_price, category, is_active FROM products")}
        sets = {r["id"]: dict(r) for r in await conn.fetch("SELECT id, name FROM product_sets")}
    set_costs = await get_set_costs()
    cost_map = {pid: p.get("cost_price") or 0 for pid, p in products.items()}

    rows: dict[tuple, dict] = {}
    postage_orders = []
    first_at = None
    for o in orders:
        first_at = o["created_at"] if first_at is None or o["created_at"] < first_at else first_at
        raw = o["items"]
        try:
            items = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except Exception:
            continue
        # Read the charge frozen in the order, never today's postal tariff.
        # One parcel may contain several products, so keep its charge once,
        # separately from goods revenue. Missing/broken items cannot establish
        # how much of an order total was postage.
        if (o.get("delivery_method") in ("uzpost", "bts", "emu")
                and isinstance(items, list) and items
                and all(isinstance(it, dict) for it in items)):
            try:
                if not all(math.isfinite(float(it["price"]))
                           and math.isfinite(float(it["quantity"])) for it in items):
                    raise ValueError("Cannot establish the order's goods subtotal")
                fee = max(0, int(round(float(o.get("total") or 0)
                                      + float(o.get("keto_redeemed") or 0)
                                      - order_goods_total(items))))
            except (KeyError, TypeError, ValueError, OverflowError):
                fee = 0
            if fee:
                postage_orders.append({"id": o["id"], "created_at": o["created_at"],
                                       "method": o["delivery_method"], "fee": fee})
        b2b = o["source"] == "b2b"
        for it in items or []:
            if not isinstance(it, dict):
                continue
            if it.get("is_set"):
                key_id = _line_set_id(it)
                key = ("set", key_id)
                name = (sets.get(key_id) or {}).get("name") or it.get("name") or "—"
                unit, stock, category = it.get("unit") or "", None, "set"
            else:
                key_id = _line_product_id(it)
                if key_id is None:
                    continue
                key = ("product", key_id)
                p = products.get(key_id) or {}
                name = p.get("name") or it.get("name") or "—"
                unit = p.get("unit") or it.get("unit") or ""
                stock = p.get("quantity")
                category = p.get("category") or ""
            row = rows.setdefault(key, {
                "kind": key[0], "id": key_id, "name": name, "unit": unit,
                "category": category, "stock": stock,
                "qty": 0.0, "gift_qty": 0.0, "revenue": 0.0, "cost": 0.0,
                "b2b_qty": 0.0, "b2b_revenue": 0.0, "orders": set(), "cost_known": True,
            })
            try:
                qty = float(it.get("quantity") or 0)
                price = float(it.get("price") or 0)
            except (TypeError, ValueError):
                continue
            row["orders"].add(o["id"])
            if it.get("is_gift") or it.get("is_bonus"):
                row["gift_qty"] += float(it.get("stock_quantity") or qty) if it.get("is_bonus") else qty
                row["cost"] += line_cost(it, cost_map, set_costs)[0]
                continue
            revenue = qty * price
            cost, known = line_cost(it, cost_map, set_costs)
            row["qty"] += qty
            row["revenue"] += revenue
            row["cost"] += cost
            if not known and revenue > 0:
                row["cost_known"] = False
            if b2b:
                row["b2b_qty"] += qty
                row["b2b_revenue"] += revenue

    days = _window_days(start_time or first_at, end_time)
    out = []
    for row in rows.values():
        row["orders"] = len(row["orders"])
        row["profit"] = row["revenue"] - row["cost"]
        row["margin_pct"] = round(row["profit"] * 100.0 / row["revenue"], 1) if row["revenue"] else None
        moved = row["qty"] + row["gift_qty"]
        if row["kind"] == "product" and moved > 0:
            row["per_day"] = round(moved / days, 2)
            stock = float(row["stock"] or 0)
            row["days_left"] = round(stock / row["per_day"], 1) if row["per_day"] else None
        else:
            row["per_day"] = None
            row["days_left"] = None
        for k in ("qty", "gift_qty", "b2b_qty"):
            row[k] = round(row[k], 3)
        for k in ("revenue", "cost", "profit", "b2b_revenue"):
            row[k] = int(round(row[k]))
        out.append(row)
    out.sort(key=lambda r: (-r["revenue"], -r["qty"], r["name"]))
    totals = {
        "revenue": sum(r["revenue"] for r in out),
        "cost": sum(r["cost"] for r in out),
        "profit": sum(r["profit"] for r in out),
        "b2b_revenue": sum(r["b2b_revenue"] for r in out),
        "orders": len(orders),
        "products": len(out),
        "days": round(days, 1),
    }
    totals["margin_pct"] = round(totals["profit"] * 100.0 / totals["revenue"], 1) if totals["revenue"] else None
    postage_orders.sort(key=lambda o: (o["created_at"], o["id"]))
    return {"rows": out, "totals": totals, "postage_orders": postage_orders}


async def get_daily_sales(period: str | dict = "30d", max_days: int = 90) -> list[dict]:
    """Orders and their value per Tashkent day — the dashboard's daily chart.

    Same orders as «Buyurtma qiymati» (SALE_SQL on created_at), so the bars
    add up to the KPI above them. A window shorter than a week ("today")
    shows the last 7 days for context, and all-time shows the last
    `max_days`. Days without a sale are there with zeros, or the chart would
    close up the gaps and hide them.
    """
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    shift = timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
    start_time, end_time = _period_range(period)
    end = end_time or now
    if start_time is None or (end - start_time).days > max_days:
        start_time = end - timedelta(days=max_days)
    if (end - start_time).days < 7:
        start_time = end - timedelta(days=7)
    first_day = (start_time + shift).date()
    last_day = (end + shift).date()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT (created_at + make_interval(hours => $3))::date AS day,
                       COUNT(*) AS orders, COALESCE(SUM(total), 0) AS value
                  FROM orders
                 WHERE {SALE_SQL} AND created_at >= $1 AND created_at <= $2
                 GROUP BY 1""",
            start_time, end, DISPLAY_TZ_OFFSET_HOURS)
    by_day = {r["day"]: r for r in rows}
    out, day = [], first_day
    while day <= last_day:
        r = by_day.get(day)
        out.append({"date": day.isoformat(), "orders": int(r["orders"]) if r else 0,
                    "value": int(r["value"] or 0) if r else 0})
        day += timedelta(days=1)
    return out


async def get_weekly_sales() -> dict:
    """Every Tashkent week (Monday start) from the first sale to now — the
    history the «🔮 Prognoz» tab forecasts from (owner, 2026-12-06).

    Same orders as «Buyurtma qiymati» (SALE_SQL on created_at), minus
    source='test'. B2B and the internal accounts' own (non-manual, non-B2B)
    orders are split out so the page can leave them out; manual and B2B
    orders carry the admin's user_id, so they never count as internal.
    Weeks without a sale are there with zeros. The current week is still
    open and marked so: the model does not learn from a half week.
    """
    from datetime import datetime, timedelta, timezone
    now_local = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT date_trunc('week', created_at + make_interval(hours => $1))::date AS week,
                       COUNT(*) AS orders, COALESCE(SUM(total), 0) AS value,
                       COALESCE(SUM(total) FILTER (WHERE source = 'b2b'), 0) AS b2b_value,
                       COUNT(*) FILTER (WHERE source = 'b2b') AS b2b_orders,
                       COALESCE(SUM(total) FILTER (
                           WHERE COALESCE(source, '') NOT IN ('manual', 'b2b')
                             AND user_id = ANY($2::bigint[])), 0) AS internal_value
                  FROM orders
                 WHERE {SALE_SQL} AND COALESCE(source, '') <> 'test'
                 GROUP BY 1 ORDER BY 1""",
            DISPLAY_TZ_OFFSET_HOURS, list(LEADERBOARD_EXCLUDED_USER_IDS))
        drivers = await _weekly_drivers(conn)
    this_week = (now_local - timedelta(days=now_local.weekday())).date()
    by_week = {r["week"]: r for r in rows}
    out = []
    if by_week:
        week = min(by_week)
        while week <= this_week:
            r = by_week.get(week)
            out.append({
                "week": week.isoformat(),
                "orders": int(r["orders"]) if r else 0,
                "value": int(r["value"] or 0) if r else 0,
                "b2b_value": int(r["b2b_value"] or 0) if r else 0,
                "b2b_orders": int(r["b2b_orders"]) if r else 0,
                "internal_value": int(r["internal_value"] or 0) if r else 0,
                "partial": week == this_week,
                **{k: v.get(week, 0) for k, v in drivers.items()},
            })
            week += timedelta(days=7)
    product_rev: dict = {}
    if out:
        # Tizimning o'zidan: chegirma/sovg'a ulushi, tovar tugashi, Meta reklama (forecast_data.py).
        try:
            import forecast_data
            async with pool.acquire() as conn:
                extra = await forecast_data.weekly_extras(conn, min(by_week), this_week)
            product_rev = extra["product_share"]
            for w in out:
                w.update(extra["weeks"].get(datetime.fromisoformat(w["week"]).date(), {}))
        except Exception:
            import logging
            logging.getLogger(__name__).warning("forecast extras failed", exc_info=True)
    return {"weeks": out, "today": now_local.date().isoformat(),
            "days_into_week": now_local.weekday() + 1, "product_rev": product_rev}


# Words that mark a «Chiqimlar» row as advertising — in the row's own name or
# its category's (categories are typed by hand, so several spellings).
AD_SPEND_PATTERNS = ["%reklam%", "%реклам%", "%target%", "%таргет%", "%bloger%", "%блогер%",
                     "%instagram%", "%инстаграм%", "%facebook%", "%smm%"]


async def _weekly_drivers(conn) -> dict[str, dict]:
    """What the shop itself did each Tashkent week — the «🔮 Prognoz» model
    tries each as a regressor and keeps it only when the backtest improves
    (prognoz.js). new_users: users who joined; blogger_users / ad_users: of
    them, via a blogger's or a Facebook/Instagram ad link; ad_spend: so'm in
    «Chiqimlar» rows whose name or category reads as advertising. Read-only."""
    week = "date_trunc('week', {col} + make_interval(hours => $1))::date"
    queries = {
        "new_users": f"SELECT {week.format(col='created_at')} AS w, COUNT(*) AS n FROM users "
                     "WHERE created_at IS NOT NULL GROUP BY 1",
        "blogger_users": f"SELECT {week.format(col='created_at')} AS w, COUNT(*) AS n FROM blogger_referrals GROUP BY 1",
        "ad_users": f"SELECT {week.format(col='created_at')} AS w, COUNT(*) AS n FROM ad_referrals GROUP BY 1",
        "ad_spend": f"""SELECT {week.format(col='e.created_at')} AS w, COALESCE(SUM(e.amount), 0) AS n
                          FROM expenses e LEFT JOIN expense_categories c ON c.id = e.category_id
                         WHERE e.name ILIKE ANY($2::text[]) OR c.name ILIKE ANY($2::text[])
                         GROUP BY 1""",
    }
    out: dict[str, dict] = {}
    for key, sql in queries.items():
        args = [DISPLAY_TZ_OFFSET_HOURS] + ([AD_SPEND_PATTERNS] if "$2" in sql else [])
        try:
            rows = await conn.fetch(sql, *args)
        except Exception:
            # A missing table on an old database must not take the forecast down.
            import logging
            logging.getLogger(__name__).warning("weekly driver %s unavailable", key, exc_info=True)
            rows = []
        out[key] = {r["w"]: int(r["n"] or 0) for r in rows}
    return out


async def get_orders_by_region(period: str | dict = "all", top_products: int = 3) -> list[dict]:
    """Orders broken down by Uzbek region, busiest first.

    The region isn't a column — buyers either type an address or drop a
    Telegram pin — so it is derived per order (regions.region_of) and the
    grouping happens in Python. That is affordable because the work is a
    single pass over one window of orders, and it means no migration and no
    backfill: every order the shop has ever taken is classified the same way,
    old ones included.

    Each row also carries that region's own bestsellers, which is the part
    that actually changes what the shop does — Andijon ordering flour while
    Toshkent orders sweetener is a stocking decision, not a trivia fact.

    Cancelled orders are excluded: they are not demand, and counting them
    would flatter a region that mostly changes its mind.
    """
    import regions as _regions

    start_time, end_time = _period_range(period)
    conds = ["status <> 'cancelled'"]
    args = []
    if start_time:
        conds.append(f"created_at >= ${len(args) + 1}")
        args.append(start_time)
    if end_time:
        conds.append(f"created_at <= ${len(args) + 1}")
        args.append(end_time)
    where = " WHERE " + " AND ".join(conds)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT id, user_id, address, latitude, longitude, items, total,
                       status, delivery_method, created_at
                  FROM orders{where}""",
            *args,
        )

    buckets: dict[str, dict] = {}
    for r in rows:
        order = dict(r)
        key = _regions.region_of(order)
        b = buckets.setdefault(key, {
            "key": key,
            "name_uz": _regions.region_name(key, "uz"),
            "name_ru": _regions.region_name(key, "ru"),
            "orders": 0, "revenue": 0.0, "delivered": 0,
            "buyers": set(), "_qty": {}, "_rev": {},
        })
        b["orders"] += 1
        b["revenue"] += float(order.get("total") or 0)
        if order.get("status") == "delivered":
            b["delivered"] += 1
        if order.get("user_id"):
            b["buyers"].add(order["user_id"])

        raw = order.get("items")
        try:
            items = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except (ValueError, TypeError):
            continue
        for it in items:
            if not isinstance(it, dict) or it.get("is_gift"):
                continue
            name = (it.get("name") or "").strip()
            if not name:
                continue
            try:
                qty = float(it.get("quantity") or 0)
                line = float(it.get("price") or 0) * qty
            except (TypeError, ValueError):
                continue
            b["_qty"][name] = b["_qty"].get(name, 0.0) + qty
            b["_rev"][name] = b["_rev"].get(name, 0.0) + line

    result = []
    for b in buckets.values():
        top = sorted(b["_qty"].items(), key=lambda kv: kv[1], reverse=True)[:top_products]
        result.append({
            "key": b["key"], "name_uz": b["name_uz"], "name_ru": b["name_ru"],
            "orders": b["orders"],
            "delivered": b["delivered"],
            "revenue": round(b["revenue"]),
            "buyers": len(b["buyers"]),
            "avg_check": round(b["revenue"] / b["orders"]) if b["orders"] else 0,
            "top_products": [
                {"name": n, "quantity": round(q, 2), "revenue": round(b["_rev"].get(n, 0))}
                for n, q in top
            ],
        })
    # Busiest first; "Aniqlanmagan" last regardless of size, because it is a
    # data-quality bucket rather than a place anyone can act on.
    result.sort(key=lambda r: (r["key"] == _regions.UNKNOWN_KEY, -r["orders"]))
    return result


async def get_admin_stats(period: str | dict = "all") -> dict:
    """KPI snapshot for one time window.

    Read by the bot's Statistika screen (an admin waiting on it), the admin
    website's Dashboard, and the Maqsadlar scheduler twice every half hour —
    so it is worth it not being slow. It reads catalogue/status counters,
    booked order aggregates, delivered aggregates, expenses, and delivered
    line items separately so each time basis stays explicit.

    New-order count/value follow created_at and exclude cancellations.
    Delivered revenue and COGS follow delivered_at. Net profit is the latter
    less expenses booked in the selected period. This keeps the daily sales
    goal actionable while making revenue/profit describe completed sales.
    All database reads run in one repeatable-read, read-only transaction so a
    delivery or cost edit cannot land between the revenue and COGS queries.

    Deliberately not one query: mixing unrelated tables into a single
    statement makes the plan worse, not better, and these scopes stay readable.
    """
    start_time, end_time = _period_range(period)

    # Same window expressed for the three tables it is applied to. asyncpg
    # placeholders are positional, so each statement gets its own args list.
    conds, args = [], []
    if start_time:
        conds.append(f"created_at >= ${len(args) + 1}")
        args.append(start_time)
    if end_time:
        conds.append(f"created_at <= ${len(args) + 1}")
        args.append(end_time)
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    order_where = (" AND " + " AND ".join(conds)) if conds else ""
    delivered_conds, delivered_args = [], []
    if start_time:
        delivered_conds.append(f"delivered_at >= ${len(delivered_args) + 1}")
        delivered_args.append(start_time)
    if end_time:
        delivered_conds.append(f"delivered_at <= ${len(delivered_args) + 1}")
        delivered_args.append(end_time)
    delivered_where = (" AND " + " AND ".join(delivered_conds)) if delivered_conds else ""

    async with pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            catalog = await conn.fetchrow("""
                SELECT (SELECT COUNT(*) FROM users)   AS users_total,
                       (SELECT COUNT(*) FROM reviews) AS reviews_total,
                       (SELECT COUNT(*) FROM products WHERE is_active = 1) AS products_active,
                       (SELECT COUNT(*) FROM products WHERE is_active = 1 AND quantity > 0)
                           AS products_in_stock
            """)

            orders_row = await conn.fetchrow(f"""
                SELECT COUNT(*)                                            AS total,
                       COUNT(*) FILTER (WHERE status = 'pending')          AS pending,
                       COUNT(*) FILTER (WHERE status = 'confirmed')        AS confirmed,
                       COUNT(*) FILTER (WHERE status = 'delivered')        AS delivered,
                       COUNT(*) FILTER (WHERE status = 'cancelled')        AS cancelled
                  FROM orders{where}
            """, *args)

            # Booked orders answer how many new orders arrived and their order
            # value. Delivery revenue is a separate clock used for profit.
            booked_row = await conn.fetchrow(f"""
                SELECT COUNT(*) AS sold,
                       COALESCE(SUM(total), 0) AS booked_value,
                       COALESCE(SUM(COALESCE(keto_redeemed, 0)), 0) AS keto_discount
                  FROM orders WHERE {SALE_SQL}{order_where}
            """, *args)
            delivered_row = await conn.fetchrow(f"""
                SELECT COUNT(*) AS delivered,
                       COALESCE(SUM(total), 0) AS revenue,
                       COALESCE(SUM(total) FILTER (WHERE source = 'b2b'), 0) AS b2b_revenue,
                       COUNT(*) FILTER (WHERE source = 'b2b') AS b2b_orders,
                       COALESCE(SUM(COALESCE(keto_redeemed, 0)), 0) AS keto_discount
                  FROM orders WHERE status = 'delivered'{delivered_where}
            """, *delivered_args)

            if where:
                window = await conn.fetchrow(f"""
                    SELECT (SELECT COUNT(*) FROM users{where})    AS users_new,
                           (SELECT COUNT(*) FROM reviews{where})  AS reviews_new,
                           (SELECT COALESCE(SUM(amount), 0) FROM expenses{where})
                               AS expenses
                """, *args)
                users_new = int(window["users_new"])
                reviews_new = int(window["reviews_new"])
                expenses_total = int(window["expenses"] or 0)
            else:
                users_new = int(catalog["users_total"])
                reviews_new = int(catalog["reviews_total"])
                expenses_total = int(
                    await conn.fetchval("SELECT COALESCE(SUM(amount), 0) FROM expenses") or 0
                )

            # Cost of goods. The item lines live as JSON text inside orders.items,
            # so this stays in Python: a malformed row must be skipped, not blow up
            # a dashboard, and casting text to jsonb in SQL cannot be made to skip.
            delivered_orders_where = (f" WHERE status = 'delivered'{delivered_where}")
            orders_rows = await conn.fetch(
                f"SELECT items FROM orders{delivered_orders_where}", *delivered_args
            )
            cost_map = {
                row["id"]: row["cost_price"] or 0
                for row in await conn.fetch("SELECT id, cost_price FROM products")
            }
            set_costs = {
                row["set_id"]: float(row["cost"])
                for row in await conn.fetch(
                    """SELECT i.set_id,
                              COALESCE(SUM(COALESCE(p.cost_price, 0) * i.quantity), 0) AS cost
                         FROM product_set_items i
                         JOIN products p ON p.id = i.product_id
                        GROUP BY i.set_id"""
                )
            }

    product_cost_total = 0.0
    missing_cost = set()
    for r in orders_rows:
        try:
            for item in json.loads(r["items"] or "[]"):
                cost, known = line_cost(item, cost_map, set_costs)
                product_cost_total += cost
                if not known:
                    missing_cost.add(item.get("name") or "?")
        except Exception:
            # One unreadable order must not cost the whole report.
            continue

    revenue = int(delivered_row["revenue"] or 0)
    booked_value = int(booked_row["booked_value"] or 0)
    orders_sold = int(booked_row["sold"])
    keto_discount = int(delivered_row["keto_discount"] or 0)
    orders_delivered = int(delivered_row["delivered"])
    product_cost_total = int(product_cost_total)
    profit = revenue - expenses_total - product_cost_total
    # Margins (owner request 2026-10-01), both on delivered revenue:
    #   gross — before Chiqimlar: what the goods themselves earn;
    #   net   — after Chiqimlar: the same `profit` as above, as a share.
    gross_profit = revenue - product_cost_total

    def _pct(part: int) -> float | None:
        return round(part * 100.0 / revenue, 1) if revenue else None

    return {
        "period": period if isinstance(period, str) else "custom",
        "users_total": int(catalog["users_total"]),
        "users_new": users_new,
        "products_active": int(catalog["products_active"]),
        "products_in_stock": int(catalog["products_in_stock"]),
        "reviews_total": int(catalog["reviews_total"]),
        "reviews_new": reviews_new,
        "orders_total": int(orders_row["total"]),
        "orders_pending": int(orders_row["pending"]),
        "orders_confirmed": int(orders_row["confirmed"]),
        "orders_delivered": orders_delivered,
        "orders_delivered_created": int(orders_row["delivered"]),
        "orders_cancelled": int(orders_row["cancelled"]),
        # Daily goal/order intake count, scoped by created_at.
        "orders_sold": orders_sold,
        "orders_booked": orders_sold,
        "booked_value": booked_value,
        "delivered_revenue": revenue,
        # Keto spent as a checkout discount. Deliberately NOT an expense: the
        # buyer already paid that much less, so `revenue` is lower by exactly
        # this, and booking it in Chiqimlar as well would subtract the same
        # so'm twice and under-report the month's profit. It is reported on
        # its own line instead, so the owner can see what the coins cost
        # without that cost being counted against the shop a second time.
        "keto_discount": keto_discount,
        "revenue": revenue,
        "aov": int(booked_value / orders_sold) if orders_sold else 0,
        "b2b_revenue": int(delivered_row["b2b_revenue"] or 0),
        "b2b_orders": int(delivered_row["b2b_orders"]),
        "expenses": expenses_total,
        "product_cost": product_cost_total,
        "profit": profit,
        "gross_profit": gross_profit,
        "gross_margin_pct": _pct(gross_profit),
        "net_margin_pct": _pct(profit),
        # Products sold in the window with no cost_price — their cost counts
        # as 0, so profit is overstated by exactly what they really cost.
        "missing_cost_products": sorted(missing_cost),
    }


async def get_delivered_orders_for_period(period: str | dict = "all") -> list[dict]:
    """Order detail behind delivered-sales summaries, using delivered_at.

    Keep the filter identical to get_admin_stats so exports can reconcile to
    their summary without including orders created in the period but delivered
    later. No buyer or address fields are returned.
    """
    start_time, end_time = _period_range(period)
    conds = ["status = 'delivered'"]
    args = []
    if start_time:
        args.append(start_time)
        conds.append(f"delivered_at >= ${len(args)}")
    if end_time:
        args.append(end_time)
        conds.append(f"delivered_at <= ${len(args)}")
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, items, total, source, created_at, delivered_at
                 FROM orders WHERE """ + " AND ".join(conds) + " ORDER BY delivered_at, id",
            *args,
        )
        return [dict(row) for row in rows]


async def get_expenses_for_period(period: str | dict = "all") -> list[dict]:
    """Expense detail behind profit, scoped by when each expense was booked."""
    start_time, end_time = _period_range(period)
    conds, args = [], []
    if start_time:
        args.append(start_time)
        conds.append(f"created_at >= ${len(args)}")
    if end_time:
        args.append(end_time)
        conds.append(f"created_at <= ${len(args)}")
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, name, amount, created_at FROM expenses" + where + " ORDER BY created_at, id",
            *args,
        )
        return [dict(row) for row in rows]

# ===== MAQSADLAR / TARGETS (2026-09-02) =====

_TARGETS_EDITABLE = {"enabled", "daily_orders", "monthly_profit_usd", "usd_rate"}


async def get_targets_state() -> dict:
    """The single settings row, created with the owner's numbers on first read."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM targets_state WHERE id = 1")
        if row is None:
            await conn.execute(
                "INSERT INTO targets_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
            )
            row = await conn.fetchrow("SELECT * FROM targets_state WHERE id = 1")
        return dict(row)


async def set_targets(**fields) -> None:
    sets, values = [], []
    for key, value in fields.items():
        if key in _TARGETS_EDITABLE:
            values.append(value)
            sets.append(f"{key} = ${len(values)}")
    if not sets:
        return
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE targets_state SET {', '.join(sets)} WHERE id = 1", *values)


async def mark_targets_sent(day, slot: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE targets_state SET last_sent_date = $1, last_sent_slot = $2 WHERE id = 1",
            day, int(slot),
        )


async def record_target_day(day, orders: int, daily_target: int, revenue: float,
                            profit: float, month_profit: float,
                            monthly_target_usd: float, usd_rate: float,
                            booked_value: float = 0) -> None:
    """Upsert today's line in the target history. Called on every tick, so the
    row tracks the day as it happens instead of freezing at whatever moment a
    report was generated."""
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO target_days
                   (day, orders, daily_target, revenue, booked_value, profit, month_profit,
                    monthly_target_usd, usd_rate, updated_at)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, CURRENT_TIMESTAMP)
               ON CONFLICT (day) DO UPDATE SET
                   orders = EXCLUDED.orders,
                   daily_target = EXCLUDED.daily_target,
                   revenue = EXCLUDED.revenue,
                   booked_value = EXCLUDED.booked_value,
                   profit = EXCLUDED.profit,
                   month_profit = EXCLUDED.month_profit,
                   monthly_target_usd = EXCLUDED.monthly_target_usd,
                   usd_rate = EXCLUDED.usd_rate,
                   updated_at = CURRENT_TIMESTAMP""",
            day, int(orders), int(daily_target), float(revenue), float(booked_value),
            float(profit), float(month_profit), float(monthly_target_usd), float(usd_rate),
        )


async def record_target_report_snapshot(day, slot: int, snapshot: dict,
                                        message: str) -> bool:
    """Freeze figures and text prepared for a scheduled admin report.

    A later live refresh may change target_days, but an already issued report
    is immutable. Delivery outcome and sent_at are recorded separately after
    the attempt. The primary key makes scheduler retries idempotent.
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO target_report_snapshots (report_date, slot, snapshot, message)
               VALUES ($1, $2, $3::jsonb, $4)
               ON CONFLICT (report_date, slot) DO NOTHING
               RETURNING report_date""",
            day, int(slot), json.dumps(snapshot, ensure_ascii=False, default=str), message,
        )
        return row is not None


async def finish_target_report_snapshot(day, slot: int, attempted: int,
                                        delivered: int) -> None:
    """Record actual delivery outcome without changing the frozen report."""
    status = "sent" if delivered == attempted and delivered else (
        "partial" if delivered else "failed"
    )
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE target_report_snapshots
                  SET status = $3, attempted_count = $4, delivered_count = $5,
                      sent_at = CASE WHEN $5 > 0 THEN CURRENT_TIMESTAMP ELSE NULL END
                WHERE report_date = $1 AND slot = $2""",
            day, int(slot), status, int(attempted), int(delivered),
        )


async def get_target_days(limit: int = 14) -> list[dict]:
    """Most recent days first."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM target_days ORDER BY day DESC LIMIT $1", int(limit)
        )
        return [dict(r) for r in rows]


async def get_target_month_summary(first_day) -> dict:
    """How the current month has gone so far: days recorded, how many hit the
    daily target, and the best day. Read from target_days rather than
    recomputed, so it agrees exactly with what the admins were told."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS days,
                      COALESCE(SUM(orders), 0) AS orders,
                      COUNT(*) FILTER (WHERE orders >= daily_target) AS days_hit,
                      COALESCE(MAX(orders), 0) AS best_day
                 FROM target_days WHERE day >= $1""",
            first_day,
        )
        return dict(row) if row else {"days": 0, "orders": 0, "days_hit": 0, "best_day": 0}


async def add_expense(name: str, amount: float, category_id: int | None = None, kind: str | None = None) -> int:
    """`kind` — an automatic kind entered by hand (EXPENSE_KINDS_MANUAL); it replaces the category."""
    kind = _manual_kind(kind)
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO expenses (name, amount, category_id, kind) VALUES ($1, $2, $3, $4) RETURNING id",
            name, amount, None if kind else category_id, kind
        )


_MANUAL_EXPENSE = ("bonus_order_id IS NULL AND gift_order_id IS NULL AND delivery_order_id IS NULL "
                   "AND auto_key IS NULL")

# Order-linked expenses have no category of their own — their kind is it.
EXPENSE_AUTO_CATEGORIES = (
    ("delivery_order_id", "auto:kuryer", "🚚 Kuryer (avtomatik)"),
    ("gift_order_id", "auto:sovga", "🎁 Sovg'a (avtomatik)"),
    ("bonus_order_id", "auto:aksiya", "🎁 Aksiya bonusi (avtomatik)"),
)
# The same kinds entered by hand (2026-12-02): {kind: name}. In the totals a
# kind is one line, automatic and manual rows together.
EXPENSE_KINDS = {"kuryer": "🚚 Kuryer", "sovga": "🎁 Sovg'a", "aksiya": "🎁 Aksiya bonusi",
                 # Faqat avtomatik (auto_costs.py, auto_key bilan): qo'lda kiritilmaydi — ikki marta hisoblanmasin.
                 "ai": "🤖 Sun'iy intellekt", "target": "📣 Target reklama"}
EXPENSE_KINDS_MANUAL = ("kuryer", "sovga", "aksiya")


def _expense_kind(kind) -> str | None:
    return kind if kind in EXPENSE_KINDS else None


def _manual_kind(kind) -> str | None:
    """Qo'lda kiritiladigan tur — AI/target emas (ular faqat avtomatik, ikki marta hisoblanmasin)."""
    return kind if kind in EXPENSE_KINDS_MANUAL else None


async def book_auto_expense(auto_key: str, kind: str, name: str, amount: float, created_at, update: bool) -> str:
    """Kunlik avtomatik sarf (AI, target). update=True — bor qator summasi/nomi yangilanadi (oxirgi kunlar,
    Meta sarfni kech aniqlaydi); False — faqat yo'q bo'lsa yoziladi. Qaytaradi: 'new' | 'updated' | 'same'."""
    if kind not in EXPENSE_KINDS or kind in EXPENSE_KINDS_MANUAL:
        raise ValueError(kind)
    async with pool.acquire() as conn:
        old = await conn.fetchrow("SELECT id, amount, name FROM expenses WHERE auto_key = $1", auto_key)
        if old is None:
            await conn.execute(
                """INSERT INTO expenses (name, amount, kind, auto_key, created_at) VALUES ($1, $2, $3, $4, $5)
                   ON CONFLICT (auto_key) WHERE auto_key IS NOT NULL DO NOTHING""",
                name, amount, kind, auto_key, created_at)
            return "new"
        if update and (abs(float(old["amount"]) - amount) >= 1 or old["name"] != name):
            await conn.execute("UPDATE expenses SET amount = $2, name = $3 WHERE id = $1", old["id"], amount, name)
            return "updated"
        return "same"


def expense_kind_name(key: str) -> str | None:
    """'auto:kuryer' -> '🚚 Kuryer' (the totals' line for both kinds of row)."""
    return EXPENSE_KINDS.get(key[5:]) if key.startswith("auto:") else None


def expense_category_key(row: dict) -> str:
    """'12' for a chosen category, 'auto:…' for an order-linked expense or the
    same kind entered by hand, 'none' for a manual one without a category."""
    for column, key, _ in EXPENSE_AUTO_CATEGORIES:
        if row.get(column) is not None:
            return key
    if _expense_kind(row.get("kind")):
        return "auto:" + row["kind"]
    return str(row["category_id"]) if row.get("category_id") is not None else "none"


async def update_expense(expense_id: int, name: str, amount: float,
                         category_id: int | None = None, kind: str | None = None) -> bool:
    """Edit only a manual expense, preserving its original booking date."""
    kind = _manual_kind(kind)
    async with pool.acquire() as conn:
        changed = await conn.fetchval(
            f"UPDATE expenses SET name=$2, amount=$3, category_id=$4, kind=$5 WHERE id=$1 AND {_MANUAL_EXPENSE} RETURNING id",
            expense_id, name, amount, None if kind else category_id, kind,
        )
        if changed is not None:
            return True
        if await conn.fetchval("SELECT id FROM expenses WHERE id=$1", expense_id) is not None:
            raise ValueError("Avtomatik chiqim (buyurtma yoki kunlik AI/target sarfi); uni bu yerdan tahrirlab bo'lmaydi")
        return False


async def delete_expense(expense_id: int) -> bool:
    """Order-linked expenses are reconciled by their owning order workflows."""
    async with pool.acquire() as conn:
        changed = await conn.fetchval(
            f"DELETE FROM expenses WHERE id=$1 AND {_MANUAL_EXPENSE} RETURNING id", expense_id,
        )
        if changed is not None:
            return True
        if await conn.fetchval("SELECT id FROM expenses WHERE id=$1", expense_id) is not None:
            raise ValueError("Avtomatik chiqim (buyurtma yoki kunlik AI/target sarfi); uni bu yerdan o'chirib bo'lmaydi")
        return False


async def get_gift_campaign(key: str) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM gift_campaigns WHERE key = $1", key)
        return dict(row) if row else None


async def ensure_gift_campaign(key: str) -> dict:
    """Create the campaign row on first boot; a later boot just reads it."""
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO gift_campaigns (key) VALUES ($1) ON CONFLICT (key) DO NOTHING", key
        )
        row = await conn.fetchrow("SELECT * FROM gift_campaigns WHERE key = $1", key)
        return dict(row)


async def mark_gift_announced(key: str, days: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE gift_campaigns
                  SET announced_at = CURRENT_TIMESTAMP,
                      ends_at = CURRENT_TIMESTAMP + make_interval(days => $2)
                WHERE key = $1 AND announced_at IS NULL""",
            key, days,
        )


async def extend_gift_campaign(key: str, days: int) -> None:
    """Switch an announced campaign (back) on for `days` from now; its
    wrap-up message is owed again at the new end."""
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE gift_campaigns
                  SET ends_at = CURRENT_TIMESTAMP + make_interval(days => $2),
                      ended_notified_at = NULL
                WHERE key = $1 AND announced_at IS NOT NULL""",
            key, days,
        )


async def mark_gift_ended_notified(key: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE gift_campaigns SET ended_notified_at = CURRENT_TIMESTAMP WHERE key = $1", key
        )


async def claim_gift_stock_alert(key: str, day) -> bool:
    """True exactly once per Tashkent day — the out-of-stock admin alert."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE gift_campaigns SET out_of_stock_alerted_on = $2
                WHERE key = $1 AND out_of_stock_alerted_on IS DISTINCT FROM $2
            RETURNING key""",
            key, day,
        )
        return row is not None


async def claim_release_notes(key: str) -> bool:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO release_notes_sent (key) VALUES ($1) ON CONFLICT (key) DO NOTHING RETURNING key",
            key,
        )
        return row is not None


async def release_release_notes(key: str) -> None:
    """Give a claimed one-off send back, so a run that failed halfway can be
    retried instead of being silently marked as done."""
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM release_notes_sent WHERE key = $1", key)


async def get_stock_snapshot() -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, name, COALESCE(quantity, 0) AS quantity, unit, low_stock_threshold
                 FROM products WHERE is_active = 1 ORDER BY id"""
        )
        return [dict(r) for r in rows]


async def get_stock_alert_levels() -> dict[int, str]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT product_id, level FROM stock_alert_levels")
        return {int(r["product_id"]): r["level"] for r in rows}


async def set_stock_alert_levels(levels: dict[int, str]) -> None:
    if not levels:
        return
    async with pool.acquire() as conn:
        await conn.executemany(
            """INSERT INTO stock_alert_levels (product_id, level) VALUES ($1, $2)
               ON CONFLICT (product_id) DO UPDATE
                  SET level = EXCLUDED.level, updated_at = CURRENT_TIMESTAMP""",
            list(levels.items()),
        )


async def add_restock_wait(user_id: int, product_id: int, lang: str, source: str) -> bool:
    """Put the buyer on the product's "tell me when it's back" list.
    False = they are already waiting for it."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO restock_waitlist (user_id, product_id, lang, source)
               VALUES ($1, $2, $3, $4)
               ON CONFLICT (user_id, product_id) WHERE notified_at IS NULL DO NOTHING
               RETURNING id""",
            user_id, product_id, lang, source,
        )
        return row is not None


async def is_waiting_restock(user_id: int, product_id: int) -> bool:
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            """SELECT 1 FROM restock_waitlist
                WHERE user_id = $1 AND product_id = $2 AND notified_at IS NULL""",
            user_id, product_id,
        ))


async def get_restock_due(limit: int = 500) -> list[dict]:
    """Open waits whose product is back on sale — oldest first, product by
    product. Banned buyers are left out (their rows simply stay open).

    "On sale" = something on the shelf that no other buyer's cart holds
    (Savat broni): a product whose last pieces sit in a cart is not back yet,
    and becomes due when that hold runs out (owner, 2026-10-16: "so'ragan
    odamga push borsin siz so'ragan mahsulot qaytdi deb")."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT w.id, w.user_id, w.product_id, w.lang, w.source
                 FROM restock_waitlist w
                 JOIN products p ON p.id = w.product_id
                WHERE w.notified_at IS NULL
                  AND p.is_active = 1
                  AND COALESCE(p.quantity, 0) - COALESCE((
                        SELECT SUM(h.qty) FROM ({_LIVE_HOLDS}) h
                         WHERE h.pid = p.id AND h.user_id <> w.user_id), 0) > 0
                  AND (p.b2b_only IS NOT TRUE)
                  AND NOT EXISTS (SELECT 1 FROM banned_users b WHERE b.user_id = w.user_id)
                ORDER BY w.product_id, w.created_at
                LIMIT $1""",
            limit,
        )
        return [dict(r) for r in rows]


async def claim_restock_notice(wait_id: int) -> bool:
    """Mark one wait as told, before sending — a restart mid-batch can't
    message the same buyer twice. False = another pass already claimed it."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE restock_waitlist SET notified_at = CURRENT_TIMESTAMP
                WHERE id = $1 AND notified_at IS NULL RETURNING id""",
            wait_id,
        )
        return row is not None


async def get_restock_wait_counts() -> dict[int, int]:
    """{product_id: buyers still waiting} — shown next to sold-out products
    in /ombor, so the most-wanted ones get restocked first."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT product_id, COUNT(*) AS n FROM restock_waitlist
                WHERE notified_at IS NULL GROUP BY product_id"""
        )
        return {int(r["product_id"]): int(r["n"]) for r in rows}


async def stock_alerts_initialized() -> bool:
    async with pool.acquire() as conn:
        return bool(await conn.fetchval("SELECT 1 FROM stock_alert_meta WHERE id = 1"))


async def init_stock_alerts() -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO stock_alert_meta (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
        )


async def claim_stock_summary() -> bool:
    """True exactly once — the first-run summary of what's already low/out."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE stock_alert_meta SET summary_pending = FALSE
                WHERE id = 1 AND summary_pending RETURNING id"""
        )
        return row is not None


async def get_product_category_map() -> dict[str, str]:
    """{lower-cased product name: category} for every product, active or not —
    order items only store the name, so that's the join key the personal
    recommendations use to fall back to a product's category."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT name, category FROM products WHERE category IS NOT NULL")
        return {(r["name"] or "").strip().lower(): r["category"] for r in rows}


async def find_products_by_name_fragment(fragment: str) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, name, name_ru, price, unit, photo_id,
                      COALESCE(quantity, 0) AS quantity,
                      COALESCE(cost_price, 0) AS cost_price
                 FROM products
                WHERE is_active = 1 AND name ILIKE $1
                ORDER BY id""",
            f"%{fragment}%",
        )
        return [dict(r) for r in rows]


async def get_unbooked_gift_orders(limit: int = 200) -> list[dict]:
    """Delivered orders that carry a gift line but have no Chiqimlar row yet.
    The LIKE is only a cheap pre-filter; callers parse items to be sure.

    Admin and shop accounts are skipped here rather than at the point the
    gift is offered: the owner wants the gift to LOOK the same from an admin
    account as from a buyer's (2026-09-20), but a test order must not book a
    real giveaway cost. This is the single place where that distinction is
    enforced, so the two can't drift apart.
    """
    internal = list(set(ADMIN_IDS) | set(LEADERBOARD_EXCLUDED_USER_IDS))
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT o.id, o.items, o.delivered_at
                 FROM orders o
                WHERE o.status = 'delivered'
                  AND o.items LIKE '%is_gift%'
                  AND NOT (o.user_id = ANY($1::bigint[]))
                  AND NOT EXISTS (SELECT 1 FROM expenses e WHERE e.gift_order_id = o.id)
                ORDER BY o.id
                LIMIT $2""",
            internal, limit,
        )
        return [dict(r) for r in rows]


async def get_unbooked_bonus_orders(limit: int = 200) -> list[dict]:
    """Delivered orders carrying aksiya bonus lines that are meant to be
    booked in Chiqimlar and have no row yet.

    The `cost_in_expenses` marker is what scopes this to orders placed after
    the switch: bonuses given before it were charged as cost of goods, and
    booking them now would take the same stevia off the profit twice and dump
    months of it onto today's date."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT o.id, o.items, o.delivered_at
                 FROM orders o
                WHERE o.status = 'delivered'
                  AND o.items LIKE '%cost_in_expenses%'
                  AND NOT EXISTS (SELECT 1 FROM expenses e WHERE e.bonus_order_id = o.id)
                ORDER BY o.id
                LIMIT $1""",
            limit,
        )
        return [dict(r) for r in rows]


async def drop_order_expenses(order_id: int) -> int:
    """Unbook the gift / aksiya bonus / courier rows Chiqimlar holds for one
    order, and say how many went. Called whenever an order becomes cancelled.

    The parcel never left, so the shop never paid for any of it: the gift is
    back on the shelf and the courier was never sent. Left behind, those rows
    go on eating the month's profit for goods that were never given away —
    the mirror image of the sale itself, which SALE_SQL already takes back out
    of the revenue the moment the order is cancelled.

    The three sweeps that book them only look at delivered orders and skip an
    order that already has its row, so an order that is cancelled by mistake
    and delivered after all simply gets booked again on the next pass.
    """
    async with pool.acquire() as conn:
        result = await conn.execute(
            """DELETE FROM expenses
                WHERE gift_order_id = $1 OR bonus_order_id = $1
                   OR delivery_order_id = $1""",
            order_id,
        )
    # asyncpg returns "DELETE <n>".
    try:
        return int(str(result).rsplit(" ", 1)[1])
    except (IndexError, ValueError):
        return 0


async def drop_cancelled_order_expenses() -> int:
    """The same unbooking, swept over every cancelled order at once.

    drop_order_expenses runs at the moment of cancellation, which only helps
    from the day it ships. This catches the rows already sitting in Chiqimlar
    against orders cancelled before that, and any cancellation that went
    around the three status helpers (a hand-run SQL fix, say). Cheap enough to
    run on the Maqsadlar tick: it touches nothing unless something is wrong.
    """
    async with pool.acquire() as conn:
        result = await conn.execute(
            """DELETE FROM expenses e
                USING orders o
                WHERE o.status = 'cancelled'
                  AND o.id IN (e.gift_order_id, e.bonus_order_id, e.delivery_order_id)"""
        )
    try:
        return int(str(result).rsplit(" ", 1)[1])
    except (IndexError, ValueError):
        return 0


async def book_bonus_expense(order_id: int, name: str, amount: float) -> bool:
    """Book one order's aksiya bonuses into Chiqimlar. False when already
    booked — the sweep is idempotent and may run every few minutes."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO expenses (name, amount, bonus_order_id) VALUES ($1, $2, $3)
               ON CONFLICT (bonus_order_id) WHERE bonus_order_id IS NOT NULL DO NOTHING
               RETURNING id""",
            name, amount, order_id,
        )
        return row is not None


async def book_gift_expense(order_id: int, name: str, amount: float) -> bool:
    """Book one gift into Chiqimlar. False if this order was already booked."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO expenses (name, amount, gift_order_id) VALUES ($1, $2, $3)
               ON CONFLICT (gift_order_id) WHERE gift_order_id IS NOT NULL DO NOTHING
               RETURNING id""",
            name, amount, order_id,
        )
        return row is not None


async def get_unbooked_delivery_orders(methods: list[str], since, limit: int = 200,
                                       skip_address: str | None = None) -> list[dict]:
    """Delivered orders on one of `methods`, delivered at or after `since`,
    with no courier-fee row yet.

    `since` is what keeps the feature from retroactively re-costing the whole
    archive: an expenses row is stamped with the time it is written, not the
    time of the order, so booking years of past deliveries would dump all of
    it onto today and make one day's profit look catastrophic. Owner's call
    (2026-09-18): only orders delivered from the moment this went live.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT o.id, o.delivery_method, o.delivered_at,
                      o.total, o.keto_redeemed, o.items, o.post_office
                 FROM orders o
                WHERE o.status = 'delivered'
                  AND o.delivery_method = ANY($1::text[])
                  AND COALESCE(o.delivered_at, o.created_at) >= $2
                  AND NOT EXISTS (SELECT 1 FROM expenses e WHERE e.delivery_order_id = o.id)
                  AND o.delivery_joined_with IS NULL     -- birga yetkazilgan: kuryer bitta bordi
                  AND ($4::text IS NULL OR COALESCE(o.address, '') !~* $4)
                ORDER BY o.id
                LIMIT $3""",
            methods, since, limit, skip_address,
        )
        return [dict(r) for r in rows]


async def remove_pickup_courier_expenses(address_re: str) -> list[dict]:
    """Delete the courier-fee rows booked on orders the buyer collected —
    delivery method "pickup", or an address matching `address_re`
    (delivery_costs.PICKUP_ADDRESS_RE). Returns what was removed."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """DELETE FROM expenses e
                 USING orders o
                WHERE e.delivery_order_id = o.id
                  AND (o.delivery_method = 'pickup' OR COALESCE(o.address, '') ~* $1)
            RETURNING e.id, e.amount, o.id AS order_id""",
            address_re,
        )
        return [dict(r) for r in rows]


async def book_delivery_expense(order_id: int, name: str, amount: float) -> bool:
    """Book one courier fee into Chiqimlar. False if already booked."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO expenses (name, amount, delivery_order_id) VALUES ($1, $2, $3)
               ON CONFLICT (delivery_order_id) WHERE delivery_order_id IS NOT NULL DO NOTHING
               RETURNING id""",
            name, amount, order_id,
        )
        return row is not None


async def get_delivery_expense_stats(since=None) -> dict:
    """How many courier fees were booked and what they came to."""
    async with pool.acquire() as conn:
        if since is not None:
            row = await conn.fetchrow(
                "SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM expenses "
                "WHERE delivery_order_id IS NOT NULL AND created_at >= $1", since)
        else:
            row = await conn.fetchrow(
                "SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM expenses "
                "WHERE delivery_order_id IS NOT NULL")
        return {"count": int(row["n"]), "total": float(row["total"])}


async def get_gift_campaign_stats(key: str) -> dict:
    """Orders that received the gift since the campaign started, and what the
    booked giveaways cost so far."""
    async with pool.acquire() as conn:
        camp = await conn.fetchrow("SELECT started_at FROM gift_campaigns WHERE key = $1", key)
        if not camp:
            return {"orders": 0, "delivered": 0, "buyers": 0, "buyers_delivered": 0,
                    "cost": 0.0, "revenue": 0.0}
        # buyers != orders: the gift goes on every order, so one regular
        # customer can have collected several packs by now.
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS orders,
                      COUNT(*) FILTER (WHERE status = 'delivered') AS delivered,
                      COUNT(DISTINCT user_id) AS buyers,
                      COUNT(DISTINCT user_id) FILTER (WHERE status = 'delivered')
                          AS buyers_delivered,
                      COALESCE(SUM(total) FILTER (WHERE status <> 'cancelled'), 0) AS revenue
                 FROM orders
                WHERE created_at >= $1 AND items LIKE '%is_gift%'""",
            camp["started_at"],
        )
        cost = await conn.fetchval(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE gift_order_id IS NOT NULL "
            "AND created_at >= $1",
            camp["started_at"],
        )
        return {"orders": int(row["orders"]), "delivered": int(row["delivered"]),
                "buyers": int(row["buyers"]),
                "buyers_delivered": int(row["buyers_delivered"]),
                "revenue": float(row["revenue"]), "cost": float(cost or 0)}


# ===== Tashlab ketilgan savat (abandoned_cart.py) =====

async def get_idle_carts(min_idle_minutes: int, max_idle_minutes: int) -> list[dict]:
    """Buyers whose cart has been untouched for [min, max] minutes.

    last_touch is the newest updated_at in the cart — any add, +/- or removal
    of a line resets the clock. Rows still NULL (carts that predate the
    feature) are ignored entirely, see the migration note in init_db."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT user_id, MAX(updated_at) AS last_touch
                 FROM cart
                GROUP BY user_id
               HAVING MAX(updated_at) IS NOT NULL
                  AND MAX(updated_at) <= CURRENT_TIMESTAMP - make_interval(mins => $1)
                  AND MAX(updated_at) >= CURRENT_TIMESTAMP - make_interval(mins => $2)""",
            min_idle_minutes, max_idle_minutes,
        )
        return [dict(r) for r in rows]


async def cart_reminder_sent(user_id: int, stage: int, cart_updated_at) -> bool:
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT 1 FROM cart_reminders WHERE user_id = $1 AND stage = $2 AND cart_updated_at = $3",
            user_id, stage, cart_updated_at,
        ))


async def ordered_since(user_id: int, since) -> bool:
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT 1 FROM orders WHERE user_id = $1 AND created_at >= $2 LIMIT 1",
            user_id, since,
        ))


async def record_cart_reminder(user_id: int, stage: int, cart_updated_at, cart_total: float) -> bool:
    """Claim the (user, stage, cart state) slot. False = someone already sent it."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO cart_reminders (user_id, stage, cart_updated_at, cart_total)
               VALUES ($1, $2, $3, $4)
               ON CONFLICT (user_id, stage, cart_updated_at) DO NOTHING
               RETURNING id""",
            user_id, stage, cart_updated_at, cart_total,
        )
        return row is not None


async def attribute_cart_reminder_conversions(window_days: int = 7) -> int:
    """Credit each reminder with the first order its buyer placed after it
    (within window_days). Only the latest reminder before that order gets the
    credit, so a 3h + 24h pair converting once counts as one sale."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            """WITH firsts AS (
                   SELECT r.id AS rid, r.sent_at,
                          (SELECT o.id FROM orders o
                            WHERE o.user_id = r.user_id
                              AND o.created_at >= r.sent_at
                              AND o.created_at <= r.sent_at + make_interval(days => $1)
                              AND o.status <> 'cancelled'
                            ORDER BY o.created_at LIMIT 1) AS oid
                     FROM cart_reminders r
                    WHERE r.converted_order_id IS NULL
                      AND r.sent_at >= CURRENT_TIMESTAMP - make_interval(days => $1)
               ), latest AS (
                   SELECT DISTINCT ON (f.oid) f.rid, f.oid
                     FROM firsts f
                    WHERE f.oid IS NOT NULL
                      AND NOT EXISTS (SELECT 1 FROM cart_reminders x
                                       WHERE x.converted_order_id = f.oid)
                    ORDER BY f.oid, f.sent_at DESC
               )
               UPDATE cart_reminders r
                  SET converted_order_id = l.oid,
                      converted_total = (SELECT total FROM orders WHERE id = l.oid)
                 FROM latest l
                WHERE r.id = l.rid""",
            window_days,
        )
        try:
            return int(result.split()[-1])
        except (ValueError, IndexError):
            return 0


async def get_cart_reminder_stats(days: int) -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS sent,
                      COUNT(*) FILTER (WHERE stage = 1) AS stage1,
                      COUNT(*) FILTER (WHERE stage = 2) AS stage2,
                      COUNT(converted_order_id) AS converted,
                      COALESCE(SUM(cart_total), 0) AS reminded_value,
                      COALESCE(SUM(converted_total), 0) AS converted_value
                 FROM cart_reminders
                WHERE sent_at >= CURRENT_TIMESTAMP - make_interval(days => $1)""",
            days,
        )
        return {k: (float(v) if "value" in k else int(v)) for k, v in dict(row).items()}


_AUTO_COLUMNS = {key: column for column, key, _ in EXPENSE_AUTO_CATEGORIES}


async def get_expenses(limit: int = 50, category: str | None = None) -> list[dict]:
    """Newest first. `category`: a category id, 'none' (manual, no category)
    or an 'auto:…' kind — see expense_category_key."""
    where, args = "", [limit]
    if category == "none":
        where = ("WHERE e.category_id IS NULL AND e.kind IS NULL AND e.bonus_order_id IS NULL "
                 "AND e.gift_order_id IS NULL AND e.delivery_order_id IS NULL")
    elif category in _AUTO_COLUMNS:
        args.append(category[5:])
        where = f"WHERE (e.{_AUTO_COLUMNS[category]} IS NOT NULL OR e.kind = $2)"
    elif category and category.startswith("auto:") and category[5:] in EXPENSE_KINDS:
        args.append(category[5:])
        where = "WHERE e.kind = $2"
    elif category:
        args.append(int(category))
        where = ("WHERE e.category_id = $2 AND e.bonus_order_id IS NULL "
                 "AND e.gift_order_id IS NULL AND e.delivery_order_id IS NULL")
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT e.id, e.name, e.amount, e.created_at, e.bonus_order_id, e.gift_order_id, "
            "e.delivery_order_id, e.category_id, e.kind, e.auto_key, c.name AS category_name "
            "FROM expenses e LEFT JOIN expense_categories c ON c.id = e.category_id "
            f"{where} ORDER BY e.created_at DESC, e.id DESC LIMIT $1", *args)
    out = []
    for r in rows:
        r = dict(r)
        r["editable"] = all(r[key] is None for key in ("bonus_order_id", "gift_order_id", "delivery_order_id",
                                                        "auto_key"))
        r["category_key"] = expense_category_key(r)
        if r.get("auto_key") and _expense_kind(r.get("kind")):
            r["category_name"] = EXPENSE_KINDS[r["kind"]] + " (avtomatik)"
        elif not r["editable"]:
            r["category_name"] = next(label for _, key, label in EXPENSE_AUTO_CATEGORIES
                                      if key == r["category_key"])
        elif _expense_kind(r.get("kind")):
            r["category_name"] = EXPENSE_KINDS[r["kind"]] + " (qo'lda)"
        out.append(r)
    return out


# ===== Chiqim kategoriyalari =====

async def get_expense_categories() -> list[dict]:
    """Every category the admins made, with how many expenses carry it."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT c.id, c.name, COUNT(e.id) AS uses FROM expense_categories c "
            "LEFT JOIN expenses e ON e.category_id = c.id "
            "GROUP BY c.id, c.name ORDER BY LOWER(c.name), c.id")
    return [dict(r, uses=int(r["uses"] or 0)) for r in rows]


async def expense_category_exists(category_id: int) -> bool:
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT id FROM expense_categories WHERE id = $1", category_id) is not None


async def add_expense_category(name: str) -> tuple[int, bool]:
    """(id, created). The same name in another case is the same category."""
    async with pool.acquire() as conn:
        found = await conn.fetchval(
            "SELECT id FROM expense_categories WHERE LOWER(name) = LOWER($1)", name)
        if found is not None:
            return found, False
        return await conn.fetchval(
            "INSERT INTO expense_categories (name) VALUES ($1) RETURNING id", name), True


async def rename_expense_category(category_id: int, name: str) -> bool:
    async with pool.acquire() as conn:
        clash = await conn.fetchval(
            "SELECT id FROM expense_categories WHERE LOWER(name) = LOWER($1) AND id <> $2", name, category_id)
        if clash is not None:
            raise ValueError("Bunday nomli kategoriya bor")
        return await conn.fetchval(
            "UPDATE expense_categories SET name = $2 WHERE id = $1 RETURNING id", category_id, name) is not None


async def delete_expense_category(category_id: int) -> bool:
    """The category goes; its expenses stay, without a category."""
    async with pool.acquire() as conn:
        await conn.execute("UPDATE expenses SET category_id = NULL WHERE category_id = $1", category_id)
        return await conn.fetchval(
            "DELETE FROM expense_categories WHERE id = $1 RETURNING id", category_id) is not None


async def get_expense_totals_by_category(period: str | dict = "30d") -> list[dict]:
    """How much went where in the period, biggest first: {key, name, total, count}."""
    start_time, end_time = _period_range(period)
    conds, args = [], []
    if start_time:
        args.append(start_time)
        conds.append(f"e.created_at >= ${len(args)}")
    if end_time:
        args.append(end_time)
        conds.append(f"e.created_at <= ${len(args)}")
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT e.amount, e.bonus_order_id, e.gift_order_id, e.delivery_order_id, e.category_id, e.kind, "
            "c.name AS category_name FROM expenses e "
            "LEFT JOIN expense_categories c ON c.id = e.category_id" + where, *args)
    totals: dict[str, dict] = {}
    for r in rows:
        r = dict(r)
        key = expense_category_key(r)
        name = expense_kind_name(key) or r.get("category_name") or "Kategoriyasiz"
        t = totals.setdefault(key, {"key": key, "name": name, "total": 0.0, "count": 0})
        t["total"] += float(r["amount"] or 0)
        t["count"] += 1
    return sorted(totals.values(), key=lambda t: -t["total"])


def _month_window_utc(year: int, month: int, cap_at_now: bool = False):
    """(start_utc, end_utc) for one Asia/Tashkent calendar month, shifted to
    UTC-naive for querying against created_at. If cap_at_now, the end is
    "now" instead of the month's close (for the current, still-open month) —
    same reasoning as _period_start's "today" fix: flooring in UTC directly
    would misalign the first few hours of each local month."""
    from datetime import datetime, timedelta, timezone
    start_local = datetime(year, month, 1)
    end_local = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    if cap_at_now:
        now_local = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
        end_local = min(end_local, now_local)
    offset = timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
    return start_local - offset, end_local - offset


async def _query_month(conn, start_utc, end_utc) -> dict:
    booked = await conn.fetchrow(
        f"""SELECT COALESCE(SUM(total), 0) AS booked_value, COUNT(*) AS orders
           FROM orders WHERE {SALE_SQL} AND created_at >= $1 AND created_at < $2""",
        start_utc, end_utc,
    )
    delivered = await conn.fetchrow(
        """SELECT COALESCE(SUM(total), 0) AS delivered_revenue, COUNT(*) AS delivered_orders,
                  COALESCE(SUM(total) FILTER (WHERE source = 'b2b'), 0) AS b2b_revenue
             FROM orders WHERE status = 'delivered' AND delivered_at >= $1 AND delivered_at < $2""",
        start_utc, end_utc,
    )
    b2b_revenue = delivered["b2b_revenue"]
    return {
        "revenue": int(delivered["delivered_revenue"] or 0),
        "delivered_revenue": int(delivered["delivered_revenue"] or 0),
        "delivered_orders": int(delivered["delivered_orders"] or 0),
        "booked_value": int(booked["booked_value"] or 0),
        "orders": int(booked["orders"] or 0),
        "b2b_revenue": int(b2b_revenue or 0),
    }


async def get_monthly_breakdown(months_back: int = 6) -> list[dict]:
    """Calendar-month revenue/orders, Asia/Tashkent local calendar (not a
    rolling 30-day window) — current month-to-date first, then `months_back`
    prior complete months, newest first."""
    from datetime import datetime, timedelta, timezone
    now_local = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)

    y, m = now_local.year, now_local.month
    results = []
    async with pool.acquire() as conn:
        for i in range(months_back + 1):
            is_current = (i == 0)
            start_utc, end_utc = _month_window_utc(y, m, cap_at_now=is_current)
            stats = await _query_month(conn, start_utc, end_utc)
            results.append({"year": y, "month": m, "is_current": is_current, **stats})
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return results


async def get_month_stats(year: int, month: int) -> dict:
    """A single arbitrary past calendar month's revenue/orders/B2B — for the
    monthly-report drill-down (owner request 2026-07-27)."""
    from datetime import datetime, timezone, timedelta
    now_local = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
    is_current = (year, month) == (now_local.year, now_local.month)
    start_utc, end_utc = _month_window_utc(year, month, cap_at_now=is_current)
    async with pool.acquire() as conn:
        stats = await _query_month(conn, start_utc, end_utc)
    return {"year": year, "month": month, "is_current": is_current, **stats}


# ===== Rejali xabarlar chegarasi (push_cap.py) =====

async def claim_user_push(user_id: int, kind: str, active_max: int, quiet_max: int, quiet_days: int,
                          unless: list[str] | None = None, active_week: int = 1000,
                          quiet_week: int = 1000, reserve: int = 0, gap_days: int = 0) -> bool:
    """Toshkent kuni bo'yicha shu userga yana bitta rejali xabar mumkinmi —
    mumkin bo'lsa hisobga yozadi (bitta atomik so'rov, parallel yuboruvchilar
    ham chegarani oshirolmaydi). Chegara: xaridor va oxirgi `quiet_days` kunda
    botda yoki saytda faol — kuniga `active_max`, haftasiga `active_week`;
    qolganlar — `quiet_max` / `quiet_week`. Hafta — bugun bilan oxirgi 7 kun.
    `reserve` — haftalik chegaradan shuncha o'rin muhimroq xabarlarga qoldiriladi
    (past ustunlikdagi xabar uni ishlatmaydi). `gap_days` — oxirgi shuncha kunda
    (bugundan oldin) xabar ketgan bo'lsa, bugun yo'q: odam sog'insin (egasi,
    2026-11-24). `unless` — bugun shu turlardan biri ketgan bo'lsa, bu xabar
    yuborilmaydi."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """WITH act AS (
                   SELECT EXISTS (SELECT 1 FROM orders o
                                  WHERE o.user_id = $1 AND o.status <> 'cancelled'
                                    AND COALESCE(o.source, '') NOT IN ('manual', 'b2b', 'test'))
                      AND (EXISTS (SELECT 1 FROM bot_activity a WHERE a.user_id = $1
                                     AND a.created_at > NOW() - make_interval(days => $5::int))
                           OR EXISTS (SELECT 1 FROM site_events s WHERE s.user_id = $1
                                     AND s.created_at > NOW() - make_interval(days => $5::int))) AS active
               ), lim AS (
                   SELECT CASE WHEN active THEN $3::int ELSE $4::int END AS n,
                          CASE WHEN active THEN $7::int ELSE $8::int END - $9::int AS week_n
                   FROM act
               ), prev AS (
                   SELECT COALESCE(SUM(count), 0)::int AS used,
                          COALESCE(BOOL_OR(day >= (NOW() AT TIME ZONE 'Asia/Tashkent')::date - $10::int), FALSE)
                              AS recent
                   FROM user_push_day
                   WHERE user_id = $1 AND count > 0
                     AND day > (NOW() AT TIME ZONE 'Asia/Tashkent')::date - 7
                     AND day < (NOW() AT TIME ZONE 'Asia/Tashkent')::date
               )
               INSERT INTO user_push_day (user_id, day, count, kinds)
               SELECT $1, (NOW() AT TIME ZONE 'Asia/Tashkent')::date, 1, ARRAY[$2::text]
               FROM lim, prev
               WHERE lim.n >= 1 AND prev.used < lim.week_n AND NOT prev.recent
               ON CONFLICT (user_id, day) DO UPDATE
                   SET count = user_push_day.count + 1, kinds = user_push_day.kinds || $2::text
                   WHERE user_push_day.count < (SELECT n FROM lim)
                     AND user_push_day.count + (SELECT used FROM prev) < (SELECT week_n FROM lim)
                     AND NOT (SELECT recent FROM prev)
                     AND NOT (user_push_day.kinds && $6::text[])
               RETURNING count""",
            user_id, kind, active_max, quiet_max, quiet_days, list(unless or []),
            active_week, quiet_week, reserve, gap_days)
    return row is not None


async def note_user_push(user_id: int, kind: str) -> None:
    """Count a one-off message the owner sent to everyone (aksiya_xabar.py), so
    the day's scheduled posts see it and step aside. Never refuses."""
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO user_push_day (user_id, day, count, kinds)
               VALUES ($1, (NOW() AT TIME ZONE 'Asia/Tashkent')::date, 1, ARRAY[$2::text])
               ON CONFLICT (user_id, day) DO UPDATE
                   SET count = user_push_day.count + 1, kinds = user_push_day.kinds || $2::text""",
            user_id, kind)


async def log_user_push(user_id: int, kind: str) -> None:
    """A message outside the cap: kept for the reports (kinds), but count stays as it was — so it neither
    uses up the person's day nor blocks the next scheduled message."""
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO user_push_day (user_id, day, count, kinds)
               VALUES ($1, (NOW() AT TIME ZONE 'Asia/Tashkent')::date, 0, ARRAY[$2::text])
               ON CONFLICT (user_id, day) DO UPDATE SET kinds = user_push_day.kinds || $2::text""",
            user_id, kind)


async def user_push_stats(days: int = 7) -> dict:
    """Oxirgi `days` kunda rejali xabarlar: jami, o'rtacha (xabar olganlarga) va turlari."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COALESCE(SUM(count), 0) AS total, COUNT(*) AS user_days,
                      COUNT(DISTINCT user_id) AS users
               FROM user_push_day WHERE count > 0
                 AND day > (NOW() AT TIME ZONE 'Asia/Tashkent')::date - $1::int""", days)
        kinds = await conn.fetch(
            """SELECT k AS kind, COUNT(*) AS n FROM user_push_day, unnest(kinds) AS k
               WHERE day > (NOW() AT TIME ZONE 'Asia/Tashkent')::date - $1::int GROUP BY k ORDER BY n DESC""", days)
    return {"total": int(row["total"]), "user_days": int(row["user_days"]), "users": int(row["users"]),
            "kinds": {r["kind"]: int(r["n"]) for r in kinds}}


async def log_activity(user_id: int, kind: str, action: str) -> None:
    """Record one interaction (button tap or message) for the admin activity
    dashboard. Best-effort — callers fire this without letting failures
    affect the actual user-facing action."""
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO bot_activity (user_id, kind, action) VALUES ($1, $2, $3)",
            user_id, kind, action,
        )


async def log_site_activity(user_id: int, action: str) -> None:
    """One Mini App action (see activity._SITE_ACTIONS). Best-effort, like
    log_activity."""
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO site_activity (user_id, action) VALUES ($1, $2)", user_id, action,
        )


# ─────────────── Mini App analytics (owner, 2026-10-18) ───────────────────────
# One row per thing the Mini App reports through POST /api/track (the tracker
# in webapp/index.html): kind = open | view | time | scroll | row | search |
# cart_add | fav | checkout | game. screen = home, catalog, product, set,
# recipe, cart, checkout, games, game, fav, profile, orders, promo…;
# ref = the product / set / category / recipe / game / query; src = where a
# product was opened from ('home:<row>', 'catalog:<cat>', 'search', 'recipe:…',
# 'back' for a return to the page under a closed window); ms = visible time
# on the screen (time), deepest scroll % (scroll) or the result count (search).

async def insert_site_events(user_id: int, session_id: str, rows: list[tuple]) -> None:
    async with pool.acquire() as conn:
        await conn.executemany(
            """INSERT INTO site_events (user_id, session_id, kind, screen, ref, src, ms)
               VALUES ($1, $2, $3, $4, $5, $6, $7)""",
            [(user_id, session_id, *r) for r in rows],
        )


SITE_PERIODS = {"today": 0, "7d": 7, "30d": 30, "90d": 90}


def _site_since(period: str):
    """Naive-UTC start of the period: Tashkent midnight for 'today'."""
    from datetime import datetime, timedelta
    now_local = datetime.utcnow() + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)
    days = SITE_PERIODS.get(period, 7)
    if days == 0:
        start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        start_local = now_local - timedelta(days=days)
    return start_local - timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)


_SITE_E = """WITH e AS (SELECT * FROM site_events
                         WHERE created_at >= $2 AND user_id <> ALL($1::bigint[]))"""


async def get_site_analytics(period: str = "7d") -> dict:
    """Everything the admin "Faollik" tab shows about the Mini App for the
    period: totals, per day, per screen (visits, time, where sessions end),
    the path to an order, scroll depth, home rows, products (opened from
    where, time on the card, added to cart), categories, searches, checkout
    steps, games and the people who spend the most time. Admin and shop
    accounts are left out."""
    ex = _activity_excluded_ids()
    since = _site_since(period)
    E = _SITE_E
    async with pool.acquire() as conn:
        summary = await conn.fetchrow(f"""{E},
            s AS (SELECT session_id, MIN(user_id) AS user_id,
                         COALESCE(SUM(ms) FILTER (WHERE kind = 'time'), 0) AS ms
                    FROM e GROUP BY session_id)
            SELECT COUNT(DISTINCT user_id) AS users, COUNT(*) AS sessions,
                   COALESCE(SUM(ms), 0) AS ms,
                   COALESCE(percentile_cont(0.5) WITHIN GROUP (ORDER BY ms), 0) AS median_ms
              FROM s""", ex, since)
        daily = await conn.fetch(f"""{E}
            SELECT (created_at + make_interval(hours => $3))::date AS d,
                   COUNT(DISTINCT user_id) AS users, COUNT(DISTINCT session_id) AS sessions,
                   COALESCE(SUM(ms) FILTER (WHERE kind = 'time'), 0) AS ms
              FROM e GROUP BY d ORDER BY d""", ex, since, DISPLAY_TZ_OFFSET_HOURS)
        screens = await conn.fetch(f"""{E}
            SELECT screen,
                   COUNT(*) FILTER (WHERE kind = 'view' AND COALESCE(src, '') <> 'back') AS visits,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'view') AS sessions,
                   COUNT(DISTINCT user_id) FILTER (WHERE kind = 'view') AS users,
                   COALESCE(SUM(ms) FILTER (WHERE kind = 'time'), 0) AS ms
              FROM e WHERE screen IS NOT NULL AND kind IN ('view', 'time')
             GROUP BY screen""", ex, since)
        exits = await conn.fetch(f"""{E}
            SELECT screen, ref, COUNT(*) AS exits FROM (
                SELECT DISTINCT ON (session_id) session_id, screen, ref
                  FROM e WHERE kind IN ('view', 'time') AND screen IS NOT NULL
                 ORDER BY session_id, created_at DESC, id DESC) x
             GROUP BY screen, ref ORDER BY exits DESC""", ex, since)
        funnel = await conn.fetchrow(f"""{E}
            SELECT COUNT(DISTINCT session_id) AS opened,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'view' AND screen IN ('product', 'set')) AS product,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'cart_add') AS cart_add,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'view' AND screen = 'cart') AS cart,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'view' AND screen = 'checkout') AS checkout,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'checkout' AND ref = 'submit') AS submit,
                   COUNT(DISTINCT session_id) FILTER (WHERE kind = 'checkout' AND ref = 'success') AS ordered
              FROM e""", ex, since)
        scroll = await conn.fetch(f"""{E}
            SELECT screen, COUNT(*) AS n,
                   COUNT(*) FILTER (WHERE ms >= 25) AS d25, COUNT(*) FILTER (WHERE ms >= 50) AS d50,
                   COUNT(*) FILTER (WHERE ms >= 75) AS d75, COUNT(*) FILTER (WHERE ms >= 90) AS d90
              FROM e WHERE kind = 'scroll' GROUP BY screen""", ex, since)
        rows = await conn.fetch(f"""{E}
            SELECT e.ref AS row, MAX(c.name_uz) AS name, COUNT(DISTINCT e.session_id) AS sessions
              FROM e LEFT JOIN categories c ON c.key = e.ref
             WHERE e.kind = 'row' GROUP BY e.ref""", ex, since)
        sources = await conn.fetch(f"""{E}
            SELECT COALESCE(src, '') AS src, COUNT(*) AS opens, COUNT(DISTINCT user_id) AS users
              FROM e WHERE kind = 'view' AND screen IN ('product', 'set')
             GROUP BY 1 ORDER BY opens DESC""", ex, since)
        products = await conn.fetch(f"""{E}
            SELECT e.screen, e.ref,
                   COUNT(*) FILTER (WHERE e.kind = 'view' AND COALESCE(e.src, '') <> 'back') AS opens,
                   COUNT(DISTINCT e.user_id) FILTER (WHERE e.kind = 'view') AS users,
                   COALESCE(SUM(e.ms) FILTER (WHERE e.kind = 'time'), 0) AS ms,
                   COUNT(*) FILTER (WHERE e.kind = 'cart_add') AS cart_adds,
                   COALESCE(MAX(p.name), MAX(ps.name)) AS name, MAX(p.category) AS category
              FROM e
              LEFT JOIN products p ON e.screen = 'product' AND p.id::text = e.ref
              LEFT JOIN product_sets ps ON e.screen = 'set' AND ps.id::text = e.ref
             WHERE e.screen IN ('product', 'set') AND e.kind IN ('view', 'time', 'cart_add')
             GROUP BY e.screen, e.ref ORDER BY opens DESC, ms DESC LIMIT 80""", ex, since)
        product_src = await conn.fetch(f"""{E}
            SELECT screen, ref, COALESCE(src, '') AS src, COUNT(*) AS n
              FROM e WHERE kind = 'view' AND screen IN ('product', 'set') AND COALESCE(src, '') <> 'back'
             GROUP BY 1, 2, 3""", ex, since)
        categories = await conn.fetch(f"""{E},
            t AS (SELECT CASE WHEN e.screen = 'catalog' THEN e.ref ELSE p.category END AS key,
                         e.screen, e.kind, e.user_id, e.ms, e.src
                    FROM e LEFT JOIN products p ON e.screen = 'product' AND p.id::text = e.ref
                   WHERE e.screen IN ('catalog', 'product') AND e.kind IN ('view', 'time'))
            SELECT t.key, MAX(c.name_uz) AS name,
                   COUNT(*) FILTER (WHERE t.screen = 'catalog' AND t.kind = 'view' AND COALESCE(t.src, '') <> 'back') AS visits,
                   COUNT(*) FILTER (WHERE t.screen = 'product' AND t.kind = 'view' AND COALESCE(t.src, '') <> 'back') AS product_opens,
                   COUNT(DISTINCT t.user_id) AS users,
                   COALESCE(SUM(t.ms) FILTER (WHERE t.kind = 'time'), 0) AS ms
              FROM t LEFT JOIN categories c ON c.key = t.key
             WHERE t.key IS NOT NULL GROUP BY t.key ORDER BY ms DESC""", ex, since)
        searches = await conn.fetch(f"""{E}
            SELECT lower(ref) AS q, COUNT(*) AS times, COUNT(DISTINCT user_id) AS users,
                   COUNT(*) FILTER (WHERE ms = 0) AS empty
              FROM e WHERE kind = 'search' AND ref IS NOT NULL
             GROUP BY lower(ref) ORDER BY times DESC LIMIT 50""", ex, since)
        steps = await conn.fetch(f"""{E}
            SELECT ref AS step, COUNT(DISTINCT session_id) AS sessions, COUNT(*) AS times
              FROM e WHERE kind = 'checkout' AND ref IS NOT NULL GROUP BY ref""", ex, since)
        games = await conn.fetch(f"""{E}
            SELECT ref AS game, COUNT(*) AS plays, COUNT(DISTINCT user_id) AS users
              FROM e WHERE kind = 'game' GROUP BY ref""", ex, since)
        entries = await conn.fetch(f"""{E}
            SELECT COALESCE(ref, 'direct') AS entry, COUNT(*) AS opens, COUNT(DISTINCT user_id) AS users
              FROM e WHERE kind = 'open' GROUP BY 1 ORDER BY opens DESC""", ex, since)
        people = await conn.fetch(f"""{E},
            u AS (SELECT user_id, COALESCE(SUM(ms) FILTER (WHERE kind = 'time'), 0) AS ms,
                         COUNT(DISTINCT session_id) AS sessions, MAX(created_at) AS last_seen,
                         COUNT(*) FILTER (WHERE kind = 'view' AND screen IN ('product', 'set')
                                          AND COALESCE(src, '') <> 'back') AS product_views,
                         COUNT(*) FILTER (WHERE kind = 'cart_add') AS cart_adds,
                         COUNT(*) FILTER (WHERE kind = 'checkout' AND ref = 'success') AS orders
                    FROM e GROUP BY user_id ORDER BY ms DESC LIMIT 150),
            cat AS (SELECT DISTINCT ON (user_id) user_id, key FROM (
                      SELECT e.user_id, CASE WHEN e.screen = 'catalog' THEN e.ref ELSE p.category END AS key,
                             SUM(e.ms) AS ms
                        FROM e LEFT JOIN products p ON e.screen = 'product' AND p.id::text = e.ref
                       WHERE e.kind = 'time' AND e.screen IN ('catalog', 'product')
                       GROUP BY 1, 2) x
                     WHERE key IS NOT NULL AND key NOT IN ('all', 'search')
                     ORDER BY user_id, ms DESC),
            prod AS (SELECT DISTINCT ON (user_id) user_id, ref FROM (
                       SELECT user_id, ref, SUM(ms) AS ms FROM e
                        WHERE kind = 'time' AND screen = 'product' GROUP BY 1, 2) y
                      ORDER BY user_id, ms DESC)
            SELECT u.*, us.full_name, us.username, us.phone,
                   cat.key AS top_category, c.name_uz AS top_category_name, p.name AS top_product
              FROM u LEFT JOIN users us ON us.user_id = u.user_id
              LEFT JOIN cat ON cat.user_id = u.user_id
              LEFT JOIN categories c ON c.key = cat.key
              LEFT JOIN prod ON prod.user_id = u.user_id
              LEFT JOIN products p ON p.id::text = prod.ref
             ORDER BY u.ms DESC""", ex, since)

    def plain(rs):
        out = []
        for r in rs:
            d = {}
            for k, v in dict(r).items():
                d[k] = v.isoformat() if hasattr(v, "isoformat") else (float(v) if hasattr(v, "as_integer_ratio") and not isinstance(v, int) else v)
            out.append(d)
        return out

    srcs: dict = {}
    for r in product_src:
        srcs.setdefault((r["screen"], r["ref"]), []).append({"src": r["src"], "n": int(r["n"])})
    product_rows = plain(products)
    for p in product_rows:
        p["sources"] = sorted(srcs.get((p["screen"], p["ref"]), []), key=lambda x: -x["n"])[:4]
    exit_by_screen: dict = {}
    for r in exits:
        exit_by_screen[r["screen"]] = exit_by_screen.get(r["screen"], 0) + int(r["exits"])
    screen_rows = plain(screens)
    for s in screen_rows:
        s["exits"] = exit_by_screen.get(s["screen"], 0)
    return {
        "period": period if period in SITE_PERIODS else "7d",
        "since": since.isoformat(),
        "summary": {k: (float(v) if k == "median_ms" else int(v or 0)) for k, v in dict(summary).items()},
        "daily": plain(daily),
        "screens": screen_rows,
        "exits": plain(exits[:25]),
        "funnel": {k: int(v or 0) for k, v in dict(funnel).items()},
        "scroll": plain(scroll),
        "rows": plain(rows),
        "sources": plain(sources),
        "products": product_rows,
        "categories": plain(categories),
        "searches": plain(searches),
        "checkout_steps": plain(steps),
        "games": plain(games),
        "entries": plain(entries),
        "people": plain(people),
    }


async def get_site_user(user_id: int, period: str = "90d") -> dict:
    """One buyer's Mini App profile for the admin: totals, what they look at
    most (categories, products, searches) and their last sessions step by
    step, with names in place of ids."""
    since = _site_since(period)
    async with pool.acquire() as conn:
        user = await conn.fetchrow(
            "SELECT user_id, full_name, username, phone, language, created_at FROM users WHERE user_id = $1", user_id)
        totals = await conn.fetchrow("""
            SELECT COALESCE(SUM(ms) FILTER (WHERE kind = 'time'), 0) AS ms,
                   COUNT(DISTINCT session_id) AS sessions, MIN(created_at) AS first_seen, MAX(created_at) AS last_seen,
                   COUNT(*) FILTER (WHERE kind = 'view' AND screen IN ('product', 'set') AND COALESCE(src, '') <> 'back') AS product_views,
                   COUNT(*) FILTER (WHERE kind = 'cart_add') AS cart_adds,
                   COUNT(*) FILTER (WHERE kind = 'checkout' AND ref = 'success') AS orders
              FROM site_events WHERE user_id = $1 AND created_at >= $2""", user_id, since)
        bot_taps = await conn.fetchval(
            "SELECT COUNT(*) FROM bot_activity WHERE user_id = $1 AND created_at >= $2", user_id, since)
        cats = await conn.fetch("""
            SELECT t.key, MAX(c.name_uz) AS name, COALESCE(SUM(t.ms), 0) AS ms FROM (
                SELECT CASE WHEN e.screen = 'catalog' THEN e.ref ELSE p.category END AS key, e.ms
                  FROM site_events e LEFT JOIN products p ON e.screen = 'product' AND p.id::text = e.ref
                 WHERE e.user_id = $1 AND e.created_at >= $2 AND e.kind = 'time'
                   AND e.screen IN ('catalog', 'product')) t
              LEFT JOIN categories c ON c.key = t.key
             WHERE t.key IS NOT NULL AND t.key NOT IN ('all', 'search')
             GROUP BY t.key ORDER BY ms DESC LIMIT 10""", user_id, since)
        prods = await conn.fetch("""
            SELECT e.screen, e.ref, COALESCE(MAX(p.name), MAX(ps.name)) AS name,
                   COUNT(*) FILTER (WHERE e.kind = 'view' AND COALESCE(e.src, '') <> 'back') AS opens,
                   COALESCE(SUM(e.ms) FILTER (WHERE e.kind = 'time'), 0) AS ms,
                   COUNT(*) FILTER (WHERE e.kind = 'cart_add') AS cart_adds
              FROM site_events e
              LEFT JOIN products p ON e.screen = 'product' AND p.id::text = e.ref
              LEFT JOIN product_sets ps ON e.screen = 'set' AND ps.id::text = e.ref
             WHERE e.user_id = $1 AND e.created_at >= $2 AND e.screen IN ('product', 'set')
               AND e.kind IN ('view', 'time', 'cart_add')
             GROUP BY e.screen, e.ref ORDER BY ms DESC, opens DESC LIMIT 20""", user_id, since)
        searches = await conn.fetch("""
            SELECT ref AS q, ms AS results, created_at FROM site_events
             WHERE user_id = $1 AND created_at >= $2 AND kind = 'search'
             ORDER BY created_at DESC LIMIT 20""", user_id, since)
        sessions = await conn.fetch("""
            SELECT session_id, MIN(created_at) AS started, MAX(created_at) AS ended,
                   COALESCE(SUM(ms) FILTER (WHERE kind = 'time'), 0) AS ms
              FROM site_events WHERE user_id = $1 AND created_at >= $2
             GROUP BY session_id ORDER BY started DESC LIMIT 12""", user_id, since)
        steps = await conn.fetch("""
            SELECT e.session_id, e.created_at, e.kind, e.screen, e.ref, e.src, e.ms,
                   COALESCE(p.name, ps.name, c.name_uz) AS name
              FROM site_events e
              LEFT JOIN products p ON e.screen = 'product' AND p.id::text = e.ref
              LEFT JOIN product_sets ps ON e.screen = 'set' AND ps.id::text = e.ref
              LEFT JOIN categories c ON e.screen = 'catalog' AND c.key = e.ref
             WHERE e.user_id = $1 AND e.session_id = ANY($2::text[])
               AND e.kind IN ('open', 'view', 'cart_add', 'search', 'checkout', 'fav', 'game')
             ORDER BY e.created_at, e.id""", user_id, [s["session_id"] for s in sessions])

    def iso(v):
        return v.isoformat() if hasattr(v, "isoformat") else v

    path: dict = {}
    for r in steps:
        path.setdefault(r["session_id"], []).append({k: iso(v) for k, v in dict(r).items() if k != "session_id"})
    return {
        "user": {k: iso(v) for k, v in dict(user).items()} if user else {"user_id": user_id},
        "totals": {k: iso(v) if not isinstance(v, int) else v for k, v in dict(totals).items()},
        "bot_taps": int(bot_taps or 0),
        "categories": [{"key": r["key"], "name": r["name"], "ms": int(r["ms"])} for r in cats],
        "products": [{k: iso(v) for k, v in dict(r).items()} for r in prods],
        "searches": [{k: iso(v) for k, v in dict(r).items()} for r in searches],
        "sessions": [{"started": iso(s["started"]), "ended": iso(s["ended"]), "ms": int(s["ms"]),
                      "steps": path.get(s["session_id"], [])[:60]} for s in sessions],
    }


_ACTIVITY_DAY_KEYS = (
    "active_users", "bot_users", "bot_taps", "bot_messages",
    "site_users", "site_events", "site_opens",
    "site_viewers_est", "site_views_est",
    "new_users", "orders", "order_buyers", "site_orders_est",
)


async def get_activity_report(top: int = 25) -> dict:
    """Day-by-day engagement in the bot and the Mini App plus the most-used
    buttons, for GET /admin/api/activity — read-only (owner, 2026-10-18:
    "saytdan va botdan foydalanish faolligi va qaysi tugmalar eng ko'p
    bosilgani ... qaysi yangilanishlardan keyin faollik oshgani").

    Days are Tashkent calendar days; admin and shop accounts are left out
    (_activity_excluded_ids). The bot has logged every tap and message since
    bot_activity existed; the Mini App only since site_activity did. For the
    days before that, two estimates:
      * site_views_est / site_viewers_est — product pages opened with no bot
        tap or message by the same person within 10 s either side (the bot
        logs one with every view it records; the Mini App logs none);
      * site_orders_est — self-service orders with no bot tap or message by
        the buyer in the 20 minutes before (a bot checkout is all taps and
        typed answers; a Mini App checkout is none)."""
    from datetime import datetime, timedelta
    ex = _activity_excluded_ids()
    tz = DISPLAY_TZ_OFFSET_HOURS
    local = "make_interval(hours => $2)"
    async with pool.acquire() as conn:
        first = await conn.fetchval("SELECT MIN(created_at) FROM bot_activity")
        site_first = await conn.fetchval("SELECT MIN(created_at) FROM site_activity")
        bot = await conn.fetch(f"""
            SELECT (created_at + {local})::date AS d, COUNT(DISTINCT user_id) AS users,
                   COUNT(*) FILTER (WHERE kind = 'callback') AS taps,
                   COUNT(*) FILTER (WHERE kind = 'message') AS messages
              FROM bot_activity WHERE user_id <> ALL($1::bigint[]) GROUP BY d""", ex, tz)
        site = await conn.fetch(f"""
            SELECT (created_at + {local})::date AS d, COUNT(DISTINCT user_id) AS users,
                   COUNT(*) AS events, COUNT(*) FILTER (WHERE action = 'Saytni ochdi') AS opens
              FROM site_activity WHERE user_id <> ALL($1::bigint[]) GROUP BY d""", ex, tz)
        site_est = await conn.fetch(f"""
            SELECT (v.viewed_at + {local})::date AS d, COUNT(*) AS views,
                   COUNT(DISTINCT v.user_id) AS viewers
              FROM product_views v
             WHERE v.user_id IS NOT NULL AND v.user_id <> ALL($1::bigint[])
               AND NOT EXISTS (SELECT 1 FROM bot_activity a
                                WHERE a.user_id = v.user_id
                                  AND a.created_at BETWEEN v.viewed_at - interval '10 seconds'
                                                       AND v.viewed_at + interval '10 seconds')
             GROUP BY d""", ex, tz)
        anyone = await conn.fetch(f"""
            SELECT d, COUNT(DISTINCT user_id) AS users FROM (
                SELECT (created_at + {local})::date AS d, user_id FROM bot_activity
                 WHERE user_id <> ALL($1::bigint[])
                UNION ALL
                SELECT (created_at + {local})::date, user_id FROM site_activity
                 WHERE user_id <> ALL($1::bigint[])
                UNION ALL
                SELECT (viewed_at + {local})::date, user_id FROM product_views
                 WHERE user_id IS NOT NULL AND user_id <> ALL($1::bigint[])
            ) x GROUP BY d""", ex, tz)
        joined = await conn.fetch(f"""
            SELECT (created_at + {local})::date AS d, COUNT(*) AS users
              FROM users WHERE user_id <> ALL($1::bigint[]) GROUP BY d""", ex, tz)
        orders = await conn.fetch(f"""
            SELECT (o.created_at + {local})::date AS d, COUNT(*) AS orders,
                   COUNT(DISTINCT o.user_id) AS buyers,
                   COUNT(*) FILTER (WHERE NOT EXISTS (
                       SELECT 1 FROM bot_activity a
                        WHERE a.user_id = o.user_id
                          AND a.created_at BETWEEN o.created_at - interval '20 minutes'
                                               AND o.created_at + interval '5 seconds')) AS site_est
              FROM orders o
             WHERE COALESCE(o.source, 'bot') NOT IN ('manual', 'b2b') AND o.status <> 'cancelled'
               AND o.user_id IS NOT NULL AND o.user_id <> ALL($1::bigint[])
             GROUP BY d""", ex, tz)

        now = datetime.utcnow()
        windows = {"7d": now - timedelta(days=7), "30d": now - timedelta(days=30), "all": datetime(1970, 1, 1)}
        top_buttons, top_site, totals = {}, {}, {}
        for key, since in windows.items():
            top_buttons[key] = [dict(r) for r in await conn.fetch("""
                SELECT action, COUNT(*) AS taps, COUNT(DISTINCT user_id) AS users
                  FROM bot_activity
                 WHERE kind = 'callback' AND user_id <> ALL($1::bigint[]) AND created_at >= $2
                 GROUP BY action ORDER BY taps DESC LIMIT $3""", ex, since, top)]
            top_site[key] = [dict(r) for r in await conn.fetch("""
                SELECT action, COUNT(*) AS taps, COUNT(DISTINCT user_id) AS users
                  FROM site_activity
                 WHERE user_id <> ALL($1::bigint[]) AND created_at >= $2
                 GROUP BY action ORDER BY taps DESC LIMIT $3""", ex, since, top)]
            row = await conn.fetchrow("""
                SELECT (SELECT COUNT(DISTINCT user_id) FROM bot_activity
                         WHERE user_id <> ALL($1::bigint[]) AND created_at >= $2) AS bot_users,
                       (SELECT COUNT(DISTINCT user_id) FROM site_activity
                         WHERE user_id <> ALL($1::bigint[]) AND created_at >= $2) AS site_users,
                       (SELECT COUNT(DISTINCT user_id) FROM (
                            SELECT user_id FROM bot_activity WHERE created_at >= $2
                            UNION SELECT user_id FROM site_activity WHERE created_at >= $2
                            UNION SELECT user_id FROM product_views WHERE viewed_at >= $2
                        ) u WHERE user_id IS NOT NULL AND user_id <> ALL($1::bigint[])) AS active_users""",
                ex, since)
            totals[key] = {k: int(v or 0) for k, v in dict(row).items()}
        hours = await conn.fetch(f"""
            SELECT EXTRACT(HOUR FROM created_at + {local})::int AS h,
                   COUNT(*) AS events, COUNT(DISTINCT user_id) AS users
              FROM bot_activity
             WHERE user_id <> ALL($1::bigint[]) AND created_at >= $3
             GROUP BY h""", ex, tz, windows["30d"])

    days: dict = {}

    def put(rows, mapping):
        for r in rows:
            day = days.setdefault(r["d"], {})
            for out, col in mapping.items():
                day[out] = int(r[col] or 0)

    put(bot, {"bot_users": "users", "bot_taps": "taps", "bot_messages": "messages"})
    put(site, {"site_users": "users", "site_events": "events", "site_opens": "opens"})
    put(site_est, {"site_views_est": "views", "site_viewers_est": "viewers"})
    put(anyone, {"active_users": "users"})
    put(joined, {"new_users": "users"})
    put(orders, {"orders": "orders", "order_buyers": "buyers", "site_orders_est": "site_est"})

    today = (now + timedelta(hours=tz)).date()
    start = (first + timedelta(hours=tz)).date() if first else today
    series, d = [], start
    while d <= today:
        series.append({"date": d.isoformat(), **{k: days.get(d, {}).get(k, 0) for k in _ACTIVITY_DAY_KEYS}})
        d += timedelta(days=1)
    by_hour = {r["h"]: r for r in hours}
    return {
        "since": start.isoformat(),
        "today": today.isoformat(),
        "site_logging_since": (site_first + timedelta(hours=tz)).isoformat() if site_first else None,
        "excluded_users": len(ex),
        "days": series,
        "totals": totals,
        "top_buttons": top_buttons,
        "top_site_actions": top_site,
        "hours_30d": [{"hour": h, "events": int(by_hour[h]["events"]) if h in by_hour else 0,
                       "users": int(by_hour[h]["users"]) if h in by_hour else 0} for h in range(24)],
    }


def _activity_excluded_ids() -> list[int]:
    """user_ids whose bot_activity shouldn't count as customer engagement:
    admins doing admin-panel work (ADMIN_IDS, live-updated as admins are
    added) plus the internal/shop test accounts. Owner request (2026-07-26):
    admin actions were dominating "most active users" / "top clicked
    sections" — e.g. an admin's own manual-order entry clicks ("Admin
    bo'limi", "Qo'lda buyurtma: kategoriya tanlash") swamped real customer
    signal."""
    return list(set(ADMIN_IDS) | LEADERBOARD_EXCLUDED_USER_IDS)


async def get_daily_active_users(period: str = "today") -> int:
    """Distinct real (non-admin) users who interacted with the bot at all
    (button or message) in the given period — the "how many people
    opened/used the bot" metric."""
    cutoff = _period_start(period)
    excluded = _activity_excluded_ids()
    async with pool.acquire() as conn:
        if cutoff is None:
            return await conn.fetchval(
                "SELECT COUNT(DISTINCT user_id) FROM bot_activity WHERE user_id <> ALL($1::bigint[])",
                excluded,
            )
        return await conn.fetchval(
            "SELECT COUNT(DISTINCT user_id) FROM bot_activity WHERE created_at >= $1 AND user_id <> ALL($2::bigint[])",
            cutoff, excluded,
        )


async def get_top_actions(period: str = "today", limit: int = 8) -> list[dict]:
    """Most-used buttons/sections in the period, grouped by their human
    label (see activity.py) — button taps only, messages excluded, admin/
    internal accounts excluded (see _activity_excluded_ids)."""
    cutoff = _period_start(period)
    excluded = _activity_excluded_ids()
    async with pool.acquire() as conn:
        if cutoff is None:
            rows = await conn.fetch(
                """SELECT action, COUNT(*) AS clicks FROM bot_activity
                   WHERE kind = 'callback' AND user_id <> ALL($1::bigint[])
                   GROUP BY action ORDER BY clicks DESC LIMIT $2""",
                excluded, limit,
            )
        else:
            rows = await conn.fetch(
                """SELECT action, COUNT(*) AS clicks FROM bot_activity
                   WHERE kind = 'callback' AND created_at >= $1 AND user_id <> ALL($2::bigint[])
                   GROUP BY action ORDER BY clicks DESC LIMIT $3""",
                cutoff, excluded, limit,
            )
        return [dict(r) for r in rows]


async def get_top_products(period: str | dict = "all", limit: int = 5) -> list[dict]:
    start_time, end_time = _period_range(period)

    async with pool.acquire() as conn:
        # SALE_SQL, not delivered-only: this list sits directly under the
        # window's revenue on the Statistika screen, so it has to be built
        # from the same orders that revenue was.
        q = f"SELECT items FROM orders WHERE {SALE_SQL}"
        a = []
        if start_time:
            q += f" AND created_at >= ${len(a)+1}"
            a.append(start_time)
        if end_time:
            q += f" AND created_at <= ${len(a)+1}"
            a.append(end_time)
            
        rows = await conn.fetch(q, *a)

    agg: dict[int, dict] = {}
    for r in rows:
        raw = r["items"]
        items = json.loads(raw) if isinstance(raw, str) else raw
        for it in items or []:
            pid = it.get("product_id")
            if pid is None:
                continue
            entry = agg.setdefault(pid, {
                "product_id": pid,
                "name": it.get("name", "—"),
                "qty": 0.0,
                "revenue": 0.0,
            })
            q = float(it.get("quantity", 0))
            p = float(it.get("price", 0))
            entry["qty"] += q
            entry["revenue"] += q * p

    top = sorted(agg.values(), key=lambda x: x["qty"], reverse=True)[:limit]
    for t in top:
        t["qty"] = int(t["qty"]) if float(t["qty"]).is_integer() else round(t["qty"], 1)
        t["revenue"] = int(t["revenue"])
    return top


async def get_channel_bestsellers(limit: int = 10) -> list[dict]:
    """Buyable products ranked by paid quantity in the last 30 days.

    Include retail, manual and wholesale sales, excluding cancellations,
    internal test purchases and free gifts/bonuses. No all-time fallback or
    daily rotation: the channel explicitly promises a 30-day sales ranking.

    Each product carries `sold`: the amount sold per unit, the way an order
    line prints it — "" for a count of packs, "кг" (etc.) for a real weight
    such as a wholesale line — so the post never adds kilos to packs
    (owner, 2026-11-06: the top ten shows quantities).
    """
    import locales
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT items FROM orders
                WHERE {SALE_SQL}
                  AND created_at >= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
                                      - ($1 || ' days')::interval
                  AND created_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
                  AND (source IN ('manual', 'b2b') OR user_id <> ALL($2::bigint[]))""",
            "30", _activity_excluded_ids(),
        )
        quantities: dict[int, float] = {}
        sold: dict[int, dict[str, float]] = {}
        for row in rows:
            raw = row["items"]
            items = json.loads(raw) if isinstance(raw, str) else raw
            for item in items or []:
                if not isinstance(item, dict) or item.get("is_gift") or item.get("is_bonus"):
                    continue
                try:
                    pid = int(item["product_id"])
                    qty = float(item.get("quantity") or 0)
                    price = float(item.get("price") or 0)
                except (KeyError, TypeError, ValueError):
                    continue
                if qty <= 0 or price <= 0 or not math.isfinite(qty) or not math.isfinite(price):
                    continue
                quantities[pid] = quantities.get(pid, 0.0) + qty
                per_unit = sold.setdefault(pid, {})
                label = locales.line_unit(item, "uz_cyr")
                per_unit[label] = per_unit.get(label, 0.0) + qty
        if not quantities:
            return []
        products = await conn.fetch(
            """SELECT id, name, unit FROM products
                WHERE is_active = 1 AND quantity > 0
                  AND b2b_only IS NOT TRUE AND id = ANY($1::int[])""",
            list(quantities),
        )
    by_id = {p["id"]: dict(p, sold=sold.get(p["id"], {})) for p in products}
    ranked = sorted(quantities, key=lambda pid: (-quantities[pid], pid))
    return [by_id[pid] for pid in ranked if pid in by_id][:limit]


async def get_abc_analysis(period: str | dict = "all") -> list[dict]:
    start_time, end_time = _period_range(period)

    async with pool.acquire() as conn:
        q = f"SELECT items FROM orders WHERE {SALE_SQL}"
        a = []
        if start_time:
            q += f" AND created_at >= ${len(a)+1}"
            a.append(start_time)
        if end_time:
            q += f" AND created_at <= ${len(a)+1}"
            a.append(end_time)
            
        rows = await conn.fetch(q, *a)

    agg: dict[int, dict] = {}
    total_revenue = 0.0
    import json
    for r in rows:
        raw = r["items"]
        items = json.loads(raw) if isinstance(raw, str) else raw
        for it in items or []:
            pid = it.get("product_id")
            if pid is None:
                continue
            entry = agg.setdefault(pid, {
                "product_id": pid,
                "name": it.get("name", "—"),
                "qty": 0.0,
                "revenue": 0.0,
            })
            q = float(it.get("quantity", 0))
            p = float(it.get("price", 0))
            rev = q * p
            entry["qty"] += q
            entry["revenue"] += rev
            total_revenue += rev

    # Sort descending by revenue
    sorted_items = sorted(agg.values(), key=lambda x: x["revenue"], reverse=True)
    
    cumulative = 0.0
    for item in sorted_items:
        cumulative += item["revenue"]
        pct = (cumulative / total_revenue * 100) if total_revenue > 0 else 0
        
        if pct <= 80:
            item["category"] = "A"
        elif pct <= 95:
            item["category"] = "B"
        else:
            item["category"] = "C"
            
        item["contribution"] = (item["revenue"] / total_revenue * 100) if total_revenue > 0 else 0

    return sorted_items


def rotate_daily_window(candidates: list[dict], limit: int,
                        day: int | None = None) -> list[dict]:
    """A `limit`-sized slice of `candidates` that advances once per day.

    `candidates` comes in popularity order. The window wraps, so over
    ceil(len/limit) days every product in the pool gets shown, and the slice
    is re-sorted by rank before returning — the podium's medals then rank
    what they actually show rather than pretending to rank the whole shop.

    The day counter is Tashkent-local (UTC+5), so the storefront changes at
    local midnight and not at 7pm during the evening rush.
    """
    if len(candidates) <= limit:
        return candidates
    if day is None:
        day = (datetime.utcnow() + timedelta(hours=5)).toordinal()
    start = (day * limit) % len(candidates)
    window = [candidates[(start + i) % len(candidates)] for i in range(limit)]
    rank = {id(p): i for i, p in enumerate(candidates)}
    window.sort(key=lambda p: rank[id(p)])
    return window


async def get_top_ordered_products(limit: int = 3, days: int = 30,
                                   pool_size: int = 12) -> list[dict]:
    """Products for the storefront podium — a rotating slice of the recent
    bestsellers, not a frozen all-time top three.

    Two problems with ranking over all orders forever: the same three
    products win every day, so a returning buyer never sees anything new and
    the rest of the catalogue gets no exposure; and the query had to read
    every order row ever placed on each home-page load.

    So: rank the last `days` of sales, take the top `pool_size`, and hand
    back a `limit`-sized window that advances once a day. Every product shown
    is genuinely among the recent bestsellers, and over a few days the whole
    pool gets its turn. Products are returned in popularity order within the
    window, so the podium's medals still rank what they show.

    Falls back to all-time when the recent window is empty (a quiet period,
    or a shop that has just started), because an empty podium is worse than
    an old one.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT items FROM orders
                WHERE status <> 'cancelled'
                  AND created_at >= CURRENT_TIMESTAMP - ($1 || ' days')::interval""",
            str(int(days)),
        )
        if not rows:
            rows = await conn.fetch("SELECT items FROM orders WHERE status <> 'cancelled'")

        qty_by_id: dict[int, float] = {}
        for r in rows:
            raw = r["items"]
            items = json.loads(raw) if isinstance(raw, str) else raw
            for it in (items or []):
                pid = it.get("product_id")
                if pid is None:
                    continue
                try:
                    qty_by_id[pid] = qty_by_id.get(pid, 0.0) + float(it.get("quantity", 0) or 0)
                except (TypeError, ValueError):
                    continue

        if not qty_by_id:
            return []

        ranked_ids = [pid for pid, _ in sorted(qty_by_id.items(), key=lambda kv: kv[1], reverse=True)]
        fetched = await conn.fetch(
            """SELECT p.*, u.full_name as seller_name, u.username as seller_username
               FROM products p JOIN users u ON p.seller_id = u.user_id
               WHERE p.is_active = 1 AND p.id = ANY($1::int[])""",
            ranked_ids,
        )
        by_id = {p["id"]: dict(p) for p in fetched}

        # Still-active products, best first — this is the pool to rotate over.
        candidates = [by_id[pid] for pid in ranked_ids if pid in by_id][:max(pool_size, limit)]
        return rotate_daily_window(candidates, limit)


# Internal/shop-owned Telegram accounts that place orders for testing or
# demo purposes — not real customers, so they're excluded from the public
# leaderboard (confirmed with the owner 2026-07-15).
LEADERBOARD_EXCLUDED_USER_IDS = {425609051, 6950127923}


def popular_ranking(rows) -> list[int]:
    """Product ids by how many retail orders carried them, most first.

    «🔥 Ko'p olinadi» answers "what do people buy most often", so an order
    counts once per product however much it held: the podium's quantity sum
    let one bulk line or a flour sold by the kilo outrank what many buyers
    take. B2B sales are wholesale, not storefront demand, and the shop's own
    accounts place test orders. A manual order is a real phone customer (its
    user_id is the admin who typed it in), so it counts. Ties go to the
    larger quantity."""
    orders: dict[int, int] = {}
    qty: dict[int, float] = {}
    for r in rows:
        source = r["source"] or "bot"
        if source == "b2b":
            continue
        if source != "manual" and r["user_id"] in LEADERBOARD_EXCLUDED_USER_IDS:
            continue
        raw = r["items"]
        items = json.loads(raw) if isinstance(raw, str) else raw
        seen: set[int] = set()
        for it in (items or []):
            pid = it.get("product_id")
            if pid is None or pid in seen:
                continue
            seen.add(pid)
            orders[pid] = orders.get(pid, 0) + 1
            try:
                qty[pid] = qty.get(pid, 0.0) + float(it.get("quantity", 0) or 0)
            except (TypeError, ValueError):
                pass
    return sorted(orders, key=lambda pid: (-orders[pid], -qty.get(pid, 0.0)))


async def get_popular_products(limit: int = 10, days: int = 30) -> list[dict]:
    """The Mini App's «🔥 Ko'p olinadi» row (2026-10-22): in-stock retail
    products ranked by popular_ranking over the last `days`. The row has a
    one-tap «+ Savatga», so sold-out and wholesale-only products stay out."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT items, user_id, source FROM orders
                WHERE status <> 'cancelled'
                  AND created_at >= CURRENT_TIMESTAMP - ($1 || ' days')::interval""",
            str(int(days)),
        )
        ranked = popular_ranking(rows)
        if not ranked:
            return []
        fetched = await conn.fetch(
            """SELECT p.*, u.full_name as seller_name, u.username as seller_username
               FROM products p JOIN users u ON p.seller_id = u.user_id
               WHERE p.is_active = 1 AND p.quantity > 0
                 AND NOT COALESCE(p.b2b_only, FALSE)
                 AND p.id = ANY($1::int[])""",
            ranked,
        )
        by_id = {p["id"]: dict(p) for p in fetched}
        return [by_id[pid] for pid in ranked if pid in by_id][:limit]


async def get_top_active_customers(days: int = 30, limit: int = 5) -> list[dict]:
    """Most-active real customers (by order count) in the last `days` days,
    for the storefront leaderboard. Excludes cancelled orders and internal
    shop/admin accounts (see LEADERBOARD_EXCLUDED_USER_IDS).

    Grouped by phone number rather than user_id: admin-entered manual orders
    (offline sales taken by phone, see add_manual_order) carry the *admin's*
    user_id, not the customer's, so a user_id-based count would either merge
    every manual sale into "the admin" or miss the repeat customer entirely.
    Phone numbers are normalized (digits only, last 9 kept) since the same
    person's number may be typed as "+998 90 123 45 67" via checkout vs
    "998901234567" by an admin. The exclusion list only applies to non-manual
    orders — a manual order's user_id is just whichever admin logged it, so
    it must never disqualify the underlying customer.
    """
    excluded = list(LEADERBOARD_EXCLUDED_USER_IDS)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            r"""
            SELECT MAX(COALESCE(u.full_name, o.customer_name)) AS full_name,
                   COUNT(*) AS order_count
            FROM orders o
            LEFT JOIN users u
                ON u.user_id = o.user_id AND COALESCE(o.source, 'bot') <> 'manual'
            WHERE o.created_at >= NOW() - ($1 || ' days')::interval
              AND o.status <> 'cancelled'
              AND o.phone IS NOT NULL AND o.phone <> ''
              AND NOT (COALESCE(o.source, 'bot') <> 'manual' AND o.user_id = ANY($2::bigint[]))
            GROUP BY RIGHT(REGEXP_REPLACE(o.phone, '\D', '', 'g'), 9)
            ORDER BY order_count DESC, MAX(o.created_at) DESC
            LIMIT $3
            """,
            str(days), excluded, limit,
        )
        return [dict(r) for r in rows]


async def get_top_active_users(period: str = "today", limit: int = 10) -> list[dict]:
    """Most-active real users (by bot_activity interaction count) in the
    given period, for the admin stats dashboard — each entry paired with
    the product they viewed the most in that same window. Excludes
    admin/internal accounts (see _activity_excluded_ids)."""
    cutoff = _period_start(period)
    excluded = _activity_excluded_ids()
    async with pool.acquire() as conn:
        if cutoff is None:
            rows = await conn.fetch(
                """SELECT a.user_id, COALESCE(u.full_name, '—') AS name, COUNT(*) AS clicks
                   FROM bot_activity a
                   LEFT JOIN users u ON u.user_id = a.user_id
                   WHERE a.user_id IS NOT NULL AND a.user_id <> ALL($1::bigint[])
                   GROUP BY a.user_id, u.full_name
                   ORDER BY clicks DESC
                   LIMIT $2""",
                excluded, limit,
            )
        else:
            rows = await conn.fetch(
                """SELECT a.user_id, COALESCE(u.full_name, '—') AS name, COUNT(*) AS clicks
                   FROM bot_activity a
                   LEFT JOIN users u ON u.user_id = a.user_id
                   WHERE a.created_at >= $1 AND a.user_id IS NOT NULL
                     AND a.user_id <> ALL($2::bigint[])
                   GROUP BY a.user_id, u.full_name
                   ORDER BY clicks DESC
                   LIMIT $3""",
                cutoff, excluded, limit,
            )
        users = [dict(r) for r in rows]

        # One extra query per user (max `limit`, so ≤10) to find their
        # favorite product in the same window — fine for an admin-only,
        # manually-triggered dashboard, not worth a fancier join.
        for u in users:
            if cutoff is None:
                fav = await conn.fetchrow(
                    """SELECT p.name, COUNT(*) AS views
                       FROM product_views v JOIN products p ON p.id = v.product_id
                       WHERE v.user_id = $1
                       GROUP BY p.name ORDER BY views DESC LIMIT 1""",
                    u["user_id"],
                )
            else:
                fav = await conn.fetchrow(
                    """SELECT p.name, COUNT(*) AS views
                       FROM product_views v JOIN products p ON p.id = v.product_id
                       WHERE v.user_id = $1 AND v.viewed_at >= $2
                       GROUP BY p.name ORDER BY views DESC LIMIT 1""",
                    u["user_id"], cutoff,
                )
            u["fav_product"] = fav["name"] if fav else None
        return users


async def restore_product_quantity(product_id: int, amount: float):
    """Return stock that was reserved for a cancelled order."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE products SET quantity = quantity + $1 WHERE id = $2",
            amount, product_id,
        )


# Manual and B2B orders are keyed by an admin "for the books" and never take
# stock out (add_manual_order / add_b2b_order) — so cancelling or deleting one
# must not put any back either. Until 2026-11-06 both did: deleting B2B #889
# (keyed as 6 000 kg × 50 so'm instead of 50 kg × 6 000) added 38 000 kg that
# never existed (stock_corrections.py takes it back out).
_NO_STOCK_SOURCES = ("manual", "b2b")


def _took_stock(order: dict) -> bool:
    return (order.get("source") or "bot") not in _NO_STOCK_SOURCES


async def subtract_stock(lines: list[tuple[int, float]]) -> list[dict]:
    """Take fixed amounts back out of stock, in one transaction — for a
    one-off correction (stock_corrections.py). A product holding less than
    the amount is left alone and reported."""
    done = []
    async with pool.acquire() as conn:
        async with conn.transaction():
            for pid, amount in lines:
                row = await conn.fetchrow("SELECT name, unit, quantity FROM products WHERE id = $1 FOR UPDATE", pid)
                if row is None:
                    continue
                before = float(row["quantity"] or 0)
                applied = before >= amount
                if applied:
                    await conn.execute("UPDATE products SET quantity = quantity - $1 WHERE id = $2", float(amount), pid)
                done.append({"id": pid, "name": row["name"], "unit": row["unit"], "before": before,
                             "after": before - amount if applied else before, "applied": applied})
    return done


async def delete_order_permanently(order_id: int) -> dict | None:
    """Hard-delete an order from the DB — restoring stock if it wasn't already
    cancelled — atomically. Returns the deleted row, or None if the order
    didn't exist.

    Use this only for cleanup of mistakenly-created orders. Cancellation is
    the normal flow (cancel_order); this leaves no trace, so analytics will
    no longer count the order.

    Stock is restored once: if the order was already cancelled, cancel_order
    already restored it, so we just delete the row. Otherwise we add the
    quantities back before deleting.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT * FROM orders WHERE id = $1 FOR UPDATE", order_id
            )
            if row is None:
                return None
            order = dict(row)

            if order["status"] != "cancelled" and _took_stock(order):
                items = order["items"]
                items = json.loads(items) if isinstance(items, str) else items
                for it in items or []:
                    pid = it.get("product_id")
                    qty = it.get("quantity")
                    if pid is None or qty is None:
                        continue
                    await conn.execute(
                        "UPDATE products SET quantity = quantity + $1 WHERE id = $2",
                        float(qty), pid,
                    )

            await conn.execute("DELETE FROM orders WHERE id = $1", order_id)
            return order


async def cancel_order(order_id: int) -> dict | None:
    """Mark an order cancelled and restore stock — atomically, idempotently.

    Returns the order row (post-cancellation) or None if the order doesn't exist.
    If the order is already cancelled, this is a no-op (no double-restore).
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT * FROM orders WHERE id = $1 FOR UPDATE", order_id
            )
            if row is None:
                return None
            order = dict(row)
            if order["status"] == "cancelled":
                return order  # already cancelled — don't restore stock twice

            if _took_stock(order):
                items = order["items"]
                items = json.loads(items) if isinstance(items, str) else items
                for it in items or []:
                    pid = it.get("product_id")
                    qty = it.get("quantity")
                    if pid is None or qty is None:
                        continue
                    await conn.execute(
                        "UPDATE products SET quantity = quantity + $1 WHERE id = $2",
                        float(qty), pid,
                    )
            await conn.execute(
                "UPDATE orders SET status = 'cancelled', cancelled_from = status WHERE id = $1", order_id
            )
            order["cancelled_from"] = order["status"]
            order["status"] = "cancelled"
    await drop_order_expenses(order_id)
    return order


# ♻️ Bekor qilingan buyurtmani qayta faollashtirish (owner, 2026-12-16: «bekor
# qilingan buyurtmalarni qayta faol qilish imkoni, huddi avvalgi statusga
# qaytargin»). Qaysi holatlarga qaytish mumkin:
REACTIVATABLE_STATUSES = ("pending", "confirmed", "preparing", "ready", "shipped", "delivered")


def status_before_cancel(order: dict) -> str:
    """Bekor qilishdan oldingi holat. `cancelled_from` saqlangan bo'lsa — o'sha;
    ustun qo'shilishidan oldin bekor qilinganlar uchun eng oxirgi qo'yilgan
    vaqt belgisidan (delivered_at → shipped_at → … → confirmed_at) topiladi."""
    prev = order.get("cancelled_from")
    if prev in REACTIVATABLE_STATUSES:
        return prev
    for status, col in (("delivered", "delivered_at"), ("shipped", "shipped_at"), ("ready", "ready_at"),
                        ("preparing", "preparing_at"), ("confirmed", "confirmed_at")):
        if order.get(col):
            return status
    return "pending"


async def reactivate_order(order_id: int) -> dict | None:
    """Bekor qilingan buyurtmani avvalgi holatiga qaytaradi — cancel_order'ning
    teskarisi, bitta tranzaksiyada: zaxiradan mahsulot qayta ayiriladi
    (bekor qilinganda qaytarilgan edi), holat avvalgisiga qo'yiladi.

    Qaytaradi: buyurtma (yangi holat bilan), mavjud bo'lmasa None. Buyurtma
    bekor qilinmagan bo'lsa — hech narsa o'zgarmaydi (ikki marta bosilsa,
    zaxira ikki marta ayirilmaydi). Chiqimlar (sovg'a/bonus/kuryer) yetkazilgan
    buyurtmalar uchun keyingi sweep'da o'zi qayta yoziladi (drop_order_expenses)."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("SELECT * FROM orders WHERE id = $1 FOR UPDATE", order_id)
            if row is None:
                return None
            order = dict(row)
            if order["status"] != "cancelled":
                return order
            target = status_before_cancel(order)
            if _took_stock(order):
                items = order["items"]
                items = json.loads(items) if isinstance(items, str) else items
                for it in items or []:
                    pid = it.get("product_id")
                    qty = it.get("quantity")
                    if pid is None or qty is None:
                        continue
                    await conn.execute(
                        "UPDATE products SET quantity = quantity - $1 WHERE id = $2",
                        float(qty), pid,
                    )
            col = _STATUS_STAMP.get(target)
            stamp = f", {col} = COALESCE({col}, CURRENT_TIMESTAMP)" if col else ""
            await conn.execute(
                f"UPDATE orders SET status = $1, cancelled_from = NULL{stamp} WHERE id = $2",
                target, order_id,
            )
            order["status"] = target
            order["cancelled_from"] = None
    return order


# Admin order editing (2026-09-30): an order can have its lines changed until
# it leaves for delivery. After "shipped" the box is packed and on the road.
# Owner, 2026-11-21 ("shu yerda buyurtmani o'zgartirish imkoniyatini qo'shib ber" — on a
# delivered order's card): a bot/site order can be corrected after it shipped or arrived
# too; stock still moves by the difference, as before shipping.
ORDER_EDITABLE_STATUSES = ("pending", "confirmed", "preparing", "ready", "shipped", "delivered")
# A manual order never moves stock, so a typo in it — the amount, the price,
# a forgotten product — can be fixed after the goods went out too (owner,
# 2026-11-08: "qo'lda buyurtma kiritishda buyurtmani o'zgartirish imkonini
# ham ishlatib ber"). Only a cancelled one stays shut; B2B has its own books.
MANUAL_EDITABLE_STATUSES = ORDER_EDITABLE_STATUSES + ("shipped", "delivered")


def order_editable(status: str | None, source: str | None) -> bool:
    if source == "b2b":
        return False
    return status in (MANUAL_EDITABLE_STATUSES if source == "manual" else ORDER_EDITABLE_STATUSES)


class OrderChangedError(Exception):
    """The order was changed (edited, cancelled, shipped) by someone else
    after the admin opened the editor — their draft is stale."""


def order_line_key(item: dict) -> tuple | None:
    """Identity of a PAID order line for stock accounting — ("set", id) or
    ("p", product_id). Aksiya bonus / gift lines return None: the editor never
    touches them, so they carry no stock delta."""
    if item.get("is_bonus") or item.get("is_gift"):
        return None
    if item.get("is_set"):
        sid = item.get("set_id") or item.get("product_id") or item.get("id")
        return ("set", int(sid)) if sid else None
    pid = item.get("product_id") or item.get("id")
    return ("p", int(pid)) if pid else None


def order_edit_deltas(old_items: list[dict], new_items: list[dict]) -> dict:
    """{line key: new qty - old qty} for every paid line whose quantity changed.
    Positive = more leaves the shelf, negative = goes back to stock."""
    totals: dict = {}
    for sign, items in ((-1, old_items), (1, new_items)):
        for it in items or []:
            key = order_line_key(it)
            if key is None:
                continue
            totals[key] = totals.get(key, 0.0) + sign * float(it.get("quantity") or 0)
    return {k: v for k, v in totals.items() if abs(v) > 1e-9}


def order_goods_total(items: list[dict]) -> float:
    return sum(float(it.get("price") or 0) * float(it.get("quantity") or 0) for it in items or [])


async def admin_update_order_items(order_id: int, original_items: list[dict],
                                   new_items: list[dict]) -> dict:
    """Replace an order's lines with an admin-edited list — atomically.

    * `original_items` is what the admin's editor started from; if the stored
      lines differ now (another admin edited it), or the order left the
      editable statuses, OrderChangedError is raised and nothing changes.
    * Customer-order stock moves by the difference only: added/increased lines
      are taken from the shelf (InsufficientStockError if there isn't enough, same rule
      as checkout), removed/decreased lines go back. Manual orders never move
      stock, matching add_manual_order. B2B sales are not editable here.
    * The total moves by the goods difference only, so the delivery fee and
      any Keto the buyer spent stay exactly as they were charged.

    Returns {"old_total", "new_total", "low_stock"}."""
    if not any(order_line_key(it) for it in new_items):
        raise ValueError("An order needs at least one paid line")
    for it in new_items:
        if float(it.get("quantity") or 0) <= 0:
            raise ValueError("Quantities must be positive")

    from config import LOW_STOCK_THRESHOLD
    low_stock: list[dict] = []

    async def _take(conn, pid: int, qty: float, buyer_id: int):
        # Same rule as checkout: what other buyers' carts hold stays theirs.
        row = await _take_stock(conn, pid, qty, buyer_id)
        new_qty = float(row["quantity"])
        threshold = row["low_stock_threshold"] if row["low_stock_threshold"] is not None else LOW_STOCK_THRESHOLD
        if new_qty + qty > threshold >= new_qty:
            low_stock.append({"product_id": pid, "name": row["name"], "quantity": new_qty})

    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("SELECT * FROM orders WHERE id = $1 FOR UPDATE", order_id)
            if row is None:
                raise OrderChangedError("order not found")
            stored = row["items"]
            stored = json.loads(stored) if isinstance(stored, str) else (stored or [])
            if not order_editable(row["status"], row.get("source")) or stored != original_items:
                raise OrderChangedError("order changed since the editor opened")

            deltas = {} if row.get("source") == "manual" else order_edit_deltas(stored, new_items)
            for (kind, ref_id), delta in deltas.items():
                if kind == "set":
                    parts = await conn.fetch(
                        "SELECT product_id, quantity FROM product_set_items WHERE set_id = $1", ref_id)
                    moves = [(p["product_id"], float(p["quantity"]) * delta) for p in parts]
                else:
                    moves = [(ref_id, delta)]
                for pid, qty in moves:
                    if qty > 0:
                        await _take(conn, pid, qty, row["user_id"])
                    elif qty < 0:
                        await conn.execute(
                            "UPDATE products SET quantity = quantity + $1 WHERE id = $2", -qty, pid)

            old_total = float(row["total"] or 0)
            new_total = old_total - order_goods_total(stored) + order_goods_total(new_items)
            if new_total < 0:
                raise ValueError("Total would go negative")
            if row.get("source") == "manual":
                # Newly added lines need the same cost snapshot as manual entry.
                # Leave historical lines (including legacy missing costs) alone.
                old_keys = {order_line_key(it) for it in stored}
                added_indices = [i for i, it in enumerate(new_items)
                                 if order_line_key(it) is not None
                                 and order_line_key(it) not in old_keys]
                snapshots = await _snapshot_order_costs(conn, [new_items[i] for i in added_indices])
                new_items = list(new_items)
                for i, item in zip(added_indices, snapshots):
                    new_items[i] = item
            await conn.execute(
                "UPDATE orders SET items = $1, total = $2 WHERE id = $3",
                json.dumps(new_items, ensure_ascii=False), new_total, order_id,
            )
    return {"old_total": old_total, "new_total": new_total, "low_stock": low_stock}


async def add_product_view(product_id: int, user_id: int | None = None):
    """Record one view of a product for analytics."""
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO product_views (product_id, user_id) VALUES ($1, $2)",
            product_id, user_id,
        )


# Display timezone — order timestamps are stored as naive UTC, but the bot
# is for the Uzbek market and admins/buyers think in local time. Override
# via env if you ever deploy elsewhere.
DISPLAY_TZ_OFFSET_HOURS = int(os.getenv("DISPLAY_TZ_OFFSET_HOURS", "5"))


def format_local_dt(dt, fmt: str = "%d.%m.%Y %H:%M") -> str:
    """Format a naive UTC datetime in the configured display timezone
    (Asia/Tashkent / UTC+5 by default). Empty string for None."""
    if dt is None:
        return ""
    from datetime import datetime, timedelta
    if isinstance(dt, datetime):
        return (dt + timedelta(hours=DISPLAY_TZ_OFFSET_HOURS)).strftime(fmt)
    return str(dt)[:16]


def now_local_for_display() -> "datetime":
    """Return a naive datetime that, when fed to format_local_dt, prints as
    *current* local time. Used when we need a fresh stamp for the buyer's
    cancellation notice (no DB column for it)."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def get_b2b_products(only_priced: bool = False) -> list[dict]:
    """The wholesale price list — admin-only by every caller's contract.

    Returns active products with their per-kg wholesale price, priced ones
    first: an admin opening the list wants to see what is ready to sell, and
    then what still needs a price put on it."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, name, name_ru, unit, quantity, category, price,
                      COALESCE(b2b_price, 0) AS b2b_price,
                      COALESCE(cost_price, 0) AS cost_price,
                      COALESCE(b2b_only, FALSE) AS b2b_only
                 FROM products
                WHERE is_active = 1
                  AND ($1::bool IS NOT TRUE OR COALESCE(b2b_price, 0) > 0)
                ORDER BY COALESCE(b2b_price, 0) > 0 DESC, category, name""",
            only_priced,
        )
        return [dict(r) for r in rows]


async def admin_search_products(query: str, limit: int = 20) -> list[dict]:
    """Find a product to edit, by uz or ru name.

    Unlike the shopper-facing search_products this includes ARCHIVED products
    (is_active = 0) — an admin looking for something to fix is often looking
    for exactly the one that was hidden from the catalogue. Plain ILIKE, no
    similarity ranking: the admin knows what the product is called, and an
    exact list beats a fuzzy one when the next tap edits a price."""
    from translit import to_old_latin
    like = f"%{to_old_latin((query or '').strip())}%"
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, name, name_ru, price, quantity, unit, is_active
                 FROM products
                WHERE name ILIKE $1 OR COALESCE(name_ru, '') ILIKE $1
                ORDER BY is_active DESC, name
                LIMIT $2""",
            like, int(limit),
        )
        return [dict(r) for r in rows]


async def set_b2b_price(product_id: int, price: float) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE products SET b2b_price = $2 WHERE id = $1", product_id, float(price)
        )


async def get_all_cost_prices() -> dict[int, float]:
    """Return {product_id: cost_price} for every product.

    Used by the Excel report to compute per-line-item profit. Cost price is
    admin-only (never exposed to buyers), and a single query is far cheaper
    than fetching each product separately while iterating order items.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, COALESCE(cost_price, 0) AS cost_price FROM products"
        )
        return {int(r["id"]): float(r["cost_price"]) for r in rows}


async def get_set_costs() -> dict[int, float]:
    """{set_id: cost_price of everything the set bundles}. A set line in an
    order carries the set's own price and no product id, so its cost has to
    be summed from its components — see bloggers.order_profit."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT i.set_id, COALESCE(SUM(COALESCE(p.cost_price, 0) * i.quantity), 0) AS cost
                 FROM product_set_items i
                 JOIN products p ON p.id = i.product_id
                GROUP BY i.set_id"""
        )
        return {int(r["set_id"]): float(r["cost"]) for r in rows}


async def get_orders_for_export(period: str = "all") -> list[dict]:
    """Return all orders in the given period with items already JSON-decoded.
    Used by reports.py to build Excel exports — sourced from the same time
    windows as get_admin_stats so the numbers match the dashboard."""
    cutoff = _period_start(period)
    async with pool.acquire() as conn:
        if cutoff is None:
            rows = await conn.fetch(
                "SELECT * FROM orders ORDER BY created_at DESC"
            )
        else:
            rows = await conn.fetch(
                "SELECT * FROM orders WHERE created_at >= $1 ORDER BY created_at DESC",
                cutoff,
            )
    out = []
    for r in rows:
        d = dict(r)
        raw = d.get("items")
        try:
            d["items_data"] = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except Exception:
            d["items_data"] = []
        out.append(d)
    return out


async def get_top_viewed_products(period: str = "all", limit: int = 5) -> list[dict]:
    """Top products by view count in the given period."""
    cutoff = _period_start(period)
    async with pool.acquire() as conn:
        if cutoff is None:
            rows = await conn.fetch(
                """SELECT v.product_id, p.name, COUNT(*) AS views
                   FROM product_views v
                   JOIN products p ON v.product_id = p.id
                   GROUP BY v.product_id, p.name
                   ORDER BY views DESC
                   LIMIT $1""",
                limit,
            )
        else:
            rows = await conn.fetch(
                """SELECT v.product_id, p.name, COUNT(*) AS views
                   FROM product_views v
                   JOIN products p ON v.product_id = p.id
                   WHERE v.viewed_at >= $1
                   GROUP BY v.product_id, p.name
                   ORDER BY views DESC
                   LIMIT $2""",
                cutoff, limit,
            )
    return [dict(r) for r in rows]


async def ban_user(user_id: int, reason: str = ""):
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO banned_users (user_id, reason) VALUES ($1, $2)
               ON CONFLICT (user_id) DO UPDATE SET reason = $2, banned_at = CURRENT_TIMESTAMP""",
            user_id, reason
        )


async def unban_user(user_id: int):
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM banned_users WHERE user_id = $1", user_id)


async def is_user_banned(user_id: int) -> bool:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT user_id FROM banned_users WHERE user_id = $1", user_id)
        return row is not None


async def get_extra_admin_ids() -> list[int]:
    """Admins added at runtime (on top of config.ADMIN_IDS' hardcoded/env
    set) — loaded once at bot startup and merged into that same list."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id FROM admins WHERE role = 'admin'")
        return [r["user_id"] for r in rows]


# Rollar: bot orqali beriladigan huquqlar. Operator ADMIN_IDS ga hech qachon
# tushmaydi — admin panel, buyurtma kartochkalari va hisobotlar unga bormaydi.
STAFF_ROLES = ("admin", "operator", "staff")


async def get_operator_ids() -> list[int]:
    """Call Centre operatorlari (config.OPERATOR_IDS ga startda yuklanadi)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id FROM admins WHERE role = 'operator' "
                                "OR (role = 'staff' AND 'callcentre' = ANY(string_to_array(sections, ',')))")
        return [r["user_id"] for r in rows]


async def get_staff_rows() -> list[dict]:
    """Cheklangan xodimlar (roles.load)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id, role, sections FROM admins WHERE role IN ('operator', 'staff')")
        return [dict(r) for r in rows]


async def get_staff_role(user_id: int) -> str | None:
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT role FROM admins WHERE user_id = $1", user_id)


async def add_admin_db(user_id: int, added_by: int, role: str = "admin", sections: str = "") -> None:
    """Qo'shadi yoki rolini almashtiradi (huquqni o'zgartirish ham shu)."""
    if role not in STAFF_ROLES:
        raise ValueError(f"unknown role {role!r}")
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO admins (user_id, added_by, role, sections) VALUES ($1, $2, $3, $4)
               ON CONFLICT (user_id) DO UPDATE SET role = EXCLUDED.role, sections = EXCLUDED.sections""",
            user_id, added_by, role, sections if role == "staff" else ""
        )


async def remove_admin_db(user_id: int) -> bool:
    """Revoke an admin added through the bot. False when there was no such
    row — i.e. a permanent (hardcoded/env) admin, which the bot can't revoke."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("DELETE FROM admins WHERE user_id = $1 RETURNING user_id", user_id)
        return row is not None


async def get_admin_profiles(admin_ids: list[int]) -> list[dict]:
    """One row per id in the live ADMIN_IDS list, enriched for the roster
    screen. Driven from the passed-in list rather than from the `admins`
    table, because that table only holds the ones added through the bot —
    the hardcoded/env admins have no row there and would otherwise be
    invisible on a screen whose whole point is showing everyone.

    `full_name` is NULL for an admin who has never opened the bot; that is
    worth surfacing, since the bot cannot push anything to them — no support
    cards, no broadcast summaries."""
    if not admin_ids:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT i.user_id,
                   u.full_name, u.username, u.phone, u.created_at AS joined_at,
                   a.added_by, a.created_at AS granted_at, a.role,
                   COALESCE(r.replies, 0) AS replies,
                   r.last_reply_at
              FROM unnest($1::bigint[]) AS i(user_id)
              LEFT JOIN users u ON u.user_id = i.user_id
              LEFT JOIN admins a ON a.user_id = i.user_id
              LEFT JOIN (
                    SELECT admin_id, COUNT(*) AS replies, MAX(created_at) AS last_reply_at
                      FROM support_messages
                     WHERE direction = 'out' AND admin_id IS NOT NULL
                     GROUP BY admin_id
              ) r ON r.admin_id = i.user_id
             ORDER BY a.created_at IS NOT NULL, a.created_at, i.user_id
            """,
            list(admin_ids),
        )
        return [dict(r) for r in rows]


async def get_courier_ids() -> list[int]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id FROM couriers UNION SELECT user_id FROM admins "
                                "WHERE role = 'staff' AND 'courier' = ANY(string_to_array(sections, ','))")
        return [r["user_id"] for r in rows]


async def add_courier_db(user_id: int, added_by: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO couriers (user_id, added_by) VALUES ($1, $2)
               ON CONFLICT (user_id) DO NOTHING""",
            user_id, added_by
        )


async def remove_courier_db(user_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM couriers WHERE user_id = $1", user_id)


async def admin_delete_product(product_id: int):
    await delete_product(product_id)


async def get_seller_stats(seller_id: int, all_stats: bool = False) -> dict:
    async with pool.acquire() as conn:
        if all_stats:
            products = await conn.fetchval(
                "SELECT COUNT(*) FROM products WHERE is_active = 1"
            )
            orders = await conn.fetchval(
                "SELECT COUNT(*) FROM orders"
            )
            completed = await conn.fetchval(
                "SELECT COUNT(*) FROM orders WHERE status = 'delivered'"
            )
            revenue = await conn.fetchval(
                f"SELECT COALESCE(SUM(total), 0) FROM orders WHERE {SALE_SQL}"
            )
        else:
            products = await conn.fetchval(
                "SELECT COUNT(*) FROM products WHERE seller_id = $1 AND is_active = 1",
                seller_id
            )
            orders = await conn.fetchval(
                "SELECT COUNT(*) FROM orders WHERE seller_id = $1",
                seller_id
            )
            completed = await conn.fetchval(
                "SELECT COUNT(*) FROM orders WHERE seller_id = $1 AND status = 'delivered'",
                seller_id
            )
            revenue = await conn.fetchval(
                f"SELECT COALESCE(SUM(total), 0) FROM orders WHERE seller_id = $1 AND {SALE_SQL}",
                seller_id
            )
        return {
            "products": products,
            "orders": orders,
            "completed": completed,
            "revenue": int(revenue),
        }


# ===== BROADCAST (scheduled tips) =====

async def daily_quiz_enabled() -> bool:
    async with pool.acquire() as conn:
        return bool(await conn.fetchval("SELECT enabled FROM daily_quiz_state WHERE id = 1"))


async def set_daily_quiz_enabled(enabled: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO daily_quiz_state (id, enabled) VALUES (1, $1)
               ON CONFLICT (id) DO UPDATE SET enabled = EXCLUDED.enabled""",
            enabled,
        )


async def daily_quiz_last_day():
    """Day of the last real (non-test) send, or None before the first."""
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT MAX(day) FROM daily_quiz_sends WHERE NOT is_test")


async def daily_quiz_sent_keys() -> set[str]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT DISTINCT item_key FROM daily_quiz_sends WHERE NOT is_test")
        return {r["item_key"] for r in rows}


async def start_daily_quiz(day, item_key: str, is_test: bool = False) -> int | None:
    """Claim the day's send before the long broadcast. None = that day is
    already taken (another pass, or a restart mid-send)."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO daily_quiz_sends (day, item_key, is_test) VALUES ($1, $2, $3)
               ON CONFLICT (day) DO NOTHING RETURNING id""",
            day, item_key, is_test,
        )


async def finish_daily_quiz(send_id: int, sent: int, failed: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE daily_quiz_sends SET sent = $2, failed = $3 WHERE id = $1",
            send_id, sent, failed,
        )


async def get_daily_quiz_send(send_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM daily_quiz_sends WHERE id = $1", send_id)
        return dict(row) if row else None


async def record_daily_quiz_answer(send_id: int, user_id: int, choice: int, correct: bool) -> bool:
    """One answer per buyer per send. False = they had already answered."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO daily_quiz_answers (send_id, user_id, choice, correct)
               VALUES ($1, $2, $3, $4)
               ON CONFLICT (send_id, user_id) DO NOTHING RETURNING send_id""",
            send_id, user_id, choice, correct,
        )
        return row is not None


async def daily_quiz_stats(send_id: int) -> tuple[int, int]:
    """(answered, answered right) for one send."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE correct) AS ok
                 FROM daily_quiz_answers WHERE send_id = $1""",
            send_id,
        )
        return int(row["n"]), int(row["ok"])


async def daily_quiz_recent(limit: int = 5) -> list[dict]:
    """The last real sends with their answer counts, newest first."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT s.id, s.day, s.item_key, s.sent, s.failed,
                      COUNT(a.user_id) AS answered,
                      COUNT(a.user_id) FILTER (WHERE a.correct) AS right_answers
                 FROM daily_quiz_sends s
                 LEFT JOIN daily_quiz_answers a ON a.send_id = s.id
                WHERE NOT s.is_test
                GROUP BY s.id
                ORDER BY s.day DESC
                LIMIT $1""",
            limit,
        )
        return [dict(r) for r in rows]


async def get_all_user_ids() -> list[int]:
    """All user IDs eligible for a broadcast (banned users excluded)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT user_id FROM users
            WHERE user_id NOT IN (SELECT user_id FROM banned_users)
        """)
        return [r["user_id"] for r in rows]


async def get_broadcast_state() -> dict:
    """Return the single broadcast-state row, creating it if missing."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM broadcast_state WHERE id = 1")
        if row is None:
            await conn.execute("INSERT INTO broadcast_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM broadcast_state WHERE id = 1")
        return dict(row)


async def advance_broadcast(new_index: int):
    """Record that a tip was just sent: move the pointer and stamp the time."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE broadcast_state SET next_index = $1, last_sent_at = (now() AT TIME ZONE 'utc') WHERE id = 1",
            new_index,
        )


async def set_broadcast_enabled(enabled: bool):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE broadcast_state SET enabled = $1 WHERE id = 1", enabled)


async def set_broadcast_index(index: int):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE broadcast_state SET next_index = $1 WHERE id = 1", index)


async def set_broadcast_warn_date(d):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE broadcast_state SET last_warn_date = $1 WHERE id = 1", d)


# ===== PRODUCT OF THE DAY (kun mahsuloti) =====

async def get_product_of_day_state() -> dict:
    """The single spotlight-state row, creating it if missing."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM product_of_day_state WHERE id = 1")
        if row is None:
            await conn.execute(
                "INSERT INTO product_of_day_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM product_of_day_state WHERE id = 1")
        return dict(row)


async def arm_product_of_day() -> bool:
    """Switch the daily spotlight on the very first time, and say whether
    this call is the one that did it."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE product_of_day_state SET armed = TRUE, enabled = TRUE "
            "WHERE id = 1 AND armed = FALSE RETURNING id")
        return row is not None


async def set_product_of_day_enabled(enabled: bool):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE product_of_day_state SET enabled = $1 WHERE id = 1", enabled)


async def bump_product_of_day_cycle() -> int:
    """Start a new pass over the catalogue once every product has had a turn."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "UPDATE product_of_day_state SET cycle = cycle + 1 WHERE id = 1 RETURNING cycle")


async def get_product_of_day_candidates(cycle: int) -> list[dict]:
    """Products that may be today's spotlight: in stock, retail, and not yet
    shown in this cycle. `views_30d` rides along so the picker can rank by
    how much attention each one is actually getting; `in_channel` says
    whether the channel has ever carried it as kun mahsuloti — the picker
    puts those that never made it there first."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT p.*, u.full_name AS seller_name, u.username AS seller_username,
                   (SELECT COUNT(*) FROM product_views v
                     WHERE v.product_id = p.id
                       AND v.viewed_at > (now() AT TIME ZONE 'utc') - INTERVAL '30 days'
                   ) AS views_30d,
                   EXISTS (SELECT 1 FROM product_of_day_log c
                            WHERE c.product_id = p.id AND c.channel_ok) AS in_channel
              FROM products p
              JOIN users u ON p.seller_id = u.user_id
             WHERE p.is_active = 1
               AND p.quantity > 0
               AND COALESCE(p.b2b_only, FALSE) = FALSE
               AND p.id NOT IN (SELECT product_id FROM product_of_day_log WHERE cycle = $1)
        """, cycle)
        return [dict(r) for r in rows]


async def get_product_of_day_recent(days: int) -> set[int]:
    """Products that were the spotlight in the last `days` days (qish_mahsulot.py)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT product_id FROM product_of_day_log "
            "WHERE sent_at > (now() AT TIME ZONE 'utc') - make_interval(days => $1)", days)
    return {r["product_id"] for r in rows}


async def record_product_of_day(product_id: int, cycle: int, sent: int, failed: int,
                                channel_ok: bool, day=None):
    """Log that this product has had its turn in this cycle, so it can never
    come up twice. `day` also closes the calendar day (a restart mid-send
    can't start it over); leave it out for a channel test or a manual skip,
    which retire the product without using up the day's real send."""
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO product_of_day_log (product_id, cycle, sent, failed, channel_ok)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (product_id, cycle) DO UPDATE
               SET sent = EXCLUDED.sent, failed = EXCLUDED.failed,
                   channel_ok = EXCLUDED.channel_ok, sent_at = (now() AT TIME ZONE 'utc')
        """, product_id, cycle, sent, failed, channel_ok)
        if day is not None:
            await conn.execute(
                "UPDATE product_of_day_state SET last_sent_date = $1, last_product_id = $2 WHERE id = 1",
                day, product_id)
        else:
            await conn.execute(
                "UPDATE product_of_day_state SET last_product_id = $1 WHERE id = 1",
                product_id)


async def get_product_of_day_log(product_id: int) -> dict | None:
    """The latest spotlight log row of a product (cycle, sent, failed, channel_ok)."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT product_id, cycle, sent, failed, channel_ok, sent_at FROM product_of_day_log "
            "WHERE product_id = $1 ORDER BY sent_at DESC NULLS LAST LIMIT 1", product_id)
    return dict(row) if row else None


async def get_product_of_day_channel_gap() -> dict:
    """Retail products the channel has never carried as kun mahsuloti:
    `in_stock` are next in line, `out_of_stock` wait for a restock."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT COUNT(*) FILTER (WHERE p.quantity > 0)       AS in_stock,
                   COUNT(*) FILTER (WHERE NOT (p.quantity > 0)) AS out_of_stock
              FROM products p
              JOIN users u ON p.seller_id = u.user_id
             WHERE p.is_active = 1
               AND COALESCE(p.b2b_only, FALSE) = FALSE
               AND NOT EXISTS (SELECT 1 FROM product_of_day_log c
                                WHERE c.product_id = p.id AND c.channel_ok)
        """)
        return {"in_stock": int(row["in_stock"] or 0), "out_of_stock": int(row["out_of_stock"] or 0)}


async def get_product_of_day_history(limit: int = 7) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT l.product_id, l.sent_at, l.sent, l.failed, l.channel_ok, p.name
              FROM product_of_day_log l
              LEFT JOIN products p ON p.id = l.product_id
             ORDER BY l.sent_at DESC
             LIMIT $1
        """, limit)
        return [dict(r) for r in rows]


# ===== CHANNEL POSTS (one content post a day) =====

async def get_channel_post_state() -> dict:
    """The single channel-post state row, creating it if missing."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM channel_post_state WHERE id = 1")
        if row is None:
            await conn.execute(
                "INSERT INTO channel_post_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM channel_post_state WHERE id = 1")
        return dict(row)


async def arm_channel_posts() -> bool:
    """Switch the daily channel post on the very first time, and say whether
    this call is the one that did it. A later /kanal_off is respected —
    `armed` stays TRUE, so nothing turns it back on behind the owner's back."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE channel_post_state SET armed = TRUE, enabled = TRUE "
            "WHERE id = 1 AND armed = FALSE RETURNING id")
        return row is not None


async def set_channel_posts_enabled(enabled: bool):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE channel_post_state SET enabled = $1 WHERE id = 1", enabled)


async def set_channel_post_position(position: int, cycle: int):
    """Move the cursor without sending anything (skip, or rewind by hand)."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE channel_post_state SET position = $1, cycle = $2 WHERE id = 1",
            position, cycle)


async def advance_channel_post(slug: str, position: int, cycle: int,
                               message_id: int | None, new_position: int,
                               new_cycle: int, day=None):
    """Log the post that just went out and move the cursor on. `day` also
    closes the calendar day, so a redeploy can't send a second post today;
    leave it out for a manual test that shouldn't use up the day."""
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO channel_post_log (slug, position, cycle, message_id)
            VALUES ($1, $2, $3, $4)
        """, slug, position, cycle, message_id)
        if day is not None:
            await conn.execute(
                "UPDATE channel_post_state SET position = $1, cycle = $2, "
                "last_sent_date = $3 WHERE id = 1",
                new_position, new_cycle, day)
        else:
            await conn.execute(
                "UPDATE channel_post_state SET position = $1, cycle = $2 WHERE id = 1",
                new_position, new_cycle)


async def get_channel_post_history(limit: int = 7) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT slug, position, cycle, message_id, sent_at
              FROM channel_post_log
             ORDER BY sent_at DESC
             LIMIT $1
        """, limit)
        return [dict(r) for r in rows]


# ===== PERSONALIZED RECOMMENDATION STATE =====

async def get_reco_state() -> dict:
    """Return the single personal-recommendation state row, creating if missing."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM personal_reco_state WHERE id = 1")
        if row is None:
            await conn.execute("INSERT INTO personal_reco_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM personal_reco_state WHERE id = 1")
        return dict(row)


async def advance_reco():
    """Record a personal-reco send: bump the rotation cycle and stamp the time."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE personal_reco_state SET cycle = cycle + 1, "
            "last_sent_at = (now() AT TIME ZONE 'utc') WHERE id = 1"
        )


async def set_reco_enabled(enabled: bool):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE personal_reco_state SET enabled = $1 WHERE id = 1", enabled)


async def get_reco_hashes(user_id: int) -> set[str]:
    """Fingerprints of every personalized message this buyer already received."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT msg_hash FROM personal_reco_sent WHERE user_id = $1", user_id
        )
        return {r["msg_hash"] for r in rows}


async def mark_reco_sent(user_id: int, msg_hash: str):
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO personal_reco_sent (user_id, msg_hash) VALUES ($1, $2) "
            "ON CONFLICT DO NOTHING",
            user_id, msg_hash,
        )


async def add_nps_response(user_id: int, score: int) -> int:
    """Record a new NPS score; the reason (if the buyer gives one) is added
    afterwards via set_nps_comment. Returns the new row's id."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO nps_responses (user_id, score) VALUES ($1, $2) RETURNING id",
            user_id, score,
        )


async def set_nps_comment(response_id: int, comment: str | None) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE nps_responses SET comment = $1 WHERE id = $2",
            comment, response_id,
        )


async def get_user_ids_with_orders() -> list[int]:
    """Buyers eligible for a personalized recommendation: users who have at
    least one real (non-manual) order and aren't banned.

    Manual orders are excluded because they're keyed under the admin's user_id
    but represent someone else's offline purchase — see get_user_orders."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT DISTINCT o.user_id
            FROM orders o
            WHERE COALESCE(o.source, 'bot') <> 'manual'
              AND o.user_id NOT IN (SELECT user_id FROM banned_users)
        """)
        return [r["user_id"] for r in rows]


async def get_user_ids_with_views_no_orders() -> list[int]:
    """Browse-only buyers: they've viewed at least one product but never
    ordered (so get_user_ids_with_orders skips them entirely). Used by the
    4-day personal reco to reach them too, via their most-viewed product
    instead of order history (owner request 2026-07-27: "barcha
    foydalanuvchilar" — everyone, not just past buyers)."""
    excluded = list(set(ADMIN_IDS) | LEADERBOARD_EXCLUDED_USER_IDS)
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT DISTINCT v.user_id
            FROM product_views v
            WHERE v.user_id IS NOT NULL
              AND v.user_id NOT IN (SELECT user_id FROM banned_users)
              AND v.user_id <> ALL($1::bigint[])
              AND NOT EXISTS (
                  SELECT 1 FROM orders o
                  WHERE o.user_id = v.user_id AND COALESCE(o.source, 'bot') <> 'manual'
              )
        """, excluded)
        return [r["user_id"] for r in rows]


async def get_user_top_viewed_products(user_id: int, limit: int = 3, recent_days: int = 30) -> list[dict]:
    """This user's most-viewed products (full rows + view_count), ranked by
    views within the last `recent_days` — so the spotlight tracks what
    they're *currently* interested in rather than freezing on whatever they
    looked at once, months ago (owner request 2026-07-27: "yangilanib
    qiziqishlarini kuzatib borishi kerak" — must adapt as interest shifts).
    Falls back to all-time views if they have none in the recent window
    (e.g. a one-time visitor who hasn't been back) — still worth reaching
    with *something* rather than nothing."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT p.*, COUNT(*) AS view_count
            FROM product_views v
            JOIN products p ON p.id = v.product_id
            WHERE v.user_id = $1 AND p.is_active = 1
              AND v.viewed_at >= NOW() - ($2 || ' days')::interval
            GROUP BY p.id
            ORDER BY view_count DESC, MAX(v.viewed_at) DESC
            LIMIT $3
        """, user_id, str(recent_days), limit)
        if not rows:
            rows = await conn.fetch("""
                SELECT p.*, COUNT(*) AS view_count
                FROM product_views v
                JOIN products p ON p.id = v.product_id
                WHERE v.user_id = $1 AND p.is_active = 1
                GROUP BY p.id
                ORDER BY view_count DESC
                LIMIT $2
            """, user_id, limit)
        return [dict(r) for r in rows]


# ===== ADMIN WEBSITE: PRODUCTS =====

async def admin_list_products(include_inactive: bool = True) -> list[dict]:
    """Every product (active and, optionally, archived) for the admin website,
    newest first. Includes image_url so the panel can show thumbnails."""
    where = "" if include_inactive else "WHERE is_active = 1"
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT * FROM products {where} ORDER BY created_at DESC, id DESC"
        )
        return [dict(r) for r in rows]


async def admin_create_product(seller_id: int, name: str, price: float, category: str,
                               unit: str = "kg", quantity: float = 0,
                               description: str = None, name_ru: str = None,
                               description_ru: str = None, cost_price: float = 0,
                               b2b_price: float = 0,
                               discount_percent: int = 0, image_url: str = None,
                               b2b_only: bool = False) -> int:
    """Insert a product from the admin website. seller_id must reference an
    existing users row (the caller ensures the admin user exists first)."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO products
                 (seller_id, name, description, price, unit, quantity, category,
                  name_ru, description_ru, cost_price, b2b_price, discount_percent, image_url, b2b_only)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) RETURNING id""",
            seller_id, name, description, price, unit, quantity, category,
            name_ru, description_ru, cost_price, b2b_price, discount_percent, image_url, b2b_only,
        )


async def ensure_user_exists(user_id: int, full_name: str = "Admin"):
    """Make sure a users row exists so a product's seller_id FK is satisfied."""
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO users (user_id, full_name) VALUES ($1, $2) ON CONFLICT (user_id) DO NOTHING",
            user_id, full_name,
        )


# ===== ADMIN WEBSITE: PRODUCT SETS (BUNDLES) =====

async def _set_with_items(conn, row) -> dict:
    """Hydrate a product_sets row with its member items and the computed
    combined ('separate') price so the UI can show set vs. original."""
    s = dict(row)
    items = await conn.fetch(
        """SELECT si.id AS item_id, si.product_id, si.quantity,
                  p.name, p.name_ru, p.price, p.unit, p.image_url, p.photo_id, p.is_active
           FROM product_set_items si
           JOIN products p ON p.id = si.product_id
           WHERE si.set_id = $1
           ORDER BY si.id""",
        s["id"],
    )
    items = [dict(i) for i in items]
    original_total = sum(float(i["price"]) * float(i["quantity"]) for i in items)
    s["items"] = items
    s["original_total"] = original_total
    s["savings"] = max(0.0, original_total - float(s["set_price"]))
    return s


async def get_sets(active_only: bool = False) -> list[dict]:
    where = "WHERE is_active = 1" if active_only else ""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT * FROM product_sets {where} ORDER BY created_at DESC, id DESC"
        )
        return [await _set_with_items(conn, r) for r in rows]

async def get_active_sets_for_catalog() -> list[dict]:
    # Returns all active sets, skipping any set whose individual items are inactive or out of stock
    sets = await get_sets(active_only=True)
    valid_sets = []
    for s in sets:
        valid = True
        for item in s["items"]:
            if item.get("is_active", 0) == 0:
                valid = False
                break
        if valid:
            valid_sets.append(s)
    return valid_sets


async def get_set(set_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM product_sets WHERE id = $1", set_id)
        return await _set_with_items(conn, row) if row else None


async def create_set(name: str, set_price: float, items: list[dict],
                     name_ru: str = None, description: str = None,
                     description_ru: str = None, image_url: str = None) -> int:
    """Create a bundle. `items` is a list of {product_id, quantity}."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            set_id = await conn.fetchval(
                """INSERT INTO product_sets
                     (name, name_ru, description, description_ru, set_price, image_url)
                   VALUES ($1,$2,$3,$4,$5,$6) RETURNING id""",
                name, name_ru, description, description_ru, set_price, image_url,
            )
            for it in items:
                await conn.execute(
                    "INSERT INTO product_set_items (set_id, product_id, quantity) VALUES ($1,$2,$3)",
                    set_id, int(it["product_id"]), float(it.get("quantity", 1)),
                )
        return set_id


async def update_set(set_id: int, *, items: list[dict] | None = None, **fields):
    """Update a set's scalar fields and, if `items` is provided, replace its
    membership wholesale."""
    allowed = {"name", "name_ru", "description", "description_ru", "set_price", "image_url", "is_active"}
    async with pool.acquire() as conn:
        async with conn.transaction():
            for key, value in fields.items():
                if key not in allowed:
                    raise ValueError(f"Invalid column for product_sets: {key}")
                await conn.execute(f"UPDATE product_sets SET {key} = $1 WHERE id = $2", value, set_id)
            if items is not None:
                await conn.execute("DELETE FROM product_set_items WHERE set_id = $1", set_id)
                for it in items:
                    await conn.execute(
                        "INSERT INTO product_set_items (set_id, product_id, quantity) VALUES ($1,$2,$3)",
                        set_id, int(it["product_id"]), float(it.get("quantity", 1)),
                    )


async def delete_set(set_id: int):
    """Hard-delete a set (its items cascade)."""
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM product_sets WHERE id = $1", set_id)


# ===== ADMIN WEBSITE: UPLOADED IMAGES =====

async def save_web_image(data: bytes, content_type: str) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO web_images (data, content_type) VALUES ($1, $2) RETURNING id",
            data, content_type,
        )


async def get_web_image(image_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT data, content_type FROM web_images WHERE id = $1", image_id
        )
        return dict(row) if row else None


# ===== DAILY DB BACKUP =====

async def get_backup_state() -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM db_backup_state WHERE id = 1")
        if row is None:
            await conn.execute("INSERT INTO db_backup_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM db_backup_state WHERE id = 1")
        return dict(row)


async def set_backup_date(d):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE db_backup_state SET last_backup_date = $1 WHERE id = 1", d)


# Tables excluded from the daily backup: FSM/session state that's meaningless
# outside a live process, and web_images (raw image bytes — would make the
# backup huge; product_media/photo_id Telegram file_ids already cover product
# photos for restore purposes).
_BACKUP_EXCLUDE_TABLES = {"fsm_state", "web_images", "photo_thumbs",   # photo_thumbs: rebuilt from the originals
                          "service_keys"}   # API keys (voice_order.py) never leave the server


async def dump_all_tables() -> dict:
    """Snapshot every table (except the ones excluded above) as plain
    JSON-able rows. Used by the daily backup job — deliberately a plain
    SELECT * per table rather than pg_dump, since pg_dump isn't installed
    in the bot's own container."""
    async with pool.acquire() as conn:
        table_rows = await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        )
        tables = sorted(r["table_name"] for r in table_rows if r["table_name"] not in _BACKUP_EXCLUDE_TABLES)

        out = {}
        for t in tables:
            rows = await conn.fetch(f"SELECT * FROM {t}")
            out[t] = [dict(r) for r in rows]
        return out


# ===== KETO GAMIFICATION (2026-07-26, test rollout — earn only) =====

async def credit_keto(user_id: int, order_id: int | None, amount: int, kind: str,
                       note: str | None = None) -> bool:
    """Add `amount` Keto to a user's balance+lifetime, logged in keto_ledger.
    Returns False (no-op) if this exact (order_id, kind='order') pair was
    already credited — the partial unique index on keto_ledger makes this
    safe to call more than once for the same order without double-paying."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            try:
                await conn.execute(
                    "INSERT INTO keto_ledger (user_id, order_id, amount, kind, note) "
                    "VALUES ($1, $2, $3, $4, $5)",
                    user_id, order_id, amount, kind, note,
                )
            except asyncpg.UniqueViolationError:
                return False
            await conn.execute(
                "UPDATE users SET keto_balance = keto_balance + $1, keto_lifetime = keto_lifetime + $1 "
                "WHERE user_id = $2",
                amount, user_id,
            )
    return True


async def count_user_delivered_orders(user_id: int) -> int:
    """Delivered orders placed BY this user through the bot/webapp themselves
    — excludes admin-entered manual/B2B orders, which carry the admin's
    user_id rather than the real buyer's."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM orders WHERE user_id = $1 AND status = 'delivered' "
            "AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b')",
            user_id,
        )


async def get_user_achievement_codes(user_id: int) -> set[str]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT code FROM user_achievements WHERE user_id = $1", user_id)
        return {r["code"] for r in rows}


async def unlock_achievement(user_id: int, code: str) -> bool:
    """Returns False if already unlocked (UNIQUE(user_id, code))."""
    async with pool.acquire() as conn:
        try:
            await conn.execute(
                "INSERT INTO user_achievements (user_id, code) VALUES ($1, $2)",
                user_id, code,
            )
            return True
        except asyncpg.UniqueViolationError:
            return False


async def get_user_achievements(user_id: int) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT code, unlocked_at FROM user_achievements WHERE user_id = $1 ORDER BY unlocked_at",
            user_id,
        )
        return [dict(r) for r in rows]


async def set_keto_pin_message_id(user_id: int, message_id: int | None) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET keto_pin_message_id = $1 WHERE user_id = $2",
            message_id, user_id,
        )


async def mark_kabinetim_intro_seen(user_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET kabinetim_intro_seen = TRUE WHERE user_id = $1",
            user_id,
        )


async def was_menu_keyboard_sent(user_id: int) -> bool:
    """Has this chat already been given the persistent 🏠/🛒 reply keyboard?
    Defaults to False for a user row that doesn't exist yet, so a brand-new
    user gets it on their very first /start."""
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT menu_keyboard_sent FROM users WHERE user_id = $1", user_id
        ))


async def mark_menu_keyboard_sent(user_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET menu_keyboard_sent = TRUE WHERE user_id = $1", user_id
        )


async def get_users_with_keto_pin() -> list[int]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id FROM users WHERE keto_pin_message_id IS NOT NULL")
        return [r["user_id"] for r in rows]


async def get_gamification_state() -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM gamification_state WHERE id = 1")
        if row is None:
            await conn.execute("INSERT INTO gamification_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM gamification_state WHERE id = 1")
        return dict(row)


async def set_gamification_enabled(enabled: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE gamification_state SET enabled = $1 WHERE id = 1", enabled)


async def set_redemption_enabled(enabled: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE gamification_state SET redemption_enabled = $1 WHERE id = 1", enabled)


# ===== SAYTDA FAOL VAQT (2026-11-15, site_time.py) =====

SITE_TIME_COLUMNS = (
    "active_seconds", "last_beat_at", "day_date", "day_seconds", "check_at", "check_token",
    "check_issued_at", "pattern", "pattern_seconds", "flagged_sid", "flags", "flagged_at",
)


async def update_site_time(user_id: int, change):
    """Run change(state) on this buyer's site_time row (created if missing)
    under a row lock, then save what it left in `state`. Returns
    (change's result, state). Two beats of the same buyer at once wait for
    each other here, so neither can count the same seconds twice.
    paid_through is not saved here — set_site_time_paid_through moves it."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO site_time (user_id) VALUES ($1) ON CONFLICT (user_id) DO NOTHING", user_id)
            row = await conn.fetchrow("SELECT * FROM site_time WHERE user_id = $1 FOR UPDATE", user_id)
            state = dict(row)
            result = change(state)
            sets = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(SITE_TIME_COLUMNS))
            await conn.execute(f"UPDATE site_time SET {sets} WHERE user_id = $1",
                               user_id, *[state.get(c) for c in SITE_TIME_COLUMNS])
    return result, state


async def set_site_time_paid_through(user_id: int, seconds: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE site_time SET paid_through = GREATEST(paid_through, $2) WHERE user_id = $1",
            user_id, seconds)


async def set_site_time_enabled(enabled: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE gamification_state SET site_time_enabled = $1 WHERE id = 1", enabled)


async def get_site_time_stats() -> dict:
    """/sayt_keto: how many took part, how much time and Keto, and how many
    sessions were stopped as scripted."""
    today = (datetime.utcnow() + timedelta(hours=5)).date()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS users,
                      COALESCE(SUM(active_seconds), 0) AS seconds,
                      COUNT(*) FILTER (WHERE day_date = $1 AND day_seconds > 0) AS today_users,
                      COALESCE(SUM(day_seconds) FILTER (WHERE day_date = $1), 0) AS today_seconds,
                      COALESCE(SUM(flags), 0) AS flags,
                      MAX(flagged_at) AS last_flag
                 FROM site_time""",
            today,
        )
        keto = await conn.fetchval(
            "SELECT COALESCE(SUM(amount), 0) FROM keto_ledger WHERE kind = 'site_time'")
    return {
        "users": int(row["users"] or 0),
        "seconds": int(row["seconds"] or 0),
        "today_users": int(row["today_users"] or 0),
        "today_seconds": int(row["today_seconds"] or 0),
        "flags": int(row["flags"] or 0),
        "last_flag": row["last_flag"],
        "keto": int(keto or 0),
    }


async def get_keto_balances_list() -> list[dict]:
    """Every user with any Keto (balance or lifetime), highest first — admin
    panel's Keto tab, so the owner can check who has how much without asking."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT user_id, username, full_name, keto_balance, keto_lifetime
               FROM users WHERE keto_balance > 0 OR keto_lifetime > 0
               ORDER BY keto_lifetime DESC, keto_balance DESC"""
        )
        return [dict(r) for r in rows]


async def set_gamification_pin_refresh_date(d) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE gamification_state SET last_pin_refresh_date = $1 WHERE id = 1", d)


async def get_keto_program_stats() -> dict:
    """Quick program-wide snapshot for /keto_status."""
    async with pool.acquire() as conn:
        users_with_keto = await conn.fetchval("SELECT COUNT(*) FROM users WHERE keto_lifetime > 0")
        total_awarded = await conn.fetchval("SELECT COALESCE(SUM(amount), 0) FROM keto_ledger")
        achievements_unlocked = await conn.fetchval("SELECT COUNT(*) FROM user_achievements")
    return {
        "users_with_keto": users_with_keto,
        "total_awarded": int(total_awarded or 0),
        "achievements_unlocked": achievements_unlocked,
    }


# ===== REFERRAL CONTEST ("Keto musobaqasi", 2026-07-30) =====

async def record_referral(referred_user_id: int, referrer_user_id: int) -> bool:
    """Log that `referrer_user_id` invited `referred_user_id`. Returns False
    (no-op) if this person was already credited to someone else — the UNIQUE
    constraint on referred_user_id makes this safe to call at most once per
    new user, no matter how many times /start ref... gets re-processed."""
    async with pool.acquire() as conn:
        try:
            await conn.execute(
                "INSERT INTO referrals (referred_user_id, referrer_user_id) VALUES ($1, $2)",
                referred_user_id, referrer_user_id,
            )
            return True
        except asyncpg.UniqueViolationError:
            return False


# ===== "BEPUL XARID" REFERAL KESHBEGI (2026-10-02, referral_program.py) =====

async def credit_welcome_keto(user_id: int, amount: int) -> bool:
    """Yangi foydalanuvchiga bir martalik start bonusi. Referal havola orqali
    kelib, award_referral'dan allaqachon Keto olgan bo'lsa — berilmaydi.
    True — shu chaqiruv bonus berdi."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            already = await conn.fetchval(
                "SELECT 1 FROM keto_ledger WHERE user_id = $1 AND kind IN ('welcome', 'referral') LIMIT 1",
                user_id,
            )
            if already:
                return False
            try:
                await conn.execute(
                    "INSERT INTO keto_ledger (user_id, order_id, amount, kind, note) "
                    "VALUES ($1, NULL, $2, 'welcome', 'Start bonusi')",
                    user_id, amount,
                )
            except asyncpg.UniqueViolationError:
                return False
            await conn.execute(
                "UPDATE users SET keto_balance = keto_balance + $1, keto_lifetime = keto_lifetime + $1 "
                "WHERE user_id = $2",
                amount, user_id,
            )
    return True


async def claim_referral_cashback(referred_user_id: int, order_id: int, amount: int) -> int | None:
    """Taklif qilingan odamning birinchi xaridi uchun keshbekni taklif
    qiluvchiga yozadi — referrals qatorini band qilish va Keto berish bitta
    tranzaksiyada. Taklif qiluvchi ID sini qaytaradi; referal bo'lmasa yoki
    keshbek avval to'langan bo'lsa — None."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            referrer_id = await conn.fetchval(
                "UPDATE referrals SET cashback_order_id = $2, cashback_amount = $3, "
                "cashback_at = CURRENT_TIMESTAMP "
                "WHERE referred_user_id = $1 AND cashback_order_id IS NULL AND cashback_eligible "
                "RETURNING referrer_user_id",
                referred_user_id, order_id, amount,
            )
            if referrer_id is None:
                return None
            await conn.execute(
                "INSERT INTO keto_ledger (user_id, order_id, amount, kind, note) "
                "VALUES ($1, $2, $3, 'referral_order', $4)",
                referrer_id, order_id, amount,
                f"Referal keshbek: user {referred_user_id}, buyurtma #{order_id}",
            )
            await conn.execute(
                "UPDATE users SET keto_balance = keto_balance + $1, keto_lifetime = keto_lifetime + $1 "
                "WHERE user_id = $2",
                amount, referrer_id,
            )
    return referrer_id


async def get_user_referral_summary(user_id: int) -> dict:
    """Mijozning "Bepul xarid" ekrani uchun: nechta taklif, nechtasi xarid
    qildi, referaldan jami qancha Keto ishladi."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS invited,
                      COUNT(cashback_order_id) AS bought,
                      COALESCE(SUM(cashback_amount), 0) AS cashback
                 FROM referrals WHERE referrer_user_id = $1""",
            user_id,
        )
    return {k: int(row[k] or 0) for k in ("invited", "bought", "cashback")}


async def get_referral_program_stats(since: datetime | None = None) -> dict:
    """Admin hisoboti uchun: taklif → xarid konversiyasi va berilgan Keto."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) AS invited,
                      COUNT(cashback_order_id) AS bought,
                      COALESCE(SUM(cashback_amount), 0) AS cashback
                 FROM referrals
                WHERE ($1::timestamp IS NULL OR created_at >= $1)""",
            since,
        )
        bonus = await conn.fetchrow(
            """SELECT COALESCE(SUM(amount) FILTER (WHERE kind = 'referral'), 0) AS referral_bonus,
                      COALESCE(SUM(amount) FILTER (WHERE kind = 'welcome'), 0)  AS welcome_bonus
                 FROM keto_ledger
                WHERE kind IN ('referral', 'welcome')
                  AND ($1::timestamp IS NULL OR created_at >= $1)""",
            since,
        )
    return {
        "invited": int(row["invited"] or 0),
        "bought": int(row["bought"] or 0),
        "cashback": int(row["cashback"] or 0),
        "referral_bonus": int(bonus["referral_bonus"] or 0),
        "welcome_bonus": int(bonus["welcome_bonus"] or 0),
    }


async def get_top_referral_earners(since: datetime | None = None, limit: int = 5) -> list[dict]:
    """Referal keshbekidan eng ko'p Keto ishlaganlar."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.referrer_user_id AS user_id, u.username, u.full_name,
                      COUNT(*) AS invites,
                      COUNT(r.cashback_order_id) AS bought,
                      COALESCE(SUM(r.cashback_amount), 0) AS cashback
                 FROM referrals r
                 JOIN users u ON u.user_id = r.referrer_user_id
                WHERE ($1::timestamp IS NULL OR r.created_at >= $1)
                GROUP BY r.referrer_user_id, u.username, u.full_name
               HAVING COUNT(r.cashback_order_id) > 0
                ORDER BY cashback DESC
                LIMIT $2""",
            since, limit,
        )
    return [dict(r) for r in rows]


async def get_recent_referrals(limit: int = 30) -> list[dict]:
    """Admin uchun: kim kimni taklif qildi, xarid qildimi, qancha keshbek."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.created_at, r.cashback_order_id, r.cashback_amount,
                      r.referrer_user_id, ru.username AS referrer_username, ru.full_name AS referrer_name,
                      r.referred_user_id, du.username AS referred_username, du.full_name AS referred_name
                 FROM referrals r
                 JOIN users ru ON ru.user_id = r.referrer_user_id
                 JOIN users du ON du.user_id = r.referred_user_id
                ORDER BY r.created_at DESC
                LIMIT $1""",
            limit,
        )
    return [dict(r) for r in rows]


async def get_referral_contest_state() -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM referral_contest_state WHERE id = 1")
        if row is None:
            await conn.execute("INSERT INTO referral_contest_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM referral_contest_state WHERE id = 1")
        return dict(row)


async def start_referral_contest(days: int, image_url: str | None,
                                  prize_1: str | None, prize_2: str | None, prize_3: str | None,
                                  video_file_id: str | None = None, image_file_id: str | None = None) -> dict:
    """(Re)launch the contest for `days` days from now. Re-arming after a
    previous run clears winners_announced/last_reminder_date so the new run
    gets its own fresh reminder cadence and end announcement.

    image_url/video_file_id/image_file_id are three independent media slots
    (website-hosted image URL, bot-uploaded video, bot-uploaded photo — see
    _contest_media() in referral_contest.py for send priority). Whichever
    admin surface calls this only manages its own slot(s); the caller is
    responsible for passing through the other slots' *current* values
    unchanged (both admin_web.py and handlers/admin.py do this) so starting
    from one interface doesn't wipe media set via the other."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE referral_contest_state SET
                active = TRUE,
                started_at = CURRENT_TIMESTAMP,
                ends_at = CURRENT_TIMESTAMP + ($1 || ' days')::INTERVAL,
                image_url = $2, prize_1 = $3, prize_2 = $4, prize_3 = $5, video_file_id = $6,
                image_file_id = $7,
                last_reminder_date = NULL, winners_announced = FALSE
            WHERE id = 1
            RETURNING *
            """,
            str(int(days)), image_url, prize_1, prize_2, prize_3, video_file_id, image_file_id,
        )
        return dict(row)


async def update_contest_media(video_file_id: str | None, image_file_id: str | None) -> None:
    """Swap the contest's bot-uploaded media without touching the timer,
    prizes, or active state — for a quick "just change the photo/video" edit
    from the bot's admin panel (owner request 2026-07-31), as opposed to
    start_referral_contest which re-arms the whole contest."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE referral_contest_state SET video_file_id = $1, image_file_id = $2 WHERE id = 1",
            video_file_id, image_file_id,
        )


async def update_contest_guide_video(guide_video_file_id: str | None) -> None:
    """Set/clear the ADDITIONAL 'how to participate' video — independent of
    the main promo photo/video slot (owner request 2026-07-31: add one, not
    replace the existing photo)."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE referral_contest_state SET guide_video_file_id = $1 WHERE id = 1",
            guide_video_file_id,
        )


async def stop_referral_contest() -> None:
    """Admin manual stop — e.g. to correct a mistaken launch. Does not clear
    the recorded referrals, just deactivates the contest and closes it out."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE referral_contest_state SET active = FALSE WHERE id = 1"
        )


async def set_contest_reminder_date(d) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE referral_contest_state SET last_reminder_date = $1 WHERE id = 1", d)


async def mark_contest_finished() -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE referral_contest_state SET active = FALSE, winners_announced = TRUE WHERE id = 1"
        )


async def get_contest_leaderboard(since, until, exclude: set[int], limit: int = 50) -> list[dict]:
    """Referral counts within [since, until], ranked highest first. Excludes
    admin/internal accounts as both referrer and referred (mirrors
    gamification._is_eligible / LEADERBOARD_EXCLUDED_USER_IDS)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT r.referrer_user_id AS user_id, COUNT(*) AS invites,
                   u.username, u.full_name
            FROM referrals r
            JOIN users u ON u.user_id = r.referrer_user_id
            WHERE r.created_at >= $1 AND r.created_at <= $2
              AND r.referrer_user_id != ALL($3::BIGINT[])
              AND r.referred_user_id != ALL($3::BIGINT[])
            GROUP BY r.referrer_user_id, u.username, u.full_name
            ORDER BY invites DESC, MIN(r.created_at) ASC
            LIMIT $4
            """,
            since, until, list(exclude), limit,
        )
        return [dict(r) for r in rows]


async def get_user_referral_count(user_id: int, since, until) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM referrals WHERE referrer_user_id = $1 AND created_at >= $2 AND created_at <= $3",
            user_id, since, until,
        )


# ===== META LEAD ADS (2026-08-22) =====
# Backing store for meta_leads.py — see that module's docstring for why the
# integration polls the Graph API instead of taking a webhook.

async def meta_lead_seen(lead_id: str) -> bool:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM meta_leads WHERE lead_id = $1)", lead_id
        )


async def save_meta_lead(*, lead_id, form_id=None, form_name=None, full_name=None,
                         phone=None, email=None, campaign_name=None, ad_name=None,
                         created_time=None, raw=None):
    """Insert one lead. ON CONFLICT DO NOTHING because two overlapping polls
    (a slow sweep still running when the next tick fires) must not double-write
    — the insert, not the read, is what guarantees each lead notifies once."""
    import json as _json
    from datetime import datetime as _dt

    if isinstance(created_time, str) and created_time:
        try:
            created_time = _dt.fromisoformat(created_time.replace("Z", "+00:00"))
        except ValueError:
            created_time = None

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO meta_leads (lead_id, form_id, form_name, full_name, phone,
                                    email, campaign_name, ad_name, raw, created_time)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb, $10)
            ON CONFLICT (lead_id) DO NOTHING
            """,
            lead_id, form_id, form_name, full_name, phone, email,
            campaign_name, ad_name,
            _json.dumps(raw, ensure_ascii=False, default=str) if raw is not None else None,
            created_time,
        )


async def mark_meta_lead_handled(lead_id: str, admin_id: int) -> bool:
    """Claim a lead. Returns False when another admin already claimed it —
    the WHERE handled_by IS NULL makes that race a database-level decision
    rather than a read-then-write both callers can win."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE meta_leads SET handled_by = $2, handled_at = NOW()
            WHERE lead_id = $1 AND handled_by IS NULL
            RETURNING lead_id
            """,
            lead_id, admin_id,
        )
        return row is not None


async def get_meta_lead(lead_id: str) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM meta_leads WHERE lead_id = $1", lead_id)
        return dict(row) if row else None


async def get_recent_meta_leads(limit: int = 10) -> list:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM meta_leads ORDER BY created_time DESC NULLS LAST, received_at DESC LIMIT $1",
            limit,
        )
        return [dict(r) for r in rows]


async def count_meta_leads() -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT COUNT(*) FROM meta_leads")


async def get_meta_leads_summary() -> dict:
    """Lead counters for the admin panel's Reklama tab. One aggregate query
    instead of counting a fetched list — the table only grows, and the panel
    asks for this on every period switch. "Today" is the Tashkent day, not the
    UTC one, so the number matches what the shop actually worked through."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (
                       WHERE COALESCE(created_time, received_at)
                             >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Tashkent')
                                AT TIME ZONE 'Asia/Tashkent'
                   ) AS today,
                   COUNT(*) FILTER (WHERE handled_by IS NULL) AS unhandled
            FROM meta_leads
        """)
        return {"total": row["total"], "today": row["today"], "unhandled": row["unhandled"]}


# ===== AKSIYA / BONUS (2026-08-31) =====
# Backing store for promotions.py. A promotion is created inactive and only
# becomes visible to buyers once an admin presses "Boshlash" (start_promotion),
# which is also what stamps started_at/ends_at — the `days` column is just the
# saved default, so re-starting an old campaign gives it a fresh window.


async def get_promotion(promo_id: int) -> dict | None:
    """One promotion with its bonus rules (each rule carries the trigger and
    bonus product names/units already joined in, so callers never have to
    round-trip products themselves)."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM promotions WHERE id = $1", promo_id)
        if row is None:
            return None
        promo = dict(row)
        promo["bonuses"] = await _fetch_promo_bonuses(conn, promo_id)
        return promo


async def get_active_promotion() -> dict | None:
    """The single running campaign, or None. Also self-heals an expired one:
    a promotion whose ends_at has passed is reported as inactive even if the
    scheduler hasn't ticked yet, so a restart-during-expiry can never leave a
    stale banner up in the bot or Mini App."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM promotions WHERE active AND (ends_at IS NULL OR ends_at > CURRENT_TIMESTAMP) LIMIT 1"
        )
        if row is None:
            return None
        promo = dict(row)
        promo["bonuses"] = await _fetch_promo_bonuses(conn, promo["id"])
        return promo


async def list_promotions() -> list[dict]:
    """Every campaign ever created, running one first — the admin panel's list."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM promotions ORDER BY active DESC, created_at DESC")
        out = []
        for row in rows:
            promo = dict(row)
            promo["bonuses"] = await _fetch_promo_bonuses(conn, promo["id"])
            out.append(promo)
        return out


async def _fetch_promo_bonuses(conn, promo_id: int) -> list[dict]:
    rows = await conn.fetch(
        """
        SELECT b.*,
               tp.name AS trigger_name, tp.name_ru AS trigger_name_ru, tp.unit AS trigger_unit,
               bp.name AS bonus_name,   bp.name_ru AS bonus_name_ru,   bp.unit AS bonus_product_unit,
               -- The bonus product's real shelf price, so the cart can show it
               -- struck through next to 0 ("you're getting 25 000 so'm free")
               -- instead of a bare "bepul" that reads as worth nothing.
               bp.price AS bonus_price, bp.photo_id AS bonus_photo_id
        FROM promotion_bonuses b
        JOIN products tp ON tp.id = b.trigger_product_id
        JOIN products bp ON bp.id = b.bonus_product_id
        WHERE b.promo_id = $1
        ORDER BY b.id
        """,
        promo_id,
    )
    return [dict(r) for r in rows]


async def create_promotion(name: str, name_ru: str | None, conditions: str | None,
                           conditions_ru: str | None, days: int,
                           image_url: str | None, bonus_mode: str = "scaled") -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO promotions (name, name_ru, conditions, conditions_ru, days, image_url, bonus_mode)
               VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id""",
            name, name_ru, conditions, conditions_ru, int(days), image_url, bonus_mode,
        )


async def update_promotion(promo_id: int, **fields) -> None:
    """Partial update. Editing a running campaign is allowed on purpose (fix a
    typo in the shartlar mid-flight) — only `days` needs a restart to take
    effect, since ends_at was already stamped at launch."""
    allowed = {"name", "name_ru", "conditions", "conditions_ru", "days", "image_url", "bonus_mode"}
    sets, values = [], []
    for key, value in fields.items():
        if key in allowed:
            values.append(value)
            sets.append(f"{key} = ${len(values)}")
    if not sets:
        return
    values.append(promo_id)
    async with pool.acquire() as conn:
        await conn.execute(
            f"UPDATE promotions SET {', '.join(sets)} WHERE id = ${len(values)}", *values
        )


async def set_promotion_bonuses(promo_id: int, rules: list[dict]) -> None:
    """Replace this campaign's whole bonus-rule list in one transaction.

    Same replace-don't-merge approach product_set_items already uses: the
    admin form always submits the complete list, so a row deleted in the UI
    has to disappear here too."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM promotion_bonuses WHERE promo_id = $1", promo_id)
            for rule in rules:
                await conn.execute(
                    """INSERT INTO promotion_bonuses
                       (promo_id, trigger_product_id, trigger_quantity, bonus_product_id,
                        bonus_amount, bonus_unit, bonus_stock_qty, max_bonus_amount)
                       VALUES ($1, $2, $3, $4, $5, $6, $7, $8)""",
                    promo_id,
                    int(rule["trigger_product_id"]), float(rule["trigger_quantity"]),
                    int(rule["bonus_product_id"]), float(rule["bonus_amount"]),
                    rule["bonus_unit"], float(rule["bonus_stock_qty"]),
                    rule.get("max_bonus_amount"),
                )


async def start_promotion(promo_id: int, days: int | None = None) -> dict | None:
    """Launch (or relaunch) one campaign (`days=0` means until stopped), and stop
    every other one — only a single aksiya runs at a time (a partial unique
    index on `active` backs this up). Clears announced_at so a relaunch can
    send its announcement again."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            if days is None:
                days = await conn.fetchval("SELECT days FROM promotions WHERE id = $1", promo_id)
            if days is None:
                return None
            if int(days) < 0:
                raise ValueError("days must be non-negative")
            await conn.execute("UPDATE promotions SET active = FALSE WHERE active AND id != $1", promo_id)
            row = await conn.fetchrow(
                """UPDATE promotions SET
                       active = TRUE, days = $2,
                       started_at = CURRENT_TIMESTAMP,
                       ends_at = CASE WHEN $2 = 0 THEN NULL
                                      ELSE CURRENT_TIMESTAMP + ($3 || ' days')::INTERVAL END,
                       announced_at = NULL
                   WHERE id = $1 RETURNING id""",
                promo_id, int(days), str(int(days)),
            )
    if row is None:
        return None
    return await get_promotion(promo_id)


async def stop_promotion(promo_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE promotions SET active = FALSE WHERE id = $1", promo_id)


async def delete_promotion(promo_id: int) -> None:
    """Hard delete — bonus rules cascade. Past orders keep their bonus lines
    regardless: those are frozen into orders.items as plain JSON at checkout,
    not looked up from here."""
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM promotions WHERE id = $1", promo_id)


async def mark_promotion_announced(promo_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE promotions SET announced_at = CURRENT_TIMESTAMP WHERE id = $1", promo_id
        )


async def expire_promotions() -> list[dict]:
    """Deactivate every campaign whose window has closed. Returns the ones
    that just ended, so the scheduler can tell the admins."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """UPDATE promotions SET active = FALSE
               WHERE active AND ends_at IS NOT NULL AND ends_at <= CURRENT_TIMESTAMP
               RETURNING *"""
        )
        return [dict(r) for r in rows]


async def get_bonus_trigger_product_ids() -> set[int]:
    """Product ids that trigger a bonus under the currently running campaign —
    what the catalog and Mini App use to stamp a "🎁 Bonus" badge on a card
    without loading the whole rule set per product."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT DISTINCT b.trigger_product_id
               FROM promotion_bonuses b JOIN promotions p ON p.id = b.promo_id
               WHERE p.active AND (p.ends_at IS NULL OR p.ends_at > CURRENT_TIMESTAMP)"""
        )
        return {r["trigger_product_id"] for r in rows}


async def set_promotion_showcase(promo_id: int, enabled: bool) -> None:
    """Turn the daily 3-bonus announcement on/off for one campaign, without
    touching the campaign itself — the "it's getting annoying" switch."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE promotions SET showcase_enabled = $2 WHERE id = $1", promo_id, enabled
        )


async def advance_promotion_showcase(promo_id: int, new_cursor: int, on_date) -> None:
    """Claim today's showcase and move the cursor along. Called BEFORE the
    fan-out so a crash halfway through cannot re-announce to everyone."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE promotions SET showcase_cursor = $2, last_showcase_date = $3 WHERE id = $1",
            promo_id, new_cursor, on_date,
        )


async def record_promotion_showcase(promo_id: int, sent: int, failed: int) -> None:
    """Store how the fan-out went, so tomorrow's "did it go out?" has an answer
    that outlives the log buffer."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE promotions SET last_showcase_sent = $2, last_showcase_failed = $3,"
            " last_showcase_at = CURRENT_TIMESTAMP WHERE id = $1",
            promo_id, int(sent), int(failed),
        )


async def release_promotion_showcase(promo_id: int, old_cursor: int) -> None:
    """Give today back when the fan-out reached nobody at all.

    The day is claimed up front to prevent a double send, but that also means
    a fan-out that fails wholesale (every message rejected, the bot token
    rate-limited, the network gone) silently burns the day. Zero deliveries is
    not a send, so the claim is rolled back and the next tick retries."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE promotions SET showcase_cursor = $2, last_showcase_date = NULL"
            " WHERE id = $1",
            promo_id, int(old_cursor),
        )

# ===== BLOGERLAR (influencer partner programme, 2026-09-01) =====
# Business rules live in bloggers.py — this layer is only storage. See the
# CREATE TABLE block in init_db for what each column means.

_BLOGGER_EDITABLE = {"name", "code", "user_id", "contact", "note", "percent", "max_orders", "active"}

# Orders that never belong to a blogger: admin-keyed offline entries and B2B
# wholesale rows carry an admin's user_id, not a real buyer's.
_REAL_ORDER = "COALESCE(o.source, 'bot') NOT IN ('manual', 'b2b')"


async def create_blogger(name: str, code: str, user_id: int | None = None,
                          contact: str | None = None, note: str | None = None,
                          percent: float = 10.0, max_orders: int = 10) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO bloggers (name, code, user_id, contact, note, percent, max_orders)
               VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id""",
            name, code, user_id, contact, note, percent, max_orders,
        )


async def update_blogger(blogger_id: int, **fields) -> None:
    """Partial update. Unknown keys are ignored rather than raising, same
    contract as update_product."""
    sets, args = [], []
    for key, value in fields.items():
        if key not in _BLOGGER_EDITABLE:
            continue
        args.append(value)
        sets.append(f"{key} = ${len(args)}")
    if not sets:
        return
    args.append(blogger_id)
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE bloggers SET {', '.join(sets)} WHERE id = ${len(args)}", *args)


async def delete_blogger(blogger_id: int) -> None:
    """Hard delete — referrals and earning rows cascade. Keto already paid to
    the blogger stays paid: that lives in users.keto_balance / keto_ledger,
    which this never touches."""
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM bloggers WHERE id = $1", blogger_id)


async def get_blogger(blogger_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM bloggers WHERE id = $1", blogger_id)
        return dict(row) if row else None


async def get_blogger_by_code(code: str) -> dict | None:
    """Case-insensitive: a blogger's link gets retyped and re-shared by hand,
    so ?start=Aziza must resolve the same as ?start=aziza."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM bloggers WHERE LOWER(code) = LOWER($1)", code)
        return dict(row) if row else None


async def get_blogger_by_user_id(user_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM bloggers WHERE user_id = $1", user_id)
        return dict(row) if row else None


async def get_blogger_user_ids() -> set[int]:
    """Telegram ids of every active blogger — used to decide whether to show
    the "Bloger kabineti" entry and to open Keto redemption for them."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id FROM bloggers WHERE active AND user_id IS NOT NULL")
        return {int(r["user_id"]) for r in rows}


async def get_bloggers_with_stats() -> list[dict]:
    """Every blogger + their headline numbers, for the admin panel list."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(f"""
            SELECT b.*,
                   u.full_name AS tg_name, u.username AS tg_username,
                   COALESCE(u.keto_balance, 0) AS balance,
                   (SELECT COUNT(*) FROM blogger_referrals r WHERE r.blogger_id = b.id) AS referred_count,
                   (SELECT COUNT(*) FROM orders o
                      JOIN blogger_referrals r ON r.user_id = o.user_id
                     WHERE r.blogger_id = b.id AND {_REAL_ORDER}) AS orders_count,
                   (SELECT COALESCE(SUM(o.total), 0) FROM orders o
                      JOIN blogger_referrals r ON r.user_id = o.user_id
                     WHERE r.blogger_id = b.id AND o.status = 'delivered' AND {_REAL_ORDER}) AS revenue,
                   (SELECT COALESCE(SUM(e.amount), 0) FROM blogger_earnings e
                     WHERE e.blogger_id = b.id) AS earned,
                   (SELECT COALESCE(SUM(e.amount), 0) FROM blogger_earnings e
                     WHERE e.blogger_id = b.id AND NOT e.credited) AS pending
              FROM bloggers b
              LEFT JOIN users u ON u.user_id = b.user_id
             ORDER BY b.active DESC, b.created_at DESC
        """)
        return [dict(r) for r in rows]


async def record_blogger_referral(blogger_id: int, user_id: int) -> bool:
    """Tie a brand-new buyer to the blogger whose link they came through.
    Returns False if they already belong to someone — UNIQUE(user_id) means
    the first link a person opens is the only one that ever counts."""
    async with pool.acquire() as conn:
        try:
            await conn.execute(
                "INSERT INTO blogger_referrals (blogger_id, user_id) VALUES ($1, $2)",
                blogger_id, user_id,
            )
            return True
        except (asyncpg.UniqueViolationError, asyncpg.ForeignKeyViolationError):
            return False


async def get_blogger_for_buyer(user_id: int) -> dict | None:
    """The blogger this buyer was referred by (row from `bloggers`), or None."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT b.* FROM bloggers b
                 JOIN blogger_referrals r ON r.blogger_id = b.id
                WHERE r.user_id = $1""",
            user_id,
        )
        return dict(row) if row else None


async def count_blogger_earnings_for_buyer(blogger_id: int, user_id: int) -> int:
    """How many of this buyer's orders have already paid the blogger — the
    counter the `max_orders` cap is checked against."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM blogger_earnings WHERE blogger_id = $1 AND user_id = $2",
            blogger_id, user_id,
        )


async def add_blogger_earning(blogger_id: int, order_id: int, user_id: int, order_no: int,
                               order_total: float, profit: float, percent: float,
                               amount: int, credited: bool) -> bool:
    """Record one payout. Returns False if this order already paid out —
    UNIQUE(order_id) is what makes award_for_order safe to call repeatedly."""
    async with pool.acquire() as conn:
        try:
            await conn.execute(
                """INSERT INTO blogger_earnings
                       (blogger_id, order_id, user_id, order_no, order_total, profit, percent, amount, credited)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)""",
                blogger_id, order_id, user_id, order_no, order_total, profit, percent, amount, credited,
            )
            return True
        except asyncpg.UniqueViolationError:
            return False


async def get_uncredited_blogger_earnings(blogger_id: int) -> list[dict]:
    """Payouts recorded while the blogger had no Telegram id on file — they
    get settled into their Keto balance as soon as an admin fills it in."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM blogger_earnings WHERE blogger_id = $1 AND NOT credited ORDER BY id",
            blogger_id,
        )
        return [dict(r) for r in rows]


async def mark_blogger_earning_credited(earning_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE blogger_earnings SET credited = TRUE WHERE id = $1", earning_id)


async def get_blogger_referred_buyers(blogger_id: int) -> list[dict]:
    """Who this blogger brought in, with each person's order count, how much
    they've spent and how much the blogger earned from them."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(f"""
            SELECT r.user_id, r.created_at AS joined_at,
                   u.full_name, u.username, u.phone,
                   (SELECT COUNT(*) FROM orders o
                     WHERE o.user_id = r.user_id AND {_REAL_ORDER}) AS orders_count,
                   (SELECT COUNT(*) FROM orders o
                     WHERE o.user_id = r.user_id AND o.status = 'delivered' AND {_REAL_ORDER}) AS delivered_count,
                   (SELECT COALESCE(SUM(o.total), 0) FROM orders o
                     WHERE o.user_id = r.user_id AND o.status = 'delivered' AND {_REAL_ORDER}) AS spent,
                   (SELECT COALESCE(SUM(e.amount), 0) FROM blogger_earnings e
                     WHERE e.blogger_id = r.blogger_id AND e.user_id = r.user_id) AS earned
              FROM blogger_referrals r
              LEFT JOIN users u ON u.user_id = r.user_id
             WHERE r.blogger_id = $1
             ORDER BY r.created_at DESC
        """, blogger_id)
        return [dict(r) for r in rows]


async def get_blogger_orders(blogger_id: int, limit: int = 300) -> list[dict]:
    """Every order placed by this blogger's referred buyers, newest first,
    with the payout it produced (NULL when it didn't pay — not delivered yet,
    over the per-buyer cap, or zero profit)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(f"""
            SELECT o.id, o.user_id, o.created_at, o.total, o.status,
                   u.full_name, u.username,
                   e.amount AS earned, e.profit, e.order_no
              FROM orders o
              JOIN blogger_referrals r ON r.user_id = o.user_id
              LEFT JOIN users u ON u.user_id = o.user_id
              LEFT JOIN blogger_earnings e ON e.order_id = o.id AND e.blogger_id = r.blogger_id
             WHERE r.blogger_id = $1 AND {_REAL_ORDER}
             ORDER BY o.created_at DESC
             LIMIT $2
        """, blogger_id, limit)
        return [dict(r) for r in rows]


async def get_blogger_summary(blogger_id: int) -> dict:
    """Headline numbers for one blogger — used by their own in-bot cabinet."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(f"""
            SELECT (SELECT COUNT(*) FROM blogger_referrals r WHERE r.blogger_id = $1) AS referred_count,
                   (SELECT COUNT(*) FROM orders o
                      JOIN blogger_referrals r ON r.user_id = o.user_id
                     WHERE r.blogger_id = $1 AND {_REAL_ORDER}) AS orders_count,
                   (SELECT COUNT(*) FROM orders o
                      JOIN blogger_referrals r ON r.user_id = o.user_id
                     WHERE r.blogger_id = $1 AND o.status = 'delivered' AND {_REAL_ORDER}) AS delivered_count,
                   (SELECT COALESCE(SUM(o.total), 0) FROM orders o
                      JOIN blogger_referrals r ON r.user_id = o.user_id
                     WHERE r.blogger_id = $1 AND o.status = 'delivered' AND {_REAL_ORDER}) AS revenue,
                   (SELECT COALESCE(SUM(e.amount), 0) FROM blogger_earnings e
                     WHERE e.blogger_id = $1) AS earned,
                   (SELECT COALESCE(SUM(e.amount), 0) FROM blogger_earnings e
                     WHERE e.blogger_id = $1 AND NOT e.credited) AS pending
        """, blogger_id)
        return dict(row) if row else {}


# ===== KUNLIK QIZIQISH ESLATMASI (2026-09-01) =====

async def get_interest_state() -> dict:
    """The single daily-interest state row, creating it if missing."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM interest_nudge_state WHERE id = 1")
        if row is None:
            await conn.execute("INSERT INTO interest_nudge_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM interest_nudge_state WHERE id = 1")
        return dict(row)


async def set_interest_enabled(enabled: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE interest_nudge_state SET enabled = $1 WHERE id = 1", enabled)


async def advance_interest(on_date, cycle: int) -> None:
    """Claim today and move the copy rotation along — called BEFORE the
    fan-out, so a crash mid-send can't re-nudge everyone on the next tick."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE interest_nudge_state SET last_sent_date = $1, cycle = $2 WHERE id = 1",
            on_date, cycle,
        )


async def get_user_ids_with_views(recent_days: int = 30) -> list[int]:
    """Everyone we know a current interest for: they've opened at least one
    still-active product in the window. Admin/internal accounts excluded, the
    same set the activity dashboard leaves out."""
    excluded = _activity_excluded_ids()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT DISTINCT v.user_id
              FROM product_views v
              JOIN products p ON p.id = v.product_id AND p.is_active = 1
              JOIN users u ON u.user_id = v.user_id
             WHERE v.user_id IS NOT NULL
               AND v.user_id <> ALL($1::bigint[])
               AND v.viewed_at >= NOW() - ($2 || ' days')::interval
               AND u.user_id NOT IN (SELECT user_id FROM banned_users)
        """, excluded, str(recent_days))
        return [int(r["user_id"]) for r in rows]


# ===== SUPPORT YOZISHMALARI (2026-09-01) =====

async def log_support_message(user_id: int, direction: str, text: str,
                               admin_id: int | None = None,
                               order_id: int | None = None) -> int | None:
    """Record one side of a support exchange. Best-effort by contract — the
    callers wrap it, because failing to log must never stop a real message
    from reaching a buyer."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO support_messages (user_id, direction, text, admin_id, order_id)
               VALUES ($1, $2, $3, $4, $5) RETURNING id""",
            user_id, direction, text[:4000], admin_id, order_id,
        )


async def mark_support_answered(user_id: int) -> int:
    """Close out every open question from this buyer. Returns how many were
    waiting — the admin screens use that to show a "javob kutilmoqda" count."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """UPDATE support_messages SET answered_at = CURRENT_TIMESTAMP
                WHERE user_id = $1 AND direction = 'in' AND answered_at IS NULL
             RETURNING id""",
            user_id,
        )
        return len(rows)


async def get_support_threads(limit: int = 30, only_open: bool = False) -> list[dict]:
    """One row per buyer who has ever written in: their latest message, how
    many are still unanswered, and who last replied."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            WITH threads AS (
                SELECT user_id,
                       MAX(created_at) AS last_at,
                       COUNT(*) FILTER (WHERE direction = 'in' AND answered_at IS NULL) AS open_count,
                       COUNT(*) FILTER (WHERE direction = 'in') AS in_count,
                       COUNT(*) FILTER (WHERE direction = 'out') AS out_count
                  FROM support_messages
                 GROUP BY user_id
            )
            SELECT t.*, u.full_name, u.username, u.phone,
                   (SELECT s.text FROM support_messages s
                     WHERE s.user_id = t.user_id ORDER BY s.created_at DESC, s.id DESC LIMIT 1) AS last_text,
                   (SELECT s.direction FROM support_messages s
                     WHERE s.user_id = t.user_id ORDER BY s.created_at DESC, s.id DESC LIMIT 1) AS last_direction,
                   (SELECT s.admin_id FROM support_messages s
                     WHERE s.user_id = t.user_id AND s.direction = 'out'
                     ORDER BY s.created_at DESC, s.id DESC LIMIT 1) AS last_admin_id
              FROM threads t
              LEFT JOIN users u ON u.user_id = t.user_id
             WHERE ($1::bool IS NOT TRUE OR t.open_count > 0)
             ORDER BY t.open_count > 0 DESC, t.last_at DESC
             LIMIT $2
        """, only_open, limit)
        return [dict(r) for r in rows]


async def get_support_thread(user_id: int, limit: int = 40) -> list[dict]:
    """One buyer's exchange, oldest first — the reading order of a chat."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM (
                   SELECT * FROM support_messages WHERE user_id = $1
                   ORDER BY created_at DESC, id DESC LIMIT $2
               ) s ORDER BY created_at, id""",
            user_id, limit,
        )
        return [dict(r) for r in rows]


async def count_open_support() -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM support_messages WHERE direction = 'in' AND answered_at IS NULL"
        )


# ----- relay copies: the same question sitting in several admins' chats -----

async def record_support_relay(buyer_id: int, admin_id: int, chat_id: int,
                               message_id: int, body: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO support_relay_copies (buyer_id, admin_id, chat_id, message_id, body)
               VALUES ($1, $2, $3, $4, $5)""",
            buyer_id, admin_id, chat_id, message_id, body[:4000],
        )


async def open_support_relays(buyer_id: int) -> list[dict]:
    """Every still-live copy of this buyer's question, oldest first."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM support_relay_copies
                WHERE buyer_id = $1 AND closed_at IS NULL ORDER BY id""",
            buyer_id,
        )
        return [dict(r) for r in rows]


async def close_support_relays(buyer_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE support_relay_copies SET closed_at = CURRENT_TIMESTAMP"
            " WHERE buyer_id = $1 AND closed_at IS NULL",
            buyer_id,
        )


# ----- claims: one admin at a time may be writing the answer -----

SUPPORT_CLAIM_TTL_MINUTES = 15


async def claim_support(buyer_id: int, admin_id: int) -> int:
    """Take this buyer's question, or report who already has it.

    Returns the admin who holds the claim afterwards: `admin_id` when the
    claim was won (including re-taking one you already held), someone else's
    id when they got there first. A claim left untouched for
    SUPPORT_CLAIM_TTL_MINUTES is up for grabs again — otherwise an admin who
    taps "Javob berish" and then walks away freezes the buyer's question for
    everyone, which is worse than the double-reply this is preventing."""
    async with pool.acquire() as conn:
        held = await conn.fetchval(
            f"""
            INSERT INTO support_claims (buyer_id, admin_id) VALUES ($1, $2)
            ON CONFLICT (buyer_id) DO UPDATE
               SET admin_id = EXCLUDED.admin_id, claimed_at = CURRENT_TIMESTAMP
             WHERE support_claims.admin_id = EXCLUDED.admin_id
                OR support_claims.claimed_at
                   < CURRENT_TIMESTAMP - INTERVAL '{SUPPORT_CLAIM_TTL_MINUTES} minutes'
            RETURNING admin_id
            """,
            buyer_id, admin_id,
        )
        if held is not None:
            return int(held)
        # The DO UPDATE's WHERE filtered us out — somebody else is on it.
        current = await conn.fetchval(
            "SELECT admin_id FROM support_claims WHERE buyer_id = $1", buyer_id
        )
        return int(current) if current is not None else admin_id


async def support_claim_holder(buyer_id: int) -> int | None:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            f"""SELECT admin_id FROM support_claims
                 WHERE buyer_id = $1
                   AND claimed_at
                       >= CURRENT_TIMESTAMP - INTERVAL '{SUPPORT_CLAIM_TTL_MINUTES} minutes'""",
            buyer_id,
        )


async def release_support_claim(buyer_id: int, admin_id: int | None = None) -> None:
    """Give the question back. Passing admin_id keeps one admin's cancel from
    clearing a claim that has since been taken over by someone else."""
    async with pool.acquire() as conn:
        if admin_id is None:
            await conn.execute("DELETE FROM support_claims WHERE buyer_id = $1", buyer_id)
        else:
            await conn.execute(
                "DELETE FROM support_claims WHERE buyer_id = $1 AND admin_id = $2",
                buyer_id, admin_id,
            )


async def is_support_answered(buyer_id: int) -> bool:
    """True when nothing from this buyer is still waiting for a reply."""
    async with pool.acquire() as conn:
        return not await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM support_messages"
            " WHERE user_id = $1 AND direction = 'in' AND answered_at IS NULL)",
            buyer_id,
        )


async def last_support_reply(buyer_id: int) -> dict | None:
    """The most recent outbound reply to this buyer — who wrote it and what
    it said, for showing the other admins what has already been answered."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT text, admin_id, created_at FROM support_messages
                WHERE user_id = $1 AND direction = 'out'
                ORDER BY created_at DESC, id DESC LIMIT 1""",
            buyer_id,
        )
        return dict(row) if row else None


# ===== REKLAMA MANBASI (ad deep-link attribution, ad_sources.py) =====
# Business rules live in ad_sources.py — this layer is only storage.

async def record_ad_referral(user_id: int, source: str, payload: str | None = None) -> bool:
    """Tie a brand-new user to the ad link they arrived through. False when
    they already have a source — PRIMARY KEY(user_id) means the first ad a
    person clicks is the only one that ever counts."""
    async with pool.acquire() as conn:
        try:
            await conn.execute(
                "INSERT INTO ad_referrals (user_id, source, payload) VALUES ($1, $2, $3)",
                user_id, source, payload,
            )
            return True
        except (asyncpg.UniqueViolationError, asyncpg.ForeignKeyViolationError):
            return False


async def get_meta_ads_token() -> str | None:
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT ads_token FROM meta_ads_state WHERE id = 1")


async def set_meta_ads_token(token: str | None, admin_id: int) -> None:
    """None — o'chiradi (env'dagi token, bo'lsa, yana ishlay boshlaydi)."""
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO meta_ads_state (id, ads_token, updated_by, updated_at)
               VALUES (1, $1, $2, NOW() AT TIME ZONE 'UTC')
               ON CONFLICT (id) DO UPDATE
                   SET ads_token = $1, updated_by = $2, updated_at = NOW() AT TIME ZONE 'UTC'""",
            token, admin_id,
        )


# ===== Instagram/Facebook izohlari (meta_comments.py) =====

def _jsonish(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return value


def _comment_row(row) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d["tg_messages"] = _jsonish(d.get("tg_messages"), [])
    return d


async def get_meta_comments_state() -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM meta_comments_state WHERE id = 1")
        if row is None:
            await conn.execute(
                "INSERT INTO meta_comments_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
            row = await conn.fetchrow("SELECT * FROM meta_comments_state WHERE id = 1")
    d = dict(row)
    d["kb"] = _jsonish(d.get("kb"), {})
    return d


async def set_meta_comments_token(token: str | None, admin_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE meta_comments_state SET token = $1, token_by = $2, "
            "token_at = NOW() AT TIME ZONE 'UTC' WHERE id = 1", token, admin_id)


async def set_meta_comments_ai_mode(mode: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE meta_comments_state SET ai_mode = $1 WHERE id = 1", mode)


async def set_meta_comments_kb(kb: dict) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE meta_comments_state SET kb = $1::jsonb WHERE id = 1",
                           json.dumps(kb, ensure_ascii=False))


async def set_meta_comments_followup(on: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE meta_comments_state SET followup_on = $1 WHERE id = 1", on)


async def meta_comment_followup_candidates(days: int, limit: int = 10) -> list[dict]:
    """Qayta yozish uchun: `days` kundan oldin izoh qoldirgan va o'shanda javob
    olgan odamlar — har biridan oxirgi eski izohi. Bir odamga bir marta: unga
    ilgari qayta yozilgan yoki oxirgi `days` kunda o'zi izoh qoldirgan bo'lsa
    (yangi javob olgan) — tanlanmaydi. Yangiroqlari oldin."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM (
                   SELECT DISTINCT ON (lower(m.username)) m.*
                   FROM meta_comments m
                   WHERE m.username IS NOT NULL AND m.username <> ''
                     AND m.status IN ('answered', 'ai_answered')
                     AND COALESCE(m.category, '') <> 'spam'
                     AND COALESCE(m.created_at, m.received_at)
                         <= (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                     AND NOT EXISTS (
                         SELECT 1 FROM meta_comments o
                         WHERE lower(o.username) = lower(m.username)
                           AND (o.followup_at IS NOT NULL OR o.followup2_at IS NOT NULL
                                OR COALESCE(o.created_at, o.received_at)
                                   > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)))
                   ORDER BY lower(m.username), COALESCE(m.created_at, m.received_at) DESC
               ) t
               ORDER BY COALESCE(t.created_at, t.received_at) DESC
               LIMIT $2""", days, limit)
    return [_comment_row(r) for r in rows]


async def meta_comment_followup2_candidates(min_days: int, limit: int = 10) -> list[dict]:
    """Ikkinchi qayta yozish (egasi, 2026-11-24: "qayta yozib chiq"): javob olgan
    har bir odamga bir marta — uning oxirgi izohi ostiga. Izohi `min_days` kundan
    yangi bo'lsa (hozirgina javob oldi) yoki birinchi qayta xabar shu muddatda
    ketgan bo'lsa — hali emas. Yangiroqlari oldin."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM (
                   SELECT DISTINCT ON (lower(m.username)) m.*
                   FROM meta_comments m
                   WHERE m.username IS NOT NULL AND m.username <> ''
                     AND m.status IN ('answered', 'ai_answered')
                     AND COALESCE(m.category, '') <> 'spam'
                     AND NOT EXISTS (
                         SELECT 1 FROM meta_comments o
                         WHERE lower(o.username) = lower(m.username)
                           AND (o.followup2_at IS NOT NULL
                                OR o.followup_at > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                                OR COALESCE(o.created_at, o.received_at)
                                   > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)))
                   ORDER BY lower(m.username), COALESCE(m.created_at, m.received_at) DESC
               ) t
               ORDER BY COALESCE(t.created_at, t.received_at) DESC
               LIMIT $2""", min_days, limit)
    return [_comment_row(r) for r in rows]


async def meta_comment_followup3_candidates(min_days: int, limit: int = 10) -> list[dict]:
    """Uchinchi qayta yozish (egasi, 2026-11-26: "avvalgi 1 oy avval yozilganlar
    yoki umuman yozilmaganlarga ham ... qayta yoz"), har odamga bir marta, oxirgi
    izohi ostiga: (a) ikkinchi qayta xabarni olganlar — u `min_days` kundan eski
    bo'lsa; (b) hech qachon javob ham, qayta xabar ham olmaganlar. Izohi yoki
    bizning oxirgi xabarimiz `min_days` kundan yangi bo'lsa — hali emas."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM (
                   SELECT DISTINCT ON (lower(m.username)) m.*
                   FROM meta_comments m
                   WHERE m.username IS NOT NULL AND m.username <> ''
                     AND COALESCE(m.category, '') <> 'spam' AND COALESCE(m.status, '') <> 'hidden'
                     AND NOT EXISTS (
                         SELECT 1 FROM meta_comments o
                         WHERE lower(o.username) = lower(m.username)
                           AND (o.followup3_at IS NOT NULL
                                OR o.followup2_at > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                                OR o.followup_at > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                                OR COALESCE(o.created_at, o.received_at)
                                   > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)))
                     AND (EXISTS (SELECT 1 FROM meta_comments o
                                  WHERE lower(o.username) = lower(m.username)
                                    AND COALESCE(o.followup2_text, '') <> '')
                          OR NOT EXISTS (SELECT 1 FROM meta_comments o
                                         WHERE lower(o.username) = lower(m.username)
                                           AND (o.status IN ('answered', 'ai_answered')
                                                OR o.followup_at IS NOT NULL OR o.followup2_at IS NOT NULL)))
                   ORDER BY lower(m.username), COALESCE(m.created_at, m.received_at) DESC
               ) t
               ORDER BY COALESCE(t.created_at, t.received_at) DESC
               LIMIT $2""", min_days, limit)
    return [_comment_row(r) for r in rows]


# ── Oylik qayta xabar (egasi, 2026-11-28: "nahotki 3-4 oy avval yozganlarimizga ham qayta yoza
# olmasak? 1 oyda kamida bitta ... qayta yozishimiz kerak eslatib va tavsiya berib") ──────────
# 3 bosqichdan keyin har odamga oyiga bitta: biz bilan oxirgi aloqasi (izohi, har qanday qayta
# xabarimiz) `days` kundan eski bo'lsa. Har yuborish meta_comment_followup_log ga (o'chirilmaydi).

async def _ensure_followup_log(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS meta_comment_followup_log (
            id SERIAL PRIMARY KEY,
            username TEXT NOT NULL,
            comment_row INTEGER,
            text TEXT NOT NULL DEFAULT '',
            sent_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
        )
    """)
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_mc_followup_log_user "
                       "ON meta_comment_followup_log (lower(username), sent_at)")


async def meta_comment_monthly_candidates(days: int, limit: int = 10) -> list[dict]:
    async with pool.acquire() as conn:
        await _ensure_followup_log(conn)
        rows = await conn.fetch(
            """WITH touch AS (
                   SELECT lower(username) AS u,
                          MAX(GREATEST(COALESCE(created_at, received_at, TIMESTAMP 'epoch'),
                                       COALESCE(followup_at, TIMESTAMP 'epoch'),
                                       COALESCE(followup2_at, TIMESTAMP 'epoch'),
                                       COALESCE(followup3_at, TIMESTAMP 'epoch'))) AS t,
                          BOOL_OR(followup3_at IS NOT NULL) AS done3
                     FROM meta_comments
                    WHERE username IS NOT NULL AND username <> ''
                    GROUP BY 1),
               logs AS (
                   SELECT lower(username) AS u, MAX(sent_at) AS t,
                          (ARRAY_AGG(text ORDER BY sent_at DESC) FILTER (WHERE text <> ''))[1] AS last_text
                     FROM meta_comment_followup_log GROUP BY 1)
               SELECT * FROM (
                   SELECT DISTINCT ON (lower(m.username)) m.*, logs.last_text AS monthly_last_text
                     FROM meta_comments m
                     JOIN touch ON touch.u = lower(m.username)
                     LEFT JOIN logs ON logs.u = touch.u
                    WHERE touch.done3
                      AND GREATEST(touch.t, COALESCE(logs.t, TIMESTAMP 'epoch'))
                          <= (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                      AND COALESCE(m.category, '') <> 'spam' AND COALESCE(m.status, '') <> 'hidden'
                    ORDER BY lower(m.username), COALESCE(m.created_at, m.received_at) DESC
               ) t
               ORDER BY COALESCE(t.created_at, t.received_at) DESC
               LIMIT $2""", days, limit)
    return [_comment_row(r) for r in rows]


async def mark_meta_comment_monthly(key: int, text: str) -> None:
    async with pool.acquire() as conn:
        await _ensure_followup_log(conn)
        await conn.execute(
            "INSERT INTO meta_comment_followup_log (username, comment_row, text) "
            "SELECT username, id, $2 FROM meta_comments WHERE id = $1", key, text)


async def meta_comment_monthly_stats() -> dict:
    async with pool.acquire() as conn:
        await _ensure_followup_log(conn)
        row = await conn.fetchrow(
            """SELECT COUNT(*) FILTER (WHERE text <> ''
                         AND sent_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Tashkent') - INTERVAL '5 hours')
                          AS today,
                      COUNT(*) FILTER (WHERE text <> '') AS total
                 FROM meta_comment_followup_log""")
    return dict(row) if row else {"today": 0, "total": 0}


async def mark_meta_comment_followup3(key: int, text: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE meta_comments SET followup3_at = NOW() AT TIME ZONE 'UTC', followup3_text = $2 WHERE id = $1",
            key, text)


async def meta_comment_followup3_stats() -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) FILTER (WHERE followup3_text <> ''
                         AND followup3_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Tashkent')
                                             - INTERVAL '5 hours') AS today,
                      COUNT(*) FILTER (WHERE followup3_text <> '') AS total
               FROM meta_comments""")
    return dict(row) if row else {"today": 0, "total": 0}


async def mark_meta_comment_followup2(key: int, text: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE meta_comments SET followup2_at = NOW() AT TIME ZONE 'UTC', followup2_text = $2 WHERE id = $1",
            key, text)


async def meta_comment_followup2_stats(min_days: int) -> dict:
    """Ikkinchi bosqich: bugun, jami, AI yozmagan va navbatdagilar soni."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) FILTER (WHERE followup2_text <> ''
                         AND followup2_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Tashkent')
                                             - INTERVAL '5 hours') AS today,
                      COUNT(*) FILTER (WHERE followup2_text <> '') AS total,
                      COUNT(*) FILTER (WHERE followup2_at IS NOT NULL AND followup2_text = '') AS skipped
               FROM meta_comments""")
        queue = await conn.fetchval(
            """SELECT COUNT(DISTINCT lower(m.username)) FROM meta_comments m
               WHERE m.username IS NOT NULL AND m.username <> ''
                 AND m.status IN ('answered', 'ai_answered') AND COALESCE(m.category, '') <> 'spam'
                 AND NOT EXISTS (
                     SELECT 1 FROM meta_comments o WHERE lower(o.username) = lower(m.username)
                       AND (o.followup2_at IS NOT NULL
                            OR o.followup_at > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                            OR COALESCE(o.created_at, o.received_at)
                               > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)))""", min_days)
    out = {k: int(row[k] or 0) for k in ("today", "total", "skipped")}
    out["queue"] = int(queue or 0)
    return out


async def reset_meta_comments_open() -> int:
    """Hamma javobsiz izoh (AI ko'rmagan, topa olmagan yoki yuborib bo'lmagan)
    yangi qoidalar bilan qayta ko'rishga (egasi, 2026-11-24: "javob berilmagan
    izohlarga javob berib chiq")."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE meta_comments SET ai_confident = NULL WHERE status IN ('new', 'pending')")
    return int(result.split()[-1]) if result else 0


async def reset_meta_comments_stuck_sending() -> int:
    """Faqat ishga tushishda (hech narsa yuborilmayotgan payt): deploy yuborish o'rtasida
    to'xtatgan "sending" izohlar — javob ketmagan — qayta navbatga (2026-11-27: 19 ta qotgan)."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE meta_comments SET status = 'new', ai_confident = NULL "
            "WHERE status = 'sending' AND COALESCE(reply_text, '') = ''")
    return int(result.split()[-1]) if result else 0


async def mark_meta_comment_followup(key: int, text: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE meta_comments SET followup_at = NOW() AT TIME ZONE 'UTC', followup_text = $2 WHERE id = $1",
            key, text)


async def meta_comment_followup_stats(days: int) -> dict:
    """Bugun (Toshkent) va jami yuborilganlar, navbatdagilar soni, oxirgi 3 tasi."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) FILTER (WHERE followup_text <> ''
                         AND followup_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Tashkent')
                                            - INTERVAL '5 hours') AS today,
                      COUNT(*) FILTER (WHERE followup_text <> '') AS total,
                      COUNT(*) FILTER (WHERE followup_at IS NOT NULL AND followup_text = '') AS skipped
               FROM meta_comments""")
        queue = await conn.fetchval(
            """SELECT COUNT(DISTINCT lower(m.username)) FROM meta_comments m
               WHERE m.username IS NOT NULL AND m.username <> ''
                 AND m.status IN ('answered', 'ai_answered') AND COALESCE(m.category, '') <> 'spam'
                 AND COALESCE(m.created_at, m.received_at) <= (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)
                 AND NOT EXISTS (
                     SELECT 1 FROM meta_comments o WHERE lower(o.username) = lower(m.username)
                       AND (o.followup_at IS NOT NULL OR o.followup2_at IS NOT NULL
                            OR COALESCE(o.created_at, o.received_at)
                               > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $1)))""", days)
        last = await conn.fetch(
            """SELECT username, text, followup_text, post_link FROM meta_comments
               WHERE followup_text <> '' ORDER BY followup_at DESC LIMIT 3""")
    out = {k: int(row[k] or 0) for k in ("today", "total", "skipped")}
    out["queue"] = int(queue or 0)
    out["last"] = [dict(r) for r in last]
    return out


async def mark_meta_comments_state(*, backfilled: bool | None = None,
                                   webhook: bool = False, synced: bool = False) -> None:
    sets = []
    if backfilled is not None:
        sets.append("backfilled = TRUE" if backfilled else "backfilled = FALSE")
    if webhook:
        sets.append("last_webhook_at = NOW() AT TIME ZONE 'UTC'")
    if synced:
        sets.append("last_sync_at = NOW() AT TIME ZONE 'UTC'")
    if not sets:
        return
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE meta_comments_state SET {', '.join(sets)} WHERE id = 1")


async def insert_meta_comment(c: dict) -> dict | None:
    """The stored row when this comment is new, None when it was already
    there — a webhook and the next sync both see the same comment."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO meta_comments (comment_id, platform, parent_id, media_id, post_link,
                                          ad_id, ad_name, from_id, username, text, created_at,
                                          source, status, reply_text, reply_kind, note)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
               ON CONFLICT (comment_id) DO NOTHING
               RETURNING *""",
            c["comment_id"], c["platform"], c.get("parent_id"), c.get("media_id"),
            c.get("post_link"), c.get("ad_id"), c.get("ad_name"), c.get("from_id"),
            c.get("username"), c.get("text"), c.get("created_at"), c.get("source"),
            c.get("status") or "new", c.get("reply_text"), c.get("reply_kind"), c.get("note"))
    return _comment_row(row)


async def get_meta_comment(key: int) -> dict | None:
    async with pool.acquire() as conn:
        return _comment_row(await conn.fetchrow("SELECT * FROM meta_comments WHERE id = $1", key))


async def find_meta_comment_by_card(chat_id: int, message_id: int) -> dict | None:
    async with pool.acquire() as conn:
        return _comment_row(await conn.fetchrow(
            "SELECT * FROM meta_comments WHERE tg_messages @> $1::jsonb",
            json.dumps([{"c": chat_id, "m": message_id}])))


async def update_meta_comment(key: int, **fields) -> dict | None:
    """Set the given columns; `tg_messages` is stored as JSON."""
    allowed = {"status", "category", "ai_draft", "ai_model", "note", "reply_text", "reply_kind",
               "replied_by", "private_sent", "hidden", "tg_messages", "ad_name", "post_link",
               "ai_confident", "ai_dm"}
    cols, args = [], []
    for name, value in fields.items():
        if name not in allowed:
            raise ValueError(name)
        args.append(json.dumps(value) if name == "tg_messages" else value)
        cols.append(f"{name} = ${len(args)}" + ("::jsonb" if name == "tg_messages" else ""))
    if fields.get("reply_text") is not None:
        cols.append("replied_at = NOW() AT TIME ZONE 'UTC'")
    if fields.get("private_sent") is True:
        cols.append("dm_sent_at = NOW() AT TIME ZONE 'UTC'")
    args.append(key)
    async with pool.acquire() as conn:
        return _comment_row(await conn.fetchrow(
            f"UPDATE meta_comments SET {', '.join(cols)} WHERE id = ${len(args)} RETURNING *", *args))


async def claim_meta_comment(key: int, from_statuses: tuple, to_status: str) -> bool:
    """Move a comment on only if nobody else did first — two admins tapping
    «Yuborish» at once, or an admin and the AI, post one reply, not two."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE meta_comments SET status = $1 WHERE id = $2 AND status = ANY($3::text[]) RETURNING id",
            to_status, key, list(from_statuses))
    return row is not None


async def meta_comment_counts() -> dict:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT platform, status, COUNT(*) AS n FROM meta_comments GROUP BY platform, status")
    return {(r["platform"], r["status"]): int(r["n"]) for r in rows}


async def list_meta_comments_unchecked(limit: int = 40) -> list[dict]:
    """Javobsiz va AI hali ko'rmagan izohlar (ai_confident NULL), eskisi oldin."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM meta_comments WHERE status IN ('new', 'pending') AND ai_confident IS NULL "
            "ORDER BY COALESCE(created_at, received_at) LIMIT $1", limit)
    return [_comment_row(r) for r in rows]


async def list_meta_comments_with_cards(received_before=None) -> list[dict]:
    """Kartochkasi bor izohlar; received_before — faqat shu vaqtdan oldin kelganlari."""
    async with pool.acquire() as conn:
        if received_before is None:
            rows = await conn.fetch("SELECT * FROM meta_comments WHERE tg_messages <> '[]'::jsonb")
        else:
            rows = await conn.fetch("SELECT * FROM meta_comments WHERE tg_messages <> '[]'::jsonb "
                                    "AND received_at < $1", received_before)
    return [_comment_row(r) for r in rows]


async def reset_meta_comments_unconfident() -> int:
    """Javobsiz va AI «topa olmadi» degan izohlarni qayta ko'rishga qo'yadi
    (AI qoidasi yoki konteksti o'zgarganda — bir marta)."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE meta_comments SET ai_confident = NULL "
            "WHERE status IN ('new', 'pending') AND ai_confident = FALSE")
    return int(result.split()[-1]) if result else 0


async def meta_comment_same_author_texts(from_id: str | None, media_id: str | None, key: int) -> list[str]:
    """Shu odamning shu post ostidagi, javob berilgan (yoki berilayotgan) boshqa izohlari matni."""
    if not from_id or not media_id:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT text FROM meta_comments WHERE from_id = $1 AND media_id = $2 AND id <> $3 "
            "AND status IN ('ai_answered', 'answered', 'sending')", from_id, media_id, key)
    return [r["text"] or "" for r in rows]


async def meta_comment_open_breakdown() -> dict:
    """Javobsizlar: AI hali ko'rmagan / javob topa olmagan / yuborib bo'lmagan + oxirgi xato."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*) FILTER (WHERE ai_confident IS NULL) AS unchecked,
                      COUNT(*) FILTER (WHERE ai_confident IS FALSE) AS unanswerable,
                      COUNT(*) FILTER (WHERE ai_confident IS TRUE) AS failed
                 FROM meta_comments WHERE status IN ('new', 'pending')""")
        last = await conn.fetchval(
            "SELECT note FROM meta_comments WHERE note LIKE '❌%' OR note LIKE '📩 Direct yuborilmadi%' "
            "ORDER BY COALESCE(replied_at, received_at) DESC, id DESC LIMIT 1")
    out = {k: int(row[k] or 0) for k in ("unchecked", "unanswerable", "failed")} if row else {}
    out["last_error"] = last
    return out


async def list_meta_comments_ready(limit: int = 40) -> list[dict]:
    """AI javobi tayyor (ishonchli), lekin Instagram himoyasi (tun / chegara) sabab hali yuborilmagan izohlar —
    qayta yuborish uchun, AI ni qayta chaqirmasdan (2026-12-07)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM meta_comments WHERE status = 'new' AND ai_confident IS TRUE "
            "AND COALESCE(ai_draft, '') <> '' AND COALESCE(note, '') NOT LIKE '❌ AI yubora olmadi%' "
            "ORDER BY COALESCE(created_at, received_at) LIMIT $1", limit)
    return [_comment_row(r) for r in rows]


async def skip_authorless_meta_comments() -> int:
    """Muallifsiz (from_id ham, username ham yo'q) javobsiz izohlar — bizning o'z javoblarimiz, Instagram ularni
    muallifsiz qaytaradi. Bir marta 'skipped' qilinadi (2026-12-07: 711 ta, AI o'ziga javob yozib pul sarflagan)."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE meta_comments SET status = 'skipped', ai_confident = FALSE, "
            "note = 'O''z javobimiz (muallifsiz) — AI javob yozmaydi' "
            "WHERE status IN ('new', 'pending') AND platform = 'ig' "
            "AND COALESCE(from_id, '') = '' AND COALESCE(username, '') = ''")
    return int(result.split()[-1]) if result else 0


async def list_meta_comments_failed(limit: int = 200) -> list[dict]:
    """AI javobi bor, lekin Meta'ga yuborib bo'lmagan javobsiz izohlar."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM meta_comments WHERE status IN ('new', 'pending') AND ai_confident IS TRUE "
            "AND ai_draft IS NOT NULL AND note LIKE '❌ AI yubora olmadi%' "
            "ORDER BY COALESCE(created_at, received_at) LIMIT $1", limit)
    return [_comment_row(r) for r in rows]


async def meta_comments_report(scope: str = "today", limit: int = 500) -> list[dict]:
    """/izoh_hisobot va /admin/api/comments uchun. scope: 'today' — bugun
    (Toshkent) AI javob berganlari; 'open' — javobsizlar; 'all' — oxirgilari."""
    where = {
        "today": f"status = 'ai_answered' AND (replied_at + INTERVAL '5 hours')::date = {_AI_DAY}",
        "open": "status IN ('new', 'pending')",
        "all": "TRUE",
    }.get(scope, "TRUE")
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT id, platform, media_id, post_link, ad_name, username, text, status, category,
                       ai_confident, ai_draft, reply_text, reply_kind, note, private_sent,
                       created_at, replied_at, source
                  FROM meta_comments WHERE {where}
                 ORDER BY COALESCE(replied_at, created_at, received_at) DESC LIMIT $1""", limit)
    return [dict(r) for r in rows]


async def meta_comment_dm_recent(from_id: str | None, days: int = 7) -> bool:
    """Shu odamga oxirgi `days` kunda Direct ketganmi (bitta odamga bitta rahmat)."""
    if not from_id:
        return False
    async with pool.acquire() as conn:
        return bool(await conn.fetchval(
            "SELECT 1 FROM meta_comments WHERE from_id = $1 AND private_sent AND "
            "dm_sent_at > (NOW() AT TIME ZONE 'UTC') - make_interval(days => $2) LIMIT 1", from_id, days))


async def meta_comment_today() -> dict:
    """Bugun (Toshkent) AI javob bergan izohlar va ketgan Direct'lar soni."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""SELECT COUNT(*) FILTER (WHERE status = 'ai_answered'
                                         AND (replied_at + INTERVAL '5 hours')::date = {_AI_DAY}) AS ai_answered,
                       COUNT(*) FILTER (WHERE private_sent
                                         AND (dm_sent_at + INTERVAL '5 hours')::date = {_AI_DAY}) AS dms,
                       COUNT(*) FILTER (WHERE private_sent) AS dms_all
                  FROM meta_comments""")
    return {k: int(row[k] or 0) for k in ("ai_answered", "dms", "dms_all")} if row else {}


async def list_meta_comments(statuses: tuple, limit: int = 10) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM meta_comments WHERE status = ANY($1::text[]) "
            "ORDER BY COALESCE(created_at, received_at) DESC LIMIT $2", list(statuses), limit)
    return [_comment_row(r) for r in rows]


async def get_ad_source_for_user(user_id: int) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM ad_referrals WHERE user_id = $1", user_id)
        return dict(row) if row else None


async def get_ad_source_stats(since: datetime | None = None) -> list[dict]:
    """Per-source funnel: how many people the link brought in, how many of
    them ever bought, and what those buyers have actually paid us.

    Revenue counts DELIVERED orders only and excludes admin-keyed manual/B2B
    rows (the same basis as the blogger payout and the dashboard), so the
    number here is money in hand, not money ordered. `since` filters on when
    the user joined, not when they ordered — a click in July that pays off in
    September still belongs to July's ad."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT a.source,
                       COUNT(*)                                   AS users,
                       COUNT(*) FILTER (WHERE t.orders > 0)       AS buyers,
                       COALESCE(SUM(t.orders), 0)                 AS orders,
                       COALESCE(SUM(t.revenue), 0)                AS revenue,
                       MIN(a.created_at)                          AS first_seen,
                       MAX(a.created_at)                          AS last_seen
                  FROM ad_referrals a
                  LEFT JOIN LATERAL (
                       SELECT COUNT(*) AS orders, COALESCE(SUM(o.total), 0) AS revenue
                         FROM orders o
                        WHERE o.user_id = a.user_id
                          AND o.status = 'delivered'
                          AND {_REAL_ORDER}
                  ) t ON TRUE
                 WHERE ($1::timestamp IS NULL OR a.created_at >= $1)
                 GROUP BY a.source
                 ORDER BY users DESC, revenue DESC""",
            since,
        )
        return [dict(r) for r in rows]


async def get_ad_source_users(source: str, limit: int = 50) -> list[dict]:
    """Everyone who came in through one ad link, newest first, with what
    they have bought — the drill-down behind a row of get_ad_source_stats."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT a.user_id, a.created_at, u.full_name, u.username, u.phone,
                       COALESCE(t.orders, 0) AS orders, COALESCE(t.revenue, 0) AS revenue
                  FROM ad_referrals a
                  JOIN users u ON u.user_id = a.user_id
                  LEFT JOIN LATERAL (
                       SELECT COUNT(*) AS orders, COALESCE(SUM(o.total), 0) AS revenue
                         FROM orders o
                        WHERE o.user_id = a.user_id
                          AND o.status = 'delivered'
                          AND {_REAL_ORDER}
                  ) t ON TRUE
                 WHERE a.source = $1
                 ORDER BY a.created_at DESC
                 LIMIT $2""",
            source, limit,
        )
        return [dict(r) for r in rows]


async def get_sales_daily(start: datetime, end: datetime,
                          tz_hours: float | None = None) -> dict:
    """Retail sales per local (Tashkent) day in [start, end) — naive UTC
    bounds — for setting ad spend against what the shop sold (ads_impact.py).

    Same money basis as the dashboards (SALE_SQL on created_at, `total`).
    Wholesale is left out: a B2B sack of Eritritol is not ad demand and would
    swamp every retail figure. Admin-keyed manual orders stay in, because an
    Instagram ad mostly sells through Direct and an admin then types the order
    in — so the admin/internal-account filter applies only to orders the buyer
    placed themself. Gift and aksiya bonus lines are not sales of that product
    and are skipped, or the Eritritol-on-every-order gift would look like ad
    demand for Eritritol.

    `tz_hours` groups the days in another UTC offset — the Meta ad account's
    (America/Los_Angeles, UTC−7), so a sales day lines up with the ad day it
    is compared with. Default: Tashkent.
    """
    from datetime import timedelta
    shift = timedelta(hours=DISPLAY_TZ_OFFSET_HOURS if tz_hours is None else tz_hours)
    excluded = _customer_filter_ids()

    def _local_day(ts) -> str:
        return (ts + shift).date().isoformat()

    async with pool.acquire() as conn:
        orders = await conn.fetch(
            f"""SELECT created_at, total, items
                  FROM orders
                 WHERE {SALE_SQL}
                   AND COALESCE(source, 'bot') <> 'b2b'
                   AND (source = 'manual' OR user_id <> ALL($3::bigint[]))
                   AND created_at >= $1 AND created_at < $2""",
            start, end, excluded,
        )
        users = await conn.fetch(
            "SELECT created_at FROM users WHERE created_at >= $1 AND created_at < $2"
            " AND user_id <> ALL($3::bigint[])",
            start, end, excluded,
        )
        ad_users = await conn.fetch(
            "SELECT created_at FROM ad_referrals WHERE created_at >= $1 AND created_at < $2",
            start, end,
        )
        catalog = {r["id"]: dict(r) for r in
                   await conn.fetch("SELECT id, name, name_ru, quantity FROM products")}

    days: dict[str, dict] = {}

    def _day(key: str) -> dict:
        return days.setdefault(key, {"orders": 0, "revenue": 0.0, "new_users": 0,
                                     "ad_users": 0, "products": {}})

    for o in orders:
        d = _day(_local_day(o["created_at"]))
        d["orders"] += 1
        d["revenue"] += float(o["total"] or 0)
        raw = o["items"]
        items = json.loads(raw) if isinstance(raw, str) else (raw or [])
        for it in items:
            if not isinstance(it, dict) or it.get("is_gift") or it.get("is_bonus"):
                continue
            pid = it.get("product_id")
            key = pid if pid is not None else "set:" + str(it.get("name") or "—")
            qty = float(it.get("quantity") or 0)
            line = d["products"].setdefault(key, {"name": it.get("name") or "—",
                                                  "qty": 0.0, "revenue": 0.0})
            line["qty"] += qty
            line["revenue"] += qty * float(it.get("price") or 0)
    for u in users:
        _day(_local_day(u["created_at"]))["new_users"] += 1
    for a in ad_users:
        _day(_local_day(a["created_at"]))["ad_users"] += 1
    return {"days": days, "catalog": catalog}


# ===== REFERAL VA QAYTA SOTUV STATISTIKASI (2026-09-12) =====
# Ikkala panel ham (bot: referral_stats.py, sayt: admin_web.py) shu
# funksiyalarni chaqiradi — hisob bir joyda tursin, ikki xil raqam chiqmasin.

def _customer_filter_ids() -> list[int]:
    """Adminlar va ichki do'kon akkauntlari mijoz sifatida hisoblanmaydi —
    _activity_excluded_ids bilan bir xil ro'yxat."""
    return _activity_excluded_ids()


async def get_referral_channel_stats(since: datetime | None = None) -> list[dict]:
    """Har bir foydalanuvchi qaysi kanaldan kelganini va o'sha kanal qancha
    pul keltirganini qaytaradi.

    Kanallar: 'bloger' (blogger_referrals), 'reklama' (ad_referrals),
    'dost' (referrals — mijozning o'z havolasi), 'togridan' (havolasiz).
    Bittadan ortiq kanalga tushib qolgan odam yuqoridagi tartib bo'yicha
    bittasiga yoziladi — amalda /start payload bitta bo'lgani uchun bu deyarli
    uchramaydi, lekin jami hech qachon ikki marta sanalmasligi kerak.

    `since` — foydalanuvchi QO'SHILGAN vaqt bo'yicha filtr, buyurtma vaqti
    emas: iyulda kelib sentyabrda sotib olgan odam iyul kanaliga tegishli."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""WITH base AS (
                    SELECT u.user_id,
                           CASE WHEN br.user_id IS NOT NULL THEN 'bloger'
                                WHEN ar.user_id IS NOT NULL THEN 'reklama'
                                WHEN r.referred_user_id IS NOT NULL THEN 'dost'
                                ELSE 'togridan' END AS channel
                      FROM users u
                      LEFT JOIN blogger_referrals br ON br.user_id = u.user_id
                      LEFT JOIN ad_referrals ar ON ar.user_id = u.user_id
                      LEFT JOIN referrals r ON r.referred_user_id = u.user_id
                     WHERE ($1::timestamp IS NULL OR u.created_at >= $1)
                       AND u.user_id <> ALL($2::bigint[])
                )
                SELECT b.channel,
                       COUNT(*)                             AS users,
                       COUNT(*) FILTER (WHERE t.orders > 0) AS buyers,
                       COALESCE(SUM(t.orders), 0)           AS orders,
                       COALESCE(SUM(t.revenue), 0)          AS revenue
                  FROM base b
                  LEFT JOIN LATERAL (
                       SELECT COUNT(*) AS orders, COALESCE(SUM(o.total), 0) AS revenue
                         FROM orders o
                        WHERE o.user_id = b.user_id
                          AND o.status = 'delivered'
                          AND {_REAL_ORDER}
                  ) t ON TRUE
                 GROUP BY b.channel""",
            since, _customer_filter_ids(),
        )
        return [dict(r) for r in rows]


async def get_top_referrers(since: datetime | None = None, limit: int = 5) -> list[dict]:
    """Eng ko'p do'st taklif qilgan mijozlar (referrals jadvali)."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.referrer_user_id AS user_id, COUNT(*) AS invites,
                      u.full_name, u.username
                 FROM referrals r
                 JOIN users u ON u.user_id = r.referrer_user_id
                WHERE ($1::timestamp IS NULL OR r.created_at >= $1)
                  AND r.referrer_user_id <> ALL($2::bigint[])
                  AND r.referred_user_id <> ALL($2::bigint[])
                GROUP BY r.referrer_user_id, u.full_name, u.username
                ORDER BY invites DESC, user_id
                LIMIT $3""",
            since, _customer_filter_ids(), limit,
        )
        return [dict(r) for r in rows]


async def get_blogger_referral_leaders(since: datetime | None = None,
                                        limit: int = 5) -> list[dict]:
    """Davr ichida eng ko'p mijoz olib kelgan blogerlar — get_bloggers_with_
    stats dan farqi shuki, bu yerda davr bo'yicha filtr bor."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT b.id, b.name, b.code, b.active,
                       COUNT(r.user_id) AS referred,
                       COALESCE(SUM(t.revenue), 0) AS revenue
                  FROM bloggers b
                  JOIN blogger_referrals r ON r.blogger_id = b.id
                  LEFT JOIN LATERAL (
                       SELECT COALESCE(SUM(o.total), 0) AS revenue
                         FROM orders o
                        WHERE o.user_id = r.user_id
                          AND o.status = 'delivered'
                          AND {_REAL_ORDER}
                  ) t ON TRUE
                 WHERE ($1::timestamp IS NULL OR r.created_at >= $1)
                 GROUP BY b.id, b.name, b.code, b.active
                 ORDER BY referred DESC, revenue DESC
                 LIMIT $2""",
            since, limit,
        )
        return [dict(r) for r in rows]


async def get_retention_summary(since: datetime | None = None) -> dict:
    """Qayta sotuv manzarasi: nechta mijoz bir marta, nechtasi 2-3, nechtasi
    4+ marta olgan, qayta sotuvdan tushgan pul va o'rtacha chek.

    Bekor qilinmagan buyurtmalar (database.SALE_SQL), admin qo'lda kiritgan
    va B2B qatorlarsiz — boshqa hisobotlar bilan bir xil asos."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""WITH per_user AS (
                    SELECT o.user_id, COUNT(*) AS orders, SUM(o.total) AS revenue
                      FROM orders o
                     WHERE {sale_sql('o')} AND {_REAL_ORDER}
                       AND ($1::timestamp IS NULL OR o.created_at >= $1)
                       AND o.user_id <> ALL($2::bigint[])
                     GROUP BY o.user_id
                )
                SELECT COUNT(*)                                        AS customers,
                       COUNT(*) FILTER (WHERE orders = 1)              AS once,
                       COUNT(*) FILTER (WHERE orders BETWEEN 2 AND 3)  AS few,
                       COUNT(*) FILTER (WHERE orders >= 4)             AS loyal,
                       COALESCE(SUM(orders), 0)                        AS orders,
                       COALESCE(SUM(revenue), 0)                       AS revenue,
                       COALESCE(SUM(orders) FILTER (WHERE orders > 1), 0)  AS repeat_orders,
                       COALESCE(SUM(revenue) FILTER (WHERE orders > 1), 0) AS repeat_revenue
                  FROM per_user""",
            since, _customer_filter_ids(),
        )
        return dict(row) if row else {}


async def get_repeat_customers(since: datetime | None = None, limit: int = 20,
                                offset: int = 0, min_orders: int = 2,
                                sort: str = "revenue") -> tuple[list[dict], int]:
    """Mijozlar ro'yxati: kim necha marta qaytib keldi, qancha pul qoldirdi,
    oxirgi marta qachon olgan. `sort` — 'revenue' | 'orders' | 'recent'."""
    order_by = {
        "orders": "orders DESC, revenue DESC",
        "recent": "last_order DESC",
    }.get(sort, "revenue DESC, orders DESC")
    async with pool.acquire() as conn:
        base = f"""SELECT o.user_id, COUNT(*) AS orders, SUM(o.total) AS revenue,
                          MIN(o.created_at) AS first_order, MAX(o.created_at) AS last_order
                     FROM orders o
                    WHERE {sale_sql('o')} AND {_REAL_ORDER}
                      AND ($1::timestamp IS NULL OR o.created_at >= $1)
                      AND o.user_id <> ALL($2::bigint[])
                    GROUP BY o.user_id
                   HAVING COUNT(*) >= $3"""
        total = await conn.fetchval(
            f"SELECT COUNT(*) FROM ({base}) x", since, _customer_filter_ids(), min_orders)
        rows = await conn.fetch(
            f"""SELECT c.*, u.full_name, u.username, u.phone,
                       EXTRACT(DAY FROM (NOW() - c.last_order))::int AS days_since,
                       ROUND((c.revenue / NULLIF(c.orders, 0))::numeric) AS avg_check
                  FROM ({base}) c
                  JOIN users u ON u.user_id = c.user_id
                 ORDER BY {order_by}
                 LIMIT $4 OFFSET $5""",
            since, _customer_filter_ids(), min_orders, limit, offset,
        )
        return [dict(r) for r in rows], int(total or 0)


def _aggregate_items(rows: list) -> list[dict]:
    """orders.items (JSON matn) -> mahsulot bo'yicha yig'indi. SQL emas,
    Python — get_top_products ham shunday qiladi: bitta buzuq JSON butun
    hisobotni yiqitmasin, va aksiya sovg'alarini (is_bonus) chetlab o'tamiz."""
    agg: dict = {}
    for r in rows:
        raw = r["items"]
        try:
            items = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except (TypeError, ValueError):
            continue
        for it in items or []:
            if it.get("is_bonus"):
                continue
            key = it.get("product_id") or it.get("set_id") or it.get("name")
            if key is None:
                continue
            entry = agg.setdefault(key, {
                "product_id": it.get("product_id"),
                "name": it.get("name", "—"),
                "unit": it.get("unit", ""),
                "quantity": 0.0,
                "amount": 0.0,
                "times": 0,
            })
            qty = float(it.get("quantity") or 0)
            entry["quantity"] += qty
            entry["amount"] += float(it.get("price") or 0) * qty
            entry["times"] += 1
    return sorted(agg.values(), key=lambda e: e["amount"], reverse=True)


async def get_customer_purchase_profile(user_id: int) -> dict:
    """Bitta mijozning to'liq savdo tarixi: nechta buyurtma, qancha pul,
    birinchi/oxirgi xarid, buyurtmalar oralig'idagi o'rtacha kun va ASOSAN
    nima olishi."""
    async with pool.acquire() as conn:
        head = await conn.fetchrow(
            f"""SELECT COUNT(*) AS orders, COALESCE(SUM(o.total), 0) AS revenue,
                       MIN(o.created_at) AS first_order, MAX(o.created_at) AS last_order
                  FROM orders o
                 WHERE o.user_id = $1 AND {sale_sql('o')} AND {_REAL_ORDER}""",
            user_id,
        )
        rows = await conn.fetch(
            f"""SELECT o.items FROM orders o
                 WHERE o.user_id = $1 AND {sale_sql('o')} AND {_REAL_ORDER}""",
            user_id,
        )
        user = await conn.fetchrow(
            "SELECT user_id, full_name, username, phone FROM users WHERE user_id = $1",
            user_id,
        )

    profile = dict(head or {})
    profile["user"] = dict(user) if user else {"user_id": user_id}
    profile["products"] = _aggregate_items(rows)
    orders = int(profile.get("orders") or 0)
    profile["avg_check"] = (float(profile.get("revenue") or 0) / orders) if orders else 0
    first, last = profile.get("first_order"), profile.get("last_order")
    # Buyurtmalar orasidagi o'rtacha kun — "qachon yana keladi" degan savolga
    # eng arzon javob. Bitta buyurtmada ma'nosi yo'q, shuning uchun None.
    profile["avg_gap_days"] = (
        round((last - first).days / (orders - 1)) if orders > 1 and first and last else None
    )
    return profile


async def get_repeat_top_products(since: datetime | None = None, limit: int = 10,
                                   repeat_only: bool = True) -> list[dict]:
    """Qayta keladigan mijozlar asosan nima olishini ko'rsatadi — ya'ni
    do'konni ushlab turadigan mahsulotlar. repeat_only=False bo'lsa hamma
    savdolar bo'yicha."""
    repeat_clause = ""
    if repeat_only:
        repeat_clause = f"""AND o.user_id IN (
                    SELECT user_id FROM orders
                     WHERE {SALE_SQL}
                       AND COALESCE(source, 'bot') NOT IN ('manual', 'b2b')
                     GROUP BY user_id HAVING COUNT(*) > 1)"""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT o.items FROM orders o
                 WHERE {sale_sql('o')} AND {_REAL_ORDER}
                   AND ($1::timestamp IS NULL OR o.created_at >= $1)
                   AND o.user_id <> ALL($2::bigint[])
                   {repeat_clause}""",
            since, _customer_filter_ids(),
        )
    return _aggregate_items(rows)[:limit]


# ===== AI SOTUVCHI: SARF VA BILIMLAR (2026-09-13) =====
# Qoidalar ai_sales.py da, narxlar ai_provider.PRICES da — bu qatlam faqat
# saqlaydi. Kun Toshkent vaqti bo'yicha: 23:30 dagi suhbat ertangi kunga
# o'tib ketmasin, kunlik hisobot (targets.py, 20:00) ham shu kunni o'qiydi.

_AI_DAY = "(NOW() AT TIME ZONE 'UTC' + INTERVAL '5 hours')::date"


async def record_ai_usage(model: str, provider: str, input_tokens: int,
                          cached_tokens: int, output_tokens: int, cost_usd: float) -> None:
    """Bitta model chaqiruvini kunlik yig'indiga qo'shadi (kun+model bo'yicha)."""
    async with pool.acquire() as conn:
        await conn.execute(
            f"""INSERT INTO ai_usage (day, model, provider, requests, input_tokens,
                                      cached_tokens, output_tokens, cost_usd)
                VALUES ({_AI_DAY}, $1, $2, 1, $3, $4, $5, $6)
                ON CONFLICT (day, model) DO UPDATE SET
                    requests      = ai_usage.requests + 1,
                    input_tokens  = ai_usage.input_tokens + EXCLUDED.input_tokens,
                    cached_tokens = ai_usage.cached_tokens + EXCLUDED.cached_tokens,
                    output_tokens = ai_usage.output_tokens + EXCLUDED.output_tokens,
                    cost_usd      = ai_usage.cost_usd + EXCLUDED.cost_usd""",
            model, provider, int(input_tokens), int(cached_tokens), int(output_tokens),
            float(cost_usd),
        )


async def get_ai_usage_today() -> list[dict]:
    """Bugungi sarf, model bo'yicha."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT model, provider, requests, input_tokens, cached_tokens,
                       output_tokens, cost_usd
                  FROM ai_usage WHERE day = {_AI_DAY}
                 ORDER BY cost_usd DESC"""
        )
        return [dict(r) for r in rows]


async def get_ai_usage_days(days: int = 7) -> list[dict]:
    """Oxirgi N kun (Toshkent) sarfi — kun va model (" · izohlar", " · direct" ... teglari bilan)."""
    days = max(1, min(90, int(days)))
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT day, model, provider, requests, input_tokens, cached_tokens,
                       output_tokens, cost_usd
                  FROM ai_usage WHERE day > {_AI_DAY} - $1::int
                 ORDER BY day DESC, cost_usd DESC""", days)
        return [dict(r, day=r["day"].isoformat(), cost_usd=float(r["cost_usd"] or 0)) for r in rows]


async def get_ai_usage_month() -> dict:
    """Oy boshidan bugungacha jami — kunlik hisobotdagi 'oyda' qatori uchun."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""SELECT COALESCE(SUM(requests), 0)      AS requests,
                       COALESCE(SUM(input_tokens), 0)  AS input_tokens,
                       COALESCE(SUM(output_tokens), 0) AS output_tokens,
                       COALESCE(SUM(cost_usd), 0)      AS cost_usd
                  FROM ai_usage
                 WHERE day >= date_trunc('month', {_AI_DAY})::date"""
        )
        return dict(row) if row else {}


async def add_ai_fact(text: str, created_by: int | None) -> int:
    """Admin o'rgatgan fakt — AI har suhbatda shuni biladi."""
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO ai_knowledge (kind, text, created_by) VALUES ('fact', $1, $2) RETURNING id",
            text, created_by,
        )


async def list_ai_facts() -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, text, created_by, created_at FROM ai_knowledge "
            "WHERE kind = 'fact' ORDER BY id"
        )
        return [dict(r) for r in rows]


async def delete_ai_knowledge(item_id: int) -> bool:
    async with pool.acquire() as conn:
        result = await conn.execute("DELETE FROM ai_knowledge WHERE id = $1", item_id)
        return result.endswith(" 1")


async def log_ai_question(text: str, user_id: int | None) -> int | None:
    """AI javobini bilmagan savol. Bir xil savol bir kunda qayta-qayta
    yozilmasin — takrorini sanab qo'yamiz, yangi qator ochmaymiz."""
    text = (text or "").strip()[:500]
    if not text:
        return None
    async with pool.acquire() as conn:
        existing = await conn.fetchval(
            f"""SELECT id FROM ai_knowledge
                 WHERE kind = 'question' AND NOT handled
                   AND LOWER(text) = LOWER($1)
                   AND (created_at + INTERVAL '5 hours')::date = {_AI_DAY}""",
            text,
        )
        if existing:
            await conn.execute("UPDATE ai_knowledge SET times = times + 1 WHERE id = $1", existing)
            return existing
        return await conn.fetchval(
            "INSERT INTO ai_knowledge (kind, text, created_by) VALUES ('question', $1, $2) RETURNING id",
            text, user_id,
        )


async def list_ai_questions(limit: int = 20) -> list[dict]:
    """Hali o'rgatilmagan savollar, eng ko'p so'ralgani birinchi."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, text, times, created_at FROM ai_knowledge "
            "WHERE kind = 'question' AND NOT handled "
            "ORDER BY times DESC, id DESC LIMIT $1",
            limit,
        )
        return [dict(r) for r in rows]


async def count_ai_questions_today() -> int:
    async with pool.acquire() as conn:
        return int(await conn.fetchval(
            f"""SELECT COALESCE(SUM(times), 0) FROM ai_knowledge
                 WHERE kind = 'question'
                   AND (created_at + INTERVAL '5 hours')::date = {_AI_DAY}"""
        ) or 0)


async def mark_ai_question_handled(item_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE ai_knowledge SET handled = TRUE WHERE id = $1 AND kind = 'question'", item_id)


# ===== SHARHLAR STATISTIKASI (2026-09-30) =====
#
# Sharhlar bazada 2026-07 dan beri yig'ilardi, lekin adminlar uchun hech
# qayerda ko'rinmasdi: Statistika ekranida faqat umumiy SONI bor edi, yulduz
# taqsimoti ham, matnlar ham, past baho olgan mahsulot ham hech qayerda
# chiqmasdi. Ya'ni "bizni nima uchun yomon baholashdi" degan savolga javob
# beradigan joy yo'q edi — eng arzon va eng foydali ma'lumot o'qilmay yotardi.
#
# Hamma joyda mijoz filtri bitta: admin va ichki do'kon akkauntlari
# (_customer_filter_ids) hisobga olinmaydi — o'z sharhimiz o'rtacha bahoni
# ko'tarib yubormasin.


async def get_review_summary() -> dict:
    """Umumiy manzara: nechta sharh, o'rtacha baho, yulduzlar taqsimoti va
    sharh qoldirgan mijozlar soni."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT COUNT(*)                                 AS total,
                      COALESCE(AVG(rating), 0)                 AS avg_rating,
                      COUNT(DISTINCT user_id)                  AS reviewers,
                      COUNT(DISTINCT product_id)               AS products_rated,
                      COUNT(*) FILTER (WHERE rating = 5)       AS r5,
                      COUNT(*) FILTER (WHERE rating = 4)       AS r4,
                      COUNT(*) FILTER (WHERE rating = 3)       AS r3,
                      COUNT(*) FILTER (WHERE rating = 2)       AS r2,
                      COUNT(*) FILTER (WHERE rating = 1)       AS r1,
                      COUNT(*) FILTER (WHERE COALESCE(TRIM(comment), '') <> '')
                          AS with_text,
                      MIN(created_at)                          AS first_at,
                      MAX(created_at)                          AS last_at
                 FROM reviews
                WHERE user_id <> ALL($1::bigint[])""",
            _customer_filter_ids(),
        )
        # Sharh qoldirish imkoni bo'lgan mijozlar: hech bo'lmaganda bitta
        # yetkazilgan buyurtmasi borlar. "Necha foizi sharh yozdi" degan
        # raqamning maxraji — reklama emas, xizmat sifatining o'lchovi.
        buyers = await conn.fetchval(
            f"""SELECT COUNT(DISTINCT o.user_id) FROM orders o
                 WHERE o.status = 'delivered' AND {_REAL_ORDER}
                   AND o.user_id <> ALL($1::bigint[])""",
            _customer_filter_ids(),
        )
    out = dict(row or {})
    out["buyers"] = int(buyers or 0)
    return out


async def get_product_ratings(limit: int = 10, worst: bool = False,
                              min_reviews: int = 1) -> list[dict]:
    """Mahsulotlar bahosi bo'yicha. worst=True bo'lsa eng pastdan boshlab —
    aynan shu ro'yxat harakat talab qiladi."""
    order = "avg_rating ASC, cnt DESC" if worst else "avg_rating DESC, cnt DESC"
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT p.id, p.name, p.is_active,
                       COUNT(*)                   AS cnt,
                       AVG(r.rating)              AS avg_rating,
                       COUNT(*) FILTER (WHERE r.rating <= 2) AS low
                  FROM reviews r
                  JOIN products p ON p.id = r.product_id
                 WHERE r.user_id <> ALL($1::bigint[])
                 GROUP BY p.id, p.name, p.is_active
                HAVING COUNT(*) >= $2
                 ORDER BY {order}
                 LIMIT $3""",
            _customer_filter_ids(), int(min_reviews), int(limit),
        )
        return [dict(r) for r in rows]


async def get_recent_reviews(limit: int = 10, max_rating: int | None = None,
                             with_text_only: bool = False) -> list[dict]:
    """Oxirgi sharhlar, matni va muallifi bilan. max_rating berilsa faqat
    o'shandan past bahollar — shikoyatlarni bir joyda ko'rish uchun."""
    conds = ["r.user_id <> ALL($1::bigint[])"]
    args: list = [_customer_filter_ids()]
    if max_rating is not None:
        args.append(int(max_rating))
        conds.append(f"r.rating <= ${len(args)}")
    if with_text_only:
        conds.append("COALESCE(TRIM(r.comment), '') <> ''")
    args.append(int(limit))
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT r.id, r.rating, r.comment, r.created_at, r.user_id,
                       p.name AS product_name,
                       u.full_name, u.username
                  FROM reviews r
                  JOIN products p ON p.id = r.product_id
                  LEFT JOIN users u ON u.user_id = r.user_id
                 WHERE {' AND '.join(conds)}
                 ORDER BY r.created_at DESC, r.id DESC
                 LIMIT ${len(args)}""",
            *args,
        )
        return [dict(r) for r in rows]


async def get_all_reviews() -> list[dict]:
    """Every review ever left, newest first, with product and author.
    `internal` marks admin / shop accounts (_customer_filter_ids) — their
    test reviews are listed but flagged, not hidden."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.id, r.rating, r.comment, r.created_at, r.user_id,
                      p.id AS product_id, p.name AS product_name,
                      u.full_name, u.username,
                      r.user_id = ANY($1::bigint[]) AS internal
                 FROM reviews r
                 LEFT JOIN products p ON p.id = r.product_id
                 LEFT JOIN users u ON u.user_id = r.user_id
                ORDER BY r.created_at DESC, r.id DESC""",
            _customer_filter_ids(),
        )
        return [dict(r) for r in rows]


async def get_site_feedback_ask(user_id: int) -> dict:
    """How often the «sayt qulaymi?» sheet was shown to this buyer, when last,
    and whether they ever answered it."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT a.asks, a.last_asked_at,
                      EXISTS (SELECT 1 FROM site_feedback f WHERE f.user_id = $1) AS answered
                 FROM (SELECT 1) one
                 LEFT JOIN site_feedback_asks a ON a.user_id = $1""", user_id)
    return {"asks": int(row["asks"] or 0), "last_asked_at": row["last_asked_at"],
            "answered": bool(row["answered"])}


async def mark_site_feedback_asked(user_id: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO site_feedback_asks (user_id, asks, last_asked_at)
               VALUES ($1, 1, CURRENT_TIMESTAMP)
               ON CONFLICT (user_id) DO UPDATE
                  SET asks = site_feedback_asks.asks + 1, last_asked_at = CURRENT_TIMESTAMP""", user_id)


async def save_site_feedback(user_id: int, rating: int, comment: str, lang: str) -> None:
    """The Mini App's «sayt qulaymi?» stars + comment (site_feedback.py).
    Until 2026-10-18 these only went to the admins' Telegram. Rating 0 means
    "comment only, no stars" and is stored as NULL."""
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO site_feedback (user_id, rating, comment, lang) VALUES ($1, $2, $3, $4)",
            user_id, rating or None, comment or None, lang,
        )


async def get_feedback_overview() -> dict:
    """Every product review, site rating and NPS answer, newest first, with
    who left it — for the admin «💬 Izohlar» tab. `internal` marks admin /
    shop accounts; `asked_why` marks a low rating the bot already asked
    about (review_followup.py)."""
    internal = _customer_filter_ids()

    def rows(rs):
        return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in rs]

    async with pool.acquire() as conn:
        reviews = await conn.fetch(
            """SELECT r.id, r.rating, r.comment, r.created_at, r.user_id, r.order_id,
                      p.id AS product_id, p.name AS product_name, p.category,
                      u.full_name, u.username, u.phone,
                      r.user_id = ANY($1::bigint[]) AS internal,
                      (f.review_id IS NOT NULL) AS asked_why
                 FROM reviews r
                 LEFT JOIN products p ON p.id = r.product_id
                 LEFT JOIN users u ON u.user_id = r.user_id
                 LEFT JOIN review_followups f ON f.review_id = r.id
                ORDER BY r.created_at DESC, r.id DESC""", internal)
        site = await conn.fetch(
            """SELECT s.id, s.rating, s.comment, s.lang, s.created_at, s.user_id,
                      u.full_name, u.username, u.phone,
                      s.user_id = ANY($1::bigint[]) AS internal
                 FROM site_feedback s LEFT JOIN users u ON u.user_id = s.user_id
                ORDER BY s.created_at DESC, s.id DESC""", internal)
        nps = await conn.fetch(
            """SELECT n.id, n.score, n.comment, n.created_at, n.user_id,
                      u.full_name, u.username, u.phone,
                      n.user_id = ANY($1::bigint[]) AS internal
                 FROM nps_responses n LEFT JOIN users u ON u.user_id = n.user_id
                ORDER BY n.created_at DESC, n.id DESC""", internal)
        site_since = await conn.fetchval("SELECT MIN(created_at) FROM site_feedback")
    return {"reviews": rows(reviews), "site": rows(site), "nps": rows(nps),
            "site_since": site_since.isoformat() if site_since else None}


async def get_low_reviews_to_follow_up(max_rating: int, lookback_days: int,
                                       min_age_minutes: int) -> list[dict]:
    """Customers' low ratings with no comment, not yet asked about
    (review_followup.py), oldest first."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT r.id, r.user_id, r.rating, r.created_at,
                      p.name AS product_name, p.name_ru AS product_name_ru,
                      u.full_name, u.username, u.phone, u.language
                 FROM reviews r
                 JOIN products p ON p.id = r.product_id
                 JOIN users u ON u.user_id = r.user_id
                WHERE r.rating <= $1
                  AND COALESCE(BTRIM(r.comment), '') = ''
                  AND r.created_at >= CURRENT_TIMESTAMP - make_interval(days => $2)
                  AND r.created_at <= CURRENT_TIMESTAMP - make_interval(mins => $3)
                  AND NOT (r.user_id = ANY($4::bigint[]))
                  AND NOT EXISTS (SELECT 1 FROM review_followups f WHERE f.review_id = r.id)
                ORDER BY r.created_at, r.id""",
            max_rating, lookback_days, min_age_minutes, _customer_filter_ids(),
        )
        return [dict(r) for r in rows]


async def claim_review_followup(review_id: int, user_id: int) -> bool:
    """True for the one caller that may send the follow-up for this review."""
    async with pool.acquire() as conn:
        got = await conn.fetchval(
            """INSERT INTO review_followups (review_id, user_id) VALUES ($1, $2)
               ON CONFLICT (review_id) DO NOTHING RETURNING review_id""",
            review_id, user_id,
        )
        return got is not None


async def set_review_followup_delivered(review_id: int, delivered: bool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE review_followups SET delivered = $2 WHERE review_id = $1",
            review_id, delivered,
        )


async def get_review_followup_pauses(days: int) -> list[dict]:
    """Buyers asked about a low rating in the last `days` and how many
    seconds of that window are left (review_followup.restore_ai_pauses).
    sent_at was stored as CURRENT_TIMESTAMP, so LOCALTIMESTAMP is its clock."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT user_id,
                      EXTRACT(EPOCH FROM MAX(sent_at) + make_interval(days => $1)
                                         - LOCALTIMESTAMP)::int AS seconds_left
                 FROM review_followups
                WHERE delivered
                GROUP BY user_id
               HAVING MAX(sent_at) + make_interval(days => $1) > LOCALTIMESTAMP""",
            days,
        )
        return [dict(r) for r in rows]


async def get_recent_review_followup(user_id: int, days: int) -> dict | None:
    """The latest delivered follow-up to this buyer within `days`, with the
    review it asked about — for the support card's context line."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT f.review_id, f.sent_at, r.rating,
                      p.name AS product_name, p.name_ru AS product_name_ru
                 FROM review_followups f
                 JOIN reviews r ON r.id = f.review_id
                 LEFT JOIN products p ON p.id = r.product_id
                WHERE f.user_id = $1 AND f.delivered
                  AND f.sent_at >= CURRENT_TIMESTAMP - make_interval(days => $2)
                ORDER BY f.sent_at DESC
                LIMIT 1""",
            user_id, days,
        )
        return dict(row) if row else None


async def get_unreviewed_products(limit: int = 10) -> list[dict]:
    """Sotilgan, lekin hali bironta sharh olmagan mahsulotlar, ko'p
    sotilganidan boshlab. Har biri — so'ralmagan sharh.

    Buyurtma qatorlari JSON matn bo'lgani uchun sanash Python'da — SQL LIKE
    bilan qidirsak "product_id": 1 naqshi 10 va 100 ga ham tushardi, ya'ni
    ro'yxat jimgina noto'g'ri chiqardi. get_top_products ham shu sababdan
    Python'da yig'adi.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""SELECT o.items FROM orders o
                 WHERE {sale_sql('o')} AND {_REAL_ORDER}"""
        )
        products = await conn.fetch(
            """SELECT p.id, p.name FROM products p
                WHERE p.is_active = 1
                  AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.product_id = p.id)"""
        )
    wanted = {int(r["id"]): r["name"] for r in products}
    if not wanted:
        return []

    counts: dict[int, int] = {}
    for r in rows:
        try:
            items = json.loads(r["items"] or "[]")
        except (ValueError, TypeError):
            continue
        seen = set()
        for it in items:
            if not isinstance(it, dict):
                continue
            pid = it.get("product_id")
            if pid is None or int(pid) not in wanted or int(pid) in seen:
                continue
            seen.add(int(pid))                 # bitta buyurtma — bitta sanoq
            counts[int(pid)] = counts.get(int(pid), 0) + 1

    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:int(limit)]
    return [{"id": pid, "name": wanted[pid], "orders": n} for pid, n in ranked]
