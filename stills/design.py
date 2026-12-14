"""Design mode edits on a template layer document: move, resize and snap; add, delete, duplicate, reorder,
rename and style layers. Plain Python, no Unreal. Style choices come only from the brand's tokens.

Boxes are (x, y, w, h) in canvas pixels. A layer's position belongs to its "owner": a shape or image owns its own
rect, while an accent bar and the text lines of a text block sit on their host shape and move with it. So moving
the Name line moves the plate it sits on, with everything attached.

A shape with autoWidth has no fixed width: it grows with its text between min and max. Resizing it sets the
minimum (the max grows to match if needed), so a short name still gets the width the designer drew.
"""
from __future__ import annotations

import copy

from . import template as TPL

HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
MIN_SIZE = 8.0
MAX_LAYERS = 16  # the editor panel's pools of layer rows and canvas hotspots hold this many


def owner(doc: dict, layer_id: str) -> str:
    """The layer whose rect positions this one."""
    layer = _layer(doc, layer_id)
    if layer["type"] == "accentBar":
        return layer["host"]
    if layer["type"] == "text":
        for b in doc.get("textBlocks") or []:
            if layer_id in b["lines"]:
                return b["host"]
    return layer_id


def group(doc: dict, owner_id: str) -> list[str]:
    """The owner and every layer that moves with it."""
    return [l["id"] for l in doc["layers"] if owner(doc, l["id"]) == owner_id]


def width_is_min(doc: dict, layer_id: str) -> bool:
    """True when the owner's width grows with its text, so a set width is only its minimum."""
    return "autoWidth" in _layer(doc, owner(doc, layer_id))


def box(doc: dict, layer_id: str, shown_width: float | None = None) -> tuple[float, float, float, float]:
    """The owner's box. An autoWidth shape has no width of its own: pass the width it's drawn at."""
    o = _layer(doc, owner(doc, layer_id))
    r = o["rect"]
    w = r.get("w")
    if w is None:
        w = shown_width if shown_width is not None else o["autoWidth"]["min"]
    return r["x"], r["y"], w, r["h"]


def set_box(doc: dict, layer_id: str, b) -> None:
    """Writes a box to the owner's rect (rounded to whole pixels)."""
    o = _layer(doc, owner(doc, layer_id))
    x, y, w, h = (float(round(v)) for v in b)
    w, h = max(w, MIN_SIZE), max(h, MIN_SIZE)
    o["rect"]["x"], o["rect"]["y"], o["rect"]["h"] = x, y, h
    if "autoWidth" in o:
        auto = o["autoWidth"]
        auto["min"] = w
        auto["max"] = max(auto["max"], w)
    else:
        o["rect"]["w"] = w


def moved(b, dx: float, dy: float):
    return b[0] + dx, b[1] + dy, b[2], b[3]


def resized(b, handle: str, dx: float, dy: float, keep_aspect: bool = False):
    """b with the edges the handle holds moved by (dx, dy). A corner with keep_aspect keeps the proportions."""
    x0, y0, x1, y1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    if "w" in handle:
        x0 = min(x0 + dx, x1 - MIN_SIZE)
    if "e" in handle:
        x1 = max(x1 + dx, x0 + MIN_SIZE)
    if "n" in handle:
        y0 = min(y0 + dy, y1 - MIN_SIZE)
    if "s" in handle:
        y1 = max(y1 + dy, y0 + MIN_SIZE)
    if keep_aspect and len(handle) == 2 and b[2] > 0 and b[3] > 0:
        k = max((x1 - x0) / b[2], (y1 - y0) / b[3])
        w, h = b[2] * k, b[3] * k
        if "w" in handle:
            x0 = x1 - w
        else:
            x1 = x0 + w
        if "n" in handle:
            y0 = y1 - h
        else:
            y1 = y0 + h
    return x0, y0, x1 - x0, y1 - y0


def targets(canvas: tuple[float, float], safe: list, others: list) -> tuple[list[float], list[float]]:
    """Lines a box snaps to: the canvas edges and centre, the safe-area edges, and other boxes' edges and centres."""
    xs, ys = [0.0, canvas[0] / 2, canvas[0]], [0.0, canvas[1] / 2, canvas[1]]
    for r in list(safe) + list(others):
        xs += [r[0], r[0] + r[2] / 2, r[0] + r[2]]
        ys += [r[1], r[1] + r[3] / 2, r[1] + r[3]]
    return xs, ys


