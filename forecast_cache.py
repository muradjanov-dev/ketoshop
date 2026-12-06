"""
⚡ «🔮 Prognoz» ma'lumoti uchun tayyor nusxa (owner, 2026-12-06: "sayt ochilishini sekinlashtirib yubormaydimi?").

GET /admin/api/forecast-history serverda ~3 s hisoblanadi (ichki tahlil, 3 kunlik reyting, kanallar, signallar).
Natija 5 daqiqa saqlanadi; eskirgan bo'lsa (6 soatgacha) eski nusxa darhol beriladi va yangisi fonda hisoblanadi.
Har qanday o'zgartirishdan keyin (✅/❌, «Hozir yangilash», kanal qidiruvi, kunlik ish, Telegram akkaunt) clear() —
keyingi ochilishda yangi ma'lumot. Faqat shu jarayon xotirasida, bazaga yozmaydi.
"""
import asyncio
import time

TTL = 300
MAX_STALE = 6 * 3600
_state = {"at": 0.0, "data": None, "task": None, "gen": 0}


def clear() -> None:
    _state["at"], _state["data"] = 0.0, None
    _state["gen"] += 1


async def get(build):
    """build — async funksiya, to'liq ma'lumotni hisoblaydi."""
    now = time.time()
    data, age = _state["data"], now - _state["at"]
    if data is not None and age < TTL:
        return data
    if data is not None and age < MAX_STALE:
        task = _state["task"]
        if task is None or task.done():
            _state["task"] = asyncio.get_running_loop().create_task(_refresh(build))
        return data
    return await _refresh(build)


async def _refresh(build):
    gen = _state["gen"]
    data = await build()
    if gen == _state["gen"]:  # hisoblash paytida clear() bo'lgan bo'lsa, eski natijani saqlamaymiz
        _state["at"], _state["data"] = time.time(), data
    return data
