"""Layer-document templates ("kuroko.template/0"): load, validate, and lay out. Plain Python, no Unreal.

A template is a list of layers, bottom to top (also the PSD order). Positions are px on the template's canvas,
origin top-left, y down. Styles point at brand tokens ("color.primary"), or at the item's team ("team.primary"),
so a template stays on-brand whatever the producer types.

Layer types:
  shape      a filled rectangle. Optional "padding" and "autoWidth" {min, max}: as a text block's host, its
             width follows the text (padding + text + padding), clamped to min..max.
  accentBar  a bar on a host shape, drawn from the brand's accent style token: "thin-rule" along the top,
             "solid-plate" as a block at the left (the host's text is indented past it), or "none".
  image      a picture bound to data ("team.logo").
  text       one line of text, bound ("{name}") or fixed. Either a line of a text block, or standalone with its
             own "rect" and "align" (left, center, right): it shrinks (down to a floor) or squeezes to fit the
             rect's width, with its cap height centred in the rect.

Text style comes from a typography token ("font"). A layer may override its "sizePx" and "case" only when that
token isn't locked in the brand file. Any layer may carry "producerLocked" (Fill mode's producers can't change it).

A text block stacks text layers inside a host shape: lines centred on cap height with a gap between them,
shrunk (down to a floor) or squeezed to fit, and moved or shrunk so accents (Ë, Ñ) clear the top.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import layout as L

SCHEMA = "kuroko.template/0"
TYPES = ("shape", "accentBar", "image", "text")
ACCENT_STYLES = ("thin-rule", "solid-plate", "none")
CASES = ("none", "upper", "lower", "title")
ALIGNS = ("left", "center", "right")
SIZE_RANGE = (8, 400)  # px, for a text layer's sizePx
_BINDING = re.compile(r"\{([A-Za-z0-9_.]+)\}")


@dataclass
class Placed:
    """One layer after layout."""
    id: str
    name: str
    type: str
    rect: L.Rect | None                # None: the layer draws nothing (accent style "none")
    fill: str | None = None            # hex colour, for shapes, accent bars and text
    corner_radius: float = 0.0
    source: str | None = None          # image: asset path from the data (None if the data has none)
    line: L.TextLine | None = None     # text
    ink_up: float = 0.0                # text: ink above / below the baseline at the drawn size, px
    ink_down: float = 0.0


@dataclass
class Scene:
    layers: list[Placed]               # bottom to top
    text_fits: bool
    inside_title_safe: bool
    safe: L.Rect
    notes: list[str] = field(default_factory=list)

    def get(self, layer_id: str) -> Placed:
        return next(p for p in self.layers if p.id == layer_id)


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def bindings(doc: dict) -> list[str]:
    """Data fields the template reads, e.g. ["name", "title", "team.logo"]."""
    out = []
    for layer in doc["layers"]:
        refs = _BINDING.findall(layer.get("text", "")) + ([layer["source"]] if layer.get("source") else [])
        out += [r for r in refs if r not in out]
    return out


def producer_fields(doc: dict) -> list[dict]:
    """What a producer fills in (Fill mode, the producer page): fields bound by layers that aren't producerLocked,
    bottom layer first, then "team" if an unlocked layer shows a team's logo or colour. [{"field", "label"}], the
    label being the first such layer's name. A field only locked layers use is the designer's: producers don't
    see it, and items keep the value they have."""
    out, seen, team = [], set(), False
    for layer in doc["layers"]:
        if layer.get("producerLocked"):
            continue
        for f in _BINDING.findall(layer.get("text", "")):
            if f.startswith("team."):
                team = True
            elif f not in seen:
                seen.add(f)
                out.append({"field": f, "label": layer.get("name", f)})
        refs = [layer.get("source")] + [r for k in ("fill", "color") for r in
                                         (layer.get(k) if isinstance(layer.get(k), list) else [layer.get(k)])]
        team = team or any(isinstance(r, str) and r.startswith("team.") for r in refs)
    if team:
        out.append({"field": "team", "label": "Team"})
    return out


def validate(doc: dict, tokens: dict) -> list[str]:
    """Problems that stop the template being used; empty when it's fine."""
    probs = []
    if doc.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA!r}, got {doc.get('schema')!r}"]
    toks = tokens.get("tokens", {})
    layers = doc.get("layers") or []
    ids = [l.get("id") for l in layers]
    if not layers:
        probs.append("no layers")
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        probs.append(f"layer id {dup!r} is used more than once")
    by_id = {l.get("id"): l for l in layers}

    def token(ref, where, kind=None):
        if ref.startswith("team."):
            return
        if ref not in toks:
            probs.append(f"{where}: token {ref!r} isn't in the style guide")
        elif kind and toks[ref].get("type") != kind:
            probs.append(f"{where}: token {ref!r} is a {toks[ref].get('type')}, not a {kind}")

    def colour(ref, where):
        for r in ref if isinstance(ref, list) else [ref]:
            token(r, where, "color")

    def rect(r, where, need=("x", "y", "w", "h")):
        if not isinstance(r, dict) or any(not isinstance(r.get(k), (int, float)) for k in need):
            probs.append(f"{where}: rect needs numbers for {', '.join(need)}")

    for l in layers:
        where, t = f"layer {l.get('id')!r}", l.get("type")
        if t not in TYPES:
            probs.append(f"{where}: unknown type {t!r}")
            continue
        if t == "shape":
            auto = l.get("autoWidth")
            rect(l.get("rect"), where, ("x", "y", "h") if auto else ("x", "y", "w", "h"))
            if auto and not (isinstance(auto.get("min"), (int, float)) and isinstance(auto.get("max"), (int, float))
                             and auto["min"] <= auto["max"]):
                probs.append(f"{where}: autoWidth needs min <= max")
            colour(l.get("fill", ""), where)
            if l.get("cornerRadius"):
                token(l["cornerRadius"], where, "dimension")
        elif t == "accentBar":
            host = by_id.get(l.get("host"))
            if not host or host.get("type") != "shape":
                probs.append(f"{where}: host {l.get('host')!r} must be a shape layer")
            token(l.get("style", ""), where, "choice")
            token(l.get("thickness", ""), where, "dimension")
            colour(l.get("fill", ""), where)
        elif t == "image":
            rect(l.get("rect"), where)
            if not l.get("source"):
                probs.append(f"{where}: image needs a source (e.g. 'team.logo')")
        elif t == "text":
            token(l.get("font", ""), where, "typography")
            colour(l.get("color", ""), where)
            if not _BINDING.search(l.get("text", "")) and not l.get("text"):
                probs.append(f"{where}: text is empty")
            font_tok = toks.get(l.get("font", ""), {})
            for k in ("sizePx", "case"):
                if k in l and font_tok.get("locked"):
                    probs.append(f"{where}: {l['font']} is locked in the brand file, so {k} can't be changed")
            if "sizePx" in l and not (isinstance(l["sizePx"], (int, float)) and SIZE_RANGE[0] <= l["sizePx"] <= SIZE_RANGE[1]):
                probs.append(f"{where}: sizePx must be {SIZE_RANGE[0]}-{SIZE_RANGE[1]}")
            if l.get("case", "none") not in CASES:
                probs.append(f"{where}: case must be one of {', '.join(CASES)}")
            if l.get("align", "left") not in ALIGNS:
                probs.append(f"{where}: align must be one of {', '.join(ALIGNS)}")
        if "producerLocked" in l and not isinstance(l["producerLocked"], bool):
            probs.append(f"{where}: producerLocked must be true or false")

    in_block = []
    for i, b in enumerate(doc.get("textBlocks") or []):
        where = f"text block {i + 1}"
        host = by_id.get(b.get("host"))
        if not host or host.get("type") != "shape":
            probs.append(f"{where}: host {b.get('host')!r} must be a shape layer")
        elif "padding" not in host:
            probs.append(f"{where}: host {b.get('host')!r} needs a padding")
        lines = b.get("lines") or []
        if not lines:
            probs.append(f"{where}: no lines")
        for lid in lines:
            if by_id.get(lid, {}).get("type") != "text":
                probs.append(f"{where}: line {lid!r} isn't a text layer")
            in_block.append(lid)
    hosts = {b.get("host") for b in doc.get("textBlocks") or []}
    for l in layers:
        if l.get("type") == "text" and l.get("id") not in in_block:
            rect(l.get("rect"), f"layer {l.get('id')!r}")  # standalone text needs its own box
        if l.get("type") == "shape" and l.get("autoWidth") and l.get("id") not in hosts:
            probs.append(f"layer {l.get('id')!r}: autoWidth needs a text block to grow with")
    for dup in sorted({i for i in in_block if in_block.count(i) > 1}):
        probs.append(f"text layer {dup!r} is in more than one text block")
    return probs