def _nearest(values, lines, tol):
    """(shift, line) for the closest value-to-line distance within tol, or (0, None)."""
    best = (0.0, None)
    for v in values:
        for t in lines:
            d = t - v
            if abs(d) <= tol and (best[1] is None or abs(d) < abs(best[0])):
                best = (d, t)
    return best


def snap_move(b, xs, ys, tol: float):
    """b moved so its nearest edge or centre lies on a target. Returns (box, guide x or None, guide y or None)."""
    sx, gx = _nearest([b[0], b[0] + b[2] / 2, b[0] + b[2]], xs, tol)
    sy, gy = _nearest([b[1], b[1] + b[3] / 2, b[1] + b[3]], ys, tol)
    return moved(b, sx, sy), gx, gy


def snap_resize(b, handle: str, xs, ys, tol: float):
    """b with the dragged edges snapped to targets. Returns (box, guide x or None, guide y or None)."""
    x0, y0, x1, y1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    gx = gy = None
    if "w" in handle or "e" in handle:
        edge = x0 if "w" in handle else x1
        s, gx = _nearest([edge], xs, tol)
        if "w" in handle:
            x0 = min(x0 + s, x1 - MIN_SIZE)
        else:
            x1 = max(x1 + s, x0 + MIN_SIZE)
    if "n" in handle or "s" in handle:
        edge = y0 if "n" in handle else y1
        s, gy = _nearest([edge], ys, tol)
        if "n" in handle:
            y0 = min(y0 + s, y1 - MIN_SIZE)
        else:
            y1 = max(y1 + s, y0 + MIN_SIZE)
    return (x0, y0, x1 - x0, y1 - y0), gx, gy


def handle_points(b) -> list[tuple[float, float]]:
    """Canvas points of the eight handles, in HANDLES order."""
    x0, y0, x1, y1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    return [(x0, y0), (xm, y0), (x1, y0), (x1, ym), (x1, y1), (xm, y1), (x0, y1), (x0, ym)]


# --- building ---------------------------------------------------------------------------------------------
KINDS = {"text": "Text", "shape": "Shape", "image": "Image"}
NEW_SIZE = {"text": (600, 80), "shape": (400, 120), "image": (140, 140)}
FIELDS = ("name", "title")  # data a text layer can show; anything else is fixed text


def new_layer(doc: dict, kind: str, tokens: dict, above: str | None = None) -> str:
    """Adds a layer in the middle of the canvas, above `above` (or on top). Returns its id."""
    if kind not in KINDS:
        raise ValueError(f"can't add a {kind!r} layer")
    toks = tokens["tokens"]
    colours = [k for k, v in toks.items() if v.get("type") == "color"]
    w, h = NEW_SIZE[kind]
    cw, ch = doc["canvas"]["width"], doc["canvas"]["height"]
    rect = {"x": float(round((cw - w) / 2)), "y": float(round((ch - h) / 2)), "w": float(w), "h": float(h)}
    lid, name = _new_id(doc, kind), _new_name(doc, KINDS[kind])
    layer = {"id": lid, "name": name, "type": kind, "rect": rect}
    if kind == "text":
        fonts = [k for k, v in toks.items() if v.get("type") == "typography"]
        layer.update(text="New text", font=next((f for f in fonts if not toks[f].get("locked")), fonts[0]),
                     color=next((c for c in colours if "text" in c.lower()), colours[0]), align="left")
    elif kind == "shape":
        layer["fill"] = "color.secondary" if "color.secondary" in toks else colours[0]
        if "shape.cornerRadius" in toks:
            layer["cornerRadius"] = "shape.cornerRadius"
    else:
        layer["source"] = "team.logo"
    _insert(doc, layer, above)
    return lid


