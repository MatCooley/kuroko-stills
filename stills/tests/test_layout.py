"""Layout tests with a fake measurer (no Unreal)."""
import json
import unittest
from pathlib import Path

from stills import layout as L

ROOT = Path(__file__).resolve().parents[2]
TOKENS = json.loads((ROOT / "kuroko_core_tokens/samples/harbour-city-hawks.tokens.json").read_text(encoding="utf-8"))


def fake_measure(accent_px=0.0, desc_px=8.0):
    """Barlow-like: 0.43 em per char, cap 0.7 em; accents add accent_px (at 64 px) above the caps."""
    def m(text, key, size):
        k = size / 64
        up = 0.7 * size + (accent_px * k if any(c in text for c in "ËÑÚ") else 0)
        return 0.43 * size * len(text), 0.7 * size, up, (desc_px * k if any(c in text for c in "gjpqy") else 0)
    return m


class Accents(unittest.TestCase):
    def test_plain_name_unchanged(self):
        lay = L.compute(TOKENS, "Jordan Ashby", "Captain", fake_measure())
        self.assertEqual(lay.name.scale, 1.0)
        self.assertTrue(lay.text_fits)
        self.assertFalse(any("accents" in n for n in lay.notes))

    def test_accents_clear_the_accent_bar(self):
        lay = L.compute(TOKENS, "Zoë Ñúñez", "Accents are in Barlow", fake_measure(accent_px=12))
        n_up = (0.7 * 64 + 12) * lay.name.scale
        top_clear = lay.plate.y + lay.accent.h + L.INK_MARGIN
        self.assertGreaterEqual(lay.name.baseline - n_up, top_clear - 0.5)
        self.assertTrue(lay.text_fits)

    def test_title_descenders_stay_in_plate(self):
        lay = L.compute(TOKENS, "Zoë Ñúñez", "Accents are in Barlow, gjpqy", fake_measure(accent_px=12))
        t_down = 8 * 34 / 64 * lay.title.scale
        self.assertLessEqual(lay.title.baseline + t_down, lay.plate.bottom - L.INK_MARGIN + 0.5)

    def test_impossible_accent_flags(self):
        lay = L.compute(TOKENS, "Ë", "x", fake_measure(accent_px=200))
        self.assertFalse(lay.text_fits)
        self.assertTrue(any("needs a shorter or plainer name" in n for n in lay.notes))


if __name__ == "__main__":
    unittest.main()
