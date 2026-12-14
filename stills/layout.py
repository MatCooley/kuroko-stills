"""Lower-third layout from style tokens. Plain Python, no Unreal.

All values are px on the 1920x1080 raster, origin top-left, y down. Text widths are measured
by the caller (in Unreal) at the token's nominal size; width scales linearly with font size.
"""
from __future__ import annotations

from dataclasses import dataclass, field

LINE_GAP_RATIO = 0.22  # gap between name and title, as a fraction of the name's cap height
INK_MARGIN = 4         # px kept clear between any ink (accents, descenders) and the plate edge or accent bar


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h


@dataclass
class TextLine:
    text: str
    font_key: str      # "Family/weight", mapped to a UE font in config.json
    size: float        # font size used (px)
    nominal: float     # token size (px)
    x: float           # left edge
    baseline: float    # baseline y
    width: float       # rendered width at `size`
    squeeze_to: float | None = None  # if set, the text must be squeezed to this width (didn't fit)

    @property
    def scale(self):
        return self.size / self.nominal


@dataclass
class Layout:
    logo: Rect
    plate: Rect
    accent: Rect | None
    name: TextLine
    title: TextLine
    corner_radius: float
    accent_style: str
    text_fits: bool
    inside_title_safe: bool
    safe: Rect
    notes: list[str] = field(default_factory=list)


def tok(tokens: dict, key: str):
    return tokens["tokens"][key]["value"]


def apply_case(text: str, case: str) -> str:
    return {"upper": text.upper(), "lower": text.lower(), "title": text.title()}.get(case, text)


def _fit(text, font_key, nominal, measured_w, cap_ratio, avail, floor):
    """Shrink to fit `avail`, but not below floor*nominal; past the floor, squeeze."""
    size, width, squeeze = nominal, measured_w, None
    if measured_w > avail:
        size = max(nominal * avail / measured_w, nominal * floor)
        width = measured_w * size / nominal
        if width > avail + 0.5:
            squeeze, width = avail, avail
    return TextLine(text, font_key, size, nominal, 0, 0, width, squeeze), cap_ratio * size


def compute(tokens: dict, name: str, title: str, measure, floor: float = 0.75) -> Layout:
    """measure(text, font_key, size) -> (width, cap height, ink above baseline, ink below baseline), px at that size."""
    t = tokens["tokens"]
    x, y = tok(tokens, "layout.lowerThird.x"), tok(tokens, "layout.lowerThird.y")
    H, P = tok(tokens, "layout.lowerThird.height"), tok(tokens, "layout.lowerThird.padding")
    Wmax, Wmin = tok(tokens, "layout.lowerThird.maxWidth"), tok(tokens, "layout.lowerThird.minWidth")
    L, G = tok(tokens, "layout.lowerThird.logoSize"), tok(tokens, "layout.lowerThird.logoGap")
    style, thick = tok(tokens, "shape.accentBar"), tok(tokens, "shape.accentThickness")
    nt, tt = tok(tokens, "type.name"), tok(tokens, "type.title")

    block = 2 * thick if style == "solid-plate" else 0  # accent block at the plate's left edge
    avail = Wmax - 2 * P - block
    notes = []

    name_txt = apply_case(name, nt.get("case", "none"))
    title_txt = apply_case(title, tt.get("case", "none"))
    nkey, tkey = f"{nt['family']}/{nt['weight']}", f"{tt['family']}/{tt['weight']}"
    nw, ncap, n_up, _ = measure(name_txt, nkey, nt["sizePx"])
    tw, tcap, _, t_down = measure(title_txt, tkey, tt["sizePx"])
    nline, ncap = _fit(name_txt, nkey, nt["sizePx"], nw, ncap / nt["sizePx"], avail, floor)
    tline, tcap = _fit(title_txt, tkey, tt["sizePx"], tw, tcap / tt["sizePx"], avail, floor)
    for ln, label in ((nline, "name"), (tline, "title")):
        if ln.scale < 1:
            notes.append(f"{label} shrunk to {ln.scale:.0%} of token size to fit")
        if ln.squeeze_to:
            notes.append(f"{label} still too long at {floor:.0%}: squeezed horizontally, needs a shorter text")

    plate_x = x + L + G
    plate_w = min(max(2 * P + block + max(nline.width, tline.width), Wmin), Wmax)
    plate = Rect(plate_x, y, plate_w, H)
    logo = Rect(x, y + (H - L) / 2, L, L)

    gap = LINE_GAP_RATIO * ncap
    content = ncap + gap + tcap
    top = y + (H - content) / 2
    text_x = plate_x + block + P
    nb, tb = top + ncap, top + ncap + gap + tcap

    # Lines are centred on cap height. Accents above the caps (Ã‹, Ã‘) can reach the accent bar: first move both
    # lines down into the room below the title's descenders, then shrink the name until its accents clear.
    n_up, t_down = n_up * nline.scale, t_down * tline.scale
    clear_top = y + (thick if style == "thin-rule" else 0) + INK_MARGIN
    clear_bottom = y + H - INK_MARGIN
    over = clear_top - (nb - n_up)
    if over > 0:
        shift = min(over, max(clear_bottom - (tb + t_down), 0))
        if shift > 0:
            nb, tb, over = nb + shift, tb + shift, over - shift
            notes.append(f"text moved down {shift:.0f} px so accents clear the top")
    if over > 0:
        k = max((nb - clear_top) / n_up, floor / nline.scale)
        nline.size, nline.width, n_up = nline.size * k, nline.width * k, n_up * k
        notes.append(f"name shrunk to {nline.scale:.0%} of token size so accents clear the top")
        over = clear_top - (nb - n_up)
    accents_clear = over <= 0.5
    if not accents_clear:
        notes.append(f"accents still reach {over:.0f} px into the accent bar or above the plate: needs a shorter or plainer name")

    # Whole-pixel baselines: measured cap heights vary by ~0.5 px between editor sessions, and rounding
    # keeps the same data rendering the same way.
    nline.x, nline.baseline = text_x, round(nb)
    tline.x, tline.baseline = text_x, round(tb)

    accent = None
    if style == "thin-rule":
        accent = Rect(plate_x, y, plate_w, thick)
    elif style == "solid-plate":
        accent = Rect(plate_x, y, block, H)

    sa = tok(tokens, "layout.safeArea")["titleSafe"]
    W_, H_ = tokens["raster"]["width"], tokens["raster"]["height"]
    safe = Rect(W_ * (1 - sa) / 2, H_ * (1 - sa) / 2, W_ * sa, H_ * sa)
    boxes = [logo, plate] + ([accent] if accent else [])
    inside = all(b.x >= safe.x and b.y >= safe.y and b.right <= safe.right and b.bottom <= safe.bottom for b in boxes)
    if not inside:
        notes.append("graphic leaves title-safe")

    return Layout(logo, plate, accent, nline, tline, tok(tokens, "shape.cornerRadius"), style,
                  text_fits=accents_clear and not (nline.squeeze_to or tline.squeeze_to), inside_title_safe=inside,
                  safe=safe, notes=notes)
