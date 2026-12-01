"""Xodim rollari (egasi, 2026-12-01): har kimga faqat o'z roliga tegishli bo'lim
ochiladi; ro'yxatda yo'q hamma narsa yopiq. Bazasiz, hech narsa yuborilmaydi."""
import asyncio
import os
import re
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

from aiogram.types import CallbackQuery, Chat, Message, User

import call_centre_bot as ccb
import config
import database
import keyboards
import order_admin_feed
import roles
from config import ADMIN_IDS, OPERATOR_IDS, STAFF_SECTIONS

ROOT = Path(__file__).resolve().parent.parent


def run(coro):
    return asyncio.run(coro)


class Base(unittest.TestCase):
    def setUp(self):
        saved = list(ADMIN_IDS), list(OPERATOR_IDS), dict(STAFF_SECTIONS)

        def back():
            ADMIN_IDS[:], OPERATOR_IDS[:] = saved[0], saved[1]
            STAFF_SECTIONS.clear()
            STAFF_SECTIONS.update(saved[2])
        self.addCleanup(back)
        STAFF_SECTIONS.clear()
        OPERATOR_IDS.clear()


def message(uid, text="x", chat="private"):
    return Message(message_id=1, date=datetime.now(), chat=Chat(id=uid, type=chat), from_user=User(id=uid, is_bot=False, first_name="A"), text=text)


def press(uid, data, chat="private"):
    return CallbackQuery(id="1", from_user=User(id=uid, is_bot=False, first_name="A"), chat_instance="1", data=data,
                         message=message(uid, chat=chat))


def opened(event, raw_state=None):
    """Does `uid in ADMIN_IDS` pass while this event is handled?"""
    async def handler(ev, data):
        return ev.from_user.id in ADMIN_IDS, list(ADMIN_IDS), roles.current.get()
    return run(roles.GrantMiddleware()(handler, event, {"raw_state": raw_state}))


class GrantTest(Base):
    def test_only_the_role_and_only_while_it_is_handled(self):
        STAFF_SECTIONS[700] = frozenset({"orders"})
        for data in ("admin_panel", "admin_menu:products", "admin:orders", "admin:orders:pending", "order_act:5:confirmed", "oe:save",
                     "voice_order:start", "ved:card", "manualconfirm:yes"):
            self.assertTrue(opened(press(700, data))[0], data)
        for data in ("admin:stats", "admin_menu:stats", "admin:users", "admin:admins", "admin:role:700", "admin:rsave:700:511",
                     "admin:setrole:700:admin", "admin:add_admin", "admin:broadcast", "broadcast:yes", "order_delete:5",
                     "order_delete_do:5", "admin:b2b_prices", "seller:add_product", "edit_prod:1", "admin:bulk_discount", "aiset:x",
                     "aibal:b:100", "main_menu", "adm_ads:token"):
            self.assertFalse(opened(press(700, data))[0], data)
        self.assertNotIn(700, ADMIN_IDS)                                     # nothing is left open after
        self.assertNotIn(700, opened(press(700, "admin:orders"))[1])         # notifications never iterate staff

    def test_typed_input_follows_the_state_and_commands_the_role(self):
        STAFF_SECTIONS[700] = frozenset({"orders"})
        self.assertTrue(opened(message(700, "Dilnoza"), "AdminStates:manual_name")[0])
        self.assertTrue(opened(message(700, "/skip"), "AdminStates:manual_discount")[0])
        self.assertFalse(opened(message(700, "90"), "AdminStates:bulk_discount_percent")[0])
        self.assertFalse(opened(message(700, "salom"), None)[0])
        self.assertFalse(opened(message(700, "/ai_balans 5"), "AdminStates:manual_name")[0])
        for text, ok in (("/admin", True), ("/ovozli_buyurtma", True), ("/xabarlar", False), ("/ai_holat", False)):
            self.assertEqual(opened(message(700, text))[0], ok, text)

    def test_full_admins_buyers_and_groups(self):
        admin = ADMIN_IDS[0]
        self.assertTrue(opened(press(admin, "anything"))[0])
        self.assertEqual(opened(press(admin, "anything"))[2], frozenset())
        self.assertFalse(opened(press(888, "admin:orders"))[0])
        STAFF_SECTIONS[700] = frozenset({"orders"})
        self.assertFalse(opened(press(700, "admin:orders", chat="supergroup"))[0])
        self.assertFalse(opened(message(700, "/admin", chat="supergroup"))[0])
        STAFF_SECTIONS[admin] = frozenset({"orders"})                        # a full admin stays full
        self.assertEqual(roles.sections_of(admin), frozenset())

    def test_several_roles_and_courier_has_no_admin_menu(self):
        STAFF_SECTIONS[700] = frozenset({"stats", "customers"})
        for data, ok in (("admin:stats", True), ("admin:msgs", True), ("freereply:5", True), ("admin:orders", False), ("admin:ban:5", False),
                         ("admin:targets", True), ("admin:targets:edit", False)):
            self.assertEqual(opened(press(700, data))[0], ok, data)
        STAFF_SECTIONS[701] = frozenset({"courier"})
        for data in ("admin_panel", "admin:orders", "admin:stats", "voice_order:start", "order_act:1:confirmed"):
            self.assertFalse(opened(press(701, data))[0], data)
        self.assertFalse(opened(message(701, "/admin"))[0])

    def test_mass_sends_deletes_and_tokens_stay_with_full_admins(self):
        everything = frozenset(roles.KEYS)
        for data in ("admin:promo:announce:1", "admin:bloger:send:1", "admin:bloger:del:1", "admin:bloger:delyes:1", "adm_ads:token",
                     "adm_ads:token_send", "admin:broadcast", "broadcast:yes", "ovid:all:go", "ombor:send_all", "order_delete:1",
                     "admin:admins", "admin:role:1", "admin:rsave:1:1", "admin:rm_admin_yes:1", "admin:ban:1", "admin:keto:toggle",
                     "admin:edit_zone:1", "aimodel:x", "aiset:x"):
            self.assertFalse(roles.call_allowed(everything, data), data)

    def test_every_listed_button_exists_in_the_code(self):
        code = "\n".join(p.read_text(encoding="utf-8") for p in [*ROOT.glob("*.py"), *(ROOT / "handlers").glob("*.py")] if p.name != "roles.py")
        for s in roles.SECTIONS.values():
            for pattern in s["calls"]:
                self.assertIn(pattern.rstrip("*").split(":")[0], code, pattern)
            for c in s["commands"]:
                self.assertRegex(code, rf'Command\([^)]*"{c}"', c)
            for st in s["states"]:
                group, _, name = st.partition(":")
                self.assertRegex(code, rf"class {group}\(StatesGroup\)", st)
                if name.rstrip("*"):
                    self.assertRegex(code, rf"\n    {re.escape(name.rstrip('*'))}\w* = State\(\)", st)


