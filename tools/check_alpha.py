"""Report whether render PNGs carry a usable alpha channel.

Usage: python tools/check_alpha.py file.png [...]
"""
import sys

import numpy as np
from PIL import Image


def report(path: str) -> dict:
    im = Image.open(path)
    info = {"file": path, "mode": im.mode, "size": im.size}
    if im.mode not in ("RGBA", "LA"):
        info["alpha"] = "MISSING"
        return info
    a = np.asarray(im.getchannel("A"))
    rgb = np.asarray(im.convert("RGBA"))[..., :3]
    opaque = a == 255
    clear = a == 0
    info.update(
        alpha="present",
        pct_fully_transparent=round(100 * clear.mean(), 2),
        pct_fully_opaque=round(100 * opaque.mean(), 2),
        pct_partial=round(100 * (~opaque & ~clear).mean(), 2),
        corner_alpha=[int(a[0, 0]), int(a[0, -1]), int(a[-1, 0]), int(a[-1, -1])],
        # Colour leaking into fully transparent pixels would show as a fringe after compositing.
        max_rgb_in_transparent=int(rgb[clear].max()) if clear.any() else None,
    )
    ys, xs = np.nonzero(a)
    if len(xs):
        info["content_bbox_xyxy"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        info["mean_rgb_where_opaque"] = [round(float(c), 1) for c in rgb[opaque].mean(axis=0)] if opaque.any() else None
    return info


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(report(p))
