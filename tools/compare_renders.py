"""Compare two render runs: every PNG (worst pixel difference) and every PSD (layer names and pixels).

Usage, with the Python in config.json "psdPython" (needs numpy, Pillow, psd_tools):
    python tools/compare_renders.py renders/out/<baseline run> renders/out/<new run>
Exits 1 if anything differs or is missing. A regression check: the same job should render identically.
(tools/compare_passes.py is different: it checks one render's passes stack up to its full frame.)
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage


def main(old: Path, new: Path) -> int:
    bad, worst, n = 0, 0, 0
    for f in sorted(old.rglob("*.png")):
        g = new / f.relative_to(old)
        if not g.is_file():
            print(f.relative_to(old), "MISSING in new run")
            bad += 1
            continue
        x, y = np.asarray(Image.open(f)).astype(int), np.asarray(Image.open(g)).astype(int)
        if x.shape != y.shape:
            print(f.relative_to(old), "size differs", x.shape, y.shape)
            bad += 1
            continue
        d = np.abs(x - y)
        m = int(d.max())
        worst, n = max(worst, m), n + 1
        if m:
            bad += 1
            print(f.relative_to(old), "max diff", m, "on", int((d.max(axis=2) > 0).sum()), "px")
    for f in sorted(old.rglob("*.psd")):
        g = new / f.relative_to(old)
        if not g.is_file():
            print(f.relative_to(old), "MISSING in new run")
            bad += 1
            continue
        pa, pb = PSDImage.open(f), PSDImage.open(g)
        same = [l.name for l in pa] == [l.name for l in pb] and all(
            np.array_equal(np.asarray(la.topil()), np.asarray(lb.topil())) for la, lb in zip(pa, pb))
        bad += not same
        print(f.relative_to(old), [l.name for l in pb], "identical" if same else "DIFFER")
    print(n, "PNGs, worst diff", worst)
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
