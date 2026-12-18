import unittest

import portret_karta as pk


class PortretKartaTest(unittest.TestCase):
    def test_address_option(self):
        self.assertEqual(pk.address_option("Nargiza Karimova"), ("Nargiza", "f"))
        self.assertIsNone(pk.address_option("🌸🌸"))
        self.assertIsNone(pk.address_option(None))
        name, g = pk.address_option("Bobur")
        self.assertEqual(pk.honored(name, g, "uz"), "Bobur aka")
        self.assertEqual(pk.honored(name, g, "ru"), "Bobur")

    def test_steps_render_all_langs(self):
        for lang in ("uz", "ru", "uz_cyr"):
            text, kb = pk.step_name(lang, ("Nargiza", "f"))
            self.assertIn("100", text)
            self.assertEqual(kb.inline_keyboard[0][0].callback_data, "pk:n:yes")
            text, kb = pk.step_age(lang, True)
            self.assertEqual(len(kb.inline_keyboard[0]), len(pk.AGE_GROUPS))
            text, kb = pk.step_goals(lang, {"keto"})
            self.assertEqual(pk.chosen_goals(kb), {"keto"})
            for row in kb.inline_keyboard:
                for b in row:
                    self.assertLessEqual(len(b.callback_data.encode()), 64)
            self.assertIn("100", pk.finish_text(lang, True))

    def test_goal_keys_known(self):
        import customer_portrait as cp
        for g in pk.GOAL_KEYS:
            self.assertIn(g, cp.GOALS)

    def test_age_group_only_shown(self):
        import customer_portrait as cp
        lines = cp.profile_lines({"age_group": "25–34"})
        self.assertTrue(any("25–34" in l for l in lines))
        self.assertIn("25–34", cp.my_data_text({"age_group": "25–34"}, [], "uz"))
        self.assertIsNotNone(cp.my_data_keyboard({"age_group": "25–34"}, [], "uz"))
