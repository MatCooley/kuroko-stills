"""CFF (.otf) glyph heights, checked against each font's own bounding box (head table).
Uses whichever .otf fonts are installed; skipped if there are none."""
import glob
import math
import os
import struct
import unittest

from stills import cff, fontfile

OTFS = sorted(set(map(os.path.normcase,
                      glob.glob("C:/Windows/Fonts/*.otf")
                      + glob.glob(os.path.expandvars("%LOCALAPPDATA%/Microsoft/Windows/Fonts/*.otf")))))


def _tables(d):
    n, = struct.unpack_from(">H", d, 4)
    return {struct.unpack_from(">4s", d, 12 + 16 * i)[0].decode("latin-1"): struct.unpack_from(">I", d, 20 + 16 * i)[0]
            for i in range(n)}


@unittest.skipUnless(OTFS, "no .otf fonts installed")
class CffBounds(unittest.TestCase):
    def test_outline_extremes_match_head_box(self):
        for p in OTFS:
            with self.subTest(font=os.path.basename(p)):
                d = open(p, "rb").read()
                t = _tables(d)
                if "CFF " not in t:
                    continue
                _, y_min, _, y_max = struct.unpack_from(">hhhh", d, t["head"] + 36)
                f = cff._Font(d, t["CFF "])
                bounds = [b for b in (f.y_bounds(g) for g in range(len(f.charstrings))) if b]
                self.assertEqual(math.floor(min(b[0] for b in bounds)), y_min)
                self.assertEqual(math.ceil(max(b[1] for b in bounds)), y_max)

    def test_fontinfo_heights(self):
        info = fontfile.read(OTFS[0])
        self.assertEqual(info.outline_error, "")
        self.assertGreater(info.cap_height, 0)
        up, down = info.ink("HÉg")
        self.assertGreater(up, info.cap_height / info.units_per_em)  # the accent rises above the caps
        self.assertGreater(down, 0)


# Adobe's variable Source fonts (installed with Illustrator) are CFF2 with exact head boxes for the default instance.
# Their "Concept" fonts aren't used: those head boxes match no instance.
CFF2S = sorted({os.path.basename(p): p for p in glob.glob(
    "C:/Program Files/Adobe/*/Support Files/Required/Fonts/Source*Variable-*.otf")}.values())


@unittest.skipUnless(CFF2S, "no CFF2 fonts installed")
class Cff2Bounds(unittest.TestCase):
    def test_default_instance_matches_head_box(self):
        for p in CFF2S:
            with self.subTest(font=os.path.basename(p)):
                d = open(p, "rb").read()
                t = _tables(d)
                self.assertIn("CFF2", t)
                _, y_min, _, y_max = struct.unpack_from(">hhhh", d, t["head"] + 36)
                f = cff._Font(d, t["CFF2"])
                bounds = [b for b in (f.y_bounds(g) for g in range(len(f.charstrings))) if b]
                self.assertEqual(math.floor(min(b[0] for b in bounds)), y_min)
                self.assertEqual(math.ceil(max(b[1] for b in bounds)), y_max)

    def test_fontinfo_reads_cff2(self):
        info = fontfile.read(CFF2S[0])
        self.assertEqual(info.outline_error, "")
        self.assertGreater(info.cap_height, 0)


if __name__ == "__main__":
    unittest.main()