class ScreenTest(Base):
    def shown(self, sections, keyboard):
        token = roles.current.set(frozenset(sections))
        try:
            return {b.callback_data or (b.web_app and b.web_app.url) or b.url for r in keyboard().inline_keyboard for b in r}
        finally:
            roles.current.reset(token)

    def test_menus_show_only_what_opens(self):
        got = self.shown({"orders"}, lambda: keyboards.admin_panel_keyboard("uz"))
        self.assertEqual(got, {"admin_menu:products", "main_menu"})
        got = self.shown({"orders"}, lambda: keyboards.admin_products_menu_keyboard("uz"))
        self.assertEqual(got, {"admin:orders", "admin:manual_order", "admin_panel"})
        got = self.shown({"customers"}, lambda: keyboards.admin_users_menu_keyboard("uz"))
        self.assertEqual(got, {"admin:users", "admin:msgs", "admin_panel"})
        full = self.shown((), lambda: keyboards.admin_users_menu_keyboard("uz"))
        self.assertIn("admin:admins", full)
        self.assertIn("admin:broadcast", full)

    def test_main_menu(self):
        with patch.object(keyboards, "WEBAPP_URL", "https://x"), patch.object(config, "WEBAPP_URL", "https://x"):
            courier = self.shown({"courier"}, lambda: keyboards.main_menu_keyboard("uz", is_admin=True))
            orders = self.shown({"orders", "callcentre"}, lambda: keyboards.main_menu_keyboard("uz"))
            buyer = self.shown((), lambda: keyboards.main_menu_keyboard("uz"))
        self.assertIn("https://x/kuryer", courier)
        self.assertIn("courier:new_orders", courier)
        self.assertNotIn("admin_panel", courier)
        self.assertNotIn("voice_order:start", courier)
        self.assertTrue({"admin_panel", "voice_order:start", "https://x/callcentre"} <= orders)
        self.assertFalse({"admin_panel", "courier:new_orders"} & buyer)

    def test_commands(self):
        names = [c.command for c in roles.commands_for({"courier"})]
        self.assertEqual(names, ["courier"])
        names = [c.command for c in roles.commands_for({"orders", "stats"})]
        self.assertTrue({"admin", "ovozli_buyurtma", "mahsulot_savdosi"} <= set(names))
        self.assertNotIn("ai_balans", names)


class CardsTest(Base):
    def test_who_gets_order_cards(self):
        STAFF_SECTIONS.update({700: frozenset({"courier"}), 701: frozenset({"orders"}), 702: frozenset({"stats"})})
        got = order_admin_feed.recipients()
        self.assertIn(700, got)
        self.assertIn(701, got)
        self.assertNotIn(702, got)
        order = {"id": 5, "status": "confirmed", "delivery_method": "self"}
        data = lambda kb: {b.callback_data for r in kb.inline_keyboard for b in r if b.callback_data}
        self.assertTrue(all(d.startswith("cwq:") for d in data(order_admin_feed._markup(order, "uz", 700, None))))
        self.assertTrue(any(d.startswith("order_act:") for d in data(order_admin_feed._markup(order, "uz", 701, None))))


