"""Saytdagi fon musiqasi — haqiqiy yozuvlar (egasi, 2026-11-15: "fondagi saytdagi
klassik musiqa ham claude tomonidan yozilgan emas balki original internetdan
olingan top classic musiqalar bo'lsin, yuqori sifatli").

Faqat erkin litsenziyali yozuvlar — Wikimedia Commons'da public domain yoki
CC0 (muallifni ko'rsatish majburiyati yo'q); har biri 2026-11-15 da Commons
API orqali tekshirilgan (LicenseShortName). Fayllar repoga qo'yilmaydi.

Ikki yo'l:
  * SITE_MUSIC_CONTACT berilgan bo'lsa (Wikimedia qoidasi: server so'rovining
    User-Agent'ida aloqa — sayt manzili yoki email), server Commons'ning MP3
    nusxasini bir marta yuklab CACHE_DIR ga saqlaydi va /music/<nom>.mp3 dan
    o'zi beradi (Range — iOS uchun — FileResponse orqali).
  * Berilmagan bo'lsa — server Wikimedia'ga umuman murojaat qilmaydi; sahifa
    fayllarni xaridorning telefoni orqali to'g'ridan-to'g'ri upload.wikimedia.org
    dan oladi (oddiy brauzer so'rovi). 2026-11-15: aloqasiz server so'rovi
    403 oldi.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path

import aiohttp
from aiohttp import web

logger = logging.getLogger(__name__)

CACHE_DIR = Path(os.getenv("SITE_MUSIC_DIR", "/tmp/ketoshop-music"))
# Egasi, 2026-11-15: "ruxsat beraman" — aloqa sifatida do'konning ochiq sayt
# manzili (config.WEBAPP_URL); SITE_MUSIC_CONTACT bilan almashtirsa bo'ladi.
CONTACT = (os.getenv("SITE_MUSIC_CONTACT") or os.getenv("WEBAPP_URL") or "").strip()
FAIL_PAUSE = 3600                     # yuklab bo'lmadi — bir soat qayta urinmaymiz
PREFETCH_GAP = 3                      # keshga yuklashda fayllar orasida, soniya
_C = "https://upload.wikimedia.org/wikipedia/commons/"

# nom → (manba, nomi uz, nomi ru, litsenziya)
TRACKS: dict[str, tuple[str, str, str, str]] = {
    "moonlight": (
        _C + "transcoded/4/48/Ludwig_van_Beethoven_-_sonata_no._14_in_c_sharp_minor_%27moonlight%27%2C_op._27_no._2_-"
             "_i._adagio_sostenuto.ogg/Ludwig_van_Beethoven_-_sonata_no._14_in_c_sharp_minor_%27moonlight%27%2C_op._"
             "27_no._2_-_i._adagio_sostenuto.ogg.mp3",
        "Betxoven — «Oy nuri» sonatasi", "Бетховен — «Лунная соната»", "Public domain"),
    "clair-de-lune": (
        _C + "transcoded/b/be/Clair_de_lune_%28Claude_Debussy%29_Suite_bergamasque.ogg/"
             "Clair_de_lune_%28Claude_Debussy%29_Suite_bergamasque.ogg.mp3",
        "Debyussi — «Oy nuri» (Clair de lune)", "Дебюсси — «Лунный свет»", "Public domain"),
    "bach-prelude": (
        _C + "transcoded/b/b6/Kimiko_Ishizaka_-_Bach_-_Well-Tempered_Clavier%2C_Book_1_-_01_Prelude_No._1_in_C_major"
             "%2C_BWV_846.ogg/Kimiko_Ishizaka_-_Bach_-_Well-Tempered_Clavier%2C_Book_1_-_01_Prelude_No._1_in_C_major"
             "%2C_BWV_846.ogg.mp3",
        "Bax — Prelyudiya do-major", "Бах — Прелюдия до мажор", "CC0 (Kimiko Ishizaka)"),
    "gymnopedie": (
        _C + "transcoded/b/b7/Gymnopedie_No._1..ogg/Gymnopedie_No._1..ogg.mp3",
        "Sati — Gimnopediya №1", "Сати — Гимнопедия №1", "CC0"),
    "bach-air": (
        _C + "e/ec/Air_-_Air_Force_Strings_-_United_States_Air_Force_Band.mp3",
        "Bax — «Air»", "Бах — «Ария»", "Public domain (US Air Force Band)"),
    "mozart-romance": (
        _C + "transcoded/b/be/Mozart_K525_Serenade_in_G_Major_2_-_Romance.ogg/"
             "Mozart_K525_Serenade_in_G_Major_2_-_Romance.ogg.mp3",
        "Motsart — «Kichik tungi serenada»: Romans", "Моцарт — «Маленькая ночная серенада»: Романс",
        "Public domain"),
}

# 🧺 Terish paneli (egasi, 2026-12-08: "klassik musiqa yoki andijon polka kabi
# kayfiyatni ko'taradigan musiqalar") — tetik polka, marsh va raqslar. Hammasi
# 2026-12-08 da Commons API orqali tekshirilgan: Public domain. «Andijon
# polkasi»ning erkin litsenziyali yozuvi Commons'da yo'q — shuning uchun yo'q.
TERISH_TRACKS: dict[str, tuple[str, str, str, str]] = {
    "tritsch-tratsch": (
        _C + "transcoded/6/6f/Akkordeonorchester_Hof_-_Tritsch-Tratsch_Polka_-_audio.ogg/"
             "Akkordeonorchester_Hof_-_Tritsch-Tratsch_Polka_-_audio.ogg.mp3",
        "Shtraus — «Trich-trach» polkasi", "Штраус — полька «Трик-трак»", "Public domain (Akkordeonorchester Hof)"),
    "radetzky": (
        _C + "e/ef/USMC_Band_-_Radetzky_March.mp3",
        "Shtraus (otasi) — Radetskiy marshi", "Штраус-отец — Марш Радецкого", "Public domain (US Marine Band)"),
    "mozart-allegro": (
        _C + "transcoded/6/68/Mozart_K525_Serenade_in_G_Major_1_-_Allegro.ogg/"
             "Mozart_K525_Serenade_in_G_Major_1_-_Allegro.ogg.mp3",
        "Motsart — «Kichik tungi serenada»: Allegro", "Моцарт — «Маленькая ночная серенада»: Аллегро",
        "Public domain"),
    "thunder-polka": (
        _C + "transcoded/d/d6/Johann_Strauss_II_-_Thunder_and_Lightning_Polka_Op.324.ogg/"
             "Johann_Strauss_II_-_Thunder_and_Lightning_Polka_Op.324.ogg.mp3",
        "Shtraus — «Momaqaldiroq va chaqmoq» polkasi", "Штраус — полька «Гром и молния»", "Public domain"),
    "hungarian-1": (
        _C + "2/23/Hungarian_Dance_No._1_-_Strolling_Strings_-_United_States_Air_Force_Band.mp3",
        "Brams — Venger raqsi №1", "Брамс — Венгерский танец №1", "Public domain (US Air Force Band)"),
    "alla-turca": (
        _C + "transcoded/b/bd/Rondo_Alla_Turka.ogg/Rondo_Alla_Turka.ogg.mp3",
        "Motsart — «Turk marshi»", "Моцарт — «Турецкий марш»", "Public domain"),
    "can-can": (
        _C + "transcoded/7/7d/Jacques_Offenbach_-_Galop_Infernal_from_Orpheus_in_the_Underworld_%28Can_Can%29_"
             "%281858%29.ogg/Jacques_Offenbach_-_Galop_Infernal_from_Orpheus_in_the_Underworld_%28Can_Can%29_"
             "%281858%29.ogg.mp3",
        "Offenbax — Kankan", "Оффенбах — Канкан", "Public domain"),
    "mozart-rondo": (
        _C + "transcoded/3/3b/Mozart_K525_Serenade_in_G_Major_4_-_Rondo.ogg/"
             "Mozart_K525_Serenade_in_G_Major_4_-_Rondo.ogg.mp3",
        "Motsart — «Kichik tungi serenada»: Rondo", "Моцарт — «Маленькая ночная серенада»: Рондо",
        "Public domain"),
    "blue-danube": (
        _C + "d/de/%22An_der_sch%C3%B6nen%2C_blauen_Donau%22%2C_performed_by_the_US_Marine_Band.mp3",
        "Shtraus — «Moviy Dunay» valsi", "Штраус — вальс «На прекрасном голубом Дунае»",
        "Public domain (US Marine Band)"),
}
PLAYLISTS = {"site": TRACKS, "terish": TERISH_TRACKS}
_ALL: dict[str, tuple[str, str, str, str]] = {**TRACKS, **TERISH_TRACKS}

_locks: dict[str, asyncio.Lock] = {}
_failed: dict[str, float] = {}


def enabled() -> bool:
    """Server keshlaydimi (Wikimedia talab qilgan aloqa berilganmi)."""
    return bool(CONTACT)


def user_agent() -> str:
    return f"KetoshopSite/1.0 ({CONTACT}) aiohttp"


def path_for(name: str) -> Path:
    return CACHE_DIR / f"{name}.mp3"


async def ensure(name: str, session: aiohttp.ClientSession | None = None) -> Path | None:
    """Kesh fayli (kerak bo'lsa yuklab olinadi) yoki None — manba ochilmadi."""
    if name not in _ALL or not enabled():
        return None
    path = path_for(name)
    if path.exists() and path.stat().st_size > 0:
        return path
    lock = _locks.setdefault(name, asyncio.Lock())
    async with lock:
        if path.exists() and path.stat().st_size > 0:
            return path
        if time.monotonic() - _failed.get(name, -1e9) < FAIL_PAUSE:
            return None
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        own = session is None
        session = session or aiohttp.ClientSession()
        try:
            async with session.get(_ALL[name][0], headers={"User-Agent": user_agent()},
                                   timeout=aiohttp.ClientTimeout(total=180)) as resp:
                if resp.status != 200:
                    logger.warning("site music %s: HTTP %s", name, resp.status)
                    _failed[name] = time.monotonic()
                    return None
                with open(tmp, "wb") as fh:
                    async for chunk in resp.content.iter_chunked(1 << 16):
                        fh.write(chunk)
            os.replace(tmp, path)
            logger.info("site music %s cached (%d KB)", name, path.stat().st_size // 1024)
            return path
        except Exception:
            logger.warning("site music %s download failed", name, exc_info=True)
            _failed[name] = time.monotonic()
            try:
                tmp.unlink()
            except OSError:
                pass
            return None
        finally:
            if own:
                await session.close()


async def music_file(request: web.Request) -> web.StreamResponse:
    name = request.match_info.get("name", "").removesuffix(".mp3")
    path = await ensure(name)
    if path is None:
        return web.Response(status=404 if name not in _ALL else 503)
    return web.FileResponse(path, headers={"Cache-Control": "public, max-age=604800",
                                           "Content-Type": "audio/mpeg"})


async def prefetch() -> None:
    """Ishga tushganda hammasini birma-bir keshga — birinchi xaridor kutmasin."""
    async with aiohttp.ClientSession() as session:
        for name in _ALL:                      # the site's first, then the terish panel's
            cached = path_for(name).exists()
            await ensure(name, session)
            if not cached:
                await asyncio.sleep(PREFETCH_GAP)   # Wikimedia answers a quick series with 429


def setup_routes(app: web.Application) -> None:
    app.router.add_get("/music/{name}", music_file)

    async def _start(_app):
        if enabled():
            _app["site_music_task"] = asyncio.create_task(prefetch())

    app.on_startup.append(_start)


def playlist(kind: str = "site") -> list[dict]:
    """Sahifa uchun (kind: "site" — sayt, "terish" — 🧺 terish paneli) (#music-playlist): [{id, src, remote, uz, ru}] — tartib bilan.
    src — bizning server (kesh yoqilgan bo'lsa) yoki to'g'ridan-to'g'ri Wikimedia;
    remote — Wikimedia (serverdagi nusxa ochilmasa, sahifa shunga o'tadi)."""
    return [{"id": k, "src": f"/music/{k}.mp3" if enabled() else v[0], "remote": v[0], "uz": v[1], "ru": v[2]}
            for k, v in PLAYLISTS.get(kind, TRACKS).items()]
