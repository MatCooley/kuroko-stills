"""Fill the lower-third template in the open level from tokens + one data item. Runs inside Unreal.

World mapping (orthographic camera, 1920 units wide, looking down +X):
    world Y = px_x - 960, world Z = 540 - px_y. X is depth only (smaller X = nearer the camera).

Two editor behaviours shape this file (found on UE 5.9):
  - set_editor_property on the template actor, or on one of its Blueprint components, re-runs the
    construction script. That recreates the components (old Python references go stale) and resets
    their transforms. So read-out variables are set first, components are fetched afterwards, and
    component properties are set with notify mode NEVER.
  - Text3D rebuilds its glyphs on a later editor frame, and only when a setter asks it to. After a
    NEVER-notify text change, nudging the font size triggers the rebuild; bounds are read a few frames later (the apply_steps generator yields a wait).
"""
from __future__ import annotations

import os

import unreal

from . import fontfile
from . import layout as L
from . import template as TPL

DEPTH = {"plate": 30.0, "accent": 20.0, "logo": 10.0, "name": 0.0, "title": 0.0}
COMPONENTS = {"plate": "Plate", "accent": "Accent", "logo": "Logo", "name": "NameText", "title": "TitleText"}
LAYERS = ["plate", "accent", "logo", "name", "title"]  # PSD order, bottom to top
NEVER = unreal.PropertyAccessChangeNotifyMode.NEVER
REBUILD_WAIT_S = 0.08
# Text3D font size is in points: one em is 4/3 world units (96/72). Its built glyphs differ from the outlines
# by about +-1.5% per glyph, which the layout's INK_MARGIN absorbs.
TEXT3D_EM_PER_SIZE = 4 / 3
mel = unreal.MaterialEditingLibrary

# The engine Plane faces +Z with texture U along its local X. Turn it 90 deg about its own normal,
# then pitch it 90 deg to face the camera: U ends up along screen right, V along screen down.
_PLANE_ROT = (unreal.Rotator(roll=0, pitch=90, yaw=0).quaternion() * unreal.Rotator(roll=0, pitch=0, yaw=90).quaternion()).rotator()


def hex_to_linear(h: str) -> unreal.LinearColor:
    h = h.lstrip("#")
    def lin(c):
        c = int(c, 16) / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return unreal.LinearColor(lin(h[0:2]), lin(h[2:4]), lin(h[4:6]), 1.0)


def find_template(tag: str):
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if tag in [str(t) for t in a.tags]:
            return a
    raise RuntimeError(f"no actor tagged {tag} in the open level")


def components(actor) -> dict:
    by_name = {c.get_name(): c for c in actor.get_components_by_class(unreal.ActorComponent)}
    missing = [n for n in COMPONENTS.values() if n not in by_name]
    if missing:
        raise RuntimeError(f"template is missing components {missing}")
    return {k: by_name[v] for k, v in COMPONENTS.items()}


def _set_text(tc, text, font, size):
    tc.set_editor_property("font", font, NEVER)
    tc.set_editor_property("text", unreal.Text(text), NEVER)
    tc.set_font_size(size + 0.01)  # a size change is what makes Text3D rebuild
    tc.set_font_size(size)


def _text_box(tc, text, font, size):
    """(left, right, bottom, top) of the rendered text, relative to the component, in world units."""
    _set_text(tc, text, font, size)
    tc.set_has_max_width(False)
    yield REBUILD_WAIT_S
    loc = tc.get_world_location()
    box = None
    for _ in range(20):  # the rebuild can span several frames: wait for two identical readings
        o, e = tc.get_bounds()
        new = (o.y - e.y - loc.y, o.y + e.y - loc.y, o.z - e.z - loc.z, o.z + e.z - loc.z)
        if new == box:
            return box
        box = new
        yield 0.03
    raise RuntimeError(f"text bounds never settled for {text!r}")


def _measure_all(tc, jobs, fonts):
    """jobs: [(text, font_key, size)]. Returns {(text, key, size): box}; only the horizontal extent is used."""
    out = {}
    for text, key, size in jobs:
        out[(text, key, size)] = yield from _text_box(tc, text, fonts(key), size)
    return out


_font_infos: dict = {}


def font_info(ue_font_path: str) -> fontfile.FontInfo:
    """The font file behind a UE Font (through the FontFace it depends on), read once per editor session."""
    if ue_font_path not in _font_infos:
        if unreal.load_asset(ue_font_path) is None:
            raise ValueError(f"UE font {ue_font_path} not found")
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        src = None
        for dep in reg.get_dependencies(ue_font_path.split(".")[0], unreal.AssetRegistryDependencyOptions()) or []:
            face = unreal.load_asset(str(dep))
            if isinstance(face, unreal.FontFace):
                src = face.get_editor_property("source_filename")
                if not (src and os.path.isfile(src)):
                    raise ValueError(f"{dep}: source font file {src!r} is missing")
                break
        if src is None:
            raise ValueError(f"UE font {ue_font_path} has no FontFace")
        _font_infos[ue_font_path] = fontfile.read(src)
    return _font_infos[ue_font_path]


