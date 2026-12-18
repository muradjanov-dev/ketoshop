import unittest

import personal_recommend as pr
import reco_content


class NewProfilesTests(unittest.TestCase):
    """Egasi, 2026-12-18: profili yo'q mahsulotlarga ham shaxsiy tavsiya."""

    def test_names_from_report_get_profiles(self):
        cases = {
            "Bez guleten makaron 250 gr": "pasta", "Glyutensiz spagetti Barilla": "pasta",
            "Ismaloqli spagetti \"Makfa\" 500g": "pasta", "Makaron Raguşka 250 gr": "pasta",
            "Keto set": "keto_set", "Kofe sikoriy Elza 100gr": "coffee_chicory",
            "Kukuruz makajohori": "corn", "Lyupin": "lupin",
            "Grechka unli vermishel makaron 500g": "buckwheat_plain", "Makkajo'xori uni": "pp_flour",
        }
        for name, key in cases.items():
            self.assertEqual(pr.name_profile(name)["key"], key, name)

    def test_each_has_uz_ru_content(self):
        for key in ("pasta", "coffee_chicory", "lupin", "corn", "keto_set"):
            prof = next(p for p in reco_content.PROFILES if p["key"] == key)
            self.assertGreaterEqual(len(prof["benefits"]), 2)
            self.assertGreaterEqual(len(prof["recipes"]), 2)
            for item in prof["benefits"] + prof["recipes"]:
                self.assertTrue(item["uz"] and item["ru"])


if __name__ == "__main__":
    unittest.main()
