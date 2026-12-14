"""Stack element passes bottom-to-top ("over") and compare with the full render.

If the stack matches the full render, the passes can become PSD layers in that order.
Usage: python tools/compare_passes.py full.png bottom.png [... top.png] [--out stacked.png]
"""
import argparse

import numpy as np
from PIL import Image


def load(p):
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.float64) / 255.0


def over(dst, src):
    # Straight (unpremultiplied) alpha, as PNG stores it.
    sa, da = src[..., 3:4], dst[..., 3:4]
    oa = sa + da * (1 - sa)
    rgb = np.where(oa > 0, (src[..., :3] * sa + dst[..., :3] * da * (1 - sa)) / np.maximum(oa, 1e-12), 0)
    return np.concatenate([rgb, oa], axis=-1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("full")
    ap.add_argument("layers", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args()
    full = load(a.full)
    stack = np.zeros_like(full)
    for p in a.layers:
        stack = over(stack, load(p))
    diff = np.abs(stack - full) * 255
    print({
        "max_abs_diff_rgb": round(float(diff[..., :3].max()), 2),
        "max_abs_diff_alpha": round(float(diff[..., 3].max()), 2),
        "mean_abs_diff": round(float(diff.mean()), 4),
        "pct_pixels_off_by_more_than_2": round(100 * float((diff.max(axis=-1) > 2).mean()), 3),
    })
    if a.out:
        Image.fromarray(np.clip(stack * 255 + 0.5, 0, 255).astype(np.uint8), "RGBA").save(a.out)


if __name__ == "__main__":
    main()
