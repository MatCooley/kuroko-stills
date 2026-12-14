"""Producer-page preview: font-file text widths against Unreal's, and the laid-out still."""
import json
import unittest
from pathlib import Path

from stills import preview as PV, template as TPL

ROOT = Path(__file__).resolve().parents[2]
CONFIG = json.loads((ROOT / "stills" / "config.json").read_text(encoding="utf-8"))
FONTS = CONFIG.get("fontFiles", {})
HAVE_FONTS = FONTS and all(Path(p).is_file() for p in FONTS.values())
# [kind, text, Unreal Text3D width, browser kerning on, browser kerning off], measured 2026-12-14
MEASURED = json.loads((ROOT / "docs" / "experiments" / "text_width_unreal_vs_browser.json").read_text(encoding="utf-8"))
SPEC = {"name": ("Barlow Condensed/700", 64), "title": ("Barlow Condensed/500", 34)}


@unittest.skipUnless(HAVE_FONTS, "the font files in config.json fontFiles aren't on this PC")
class Widths(unittest.TestCase):
    def test_close_to_unreal_and_never_narrower(self):
        # Never narrower matters most: the preview may shrink a little early, but must not fit what the render won't.
        for kind, text, unreal, _, _ in MEASURED:
            key, size = SPEC[kind]
            left, right = PV.font(FONTS[key]).ink_x(text)
            w = (right - left) * size * PV.TEXT3D_EM_PER_SIZE
            self.assertGreater(w, unreal - 0.5, text)
            self.assertLess(w, unreal + 8, text)


@unittest.skipUnless(HAVE_FONTS, "the font files in config.json fontFiles aren't on this PC")
class Build(unittest.TestCase):
    def setUp(self):
        self.doc = TPL.load(TPL.path_for("lower_third"))
        self.tokens = json.loads((TPL.path_for("lower_third").parent / self.doc["tokens"]).read_text(encoding="utf-8"))

    def test_layers_and_logo(self):
        s = PV.build(self.doc, self.tokens, {"name": "Jordan Ashby", "title": "Captain"},
                     {"primary": "#E8B04B", "logo": "/Game/KurokoStills/Logos/T_Logo_HarbourCityHawks"}, FONTS)
        by = {l["id"]: l for l in s["layers"]}
        self.assertEqual(by["name"]["text"]["text"], "JORDAN ASHBY")
        self.assertEqual(by["accent"]["fill"], "#E8B04B")
        self.assertEqual(by["logo"]["logo"], "T_Logo_HarbourCityHawks.png")
        self.assertTrue(s["textFits"] and s["insideTitleSafe"])

    def test_long_name_shrinks(self):
        s = PV.build(self.doc, self.tokens, {"name": "Bartholomew Featherstonehaugh-Okonkwo-Smythe", "title": "x"}, {}, FONTS)
        self.assertTrue(any("shrunk" in n for n in s["notes"]))

    def test_missing_glyph_is_reported(self):
        s = PV.build(self.doc, self.tokens, {"name": "Kim 金", "title": "x"}, {}, FONTS)
        self.assertTrue(s["problems"])


if __name__ == "__main__":
    unittest.main()
