"""python -m unittest discover -s stills/tests -t .   (from U:/Kuroko_Stills; needs Pillow + numpy for the logo test)"""
import json
import tempfile
import unittest
from pathlib import Path

from stills import fontfile
from stills import guardrails as G

ROOT = Path(__file__).resolve().parents[2]
LIM = {"lumaMax": 100, "compositeMax": 110, "compositeMin": -7.5, "textContrastMin": 4.5, "logoBadPixelPctMax": 0.5}
BOLD = Path("C:/Windows/Fonts/BarlowCondensed-Bold.ttf")


class Colour(unittest.TestCase):
    def test_textbook_values(self):
        # 100% colour bars, Rec.601 composite: yellow peaks ~133%, red swings +93/-33%.
        self.assertAlmostEqual(G.signal("#FFFF00")["compositeMax"], 133.3, delta=0.2)
        red = G.signal("#FF0000")
        self.assertAlmostEqual(red["compositeMax"], 93.1, delta=0.2)
        self.assertAlmostEqual(red["compositeMin"], -33.3, delta=0.2)
        self.assertAlmostEqual(G.signal("#FFFFFF")["luma"], 100.0, delta=0.01)

    def test_safe_and_unsafe(self):
        self.assertEqual(G.check_colour("#0B2A3C", "x", LIM), [])
        self.assertTrue(all(p.severity == "block" for p in G.check_colour("#FFFF00", "x", LIM)))
        self.assertTrue(G.check_colour("#0000FF", "x", LIM))                     # trough below -7.5%
        self.assertTrue(G.check_colour("#F2F2F2", "x", dict(LIM, lumaMax=90)))   # house headroom limit
        self.assertTrue(G.check_colour("red", "x", LIM))                         # not a hex colour

    def test_sample_brand_passes(self):
        tokens = json.loads((ROOT / "kuroko_core_tokens/samples/harbour-city-hawks.tokens.json").read_text(encoding="utf-8"))
        self.assertEqual([p for p in G.check_tokens(tokens, LIM) if p.severity == "block"], [])

    def test_unsafe_option_blocks(self):
        tokens = json.loads((ROOT / "kuroko_core_tokens/samples/harbour-city-hawks.tokens.json").read_text(encoding="utf-8"))
        tokens["tokens"]["color.accent"]["options"].append("#FFFF00")
        probs = G.check_tokens(tokens, LIM)
        self.assertTrue(any(p.where == "color.accent option" and p.severity == "block" for p in probs))

    def test_low_contrast_flags(self):
        tokens = json.loads((ROOT / "kuroko_core_tokens/samples/harbour-city-hawks.tokens.json").read_text(encoding="utf-8"))
        tokens["tokens"]["color.subTextOnPlate"]["value"] = "#2A4A5C"
        probs = [p for p in G.check_tokens(tokens, LIM) if p.where == "color.subTextOnPlate"]
        self.assertEqual([p.severity for p in probs], ["flag"])

    def test_team_colour(self):
        self.assertEqual(G.check_team("away", {"primary": "#2E8B57"}, LIM), [])
        self.assertTrue(G.check_team("red", {"primary": "#C8102E"}, LIM))

    def test_logo_pixels(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            ok, bad = Path(d, "ok.png"), Path(d, "bad.png")
            Image.new("RGBA", (16, 16), (11, 42, 60, 255)).save(ok)
            im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
            im.paste((255, 255, 0, 255), (0, 0, 8, 8))
            im.save(bad)
            self.assertEqual(G.check_logo_pixels(str(ok), LIM), [])
            self.assertTrue(G.check_logo_pixels(str(bad), LIM))


@unittest.skipUnless(BOLD.exists(), "Barlow Condensed not installed")
class Font(unittest.TestCase):
    def test_reads_barlow(self):
        info = fontfile.read(BOLD)
        self.assertEqual((info.family, info.weight, info.embedding_restricted), ("Barlow Condensed", 700, False))
        self.assertEqual(info.missing("MAXIMILIAN FEATHERSTONEHAUGH-WORTHINGTON · Zoë"), [])

    def test_vertical_metrics(self):
        info = fontfile.read(BOLD)
        self.assertEqual((info.units_per_em, info.cap_height), (1000, 700))
        self.assertEqual(info.ink("HHH"), (0.7, 0.0))
        up, down = info.ink("ÉH g")
        self.assertGreater(up, 0.8)      # the accent rises above the caps
        self.assertGreater(down, 0.15)   # g descends below the baseline

    def test_wrong_weight_and_family(self):
        info = fontfile.read(BOLD)
        self.assertEqual(G.check_font_file("k", info, "Barlow Condensed", 700), [])
        self.assertTrue(G.check_font_file("k", info, "Barlow Condensed", 500))
        self.assertTrue(G.check_font_file("k", info, "Inter", 700))

    def test_restricted_embedding(self):
        info = fontfile.read(BOLD)
        info.fs_type = 0x0002
        self.assertTrue(G.check_font_file("k", info, "Barlow Condensed", 700))
        info.fs_type = 0x0008  # editable embedding: allowed
        self.assertEqual(G.check_font_file("k", info, "Barlow Condensed", 700), [])

    def test_missing_glyphs(self):
        info = fontfile.read(BOLD)
        probs = G.check_glyphs("lt_x", "name", "ZHANG WEI 张伟", info)
        self.assertEqual(len(probs), 1)
        self.assertIn("U+5F20", probs[0].message)


if __name__ == "__main__":
    unittest.main()
