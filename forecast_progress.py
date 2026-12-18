"""🔮 Prognoz aniqligi: birinchi kunlarga nisbatan qanchaga yaxshilandi.

Egasi, 2026-12-18: "prognozlarimiz birinchi kunga qaraganda necha foiz aniqlashdi va
yaxshilandi?". Raqamlar faqat bazada bo'lgani uchun bot o'zi hisoblab adminlarga
yuboradi (bir marta, KEY bilan; kunduzi) va /prognoz_aniqlik buyrug'i bilan istalgan payt.

Uch o'lchov, hammasi WAPE (|haqiqat − prognoz| yig'indisi / haqiqat yig'indisi),
aniqlik = 100% − xato:
  1. Haftalik prognoz, jonli: 1 hafta oldin qilingan prognoz (forecast_snapshots, h=1)
     vs o'sha haftaning haqiqiy sotuvi — dastlabki tugagan haftalar va oxirgilari.
  2. 3 kunlik prognoz, jonli: forecast_3d_snapshots (ansambl, ens_weighted) vs 3 kunlik
     haqiqiy sotuv — birinchi WINDOW ta oyna va oxirgi WINDOW ta oyna.
  3. Model o'z tarixida (backtest): forecast_tuning_log dagi birinchi kun va oxirgi kun.
Nuqta kam bo'lsa — shuni ochiq aytadi, raqam to'qimaydi. Faqat o'qiydi.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
from datetime import date, datetime, timedelta, timezone

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

import database

logger = logging.getLogger(__name__)
router = Router(name="forecast_progress")

TZ = timezone(timedelta(hours=5))
KEY = "2026-12-18-prognoz-aniqlik-v2"   # v1 bir haftani bir necha marta sanardi
SEND_HOURS = (9, 21)
WINDOW = 7            # 3 kunlik: birinchi/oxirgi 7 ta oyna
WEEKS = 2             # haftalik: birinchi/oxirgi 2 ta hafta
D3_MODEL = "ens_weighted"


def wape(pairs: list[tuple[float, float]]) -> float | None:
    """pairs: (haqiqat, prognoz). Xato ulushi yoki None."""
    act = sum(a for a, _ in pairs)
    return sum(abs(a - p) for a, p in pairs) / act if act > 0 else None


def compare(series: list[tuple[str, float, float]], size: int) -> dict | None:
    """series: (sana, haqiqat, prognoz), vaqt bo'yicha. Birinchi `size` ta va oxirgi `size` ta."""
    series = sorted(s for s in series if s[1] and s[1] > 0)
    if len(series) < 2:
        return None
    k = min(size, len(series) // 2)
    first, last = series[:k], series[-k:]
    e0, e1 = wape([(a, p) for _, a, p in first]), wape([(a, p) for _, a, p in last])
    if e0 is None or e1 is None:
        return None
    return {"first_from": first[0][0], "first_to": first[-1][0], "last_from": last[0][0], "last_to": last[-1][0],
            "n": len(series), "k": k, "err0": e0, "err1": e1, "bias0": bias(first), "bias1": bias(last)}


def bias(points) -> float:
    """(prognoz − haqiqat) / haqiqat: manfiy — prognoz past edi (sotuv kutilgandan ko'p)."""
    act = sum(a for _, a, _ in points)
    return (sum(p for _, _, p in points) - act) / act if act else 0.0


def weekly_points(rows: list[dict]) -> list[tuple[str, float, float]]:
    """Har tugagan hafta uchun BITTA prognoz: hafta boshlanishidan oldingi oxirgi kun (made_on < hafta)
    qilingani. (Oldin har kungi surat alohida nuqta bo'lib, bir hafta bir necha marta sanalardi.)"""
    best: dict[str, dict] = {}
    for r in rows:
        wk, made = r["target_week"], r["made_on"]
        if not made < wk or not r.get("actual"):
            continue
        if wk not in best or made > best[wk]["made_on"]:
            best[wk] = r
    return [(wk, float(r["actual"]), float(r["p50"])) for wk, r in sorted(best.items())]


def backtest_change(log: list[tuple[str, float | None]]) -> dict | None:
    pts = sorted((d, m) for d, m in log if m is not None)
    if len(pts) < 2:
        return None
    return {"first_day": pts[0][0], "last_day": pts[-1][0], "err0": pts[0][1], "err1": pts[-1][1], "days": len(pts)}


async def collect() -> dict:
    import forecast_3d
    import forecast_engine
    await forecast_engine.ensure_tables()
    weekly = await database.get_weekly_sales()
    weeks = weekly.get("weeks") or []
    async with database.pool.acquire() as conn:
        rows = await forecast_engine.evaluation_rows(conn, weeks)
        log = await conn.fetch("SELECT day, data FROM forecast_tuning_log ORDER BY day")
        await forecast_3d.ensure_tables(conn)
        days = await forecast_3d._days(conn)
        snaps = await conn.fetch("SELECT made_on, model, window_start, p50 FROM forecast_3d_snapshots")
    today = datetime.now(TZ).date()
    by_day = {d["day"]: d["value"] for d in days}
    d3 = []
    for r in snaps:
        if r["model"] != D3_MODEL:
            continue
        ws = r["window_start"]
        if ws + timedelta(days=forecast_3d.WIN - 1) >= today:
            continue
        actual = sum(by_day.get(ws + timedelta(days=i), 0.0) for i in range(forecast_3d.WIN))
        d3.append((ws.isoformat(), actual, float(r["p50"])))
    wk = weekly_points(rows)
    floor = {}
    try:  # mukammal model ham erisha olmaydigan xato (buyurtmalar tasodifiyligi) — forecast_daily.noise_floor
        import forecast_daily
        import forecast_split
        hist = {d["day"]: d for d in days if d["day"] < today}
        full = forecast_split.series_days(hist, min(hist), today - timedelta(days=1))
        S = forecast_daily.series(full)
        floor = {h: forecast_daily.noise_floor(S, h) for h in (3, 7)}
    except Exception:
        logger.warning("noise floor failed", exc_info=True)
    bt = []
    for r in log:
        try:
            bt.append((r["day"].isoformat(), json.loads(r["data"]).get("bt_mape")))
        except Exception:
            continue
    return {"weekly": compare(wk, WEEKS), "weeks": wk[-8:], "d3": compare(d3, WINDOW), "backtest": backtest_change(bt),
            "floor": floor,
            "first_snapshot": min((r["made_on"] for r in rows), default=None), "today": today.isoformat()}


def _mln(v: float) -> str:
    return f"{v / 1e6:.1f} mln"


def _d(iso: str) -> str:
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m")
    except ValueError:
        return iso


def _line(title: str, c: dict | None, unit: str) -> str:
    if not c:
        return f"{title}\n   hali solishtirishga yetarli tugagan {unit} yo'q."
    acc0, acc1 = 100 * (1 - c["err0"]), 100 * (1 - c["err1"])
    pp = acc1 - acc0
    rel = (c["err0"] - c["err1"]) / c["err0"] * 100 if c["err0"] else 0
    word = "yaxshilandi" if pp > 0.5 else "yomonlashdi" if pp < -0.5 else "deyarli o'zgarmadi"
    change = f"xato {abs(rel):.0f}% ga {'kamaydi' if rel >= 0 else 'oshdi'}"
    return (f"{title}\n"
            f"   boshida ({_d(c['first_from'])}–{_d(c['first_to'])}): aniqlik <b>{acc0:.0f}%</b> (xato {100 * c['err0']:.0f}%)\n"
            f"   hozir ({_d(c['last_from'])}–{_d(c['last_to'])}): aniqlik <b>{acc1:.0f}%</b> (xato {100 * c['err1']:.0f}%)\n"
            f"   → {word}: <b>{pp:+.0f} foiz punkt</b>, {change}\n"
            f"   ({c['n']} ta {unit}, har tomonda {c['k']} tadan)"
            + (f"\n   ⚠️ {unit.capitalize()} juda kam — bu tasodif bo'lishi mumkin, xulosa erta." if c["n"] < 6 else "")
            + f"\n   Hozirgi davrda prognoz haqiqatdan {_dir(c['bias1'])}")


def _dir(b: float) -> str:
    if abs(b) < .05:
        return "deyarli farq qilmadi (siljish yo'q)."
    if b < 0:
        return f"<b>{abs(b) * 100:.0f}% past</b> edi — sotuv kutilgandan ko'p bo'ldi."
    return f"<b>{b * 100:.0f}% yuqori</b> edi — sotuv kutilgandan kam bo'ldi."


def report_text(r: dict) -> str:
    parts = ["🔮 <b>Prognozlar aniqligi — boshidan hozirgacha</b>\n"]
    parts.append(_line("📅 <b>Haftalik sotuv</b> (hafta boshlanishidan oldingi kun aytilgani):", r.get("weekly"), "hafta"))
    if r.get("weeks"):
        parts.append("   " + "\n   ".join(
            f"{_d(w)}-hafta: prognoz {_mln(p)} · haqiqat {_mln(a)} ({(p - a) / a * 100:+.0f}%)" for w, a, p in r["weeks"]))
    parts.append(_line("⏱ <b>3 kunlik sotuv</b> (ansambl model):", r.get("d3"), "oyna"))
    bt = r.get("backtest")
    if bt:
        a0, a1 = 100 * (1 - bt["err0"]), 100 * (1 - bt["err1"])
        parts.append(f"🧪 <b>Model o'z tarixida tekshiruvda</b> (backtest):\n"
                     f"   {_d(bt['first_day'])}: aniqlik <b>{a0:.0f}%</b> → {_d(bt['last_day'])}: <b>{a1:.0f}%</b> "
                     f"({a1 - a0:+.0f} foiz punkt, {bt['days']} kunlik sozlash)")
    fl = r.get("floor") or {}
    if fl.get(3) or fl.get(7):
        parts.append("🎲 <b>Eng yuqori mumkin bo'lgan aniqlik</b> (buyurtmalar tasodifiyligi tufayli mukammal model ham "
                     "shundan oshmaydi):\n"
                     + "\n".join(f"   {h} kun: ~{100 * (1 - v):.0f}%" for h, v in sorted(fl.items()) if v))
    parts.append("ℹ️ Aniqlik = 100% − o'rtacha xato (WAPE). Birinchi haftalarda nuqta kam — raqam "
                 "har hafta aniqlashib boradi. Bu hisobot faqat bazadagi haqiqiy prognoz va sotuvdan.")
    return "\n\n".join(parts)


async def send_to_admins(bot) -> int:
    from config import ADMIN_IDS
    text = report_text(await collect())
    n = 0
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode="HTML", disable_web_page_preview=True)
            n += 1
        except Exception:
            pass
    return n


async def start(bot) -> None:
    """Bir marta, kunduzi: adminlarga hisobot (egasining savoliga javob)."""
    await asyncio.sleep(240)
    while True:
        try:
            now = datetime.now(TZ)
            if SEND_HOURS[0] <= now.hour < SEND_HOURS[1]:
                if await database.claim_release_notes(KEY):
                    try:
                        await send_to_admins(bot)
                    except Exception:
                        await database.release_release_notes(KEY)
                        raise
                return
        except Exception:
            logger.exception("forecast progress report failed")
        await asyncio.sleep(900)


@router.message(Command("prognoz_aniqlik"))
async def cmd_report(message: Message):
    from config import ADMIN_IDS
    if message.from_user is None or message.from_user.id not in ADMIN_IDS:
        return
    try:
        text = report_text(await collect())
    except Exception as exc:
        logger.exception("forecast progress command failed")
        text = f"⚠️ Hisoblab bo'lmadi: {html.escape(str(exc))}"
    await message.answer(text, parse_mode="HTML", disable_web_page_preview=True)