def _place_plane(c, r: L.Rect, depth):
    c.set_relative_rotation(_PLANE_ROT, False, False)
    c.set_relative_location(unreal.Vector(depth, r.x + r.w / 2 - 960, 540 - (r.y + r.h / 2)), False, False)
    c.set_relative_scale3d(unreal.Vector(r.w / 100.0, r.h / 100.0, 1.0))


def _set_text_material(tc, mi_path):
    # Text3D colours its glyphs through its material extension, not the component's materials.
    # Custom style with our unlit MI keeps the same exact-colour path as the plate.
    ext = tc.get_material_extension(unreal.Text3DDefaultMaterialExtension)
    ext.set_style(unreal.Text3DMaterialStyle.CUSTOM)
    ext.set_use_single_material(True)
    ext.set_front_material(unreal.load_asset(mi_path))


def _place_text(tc, line: L.TextLine, font, box, depth):
    s = line.scale  # measured at nominal size; offsets scale linearly with font size
    _set_text(tc, line.text, font, line.size)
    tc.set_has_max_width(line.squeeze_to is not None)
    if line.squeeze_to is not None:
        tc.set_max_width(line.squeeze_to)
        tc.set_scale_proportionally(False)
    # Text3D's pivot is the baseline (an H measures bottom 0.0), so only the left bearing needs correcting.
    tc.set_relative_location(unreal.Vector(depth, line.x - 960 - box[0] * s, 540 - line.baseline), False, False)


def _set_mi(path, vectors=None, scalars=None, textures=None):
    mi = unreal.load_asset(path)
    for k, v in (vectors or {}).items():
        mel.set_material_instance_vector_parameter_value(mi, k, v)
    for k, v in (scalars or {}).items():
        mel.set_material_instance_scalar_parameter_value(mi, k, v)
    for k, v in (textures or {}).items():
        mel.set_material_instance_texture_parameter_value(mi, k, v)
    mel.update_material_instance(mi)


