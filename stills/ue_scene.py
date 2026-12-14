"""Build a template's layers as actors in the open level and fill them with one data item. Runs inside Unreal.

Same contract as ue_template (apply_steps, show_layer, the report), but the scene comes from the template's layer
document instead of a fixed Blueprint: one actor per layer, tagged KS_Layer and KS_Layer.<id>, kept in the
Outliner folder KurokoStills/Scene and reused from fill to fill.

  shape, accentBar, image  engine Plane (StaticMeshActor)
  text                     Text3DActor

Colours and sizes go into a transient material instance per layer, made from the template's MI for that kind of
layer (config "materials": shape -> plate, accentBar -> accent, image -> logo, text -> name), so every other
material setting matches the Blueprint's. Transient: the level never saves them; each fill sets them again.
"""
from __future__ import annotations

import sys

import unreal

from . import layout as L
from . import template as TPL
from . import ue_template as UT


def renderer(config: dict):
    """The module that fills and shows templates: this one, or the Blueprint (config "renderer")."""
    return UT if config.get("renderer", "blueprint") == "blueprint" else sys.modules[__name__]

def template_config(config: dict, template: str) -> dict:
    """A template's Unreal settings (its materials). Templates made in Design mode share the first entry's."""
    return config["templates"].get(template) or next(iter(config["templates"].values()))


TAG = "KS_Layer"
FOLDER = "KurokoStills/Scene"
DEPTH_STEP = 10.0     # world units between layers; the bottom layer is farthest from the (orthographic) camera
MI_FOR = {"shape": "plate", "accentBar": "accent", "image": "logo", "text": "name"}
PLANE = "/Engine/BasicShapes/Plane.Plane"
_actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def _scene_actors() -> dict:
    """{layer id: actor} for every KS_Layer actor in the level."""
    out = {}
    for a in _actors.get_all_level_actors():
        tags = [str(t) for t in a.tags]
        if TAG in tags:
            lid = next((t[len(TAG) + 1:] for t in tags if t.startswith(TAG + ".")), None)
            out[lid] = a
    return out


def _wants_text(layer_type: str) -> bool:
    return layer_type == "text"


def _make_actor(layer: dict):
    if _wants_text(layer["type"]):
        a = _actors.spawn_actor_from_class(unreal.Text3DActor, unreal.Vector(0, 0, 0))
    else:
        a = _actors.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0, 0, 0))
        smc = a.static_mesh_component
        smc.set_mobility(unreal.ComponentMobility.MOVABLE)
        smc.set_static_mesh(unreal.load_asset(PLANE))
        smc.set_editor_property("cast_shadow", False)
    if a is None:
        raise RuntimeError(f"couldn't spawn an actor for layer {layer['id']}")
    a.set_editor_property("tags", [TAG, f"{TAG}.{layer['id']}"])
    a.set_actor_label(f"KS_{layer['id']}")
    a.set_folder_path(FOLDER)
    return a


def sync_actors(doc: dict) -> dict:
    """Makes the level hold exactly one actor of the right kind per template layer. Returns {id: actor}."""
    have = _scene_actors()
    want = {l["id"]: l for l in doc["layers"]}
    for lid, a in list(have.items()):
        layer = want.get(lid)
        if layer is None or _wants_text(layer["type"]) != isinstance(a, unreal.Text3DActor):
            _actors.destroy_actor(a)
            del have[lid]
    for lid, layer in want.items():
        if lid not in have:
            have[lid] = _make_actor(layer)
    return have


def _text_component(actor):
    return actor.get_component_by_class(unreal.Text3DComponent)


def _reset_text(tc):
    """Back to the Blueprint text's settings. Its construction script rebuilds its text with these on every fill;
    these actors keep what the last item set (a squeeze), and a new Text3DActor starts from other defaults."""
    tc.set_has_max_width(False)
    tc.set_has_max_height(False)
    tc.set_max_width(500.0)
    tc.set_max_height(500.0)
    tc.set_scale_proportionally(True)
    tc.set_cast_shadow(False)


def _plane_component(actor):
    return actor.static_mesh_component


def _hide_blueprint(config: dict, hidden: bool):
    for tcfg in config["templates"].values():
        try:
            UT.find_template(tcfg["actorTag"]).set_actor_hidden_in_game(hidden)
        except RuntimeError:
            pass  # that template's Blueprint isn't in this level


def hide_scene(hidden: bool = True):
    """For the Blueprint renderer: keeps the scene actors out of its renders."""
    for a in _scene_actors().values():
        a.set_actor_hidden_in_game(hidden)


def _material(comp, parent_path: str, slot: int = 0):
    mid = unreal.MaterialLibrary.create_dynamic_material_instance(
        comp, unreal.load_asset(parent_path), "", unreal.MIDCreationFlags.TRANSIENT)
    comp.set_material(slot, mid)
    return mid


_text_mics: dict = {}


def _text_material(tc, layer_id: str, parent_path: str, colour: unreal.LinearColor):
    # Text3D gets a material instance constant, as the Blueprint's text does: given a dynamic instance, its
    # colour was lost in Movie Render Queue's play-in-editor copy of the level (the text came out in the
    # parent's colour). This one lives in the transient package, so it's never saved; one per layer, reused.
    mic = _text_mics.get(layer_id)
    if mic is None or not unreal.SystemLibrary.is_valid(mic):
        mic = unreal.new_object(unreal.MaterialInstanceConstant, None, f"KS_TextMI_{layer_id}")  # no outer: the transient package
        _text_mics[layer_id] = mic
    mel = unreal.MaterialEditingLibrary
    mel.set_material_instance_parent(mic, unreal.load_asset(parent_path))
    mel.set_material_instance_vector_parameter_value(mic, "Color", colour)
    mel.update_material_instance(mic)
    ext = tc.get_material_extension(unreal.Text3DDefaultMaterialExtension)
    ext.set_style(unreal.Text3DMaterialStyle.CUSTOM)
    ext.set_use_single_material(True)
    ext.set_front_material(mic)
    return mic


