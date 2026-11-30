"""Aytilgan mahsulot — tanlangani shumi (owner, 2026-11-30). Pure functions."""
import unittest

import voice_match as vm

NAMES = [(173, "STEVIYA 5kg"), (124, "Steviya 1000g"), (101, "Steviya 200gr"), (14, "Toza Steviya 20gr"), (92, "Toza Steviya 40gr"),
         (128, "TOZA STEVIA 1000G"), (18, "Kepakli bug'doy uni"), (38, "Kepak. -o\u2018rtacha kattalikda (sredniy)"),
         (53, "Grechka uni"), (55, "Yashil grechka uni 1000gr"), (9, "Yashil grechka uni 500gr"), (19, "Bodom uni 500gr"),
         (10, "Bodom uni 1000gr"), (176, "Bodom uni po\u02bbstlog\u02bbligi 500 gr"), (168, "Oq shokolad granula 300 gr"),
         (130, "Qora shokolad granula 300g"), (61, "Psillium sheluxa 150gr"), (8, "Psillium uni 300gr"), (93, "Eritritol 100gr"),
         (95, "Eritritol 500gr"), (28, "Uy kuvi saryog'i 800gr")]
CAT = [{"id": i, "name": n, "unit": "kg", "b2b_only": i == 128} for i, n in NAMES]
BY = {p["id"]: p for p in CAT}


def doubt(said, pid, pack_g=0, total_g=0, learned=None):
    return vm.doubt(said, BY[pid], CAT, pack_g, total_g, learned)


class DoubtTest(unittest.TestCase):
    def test_toza_steviya_is_never_plain_steviya(self):
        self.assertIn("toza", doubt("Toza Steviya", 173, total_g=5000))
        self.assertEqual(vm.rank("Toza Steviya", CAT, total_g=5000)[:2], [14, 92])
        self.assertIn(128, vm.rank("Toza Steviya", CAT, total_g=5000))
        self.assertEqual(doubt("toza stevia", 14, pack_g=20), "")
        self.assertEqual(doubt("тоза стевия", 92, pack_g=40), "")

    def test_wholesale_product_always_asks(self):
        self.assertIn("ulgurji", doubt("toza steviya", 128, pack_g=1000))

    def test_a_plainer_product_is_asked(self):
        for said, pid, size in (("steviya", 14, 0), ("grechka uni", 55, 1000), ("bodom uni", 176, 500)):
            self.assertTrue(doubt(said, pid, pack_g=size), said)
        for said, pid, size in (("yashil grechka uni", 55, 1000), ("grechka uni", 53, 0), ("bodom unidan", 19, 500),
                                ("po'stlog'li bodom uni", 176, 500), ("saryog'", 28, 800), ("kepak uni", 18, 0)):
            self.assertEqual(doubt(said, pid, pack_g=size), "", said)

    def test_sibling_without_the_said_size_does_not_count(self):
        self.assertEqual(doubt("psillium", 61, pack_g=150), "")

    def test_size(self):
        self.assertIn("o'lchami aytilmagan", doubt("bodom uni", 19))
        self.assertIn("qadoqqa", doubt("bodom uni", 19, pack_g=300))
        self.assertEqual(doubt("oq shokolad, shakarsiz oq shokolad", 168, pack_g=300), "")


class QuantityTest(unittest.TestCase):
    def test_packs_from_weight(self):
        for pid, qty, pack, total, want in (
                (18, 0, 0, 5000, (5, True)), (173, 0, 0, 5000, (1, True)), (124, 0, 5000, 0, (5, True)), (95, 0, 0, 1000, (2, True)),
                (92, 0, 0, 100, (3, False)), (19, 2, 500, 0, (2, True)), (19, 0, 0, 0, (1, True)), (19, 2, 300, 0, (2, False))):
            self.assertEqual(vm.quantity(BY[pid], qty, pack, total), want, (pid, qty, pack, total))


class LearnTest(unittest.TestCase):
    def test_picked_twice_is_trusted_and_comes_first(self):
        k = vm.key("grechka uni")
        self.assertEqual(k, vm.key("Uni  grechka"))
        self.assertTrue(doubt("grechka uni", 55, pack_g=1000, learned={k: {55: 1}}))
        self.assertEqual(doubt("grechka uni", 55, pack_g=1000, learned={k: {55: 1, 9: 1}}), "")
        self.assertTrue(doubt("grechka uni", 55, pack_g=1000, learned={k: {55: 5, 53: 1}}))
        self.assertIn("aytilmagan", doubt("grechka uni", 55, learned={k: {55: 5}}))      # the size is still asked
        self.assertEqual(vm.rank("grechka uni", CAT, learned={k: {55: 2}})[0], 55)

    def test_learned_pick_never_unlocks_wholesale(self):
        self.assertTrue(doubt("toza steviya", 128, pack_g=1000, learned={vm.key("toza steviya"): {128: 9}}))


if __name__ == "__main__":
    unittest.main()
