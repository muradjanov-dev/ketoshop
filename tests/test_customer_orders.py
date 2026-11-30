"""Buyurtmalar akkaunt va TASDIQLANGAN telefon bo'yicha (customer_orders.py, egasi 2026-11-30)."""
import asyncio
import os
import unittest
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales
import customer_orders as co
import site_assistant

MANUAL = {"id": 1201, "status": "confirmed", "delivery_method": "self", "total": 120000, "payment_method": "cash",
          "address": "Maxfiy ko'cha 5", "address_note": None, "cheque_file_id": None, "user_id": 1,
          "created_at": datetime(2026, 11, 29, 9, 0), "items": '[{"name": "Bodom uni 500gr", "quantity": 1}]'}
OWN = dict(MANUAL, id=900, status="delivered", address="Uyim", created_at=datetime(2026, 11, 1), delivered_at=None)


def contact(owner, sender=77, phone="998901234567"):
    return NS(contact=NS(user_id=owner, phone_number=phone), from_user=NS(id=sender, full_name="A", username=None),
              chat=NS(type="private", id=sender), answer=AsyncMock())


class TrustTest(unittest.TestCase):
    def setUp(self):
        co._pending.clear()
        co._alerted.clear()

    def test_only_own_contact_is_trusted(self):
        self.assertTrue(co.is_own_contact(contact(77)))
        for other in (contact(99), contact(None)):
            self.assertFalse(co.is_own_contact(other))
            self.assertIsNone(asyncio.run(co.remember(other)))
        self.assertEqual(co.phone9("+998 90 123-45-67"), "901234567")
        self.assertIsNone(co.phone9("12345"))

    def test_phone_orders_merged_without_address(self):
        with patch.object(co.database, "get_user_orders", AsyncMock(return_value=[OWN])), \
                patch.object(co, "trusted_phones", AsyncMock(return_value={"901234567"})), \
                patch.object(co, "by_phones", AsyncMock(return_value=[MANUAL, OWN])):
            out = asyncio.run(co.for_customer(77))
        self.assertEqual([o["id"] for o in out], [1201, 900])
        self.assertIsNone(out[0]["address"])
        self.assertEqual(out[1]["address"], "Uyim")
        self.assertEqual([o["id"] for o in co.choose(out)], [1201])
        self.assertEqual([o["id"] for o in co.choose(out, 900)], [900])
        self.assertEqual(co.choose(out, 5), [])

    def test_no_trusted_phone_means_no_phone_search(self):
        self.assertEqual(asyncio.run(co.by_phones(set())), [])
        self.assertEqual(asyncio.run(co.by_phones({"abc", "' OR 1=1"})), [])


class ToolTest(unittest.TestCase):
    def setUp(self):
        co._pending.clear()
        co._alerted.clear()
        ai_sales._sessions.clear()
        self.addCleanup(ai_sales._sessions.clear)

    def _status(self, message, trusted=(), orders=(), bot=None, args=None):
        with patch.object(co, "for_customer", AsyncMock(return_value=list(orders))), \
                patch.object(co, "trusted_phones", AsyncMock(return_value=set(trusted))), \
                patch.object(ai_sales, "_lang", AsyncMock(return_value="uz")):
            return asyncio.run(ai_sales._tool_order_status(77, args or {}, bot, message))

    def test_manual_order_status_is_told(self):
        out = self._status(contact(77), orders=[dict(MANUAL, address=None)])
        self.assertIn("#1201", out)
        self.assertIn("tasdiqlangan", out)
        self.assertNotIn("Maxfiy", out)

    def test_bot_chat_gets_the_contact_button(self):
        out = self._status(contact(77))
        self.assertIn("Raqamni yuborish", out)
        self.assertEqual(ai_sales._session(77)["keyboard"], "contact")
        self.assertIn(77, co._pending)
        kb = co.contact_keyboard("uz")
        self.assertTrue(kb.keyboard[0][0].request_contact)

    def test_site_button_is_sent_to_the_bot(self):
        bot = NS(send_message=AsyncMock())
        message = NS(web_cards=[], from_user=NS(id=77), chat=NS(id=77))
        out = self._status(message, bot=bot)
        bot.send_message.assert_awaited_once()
        self.assertIn("ketoshopbot", out)
        self.assertNotIn("keyboard", ai_sales._session(77))

    def test_confirmed_but_missing_goes_to_admins_once(self):
        with patch("handlers.support_relay._to_admins", AsyncMock()) as to_admins:
            for _ in range(2):
                out = self._status(contact(77), trusted={"901234567"}, bot=NS())
        self.assertEqual(to_admins.await_count, 1)
        self.assertIn("Xodimimizga yubordik", out)

    def test_foreign_number_never_revealed(self):
        out = self._status(contact(77), orders=[OWN], args={"buyurtma_raqami": 1201})
        self.assertIn("HECH NARSA AYTMA", out)
        self.assertNotIn("Bodom", out)


class ContactTest(unittest.TestCase):
    def test_waits_only_for_own_contact_after_a_question(self):
        co._pending.clear()
        self.assertFalse(asyncio.run(co._waiting(contact(77))))
        co.wait_for(77)
        self.assertTrue(asyncio.run(co._waiting(contact(77))))
        self.assertFalse(asyncio.run(co._waiting(contact(99))))          # birovning kontakti

    def test_answer_after_confirmation(self):
        import ai_dialog
        co.wait_for(77)
        message = contact(77)
        with patch.object(co, "remember", AsyncMock(return_value="901234567")), \
                patch.object(co, "for_customer", AsyncMock(return_value=[dict(MANUAL, address=None)])), \
                patch.object(ai_sales, "_lang", AsyncMock(return_value="uz")), \
                patch.object(ai_dialog, "record", AsyncMock()):
            asyncio.run(co.on_lookup_contact(message, None))
        text = message.answer.await_args.args[0]
        self.assertIn("#1201", text)
        self.assertIn("Bodom uni 500gr ×1", text)
        self.assertNotIn("Maxfiy", text)
        self.assertNotIn(77, co._pending)


class WiringTest(unittest.TestCase):
    def test_site_cards_use_the_same_orders(self):
        with patch.object(co, "for_customer", AsyncMock(return_value=[dict(MANUAL, address=None)])):
            cards = asyncio.run(site_assistant.order_cards(77, "uz", None))
        self.assertEqual(cards[0]["id"], 1201)
        self.assertIsNone(cards[0]["address"])

    def test_rule(self):
        self.assertIn("'buyurtmangiz yo'q' deb tugatma", ai_sales._sales_rules())


if __name__ == "__main__":
    unittest.main()