def apply_steps(tokens: dict, item: dict, team: dict, config: dict, template="lower_third", doc: dict | None = None) -> dict:
    """Generator: builds and fills the scene, yielding seconds to wait for Text3D rebuilds (stills.runner drives
    it). Its return value is the report. doc: a template being edited (Design mode) instead of the saved file."""
    mats = template_config(config, template)["materials"]
    if doc is None:
        doc = TPL.load(TPL.path_for(template))
    problems = TPL.validate(doc, tokens)
    if problems:
        raise RuntimeError(f"template {template}: " + "; ".join(problems))
    by_id = {l["id"]: l for l in doc["layers"]}
    font_cache = {}

    def fonts(key):
        if key not in font_cache:
            path = config["fonts"].get(key)
            font_cache[key] = unreal.load_asset(path) if path else None
            if font_cache[key] is None:
                raise RuntimeError(f"no UE font for {key} (config.json 'fonts')")
        return font_cache[key]

    _hide_blueprint(config, True)
    actors = sync_actors(doc)
    for l in doc["layers"]:
        if l["type"] == "text":
            _reset_text(_text_component(actors[l["id"]]))

    # Measure every text at its token size (the only Text3D round trips), then lay out in plain Python.
    jobs = {lid: (txt, key, size) for lid, txt, key, size in TPL.text_jobs(doc, tokens, item)}
    boxes = {}
    if jobs:
        boxes = yield from UT._measure_all(_text_component(actors[next(iter(jobs))]), list(jobs.values()), fonts)

    def measure(text, key, size):
        # Width from Text3D (identical across editor sessions); heights from the font file (see ue_template).
        b = boxes[(text, key, size)]
        info, px_per_em = UT.font_info(config["fonts"][key]), size * UT.TEXT3D_EM_PER_SIZE
        up, down = info.ink(text)
        return b[1] - b[0], info.cap_height / info.units_per_em * px_per_em, up * px_per_em, down * px_per_em

    scene = TPL.compute(doc, tokens, item, team, measure, config.get("textShrinkFloor", 0.75))

    present, report_layers, names, colours = {}, {}, {}, {}
    n = len(scene.layers)
    for i, p in enumerate(scene.layers):
        a = actors[p.id]
        depth = (n - 1 - i) * DEPTH_STEP
        names[p.id] = p.name
        parent = mats[MI_FOR[p.type]]
        if p.type == "text":
            tc = _text_component(a)
            txt, key, size = jobs[p.id]
            _text_material(tc, p.id, parent, UT.hex_to_linear(p.fill))
            UT._place_text(tc, p.line, fonts(key), boxes[(txt, key, size)], depth)
            present[p.id] = True
            report_layers[p.id] = UT._line_report(p.line, config)
            colours[p.id] = p.fill
            continue
        smc = _plane_component(a)
        if p.type == "image":
            tex = unreal.load_asset(p.source) if p.source else None
            if p.source and tex is None:
                raise RuntimeError(f"{p.id}: image not found: {p.source}")
            present[p.id] = tex is not None
            if tex:
                _material(smc, parent).set_texture_parameter_value("Logo", tex)
        else:
            present[p.id] = p.rect is not None
            if p.rect:
                mid = _material(smc, parent)
                mid.set_vector_parameter_value("Color", UT.hex_to_linear(p.fill))
                mid.set_vector_parameter_value("SizePx", unreal.LinearColor(p.rect.w, p.rect.h, 0, 0))
                mid.set_scalar_parameter_value("RadiusPx", p.corner_radius)
                colours[p.id] = p.fill
        if p.rect:
            UT._place_plane(smc, p.rect, depth)
        report_layers[p.id] = vars(p.rect) if p.rect else None

    for lid, a in actors.items():
        a.set_actor_hidden_in_game(not present.get(lid, False))
    yield UT.REBUILD_WAIT_S  # let the final text rebuild before anyone renders

    first_text = next((p.line for p in scene.layers if p.type == "text"), None)
    second_text = next((p.line for p in scene.layers[::-1] if p.type == "text"), None)
    report = {
        "id": item["id"], "template": doc["id"], "layers": [p.id for p in scene.layers if present[p.id]],
        "names": names, "textFits": scene.text_fits, "insideTitleSafe": scene.inside_title_safe, "notes": scene.notes,
        "safe": vars(scene.safe), "expectedColors": colours, "rects": report_layers,
    }
    if first_text:  # kept from the Blueprint report, which the editor and page still read
        report["nameScale"], report["titleScale"] = round(first_text.scale, 3), round(second_text.scale, 3)
    for lid, v in report_layers.items():
        report.setdefault(lid, v)
    return report


def apply_visibility(config: dict, visible: list[str], template="lower_third"):
    """Shows exactly these layers (the editor's eye toggles)."""
    for lid, a in _scene_actors().items():
        a.set_actor_hidden_in_game(lid not in visible)


def show_layer(report: dict, config: dict, layer: str, template="lower_third"):
    """'all' shows every layer present; otherwise only that layer."""
    for lid, a in _scene_actors().items():
        a.set_actor_hidden_in_game(not (lid in report["layers"] and (layer == "all" or layer == lid)))
