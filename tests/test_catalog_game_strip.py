"""Katalogda «🧩 Bugungi jumboq» qatori — 7 kunlik sinov (egasi, 2026-12-04: "ok").
O'yinni ochadi, bosilishlar Faollik → O'yinlar da «katalog_qatori» bo'lib ko'rinadi."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "webapp" / "index.html").read_text(encoding="utf-8")


class StripTest(unittest.TestCase):
    def test_placed_under_the_tiles_and_wired(self):
        self.assertLess(HTML.index('id="cat-tiles"'), HTML.index('id="catalog-game-strip"'))
        self.assertLess(HTML.index('id="catalog-game-strip"'), HTML.index('id="catalog-toolbar"'))
        self.assertIn("renderGameStrip(true);", HTML)
        self.assertIn("openGame('clue');", HTML)
        self.assertIn("Trk.ev('game', 'strip', 'katalog_qatori')", HTML)

    @unittest.skipUnless(shutil.which("node"), "node yo'q")
    def test_hidden_once_solved_or_without_tiles(self):
        fn = re.search(r"function renderGameStrip\(show\) \{.*?\n\}\n", HTML, re.S).group(0)
        js = ("const el={hidden:true,innerHTML:''};const document={getElementById:()=>el};const escapeHtml=s=>s;"
              "const gx=(u,r)=>u;function openGame(){};let window={};" + fn +
              "const out=[];renderGameStrip(true);out.push(el.hidden,el.innerHTML.includes('Bugungi jumboq'));"
              "renderGameStrip(false);out.push(el.hidden);"
              "window.G2={tileLabel:()=>'✓ Bugun yechildi'};var G2=window.G2;renderGameStrip(true);out.push(el.hidden);"
              "console.log(JSON.stringify(out));")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertEqual(out.strip(), "[false,true,true,true]")


if __name__ == "__main__":
    unittest.main()