def apply_steps(tokens: dict, item: dict, team: dict, config: dict, template="lower_third") -> dict:
    """Generator: fills the template, yielding seconds to wait for Text3D rebuilds (stills.runner drives it).
    Its return value is the report with the layout and guardrail results."""
    tcfg = config["templates"][template]
    mats = tcfg["materials"]
    tv = lambda k: tokens["tokens"][k]["value"]
    font_cache = {}

    def fonts(key):
        if key not in font_cache:
            path = config["fonts"].get(key)
            font_cache[key] = unreal.load_asset(path) if path else None
            if font_cache[key] is None:
                raise RuntimeError(f"no UE font for {key} (config.json 'fonts')")
        return font_cache[key]

    plate_c = hex_to_linear(tv("color.primary"))
    # A team's primary colour overrides the accent token, as the token's description says.
    accent_hex = team.get("primary", tv("color.accent"))
    accent_c, name_c, title_c = hex_to_linear(accent_hex), hex_to_linear(tv("color.textOnPlate")), hex_to_linear(tv("color.subTextOnPlate"))
    logo_tex = unreal.load_asset(team["logo"]) if team.get("logo") else None
    if team.get("logo") and logo_tex is None:
        raise RuntimeError(f"logo not found: {team['logo']}")

    # The layout comes from the template's layer document; this Blueprint still draws it.
    doc = TPL.load(TPL.path_for(template))
    problems = TPL.validate(doc, tokens)
    if problems:
        raise RuntimeError(f"template {template}: " + "; ".join(problems))

    # Measure at the token sizes (the only Text3D round trips), then lay out in plain Python.
    jobs = {lid: (txt, key, size) for lid, txt, key, size in TPL.text_jobs(doc, tokens, item)}
    (name_txt, nkey, nsize), (title_txt, tkey, tsize) = jobs["name"], jobs["title"]
    actor = find_template(tcfg["actorTag"])
    actor.set_actor_hidden_in_game(False)  # the scene renderer hides it
    from . import ue_scene
    ue_scene.hide_scene()
    boxes = yield from _measure_all(components(actor)["name"], list(jobs.values()), fonts)

    def measure(text, key, size):
        # Width from Text3D (identical across editor sessions). Heights from the font file: Text3D's own glyph
        # heights shift by ~1% from one editor session to the next, which moved whole lines by a pixel.
        b = boxes[(text, key, size)]
        info, px_per_em = font_info(config["fonts"][key]), size * TEXT3D_EM_PER_SIZE
        up, down = info.ink(text)
        return b[1] - b[0], info.cap_height / info.units_per_em * px_per_em, up * px_per_em, down * px_per_em

    scene = TPL.compute(doc, tokens, item, team, measure, config.get("textShrinkFloor", 0.75))
    acc = scene.get("accent")
    lay = L.Layout(scene.get("logo").rect, scene.get("plate").rect, acc.rect, scene.get("name").line, scene.get("title").line,
                   scene.get("plate").corner_radius, tv("shape.accentBar"), scene.text_fits, scene.inside_title_safe,
                   scene.safe, scene.notes)

    # Read-out variables first: each set re-runs the construction script (see module docstring).
    sg = tokens["styleGuide"]
    for prop, val in [("StyleGuide", f"{sg['id']} v{sg['version']}"), ("DisplayName", lay.name.text), ("DisplayTitle", lay.title.text),
                      ("Team", item.get("team", "")), ("PlateColor", plate_c), ("AccentColor", accent_c), ("TextColor", name_c),
                      ("SubTextColor", title_c), ("AccentBarStyle", lay.accent_style), ("CornerRadius", float(lay.corner_radius)),
                      ("MaxTextWidth", float(tv("layout.lowerThird.maxWidth"))), ("NameScale", float(lay.name.scale)),
                      ("TextFits", lay.text_fits), ("InsideTitleSafe", lay.inside_title_safe), ("LogoTexture", logo_tex)]:
        actor.set_editor_property(prop, val)
    c = components(actor)

    _set_mi(mats["plate"], {"Color": plate_c, "SizePx": unreal.LinearColor(lay.plate.w, lay.plate.h, 0, 0)}, {"RadiusPx": float(lay.corner_radius)})
    _place_plane(c["plate"], lay.plate, DEPTH["plate"])
    if lay.accent:
        _set_mi(mats["accent"], {"Color": accent_c, "SizePx": unreal.LinearColor(lay.accent.w, lay.accent.h, 0, 0)}, {"RadiusPx": 0.0})
        _place_plane(c["accent"], lay.accent, DEPTH["accent"])
    if logo_tex:
        _set_mi(mats["logo"], textures={"Logo": logo_tex})
    _place_plane(c["logo"], lay.logo, DEPTH["logo"])
    _set_mi(mats["name"], {"Color": name_c})
    _set_mi(mats["title"], {"Color": title_c})
    _set_text_material(c["name"], mats["name"])
    _set_text_material(c["title"], mats["title"])
    _place_text(c["name"], lay.name, fonts(nkey), boxes[(name_txt, nkey, nsize)], DEPTH["name"])
    _place_text(c["title"], lay.title, fonts(tkey), boxes[(title_txt, tkey, tsize)], DEPTH["title"])

    present = {"plate": True, "accent": lay.accent is not None, "logo": logo_tex is not None, "name": True, "title": True}
    for k, comp in c.items():
        comp.set_hidden_in_game(not present[k])
    yield REBUILD_WAIT_S  # let the final text rebuild before anyone renders

    return {
        "id": item["id"], "layers": [k for k in LAYERS if present[k]],
        "textFits": lay.text_fits, "insideTitleSafe": lay.inside_title_safe, "notes": lay.notes,
        "nameScale": round(lay.name.scale, 3), "titleScale": round(lay.title.scale, 3),
        "plate": vars(lay.plate), "logo": vars(lay.logo), "accent": vars(lay.accent) if lay.accent else None,
        "name": _line_report(lay.name, config), "title": _line_report(lay.title, config),
        "safe": vars(lay.safe),
        "expectedColors": {"plate": tv("color.primary"), "accent": accent_hex,
                           "name": tv("color.textOnPlate"), "title": tv("color.subTextOnPlate")},
    }


def _line_report(line: L.TextLine, config: dict) -> dict:
    """A text line's position, with its ink box (top/bottom in px, from the font outlines) for selection outlines."""
    info = font_info(config["fonts"][line.font_key])
    up, down = info.ink(line.text)
    px_per_em = line.size * TEXT3D_EM_PER_SIZE
    return {"text": line.text, "x": line.x, "baseline": line.baseline, "width": line.width,
            "drawnWidth": line.squeeze_to or line.width,
            "top": line.baseline - up * px_per_em, "bottom": line.baseline + down * px_per_em}


def apply_visibility(config: dict, visible: list[str], template="lower_third"):
    """Shows exactly these layers (the editor's eye toggles)."""
    for k, comp in components(find_template(config["templates"][template]["actorTag"])).items():
        comp.set_hidden_in_game(k not in visible)


def show_layer(report: dict, config: dict, layer: str, template="lower_third"):
    """'all' shows every element present; otherwise only that element."""
    c = components(find_template(config["templates"][template]["actorTag"]))
    for k, comp in c.items():
        comp.set_hidden_in_game(not (k in report["layers"] and (layer == "all" or layer == k)))
