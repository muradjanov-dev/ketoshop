"""Notabiiy javoblar tahlilidan keyingi kafolatlar (egasi, 2026-11-30). Misollar — real javoblardan."""
import asyncio
import os
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")

import ai_sales
import ai_tone as t
import comment_ai as c
import complaints
import customer_portrait
import unpaid_cases as u


class LettersTest(unittest.TestCase):
    def test_broken_letters(self):
        for bad, good in (("каталогда ё‘қ", "каталогда йўқ"), ("41 000 со‘м", "41 000 сўм"), ("ёг‘и", "ёғи"),
                          ("хами́рни", "хамирни"), ("зәйтун", "зайтун"), ("та’ми", "таъми"), ("о‘рнига", "ўрнига")):
            self.assertEqual(t.clean_letters(bad), good)
        self.assertEqual(t.clean_letters("bo‘ladi, yog‘i"), "bo'ladi, yog'i")

    def test_brand_names_stay_latin(self):
        from translit import lat_to_cyr
        self.assertIn("Extra Virgin", lat_to_cyr("Zaytun yog'i PICASSO Extra Virgin Olive Oil"))


class TidyTest(unittest.TestCase):
    BODY = "Salqin va quruq joyda, og'zi mahkam yopiq holda saqlang."

    def test_alik_only_to_a_greeting(self):
        self.assertEqual(t.tidy("Ва алайкум ассалом! Сизга ҳам раҳмат.", "Рахмат", None), "Сизга ҳам раҳмат.")
        self.assertTrue(t.tidy("Va alaykum assalom! Bor.", "Assalomu alaykum, kepak bormi", None).startswith("Va alaykum"))

    def test_internal_price_talk_removed(self):
        out = t.tidy("Kechirasiz, narxlarni aniqroq yozib beraman. 2-nav un bilan uy noni qilish qulay.", "2 navli un", None)
        self.assertEqual(out, "2-nav un bilan uy noni qilish qulay.")

    def test_info_offer_tail_removed_but_order_offer_kept(self):
        tail = " Agar xohlasangiz, aynan bulochka uchun nisbatini ham yozib beraman."
        self.assertEqual(t.tidy(self.BODY + tail, "qancha", None), self.BODY)
        for keep in (" Xohlasangiz, undan 1-2 dona qo'shib beramiz.",
                     " Хоҳласангиз, шуни ботда расмийлаштириб бериб қўямиз: @ketoshopbot"):
            self.assertIn(keep.strip()[:15], t.tidy(self.BODY + keep, "?", None))

    def test_second_question_in_a_row_removed_unless_needed(self):
        q = self.BODY + " Nonni qolipda qilmoqchimisiz?"
        self.assertEqual(t.tidy(q, "x", "Kepakli nonmi?"), self.BODY)
        self.assertEqual(t.tidy(q, "x", "Kepakli non."), q)
        need = self.BODY + " Qaysi viloyatga yuboramiz?"
        self.assertEqual(t.tidy(need, "x", "Kepakli nonmi?"), need)
        self.assertEqual(t.tidy("Qaysi biri?", "x", "Bormi?"), "Qaysi biri?")

    def test_delivery_question_kept_and_greeting_after_break_survives(self):
        q = self.BODY + " Qaysi usul qulay?"
        self.assertEqual(t.tidy(q, "x", "Bormi?"), q)
        out = t.greet_first(t.tidy("Ва алайкум ассалом! Бодом сути йўқ.", "бодом сути борми", None), "uz_cyr", True)
        self.assertEqual(out, "Ассалому алайкум! Бодом сути йўқ.")

    def test_greeting_in_the_script_of_the_reply(self):
        self.assertTrue(t.greet_first("Почта орқали ҳам юборамиз.", "uz", True).startswith("Ассалому алайкум!"))
        self.assertTrue(t.greet_first("Pochta orqali yuboramiz.", "uz_cyr", True).startswith("Assalomu alaykum!"))
        self.assertTrue(t.greet_first("Есть, 41 000 сум.", "ru", True).startswith("Здравствуйте!"))
        self.assertTrue(t.greet_first("Доставка по городу быстрая, выбирайте.", "uz", True).startswith("Здравствуйте!"))

    def test_promise_detected(self):
        self.assertTrue(t.is_promise("10:00 дан 18:30 гача қилиб қўямиз, шу орада олиб боришга узатамиз."))
        self.assertFalse(t.is_promise("Kuryer odatda 24 soat ichida yetkazadi."))


class PromptTest(unittest.TestCase):
    def test_contradictions_are_gone(self):
        rules = ai_sales._sales_rules()
        for gone in ("AVVAL to'g'ridan javob ('Ha, bo'ladi'", "Sizga qanday murojaat qilaylik?", "Yoshingizni bilsak",
                     "javobni 'Assalomu alaykum!' bilan boshla, mijoz salom bergan"):
            self.assertNotIn(gone, rules)
        for there in ("ISM VA YOSHNI SO'RAMA", "VA'DA BERMA", "Shior", "Ketma-ket ikki javobni savol bilan tugatma"):
            self.assertIn(there, rules)
        self.assertFalse(customer_portrait.ASK_ENABLED)
        self.assertEqual(customer_portrait.drop_profile_questions(
            "Uy raqamini oldik. Sizga qanday murojaat qilaylik?", None), "Uy raqamini oldik.")