class ApplyTest(Base):
    def apply(self, uid, role, sections=frozenset()):
        bot = MagicMock(set_my_commands=AsyncMock(), send_message=AsyncMock(), delete_my_commands=AsyncMock())
        with patch.object(database, "add_admin_db", AsyncMock()) as add, patch.object(database, "remove_courier_db", AsyncMock()) as rm, \
                patch.object(roles, "drop_state", AsyncMock()):
            run(ccb.apply_role(bot, uid, role, 1, sections))
        return add, rm, bot

    def test_courier_role(self):
        add, rm, bot = self.apply(700, "staff", {"courier"})
        add.assert_awaited_once_with(700, 1, "staff", "courier")
        rm.assert_not_awaited()
        self.assertEqual(roles.sections_of(700), {"courier"})
        self.assertNotIn(700, ADMIN_IDS)
        self.assertNotIn(700, OPERATOR_IDS)
        self.assertIn("Kuryer", bot.send_message.await_args.args[1])

    def test_admin_becomes_staff_and_back(self):
        ADMIN_IDS.append(700)
        add, rm, _ = self.apply(700, "staff", {"orders", "callcentre"})
        rm.assert_awaited_once_with(700)
        self.assertEqual((700 in ADMIN_IDS, 700 in OPERATOR_IDS), (False, True))
        self.apply(700, "admin")
        self.assertEqual((700 in ADMIN_IDS, 700 in OPERATOR_IDS, 700 in STAFF_SECTIONS), (True, False, False))
        with self.assertRaises(ValueError):
            self.apply(700, "staff", set())
        with self.assertRaises(ValueError):
            self.apply(700, "staff", {"root"})

    def test_load(self):
        rows = [{"user_id": 1001, "role": "operator", "sections": ""}, {"user_id": 1002, "role": "staff", "sections": "orders,root"},
                {"user_id": ADMIN_IDS[0], "role": "staff", "sections": "orders"}, {"user_id": 1003, "role": "staff", "sections": ""}]
        with patch.object(database, "get_staff_rows", AsyncMock(return_value=rows)):
            run(roles.load())
        self.assertEqual(STAFF_SECTIONS, {1001: {"callcentre"}, 1002: {"orders"}})

    def test_seed_once(self):
        uid = roles.SEED[0][0]
        with patch.object(database, "claim_release_notes", AsyncMock(side_effect=[True, False])), patch.object(ccb, "apply_role", AsyncMock()) as ap:
            run(roles.seed(None))
            run(roles.seed(None))
        ap.assert_awaited_once_with(None, uid, "staff", None, frozenset({"courier"}))


class EditScreenTest(Base):
    def setUp(self):
        super().setUp()
        from handlers import admin
        self.admin, self.me = admin, ADMIN_IDS[0]

    def test_mask_round_trip(self):
        for s in (set(), {"courier"}, set(roles.KEYS), {"orders", "ads"}):
            self.assertEqual(roles.from_mask(roles.to_mask(s)), s)

    def test_toggle_screen(self):
        text, kb = self.admin._role_screen("X", 700, "", 0, 0, False)
        data = [b.callback_data for r in kb.inline_keyboard for b in r]
        self.assertEqual(sum(d.startswith("admin:rmask:700:") for d in data), len(roles.KEYS))
        self.assertFalse(any(d.startswith("admin:rsave") for d in data))      # nothing chosen yet
        self.assertLess(len(text), 4000)
        self.assertTrue(all(len(d) <= 64 for d in data))
        _, kb = self.admin._role_screen("X", 700, "", 1, 0, False)
        self.assertIn("admin:rsave:700:1", [b.callback_data for r in kb.inline_keyboard for b in r])

    def save(self, by, target, mask):
        cb = MagicMock(data=f"admin:rsave:{target}:{mask}", answer=AsyncMock())
        cb.from_user.id = by
        with patch.object(ccb, "apply_role", AsyncMock()) as ap, patch.object(self.admin, "_render_admin_list", AsyncMock(return_value=("t", None))), \
                patch.object(self.admin, "_support_show", AsyncMock()), patch.object(self.admin, "_admin_name", AsyncMock(return_value="X")):
            run(self.admin.admin_role_save(cb, MagicMock(send_message=AsyncMock())))
        return ap

    def test_save(self):
        courier = roles.to_mask({"courier"})
        self.assertEqual(self.save(self.me, 700, courier).await_args.args[1:], (700, "staff", self.me, {"courier"}))
        self.assertEqual(self.save(self.me, 700, roles.to_mask({"callcentre"})).await_args.args[1:], (700, "operator", self.me))
        for by, target, mask in ((999, 700, courier), (self.me, self.me, courier), (self.me, 700, 0), (self.me, 700, 1 << 20),
                                 (self.me, next(iter(config.PERMANENT_ADMIN_IDS)), courier)):
            self.save(by, target, mask).assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