def text_style(layer: dict, tokens: dict) -> dict:
    """The layer's typography: its font token's value with the layer's own sizePx and case on top."""
    ft = dict(L.tok(tokens, layer["font"]))
    for k in ("sizePx", "case"):
        if k in layer:
            ft[k] = layer[k]
    return ft


def text_jobs(doc: dict, tokens: dict, item: dict) -> list[tuple[str, str, str, float]]:
    """(layer id, text as drawn, font key, size) for every text layer: what a caller must measure."""
    out = []
    for l in doc["layers"]:
        if l["type"] == "text":
            ft = text_style(l, tokens)
            out.append((l["id"], L.apply_case(_fill_text(l["text"], item), ft.get("case", "none")),
                        f"{ft['family']}/{ft['weight']}", ft["sizePx"]))
    return out


def path_for(name: str) -> Path:
    """templates/<name>.template.json in the Stills folder."""
    return Path(__file__).resolve().parents[1] / "templates" / f"{name}.template.json"


def _fill_text(template: str, item: dict) -> str:
    return _BINDING.sub(lambda m: str(item.get(m.group(1), "")), template)


def _colour(ref, tokens: dict, team: dict) -> str | None:
    """First of the refs that resolves: a team's value, then a token's."""
    for r in ref if isinstance(ref, list) else [ref]:
        if r.startswith("team."):
            if team.get(r[5:]):
                return team[r[5:]]
        elif r in tokens["tokens"]:
            return L.tok(tokens, r)
    return None