def delete_layer(doc: dict, layer_id: str) -> list[str]:
    """Removes a layer. A shape that holds an accent or a text block takes them with it. Returns the ids removed."""
    layer = _layer(doc, layer_id)
    gone = [layer_id]
    if layer["type"] == "shape":
        gone += [l["id"] for l in doc["layers"] if l["type"] == "accentBar" and l["host"] == layer_id]
        for b in doc.get("textBlocks") or []:
            if b["host"] == layer_id:
                gone += b["lines"]
        doc["textBlocks"] = [b for b in doc.get("textBlocks") or [] if b["host"] != layer_id]
    for b in list(doc.get("textBlocks") or []):
        b["lines"] = [x for x in b["lines"] if x not in gone]
        if not b["lines"]:  # its host no longer has text to grow with: it keeps the width it had at its minimum
            doc["textBlocks"].remove(b)
            host = _layer(doc, b["host"])
            if "autoWidth" in host:
                host["rect"]["w"] = host.pop("autoWidth")["min"]
    doc["layers"] = [l for l in doc["layers"] if l["id"] not in gone]
    return gone


def duplicate_layer(doc: dict, layer_id: str, shown) -> str:
    """Copies a layer above itself, 20 px down and right. A text line or a grow-with-text shape becomes a
    standalone layer in the box it's drawn at (shown, (x, y, w, h))."""
    src = _layer(doc, layer_id)
    if src["type"] == "accentBar":
        raise ValueError("an accent belongs to its shape: duplicate the shape instead")
    layer = copy.deepcopy(src)
    layer["id"], layer["name"] = _new_id(doc, src["type"]), f"{src.get('name', layer_id)} copy"
    if src["type"] == "text" and owner(doc, layer_id) != layer_id:
        x, y, w, h = shown
        layer["rect"] = {"x": x, "y": y - 8, "w": w + 40, "h": h + 16}  # room to breathe, so it doesn't shrink
        layer.setdefault("align", "left")
    if "autoWidth" in layer:
        layer["rect"]["w"] = float(shown[2])
        del layer["autoWidth"]
        layer.pop("padding", None)
    r = layer["rect"]
    r["x"], r["y"] = r["x"] + 20, r["y"] + 20
    _insert(doc, layer, layer_id)
    return layer["id"]


def restack(doc: dict, layer_id: str, direction: int) -> bool:
    """Moves a layer one place up (+1, towards the top) or down (-1). False at either end."""
    ids = [l["id"] for l in doc["layers"]]
    i = ids.index(layer_id)
    j = i + direction
    if not 0 <= j < len(ids):
        return False
    doc["layers"][i], doc["layers"][j] = doc["layers"][j], doc["layers"][i]
    return True


def rename(doc: dict, layer_id: str, name: str):
    name = name.strip()
    if not name:
        raise ValueError("a layer needs a name")
    _layer(doc, layer_id)["name"] = name


# --- style ------------------------------------------------------------------------------------------------
TEAM_COLOUR = "team.primary"


def choices(doc: dict, layer_id: str, tokens: dict) -> dict:
    """What can be set on a layer, as {property: [(label, value), ...]}; an empty list means fixed by the brand.
    'size' and 'fixed' take typed values instead of a list."""
    layer, toks = _layer(doc, layer_id), tokens["tokens"]
    t = layer["type"]
    colours = [(f"{k[6:] if k.startswith('color.') else k}  {v['value']}", k) for k, v in toks.items() if v.get("type") == "color"]
    colours.append(("Team colour", TEAM_COLOUR))
    out = {}
    if t in ("shape", "accentBar"):
        out["fill"] = colours
    if t == "shape":
        radii = [(f"{k}  ({v['value']} px)", k) for k, v in toks.items() if v.get("type") == "dimension" and "radius" in k.lower()]
        out["cornerRadius"] = [("Square", "")] + radii
    if t == "text":
        out["color"] = colours
        out["font"] = [(k[5:] if k.startswith("type.") else k, k) for k, v in toks.items() if v.get("type") == "typography"]
        locked = toks.get(layer["font"], {}).get("locked", False)
        out["case"] = [] if locked else [(c.capitalize(), c) for c in TPL.CASES]
        out["size"] = [] if locked else [("px", "px")]
        out["text"] = [(f"Shows {{{f}}}", f"{{{f}}}") for f in FIELDS] + [("Fixed text", "fixed")]
        if owner(doc, layer_id) == layer_id:
            out["align"] = [(a.capitalize(), a) for a in TPL.ALIGNS]
    out["producerLocked"] = [("Locked for producers", True)]
    return out


