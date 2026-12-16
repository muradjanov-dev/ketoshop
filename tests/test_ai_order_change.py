"""AI: berilgan buyurtmani o'zgartirish so'rovi adminlarga boradi; retsept
davomida miqdor so'ralsa narx emas, proportsiya beriladi (egasi, 2026-12-16).
Bazaga ulanmaydi, xabar yuborilmaydi."""
import asyncio
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales
import customer_orders
from handlers import support_relay

ORDER = {"id": 1450, "status": "preparing", "delivery_method": "courier",
         "address": "Toshkent, Chilonzor", "phone": "+998901234567"}


def _message(uid=7470336601):
    return NS(from_user=NS(id=uid, full_name="Salima", username=None))


class OrderChangeTool(unittest.TestCase):
    def setUp(self):
        ai_sales._change_sent.clear()

    def _run(self, args, orders=(ORDER,)):
        relay = AsyncMock()
        with patch.object(customer_orders, "for_customer", AsyncMock(return_value=list(orders))), \
                patch.object(support_relay, "_to_admins", relay):
            out = asyncio.run(ai_sales._run_tool(object(), _message(), "buyurtmani_ozgartirish", args))
        return out, relay

    def test_request_goes_to_admins(self):
        out, relay = self._run({"buyurtma_raqami": 1450,
                                "sorov": "Kuryer emas, UzPost orqali, indeks 110100"})
        self.assertTrue(out.startswith("YUBORILDI"))
        text = relay.call_args.args[2]
        self.assertIn("#1450", text)
        self.assertIn("UzPost orqali, indeks 110100", text)
        self.assertIn("Toshkent, Chilonzor", text)

    def test_same_request_not_resent(self):
        args = {"buyurtma_raqami": 1450, "sorov": "UzPost 110100"}
        self._run(args)
        out, relay = self._run(args)
        relay.assert_not_called()
        self.assertIn("allaqachon yuborilgan", out)

    def test_someone_elses_order_refused(self):
        out, relay = self._run({"buyurtma_raqami": 999, "sorov": "UzPost"})
        relay.assert_not_called()
        self.assertIn("Xato", out)

    def test_single_open_order_used_without_number(self):
        out, relay = self._run({"buyurtma_raqami": 0, "sorov": "manzilni o'zgartiring"})
        self.assertIn("#1450", relay.call_args.args[2])

    def test_delivered_order_not_relayed(self):
        out, relay = self._run({"buyurtma_raqami": 1450, "sorov": "UzPost"},
                               orders=({**ORDER, "status": "delivered"},))
        relay.assert_not_called()
        self.assertIn("yetkazilgan", out)


class PromptRules(unittest.TestCase):
    def test_tool_is_offered(self):
        names = [getattr(t, "name", None) or t["name"] for t in ai_sales.TOOLS]
        self.assertIn("buyurtmani_ozgartirish", names)

    def test_prompt_rules(self):
        import inspect
        src = inspect.getsource(ai_sales)
        self.assertIn("BERILGAN BUYURTMANI O'ZGARTIRISH", src)
        self.assertIn("'savat ochiq emas'", src)
        self.assertIn("RETSEPT DAVOMI", src)
        self.assertIn("ANIQ MIQDORI", src)


if __name__ == "__main__":
    unittest.main()