def _accent(doc: dict, host_id: str):
    return next((l for l in doc["layers"] if l["type"] == "accentBar" and l["host"] == host_id), None)


def compute(doc: dict, tokens: dict, item: dict, team: dict, measure, floor: float = 0.75) -> Scene:
    """measure(text, font_key, size) -> (width, cap height, ink above baseline, ink below baseline), px at that size."""
    notes: list[str] = []
    rects: dict[str, L.Rect] = {}
    lines: dict[str, tuple[L.TextLine, float, float]] = {}   # id -> (line, ink up, ink down)
    fits = True
    by_id = {l["id"]: l for l in doc["layers"]}

    def accent_geom(host_id):
        acc = _accent(doc, host_id)
        if not acc:
            return None, "none", 0.0
        return acc, L.tok(tokens, acc["style"]), float(L.tok(tokens, acc["thickness"]))

    for b in doc.get("textBlocks") or []:
        host = by_id[b["host"]]
        r, P = host["rect"], host["padding"]
        acc, style, thick = accent_geom(host["id"])
        block = 2 * thick if style == "solid-plate" else 0
        auto = host.get("autoWidth")
        avail = (auto["max"] if auto else r["w"]) - 2 * P - block

        fitted = []
        for lid in b["lines"]:
            tl = by_id[lid]
            ft = text_style(tl, tokens)
            txt = L.apply_case(_fill_text(tl["text"], item), ft.get("case", "none"))
            key = f"{ft['family']}/{ft['weight']}"
            w, cap, up, down = measure(txt, key, ft["sizePx"])
            line, cap = L._fit(txt, key, ft["sizePx"], w, cap / ft["sizePx"], avail, floor)
            if line.scale < 1:
                notes.append(f"{lid} shrunk to {line.scale:.0%} of token size to fit")
            if line.squeeze_to:
                notes.append(f"{lid} still too long at {floor:.0%}: squeezed horizontally, needs a shorter text")
            fitted.append([lid, line, cap, up * line.scale, down * line.scale])

        widest = max(f[1].width for f in fitted)
        w = min(max(2 * P + block + widest, auto["min"]), auto["max"]) if auto else r["w"]
        hr = rects[host["id"]] = L.Rect(r["x"], r["y"], w, r["h"])

        # Lines are centred on cap height, each followed by a gap of gapRatio x its own cap height.
        gaps = [b.get("gapRatio", L.LINE_GAP_RATIO) * f[2] for f in fitted[:-1]]
        content = sum(f[2] for f in fitted) + sum(gaps)
        y = hr.y + (hr.h - content) / 2
        baselines = []
        for i, f in enumerate(fitted):
            y += f[2]
            baselines.append(y)
            y += gaps[i] if i < len(gaps) else 0

        # Accents above the first line's caps can reach the accent bar: first move every line down into the room
        # below the last line's descenders, then shrink the first line until its accents clear.
        margin = b.get("inkMargin", L.INK_MARGIN)
        first, last = fitted[0], fitted[-1]
        clear_top = hr.y + (thick if style == "thin-rule" else 0) + margin
        clear_bottom = hr.y + hr.h - margin
        over = clear_top - (baselines[0] - first[3])
        if over > 0:
            shift = min(over, max(clear_bottom - (baselines[-1] + last[4]), 0))
            if shift > 0:
                baselines = [bl + shift for bl in baselines]
                over -= shift
                notes.append(f"text moved down {shift:.0f} px so accents clear the top")
        if over > 0:
            line = first[1]
            k = max((baselines[0] - clear_top) / first[3], floor / line.scale)
            line.size, line.width, first[3] = line.size * k, line.width * k, first[3] * k
            first[4] *= k
            notes.append(f"{first[0]} shrunk to {line.scale:.0%} of token size so accents clear the top")
            over = clear_top - (baselines[0] - first[3])
        accents_clear = over <= 0.5
        if not accents_clear:
            notes.append(f"accents still reach {over:.0f} px into the accent bar or above the plate: needs a shorter or plainer name")
        fits = fits and accents_clear and not any(f[1].squeeze_to for f in fitted)

        # Whole-pixel baselines: measured cap heights vary by ~0.5 px between editor sessions, and rounding
        # keeps the same data rendering the same way.
        for f, bl in zip(fitted, baselines):
            f[1].x, f[1].baseline = hr.x + block + P, round(bl)
            lines[f[0]] = (f[1], f[3], f[4])

    for l in doc["layers"]:  # standalone text: fitted to its own rect
        if l["type"] != "text" or l["id"] in lines:
            continue
        r, ft = l["rect"], text_style(l, tokens)
        txt = L.apply_case(_fill_text(l["text"], item), ft.get("case", "none"))
        key = f"{ft['family']}/{ft['weight']}"
        w, cap, up, down = measure(txt, key, ft["sizePx"])
        line, cap = L._fit(txt, key, ft["sizePx"], w, cap / ft["sizePx"], r["w"], floor)
        if line.scale < 1:
            notes.append(f"{l['id']} shrunk to {line.scale:.0%} of its size to fit")
        if line.squeeze_to:
            notes.append(f"{l['id']} still too long at {floor:.0%}: squeezed horizontally, needs a shorter text")
            fits = False
        drawn = line.squeeze_to or line.width
        line.x = r["x"] + {"left": 0.0, "center": (r["w"] - drawn) / 2, "right": r["w"] - drawn}[l.get("align", "left")]
        line.baseline = round(r["y"] + (r["h"] + cap) / 2)
        lines[l["id"]] = (line, up * line.scale, down * line.scale)

    for l in doc["layers"]:
        if l["type"] in ("shape", "image") and l["id"] not in rects:
            r = l["rect"]
            rects[l["id"]] = L.Rect(r["x"], r["y"], r["w"], r["h"])
    for l in doc["layers"]:
        if l["type"] == "accentBar":
            hr = rects[l["host"]]
            style, thick = L.tok(tokens, l["style"]), float(L.tok(tokens, l["thickness"]))
            rects[l["id"]] = {"thin-rule": L.Rect(hr.x, hr.y, hr.w, thick),
                              "solid-plate": L.Rect(hr.x, hr.y, 2 * thick, hr.h)}.get(style)

    placed = []
    for l in doc["layers"]:
        p = Placed(l["id"], l.get("name", l["id"]), l["type"], rects.get(l["id"]))
        if l["type"] in ("shape", "accentBar"):
            p.fill = _colour(l["fill"], tokens, team)
            p.corner_radius = float(L.tok(tokens, l["cornerRadius"])) if l.get("cornerRadius") else 0.0
        elif l["type"] == "image":
            p.source = item.get(l["source"]) if not l["source"].startswith("team.") else team.get(l["source"][5:])
        elif l["type"] == "text":
            p.line, p.ink_up, p.ink_down = lines[l["id"]]
            p.fill = _colour(l["color"], tokens, team)
            p.rect = L.Rect(p.line.x, p.line.baseline - p.ink_up, p.line.squeeze_to or p.line.width, p.ink_up + p.ink_down)
        placed.append(p)

    sa = L.tok(tokens, "layout.safeArea")["titleSafe"]
    W_, H_ = doc["canvas"]["width"], doc["canvas"]["height"]
    safe = L.Rect(W_ * (1 - sa) / 2, H_ * (1 - sa) / 2, W_ * sa, H_ * sa)
    inside = all(p.rect.x >= safe.x and p.rect.y >= safe.y and p.rect.right <= safe.right and p.rect.bottom <= safe.bottom
                 for p in placed if p.rect)
    if not inside:
        notes.append("graphic leaves title-safe")
    return Scene(placed, fits, inside, safe, notes)


