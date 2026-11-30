"""Kechki savol — 1–10-dekabr, 19:47, kunlik maslahat o'rniga.

Egasi, 2026-11-30: "biz faollikni oshirishimiz kerak" — 27–30.11 dagi maslahat
postlariga 0–2 ta izoh kelgan, odamlar o'zi haqida gapiradigan postlarga 7 ta.
O'nta savolni egasi ko'rib tasdiqlagan (4-savol — uning so'zi bilan).

Matn aynan shunday chiqadi: AI qayta yozmaydi, do'kon havolasi va «savolingiz
bo'lsa» qatori qo'shilmaydi — oxirida faqat kanal imzosi (channel_signature).
Maslahatlar navbati joyida turadi va 11-dekabrda davom etadi.
"""
from __future__ import annotations

from datetime import date

QUESTIONS: dict[date, str] = {
    date(2026, 12, 1): (
        "🍳 <b>Бугун нонуштага нима едингиз?</b>\n\n"
        "Битта сўз билан ёзсангиз ҳам бўлади. Қани, кўрайлик: ким тухумчи, ким сутчи 😄"),
    date(2026, 12, 2): (
        "🍬 <b>Стевиями ёки эритритол?</b>\n\n"
        "❤️ — стевия тарафдоримиз\n🔥 — фақат эритритол\n\nНега айнан шу? Изоҳда кутамиз."),
    date(2026, 12, 3): (
        "🍞 <b>Биринчи кето нонингиз қандай чиққан эди?</b>\n\n"
        "Тошдек қаттиқми ёки момиқми? Расмингиз бўлса, изоҳда кўришни жуда истардик 📸"),
    date(2026, 12, 4): (
        "📍 <b>Бизни қаердан туриб кузатиб боряпсиз?</b>\n\n"
        "Сизнинг ҳудудингизда соғлом овқатланиш қай даражада: одамлар қизиқяптими, маҳсулот топиш осонми?\n\n"
        "Изоҳда кутамиз 👇"),
    date(2026, 12, 5): (
        "🍰 <b>Қайси бирини ташлаш энг қийин бўлди?</b>\n\n"
        "1️⃣ Торт\n2️⃣ Шоколад\n3️⃣ Газли ичимлик\n4️⃣ Оппоқ нон\n\nРақамини ёзсангиз кифоя."),
    date(2026, 12, 6): (
        "👩‍🍳 <b>Меҳмон келди, уйда ун йўқ. Нима пиширасиз?</b>\n\n"
        "Энг тез ва мазали ғоянгизни бўлишсангиз, бошқаларга ҳам асқотади."),
    date(2026, 12, 7): (
        "😅 <b>«Нега нон емаяпсан?» деганларга нима деб жавоб берасиз?</b>\n\n"
        "Энг қизиқ жавобни кутяпмиз!"),
    date(2026, 12, 8): (
        "☕️ <b>Чой ё қаҳва?</b>\n\n❤️ — чой\n🔥 — қаҳва\n\n"
        "Ичига нима қўшасиз: стевия, сут, лимон ё ҳеч нарса?"),
    date(2026, 12, 9): (
        "🤔 <b>Топинг-чи: 🥥 + 🍫 + ❄️ = ?</b>\n\n"
        "Кўнглингизга келган биринчи ширинлик. Ким чиройлироқ ном топаркин?"),
    date(2026, 12, 10): (
        "🌿 <b>Соғлом овқатланишга ўтиб, ўзингизда нимани сездингиз?</b>\n\n"
        "Катта ё кичик, фарқи йўқ. Сизнинг битта гапингиз кимгадир туртки бўлиши мумкин 💚"),
}


def text_for(day: date) -> str | None:
    return QUESTIONS.get(day)


def is_question(text: str | None) -> bool:
    """post_ask: bu postga «savolingiz bo'lsa» qatori qo'shilmaydi."""
    return bool(text) and text.strip() in QUESTIONS.values()
