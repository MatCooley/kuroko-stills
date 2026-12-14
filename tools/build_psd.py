"""Stack element-pass PNGs into a layered PSD.

Layers are given bottom to top as name=path. Each pass is cropped to its alpha
bounds, so the PSD layer keeps its real position instead of a full-frame empty layer.

Usage:
    python tools/build_psd.py out.psd Plate=plate.png Logo=logo.png Text=text.png
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer


def _flatten(images: list[Image.Image]) -> np.ndarray:
    """Straight-alpha "over", bottom to top, matching Photoshop's Normal blend in 8-bit sRGB."""
    out = np.zeros((images[0].height, images[0].width, 4))
    for im in images:
        src = np.asarray(im).astype(np.float64) / 255.0
        sa, da = src[..., 3:4], out[..., 3:4]
        oa = sa + da * (1 - sa)
        rgb = np.where(oa > 0, (src[..., :3] * sa + out[..., :3] * da * (1 - sa)) / np.maximum(oa, 1e-12), 0)
        out = np.concatenate([rgb, oa], axis=-1)
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def _write_flattened(psd: PSDImage, flat: np.ndarray, out_path: str) -> None:
    # psd-tools 1.27 rebuilds the stored flattened image on save, but its compositor
    # returns zero alpha for an RGBA document, so viewers that read only the flattened
    # copy (thumbnails, Quick Look, some importers) would show nothing. Overwrite that
    # section with our own stack. _record is private API: recheck after upgrading psd-tools.
    channels = [np.ascontiguousarray(flat[..., c]).tobytes() for c in range(4)]
    psd._record.image_data.set_data(channels, psd._record.header)
    with open(out_path, "wb") as f:
        psd._record.write(f)


def build(out_path: str, layers: list[tuple[str, str]]) -> PSDImage:
    images = [(name, Image.open(path).convert("RGBA")) for name, path in layers]
    size = images[0][1].size
    for name, im in images:
        if im.size != size:
            raise ValueError(f"{name}: size {im.size} differs from {size}")
    psd = PSDImage.new("RGBA", size)
    for name, im in images:  # psd-tools appends bottom-up
        bbox = im.getchannel("A").getbbox()
        if bbox is None:
            raise ValueError(f"{name}: pass is fully transparent")
        left, top, _, _ = bbox
        psd.append(PixelLayer.frompil(im.crop(bbox), psd, name=name, top=top, left=left))
    psd.save(out_path)
    _write_flattened(psd, _flatten([im for _, im in images]), out_path)
    return psd


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    layers = [tuple(a.split("=", 1)) for a in argv[1:]]
    build(argv[0], layers)
    print(f"wrote {Path(argv[0]).resolve()} with layers (bottom->top): {[n for n, _ in layers]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
