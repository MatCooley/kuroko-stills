"""Colour and font guardrails. Plain Python (logo pixel checks need Pillow + numpy, run outside Unreal).

Limits come from stills/config.json "broadcastSafe" (a facility setting, not a brand one).
Each check returns a list of Problem; severity "block" stops the job or item, "flag" is reported only.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from . import fontfile

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Rec.709 luma weights for the HD luma limit; Rec.601 for the composite check, which models SD/composite
# downconversion. Both apply to gamma-encoded R'G'B', as scopes do.
KR, KG, KB = 0.2126, 0.7152, 0.0722
KR6, KG6, KB6 = 0.299, 0.587, 0.114


def _composite(r, g, b):
    """(peak, trough) of the composite signal as fractions; U/V scaling as in NTSC/PAL encoding."""
    y = KR6 * r + KG6 * g + KB6 * b
    u, v = 0.492111 * (b - y), 0.877283 * (r - y)
    c = (u * u + v * v) ** 0.5
    return y + c, y - c


@dataclass
class Problem:
    severity: str   # "block" or "flag"
    where: str      # token key, "team <id>", "logo <file>", "item <id>", "font <key>"
    message: str

    def to_dict(self):
        return asdict(self)


def signal(hex_colour: str) -> dict:
    """Luma and composite extremes of an sRGB colour, in % of the video range (0 = black, 100 = white)."""
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hi, lo = _composite(r, g, b)
    return {"luma": 100 * (KR * r + KG * g + KB * b), "compositeMax": 100 * hi, "compositeMin": 100 * lo}


def check_colour(hex_colour: str, where: str, limits: dict) -> list[Problem]:
    if not HEX.match(hex_colour or ""):
        return [Problem("block", where, f"{hex_colour!r} is not a #RRGGBB colour")]
    s = signal(hex_colour)
    out = []
    if s["luma"] > limits["lumaMax"] + 1e-9:
        out.append(Problem("block", where, f"{hex_colour} luma {s['luma']:.1f}% is over the {limits['lumaMax']}% limit"))
    if s["compositeMax"] > limits["compositeMax"] + 1e-9:
        out.append(Problem("block", where, f"{hex_colour} is too saturated: composite peak {s['compositeMax']:.1f}% "
                                           f"(limit {limits['compositeMax']}%)"))
    if s["compositeMin"] < limits["compositeMin"] - 1e-9:
        out.append(Problem("block", where, f"{hex_colour} is too saturated: composite trough {s['compositeMin']:.1f}% "
                                           f"(limit {limits['compositeMin']}%)"))
    return out


def contrast_ratio(a: str, b: str) -> float:
    def lum(h):
        def lin(c):
            c = int(c, 16) / 255
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b_ = lin(h[1:3]), lin(h[3:5]), lin(h[5:7])
        return KR * r + KG * g + KB * b_
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def check_tokens(tokens: dict, limits: dict) -> list[Problem]:
    """Every colour token, and every colour option a producer could pick."""
    out = []
    for key, tok in tokens["tokens"].items():
        if tok.get("type") != "color":
            continue
        out += check_colour(tok["value"], key, limits)
        for opt in tok.get("options", []):
            if opt != tok["value"]:
                out += check_colour(opt, f"{key} option", limits)
    plate = tokens["tokens"]["color.primary"]["value"]
    for key in ("color.textOnPlate", "color.subTextOnPlate"):
        if key in tokens["tokens"]:
            out += _contrast(tokens["tokens"][key]["value"], plate, key, limits)
    return out


def _contrast(fg, bg, where, limits) -> list[Problem]:
    if not (HEX.match(fg or "") and HEX.match(bg or "")):
        return []
    ratio = contrast_ratio(fg, bg)
    if ratio < limits["textContrastMin"]:
        return [Problem("flag", where, f"contrast {fg} on {bg} is {ratio:.1f}:1 (below {limits['textContrastMin']}:1)")]
    return []


def check_team(team_id: str, team: dict, limits: dict) -> list[Problem]:
    return check_colour(team["primary"], f"team {team_id}", limits) if team.get("primary") else []


def check_font_file(key: str, info: fontfile.FontInfo, family: str, weight: int) -> list[Problem]:
    out = []
    if info.family.lower() != family.lower():
        out.append(Problem("block", f"font {key}", f"{info.path} is '{info.family}', not '{family}'"))
    if info.weight != weight:
        out.append(Problem("block", f"font {key}", f"{info.path} is weight {info.weight}, not {weight}"))
    if info.embedding_restricted:
        out.append(Problem("block", f"font {key}", f"{info.path} has a restricted-embedding licence (fsType {info.fs_type})"))
    if info.outline_error:
        out.append(Problem("flag", f"font {key}", f"accent clearance not checked: {info.outline_error}"))
    return out


def check_glyphs(item_id: str, field_name: str, text: str, info: fontfile.FontInfo) -> list[Problem]:
    miss = info.missing(text)
    if miss:
        shown = " ".join(f"{c} (U+{ord(c):04X})" for c in miss)
        return [Problem("block", f"item {item_id}", f"{field_name} uses characters {info.family} doesn't have: {shown}")]
    return []


def check_logo_pixels(path: str, limits: dict) -> list[Problem]:
    """Opaque logo pixels outside the colour limits. Needs Pillow and numpy."""
    import numpy as np
    from PIL import Image

    im = np.asarray(Image.open(path).convert("RGBA")).astype(np.float64) / 255.0
    rgb, a = im[..., :3], im[..., 3]
    px = rgb[a > 0.5]
    if px.size == 0:
        return []
    hi, lo = _composite(px[:, 0], px[:, 1], px[:, 2])
    y709 = px @ np.array([KR, KG, KB])
    bad = (100 * y709 > limits["lumaMax"]) | (100 * hi > limits["compositeMax"]) | (100 * lo < limits["compositeMin"])
    pct = 100 * bad.mean()
    if pct > limits.get("logoBadPixelPctMax", 0.5):
        return [Problem("block", f"logo {path}", f"{pct:.1f}% of opaque pixels are outside the broadcast colour limits")]
    return []


if __name__ == "__main__":
    # python -m stills.guardrails logos <png>...  -> JSON {path: [problems]}; Unreal's Python has no Pillow, so it calls this.
    import json
    import sys
    from pathlib import Path

    if sys.argv[1:2] != ["logos"]:
        sys.exit("usage: python -m stills.guardrails logos <png>...")
    lim = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8-sig"))["broadcastSafe"]
    print(json.dumps({p: [x.to_dict() for x in check_logo_pixels(p, lim)] for p in sys.argv[2:]}))
