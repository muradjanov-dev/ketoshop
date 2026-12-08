"""🧺 Terish — o'z bo'limi, orqaga tugmasi va fon musiqasi (egasi, 2026-12-08):
"terish bo'limi alohida bo'lim bo'lsin kuryer bo'limiga o'xshab" / "yoki kuryer
paneli ichida katta bo'lim bo'lsin" / "terish panelidan ortga qaytish qismi yo'q
ekan" / "fonga musiqa ... saytdek o'chirib yoqsa boshqa musiqa". Hech qanday ovoz
chiqmaydi, Wikimedia'ga murojaat yo'q."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test/test")
os.environ.setdefault("BOT_TOKEN", "1:test")
os.environ.setdefault("ADMIN_WEB_PASSWORD", "test")

from aiohttp.test_utils import make_mocked_request  # noqa: E402

import admin_web  # noqa: E402
import site_music  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ADMIN = (ROOT / "webapp" / "admin.html").read_text(encoding="utf-8")
TERISH = (ROOT / "webapp" / "terish.html").read_text(encoding="utf-8")


class SectionTest(unittest.TestCase):
    def test_admin_has_its_own_terish_tab(self):
        self.assertIn('<button class="tab" data-view="terish">🧺 Terish</button>', ADMIN)
        views = re.search(r"const VIEWS=\[(.*?)\];", ADMIN).group(1)
        self.assertIn("'terish'", views)
        self.assertIn('<section class="view" id="view-terish">', ADMIN)
        self.assertIn('id="terishFrame"', ADMIN)
        self.assertIn("f.src='/terish?embed=1'", ADMIN)                  # loaded on first open only
        self.assertIn("v==='courier'||v==='terish'", ADMIN)              # full width like the board
        self.assertNotIn('href="/terish"', ADMIN)                        # the board's button stays inside
        self.assertIn("onclick=\"switchView('terish')\"", ADMIN)

    def test_courier_panel_has_a_big_terish_section(self):
        self.assertIn("body.kuryer-mode .view:not(#view-courier):not(#view-terish){display:none!important}", ADMIN)
        self.assertIn("body.kuryer-mode .kq-tabs{display:flex", ADMIN)
        kq = re.search(r'<div class="kq-tabs" id="kqTabs">(.*?)</div>', ADMIN, re.S).group(1)
        self.assertIn('data-view="courier">🚚 Doska', kq)
        self.assertIn('data-view="terish">🧺 Terish', kq)

    def test_back_button_in_the_standalone_panel(self):
        self.assertIn('id="back"', TERISH)
        self.assertIn("function goBack(){", TERISH)
        self.assertIn("tg.close()", TERISH)                              # from the bot: back to the chat
        self.assertIn("location.href='/admin#terish'", TERISH)
        self.assertIn("tg.BackButton.show();tg.BackButton.onClick(goBack)", TERISH)
        self.assertIn("body.embed .btn.back{display:none}", TERISH)     # inside /admin: the tabs are the way back

    def test_embedded_panel_borrows_the_parent_telegram(self):
        self.assertIn("window.parent.Telegram&&window.parent.Telegram.WebApp", TERISH)
        self.assertIn("if(!shown()||!DATA||WRITING)return;", TERISH)    # no polling while another tab is open


class PageTest(unittest.TestCase):
    def page(self, query=""):
        resp = asyncio.run(admin_web.terish_page(make_mocked_request("GET", "/terish" + query)))
        return resp.text

    def test_playlist_is_filled_and_embed_drops_the_telegram_script(self):
        with patch.object(site_music, "CONTACT", "https://example.org"):
            html = self.page()
            raw = re.search(r'id="music-playlist">(.*?)</script>', html, re.S).group(1)
            pl = json.loads(raw)
            self.assertEqual([x["id"] for x in pl], list(site_music.TERISH_TRACKS))
            self.assertEqual(pl[0]["src"], "/music/tritsch-tratsch.mp3")
            self.assertIn("telegram-web-app.js", html)
            self.assertNotIn("telegram-web-app.js", self.page("?embed=1"))


class TracksTest(unittest.TestCase):
    def test_uplifting_free_recordings_apart_from_the_site(self):
        self.assertGreaterEqual(len(site_music.TERISH_TRACKS), 6)
        self.assertFalse(set(site_music.TERISH_TRACKS) & set(site_music.TRACKS))
        for name, (url, uz, ru, licence) in site_music.TERISH_TRACKS.items():
            self.assertTrue(url.startswith("https://upload.wikimedia.org/wikipedia/commons/"), name)
            self.assertTrue(url.endswith(".mp3"), name)
            self.assertTrue(licence.startswith(("Public domain", "CC0")), (name, licence))
            self.assertTrue(uz and ru)
        self.assertEqual(site_music.playlist()[0]["id"], "moonlight")                 # the site is unchanged
        self.assertEqual(site_music.playlist("terish")[0]["id"], "tritsch-tratsch")

    def test_server_serves_and_caches_the_terish_pieces(self):
        with patch.object(site_music, "CONTACT", ""):
            req = make_mocked_request("GET", "/music/radetzky.mp3", match_info={"name": "radetzky.mp3"})
            self.assertEqual(asyncio.run(site_music.music_file(req)).status, 503)   # known, just not cached
            req = make_mocked_request("GET", "/music/nope.mp3", match_info={"name": "nope.mp3"})
            self.assertEqual(asyncio.run(site_music.music_file(req)).status, 404)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PlayerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(["node", str(ROOT / "tests" / "terish_music_check.js")],
                             capture_output=True, text=True, check=True, cwd=ROOT, encoding="utf-8").stdout
        cls.r = json.loads(out)

    def test_plays_at_a_background_level_one_piece_after_another(self):
        self.assertTrue(self.r["buttonShown"])
        self.assertEqual(self.r["firstSrc"], "/music/tritsch-tratsch.mp3")
        self.assertTrue(self.r["playsAtOnce"])
        self.assertTrue(self.r["backgroundLevel"])
        self.assertEqual(self.r["srcAfterEnd"], "/music/radetzky.mp3")
        self.assertEqual(self.r["srcAfterError"], "https://upload.wikimedia.org/x/radetzky.mp3")

    def test_off_and_on_again_plays_another_piece(self):
        self.assertTrue(self.r["silentWhenOff"])
        self.assertEqual(self.r["offButton"], "🔇")
        self.assertEqual(self.r["offStored"], "off")
        self.assertIn("o‘chirildi", self.r["offToast"])
        self.assertTrue(self.r["staysOff"])
        self.assertEqual(self.r["srcAfterToggle"], "/music/mozart-allegro.mp3")
        self.assertTrue(self.r["playingAfterToggle"])
        self.assertIn("Motsart", self.r["onToast"])

    def test_remembers_the_piece_and_the_off_choice(self):
        self.assertEqual(self.r["savedPiece"], "2")
        self.assertEqual(self.r["reopenSrc"], "/music/mozart-allegro.mp3")
        self.assertTrue(self.r["reopenedOffSilent"])

    def test_quiet_while_hidden_and_waits_for_a_touch(self):
        self.assertTrue(self.r["silentWhenHidden"])
        self.assertTrue(self.r["backWhenShown"])
        self.assertTrue(self.r["waitsForTouch"])
        self.assertTrue(self.r["playsAfterTouch"])

    def test_no_button_without_a_playlist(self):
        self.assertTrue(self.r["noPlaylistHidden"])


if __name__ == "__main__":
    unittest.main()