class CommentTest(unittest.TestCase):
    def test_price_asks_without_product_are_interest(self):
        for text in ("Narxi bn ayting", "Нархи канча", "Assalomualeykum narxi necpul ekan", "@ketoshop.uz нархи"):
            self.assertTrue(c.is_interest(text), text)
        for text in ("бодом унини нархи канча", "Rahmat", "Narhi qancha 2 kl Namanganga yuborasizmi"):
            self.assertFalse(c.is_interest(text), text)

    def test_phone_instead_of_template(self):
        self.assertIn("998", c.holding_reply("boshqa", "oka nomerisni yozvorin"))
        self.assertNotIn("998", c.holding_reply("boshqa", "Tarkibi qanaqa foizda?"))
        self.assertEqual(c.ensure_phone("Tel nomer", "Telefon: +998993641343"), "Telefon: +998993641343")

    def test_both_stevia_packs(self):
        packs = {"steviya": [(52.0, "STEVIYA 5kg", "360 000"), (50.0, "Steviya 2 kg", "150 000")]}
        with patch.dict(c._sale_packs, packs, clear=True):
            out = c.ensure_both_packs("Assalomu alaykum, 2 kg Steviya hozir aksiyada — 150 000 so'm.")
            self.assertIn("5kg ham aksiyada: 360 000 so'm (−52%)", out)
            cyr = c.ensure_both_packs("Стевия 2 кг ҳозир акцияда — 150 000 сўм.")
            self.assertIn("360 000 сўм", cyr)
            both = "Steviya 5 kg va 2 kg aksiyada, −52% va −50%."
            self.assertEqual(c.ensure_both_packs(both), both)
            self.assertEqual(c.ensure_both_packs("Steviya 2 kg bor."), "Steviya 2 kg bor.")

    def test_complaints_found_in_the_audit(self):
        for text in ("sirli sovga chiqmadi aldash yaxshi emas", "Hech kim boglanmadi",
                     "Мани заказларим нима булди? Бухорога юбордингизларми?", "А что стало с моими заказами"):
            self.assertTrue(complaints.is_complaint(text), text)


class UnpaidTest(unittest.TestCase):
    NOW = datetime(2026, 11, 30, 7, 0)                      # 12:00 Toshkent

    def case(self, **kw):
        return dict({"id": 3, "user_id": 77, "full_name": "A <b>", "username": None, "source": "chek", "note": "un",
                     "opened_at": self.NOW - timedelta(hours=5), "reminded_at": self.NOW - timedelta(hours=4)}, **kw)

    def test_claims(self):
        for text in ("Мен пул утказдим", "Почему вернулись? Верните мне мои деньги", "to'lov qildim",
                     "что стало с моими заказами, которые я оплатила?"):
            self.assertTrue(u.is_paid_claim(text), text)
        for text in ("Qanday to'lov qilaman", "Пулни Карта оркали ми", "Сизга картага пул ташимиз", "ertaga to'layman"):
            self.assertFalse(u.is_paid_claim(text), text)

    def test_reminder_schedule_and_card(self):
        self.assertTrue(u.due(self.case(), self.NOW))
        self.assertFalse(u.due(self.case(reminded_at=self.NOW - timedelta(hours=2)), self.NOW))
        old = self.case(opened_at=self.NOW - timedelta(days=5), reminded_at=self.NOW - timedelta(hours=10))
        self.assertFalse(u.due(old, self.NOW))
        self.assertIn("A &lt;b&gt;", u.card(self.case(), self.NOW))
        self.assertEqual(u.keyboard(3).inline_keyboard[0][0].callback_data, "tolov_hal:3")

    def test_remind_quiet_at_night_and_marks_after_send(self):
        conn = NS(fetch=AsyncMock(return_value=[self.case()]), execute=AsyncMock())

        class Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return False
        bot = NS(send_message=AsyncMock())
        with patch.object(u.database, "pool", NS(acquire=lambda: Ctx()), create=True), \
                patch.object(u, "_ensure", AsyncMock()), patch.object(u, "ADMIN_IDS", [1, 2]):
            self.assertEqual(asyncio.run(u.remind(bot, datetime(2026, 11, 30, 20, 0))), 0)
            bot.send_message.assert_not_awaited()
            self.assertEqual(asyncio.run(u.remind(bot, self.NOW)), 1)
        self.assertEqual({k.args[0] for k in bot.send_message.await_args_list}, {1, 2})   # faqat adminlar
        self.assertIn("reminded_at", conn.execute.await_args.args[0])

    def test_text_claim_opens_only_without_an_order(self):
        for has, expected in ((1, False), (None, True)):
            conn = NS(fetchval=AsyncMock(return_value=has))

            class Ctx:
                async def __aenter__(self):
                    return conn

                async def __aexit__(self, *a):
                    return False
            with patch.object(u.database, "pool", NS(acquire=lambda: Ctx()), create=True), \
                    patch.object(u, "open_case", AsyncMock()) as opened:
                got = asyncio.run(u.from_text(NS(id=77, full_name="A", username=None), "Мен пул утказдим"))
            self.assertEqual((got, opened.await_count), (expected, int(expected)))


if __name__ == "__main__":
    unittest.main()
