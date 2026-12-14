"""Producer-page preview: the template laid out by the renderer's own code (stills.template.compute), with text
measured from the font files instead of Unreal's Text3D. Pure Python, no Unreal.

Text3D sets text without kerning, and fontfile.FontInfo.ink_x measures it the same way. Across 30 test strings
its widths came out 0 to 6.5 px wider than Text3D's (docs/experiments/text_width_unreal_vs_browser.md), so a
preview can show a name shrinking a little before the render does, never fitting when the render wouldn't.
The render's own checks stay the final word.
"""
from __future__ import annotations

from pathlib import Path

from . import fontfile, template as TPL

TEXT3D_EM_PER_SIZE = 4 / 3  # as stills.ue_template: a Text3D font size of s draws an em of s * 4/3 px
LOGOS = Path(__file__).resolve().parents[1] / "assets" / "logos"
_fonts: dict[str, fontfile.FontInfo] = {}


def font(path: str) -> fontfile.FontInfo:
    if path not in _fonts:
        _fonts[path] = fontfile.read(path)
    return _fonts[path]


def logo_file(asset_path: str | None) -> Path | None:
    """The PNG in assets/logos that an Unreal logo texture was made from (same name), if there is one."""
    if not asset_path:
        return None
    f = LOGOS / (asset_path.rsplit("/", 1)[-1].split(".")[0] + ".png")
    return f if f.is_file() else None


def build(doc: dict, tokens: dict, item: dict, team: dict, font_files: dict, floor: float = 0.75) -> dict:
    """The laid-out still as plain data for the page to draw: canvas, safe area, layers bottom to top, checks."""
    def measure(text, key, size):
        info, em = font(font_files[key]), size * TEXT3D_EM_PER_SIZE
        left, right = info.ink_x(text)
        up, down = info.ink(text)
        return (right - left) * em, info.cap_height / info.units_per_em * em, up * em, down * em

    scene = TPL.compute(doc, tokens, item, team, measure, floor)
    layers, problems = [], []
    for p in scene.layers:
        if p.rect is None:
            continue
        out = {"id": p.id, "name": p.name, "type": p.type,
               "rect": [p.rect.x, p.rect.y, p.rect.w, p.rect.h], "fill": p.fill, "radius": p.corner_radius}
        if p.type == "image":
            f = logo_file(p.source)
            out["logo"] = f.name if f else None
        if p.line is not None:
            ln = p.line
            info = font(font_files[ln.font_key])
            em = ln.size * TEXT3D_EM_PER_SIZE
            left, _ = info.ink_x(ln.text)
            missing = info.missing(ln.text)
            if missing:
                problems.append(f"{p.name}: the font has no {' '.join(missing)}")
            out["text"] = {"text": ln.text, "font": ln.font_key, "emPx": em,
                           "x": ln.x - left * em,  # pen start: line.x is where the ink starts
                           "baseline": ln.baseline,
                           "squeeze": (ln.squeeze_to / ln.width) if ln.squeeze_to else 1.0}
        layers.append(out)
    canvas = doc.get("canvas", {"width": 1920, "height": 1080})
    return {"canvas": [canvas["width"], canvas["height"]],
            "safe": [scene.safe.x, scene.safe.y, scene.safe.w, scene.safe.h],
            "layers": layers, "textFits": scene.text_fits, "insideTitleSafe": scene.inside_title_safe,
            "notes": scene.notes, "problems": problems}
