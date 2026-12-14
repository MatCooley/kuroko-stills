"""Build the layered PSD for a rendered item from its report and layer passes. Plain Python (needs psd-tools).

    python -m stills.psd renders/out/lt_001 [more item folders...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_psd  # noqa: E402

LAYER_NAMES = {"plate": "Plate", "accent": "Accent", "logo": "Logo", "name": "Name", "title": "Title"}


def build_item(item_dir: str | Path) -> Path:
    d = Path(item_dir)
    report = json.loads(next(d.glob("*.report.json")).read_text(encoding="utf-8"))
    rid = report["id"]
    names = report.get("names", LAYER_NAMES)  # template reports name their layers; Blueprint reports don't
    layers = [(names[k], str(d / "layers" / f"{rid}_{k}.png")) for k in report["layers"]]  # bottom to top
    out = d / f"{rid}.psd"
    build_psd.build(str(out), layers)
    return out


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(build_item(arg))