def from_lower_third_tokens(tokens: dict) -> dict:
    """The lower-third as a layer document, using the positions in the brand's layout.lowerThird.* tokens."""
    t = lambda k: L.tok(tokens, k)
    x, y, H, P = t("layout.lowerThird.x"), t("layout.lowerThird.y"), t("layout.lowerThird.height"), t("layout.lowerThird.padding")
    logo, gap = t("layout.lowerThird.logoSize"), t("layout.lowerThird.logoGap")
    return {
        "schema": SCHEMA,
        "id": "lower_third",
        "name": "Lower third",
        "version": 1,
        "canvas": {"width": tokens["raster"]["width"], "height": tokens["raster"]["height"]},
        "layers": [
            {"id": "plate", "name": "Plate", "type": "shape", "rect": {"x": x + logo + gap, "y": y, "h": H},
             "padding": P, "autoWidth": {"min": t("layout.lowerThird.minWidth"), "max": t("layout.lowerThird.maxWidth")},
             "fill": "color.primary", "cornerRadius": "shape.cornerRadius"},
            {"id": "accent", "name": "Accent", "type": "accentBar", "host": "plate", "style": "shape.accentBar",
             "thickness": "shape.accentThickness", "fill": ["team.primary", "color.accent"]},
            {"id": "logo", "name": "Logo", "type": "image", "rect": {"x": x, "y": y + (H - logo) / 2, "w": logo, "h": logo},
             "source": "team.logo"},
            {"id": "name", "name": "Name", "type": "text", "text": "{name}", "font": "type.name", "color": "color.textOnPlate"},
            {"id": "title", "name": "Title", "type": "text", "text": "{title}", "font": "type.title", "color": "color.subTextOnPlate"},
        ],
        "textBlocks": [{"host": "plate", "lines": ["name", "title"], "gapRatio": L.LINE_GAP_RATIO, "inkMargin": L.INK_MARGIN}],
    }
