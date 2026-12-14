"""Compare rendered colours with the intended sRGB hex values.

Samples the median colour of opaque pixels inside each element's area (taken from
its own pass alpha), so anti-aliased edges don't skew the result.
Usage: python tools/check_colours.py full.png name=pass.png=#RRGGBB [...]
"""
import sys

import numpy as np
from PIL import Image


def hex_rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)])


def main(full, specs):
    img = np.asarray(Image.open(full).convert("RGBA")).astype(int)
    taken = np.zeros(img.shape[:2], bool)
    # Later specs sit on top, so walk top-down and exclude pixels already claimed.
    for spec in reversed(specs):
        name, mask_png, want = spec.split("=")
        m = (np.asarray(Image.open(mask_png).convert("RGBA"))[..., 3] == 255) & ~taken
        taken |= m
        got = np.median(img[m][:, :3], axis=0).astype(int)
        w = hex_rgb(want)
        print({"element": name, "want": w.tolist(), "got": got.tolist(),
               "max_channel_error": int(np.abs(got - w).max()), "pixels": int(m.sum())})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