def style_value(doc: dict, layer_id: str, key: str, tokens: dict):
    """The current value of a style property, in the form choices() uses."""
    layer = _layer(doc, layer_id)
    if key in ("fill", "color"):
        v = layer.get(key)
        return TEAM_COLOUR if isinstance(v, list) and v and v[0] == TEAM_COLOUR else (v[0] if isinstance(v, list) else v)
    if key == "case":
        return TPL.text_style(layer, tokens).get("case", "none")
    if key == "size":
        return TPL.text_style(layer, tokens)["sizePx"]
    if key == "text":
        return layer["text"] if layer["text"] in (f"{{{f}}}" for f in FIELDS) else "fixed"
    if key == "align":
        return layer.get("align", "left")
    if key == "cornerRadius":
        return layer.get("cornerRadius", "")
    if key == "producerLocked":
        return bool(layer.get("producerLocked", False))
    return layer.get(key)


def set_style(doc: dict, layer_id: str, key: str, value, tokens: dict):
    """Sets one style property. Refuses what the brand doesn't allow (validated by the caller afterwards)."""
    layer, toks = _layer(doc, layer_id), tokens["tokens"]
    allowed = choices(doc, layer_id, tokens)
    if key not in allowed and key not in ("fixed",):
        raise ValueError(f"{layer.get('name', layer_id)} has no {key} setting")
    if key in ("fill", "color"):
        if value == TEAM_COLOUR:  # a team's colour, falling back to the brand colour when the item has no team
            old = layer.get(key)
            fallback = next((c for c in (old if isinstance(old, list) else [old]) if c and not c.startswith("team.")), None)
            layer[key] = [TEAM_COLOUR, fallback or next(v for _, v in allowed[key] if v != TEAM_COLOUR)]
        elif value in (v for _, v in allowed[key]):
            layer[key] = value
        else:
            raise ValueError(f"{value!r} isn't a colour in the brand file")
    elif key == "cornerRadius":
        if value:
            layer["cornerRadius"] = value
        else:
            layer.pop("cornerRadius", None)
    elif key in ("case", "size"):
        if not allowed[key]:
            raise ValueError(f"{layer['font']} is locked in the brand file")
        if key == "size":
            value = float(value)
            if not TPL.SIZE_RANGE[0] <= value <= TPL.SIZE_RANGE[1]:
                raise ValueError(f"size must be {TPL.SIZE_RANGE[0]}-{TPL.SIZE_RANGE[1]} px")
            layer["sizePx"] = value
        else:
            layer["case"] = value
    elif key == "font":
        layer["font"] = value
        if toks.get(value, {}).get("locked"):  # a locked style keeps the brand's size and case
            layer.pop("sizePx", None)
            layer.pop("case", None)
    elif key == "text":
        layer["text"] = value if value != "fixed" else (layer["text"] if layer["text"] not in (f"{{{f}}}" for f in FIELDS) else "Text")
    elif key == "fixed":
        if not str(value).strip():
            raise ValueError("fixed text can't be empty")
        layer["text"] = str(value)
    elif key == "producerLocked":
        layer["producerLocked"] = bool(value)
    else:
        layer[key] = value


def _insert(doc: dict, layer: dict, above: str | None):
    ids = [l["id"] for l in doc["layers"]]
    doc["layers"].insert(ids.index(above) + 1 if above in ids else len(ids), layer)


def _new_id(doc: dict, kind: str) -> str:
    ids = {l["id"] for l in doc["layers"]}
    n = 1
    while f"{kind}_{n}" in ids:
        n += 1
    return f"{kind}_{n}"


def _new_name(doc: dict, base: str) -> str:
    names = {l.get("name") for l in doc["layers"]}
    n = 1
    while f"{base} {n}" in names:
        n += 1
    return f"{base} {n}"


def _layer(doc: dict, layer_id: str) -> dict:
    for l in doc["layers"]:
        if l["id"] == layer_id:
            return l
    raise KeyError(f"no layer {layer_id!r}")
