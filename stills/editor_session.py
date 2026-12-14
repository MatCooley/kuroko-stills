"""Live editing session for the Stills Editor panel: a job's open item, applied to the template as it changes.

The panel calls set_field() as the producer types and tick() every editor frame. A change is applied once typing
pauses (SETTLE_S): the template is filled with the same code a render uses, the item is re-checked, and the
preview capture (KS_PreviewCapture) redraws the canvas. Export still goes through stills.runner, so a still
always comes from the same render path as before.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path

import unreal

from . import design as D
from . import editor_doc
from . import runner as R
from . import template as TPL
from . import ue_scene

SETTLE_S = 0.25        # wait this long after the last keystroke before filling the template
FIELDS = ("name", "title", "team")
CAPTURE_LABEL = "KS_PreviewCapture"
CANVAS = (1920, 1080)
ZOOMS = (1, 2, 4, 8)   # 1 = whole canvas fits the panel
NUDGE_MERGE_S = 1.0    # arrow-key nudges this close together are one undo step


class Session:
    def __init__(self, job_path: str):
        self.config = R.load_config()
        self.job_path, self.job, self.tokens = R._load_job(job_path, self.config)
        self.template_path = TPL.path_for(self.job["template"])
        self.template = TPL.load(self.template_path)
        problems = TPL.validate(self.template, self.tokens)
        if problems:
            raise RuntimeError(f"template {self.job['template']}: " + "; ".join(problems))
        self._layer = {l["id"]: l for l in self.template["layers"]}
        self.renderer = ue_scene.renderer(self.config)  # the same module a render fills with
        # Design mode edits self.template in place; it has its own undo history and is saved to its own file.
        self.mode = "fill"
        self._t_saved = _dump(self.template)
        self._t_done: list = []    # (label, before json, after json, time)
        self._t_undone: list = []
        self.guides = (None, None)  # snap lines to draw while dragging (canvas x, canvas y)
        self._fill_doc = self._report_doc = None  # the template as filled for the report being shown
        R._open_level(self.config)  # same rule as a render: switch levels only with nothing unsaved
        # Checks that don't depend on the text run once: tokens, fonts, team colours and logo pixels.
        self.job_problems = R.G.check_tokens(self.tokens, self.config["broadcastSafe"])
        font_probs, self.fonts = R._font_problems(self.tokens, self.config)
        self.job_problems += font_probs
        self.team_problems = R._team_problems(self.job.get("teams", {}), self.config)
        self.doc = editor_doc.Document(self.job_path, self.job)
        self.fields_rev = 0        # bumps when the open item changes other than by typing (panel refills fields)
        self.export_id: str | None = None
        self.report: dict | None = None
        self.problems: list = []
        self.revision = 0          # bumps whenever what the panel shows changes
        self.status = "starting"
        self._changed_at = 0.0
        self._dirty = True
        self._gen = None
        self._wait = None
        self._paused_for_render = False
        # View state. Hidden layers only affect the preview: a render fills the template again and shows all.
        self.hidden: set[str] = set()
        self.selected: str | None = None
        self.zoom = 1
        self.center = (CANVAS[0] / 2, CANVAS[1] / 2)  # canvas pixel at the middle of the view
        self.show_safe = True
        self._capture_frames = 0  # recapture on this many coming ticks

    @property
    def item(self) -> dict:
        return self.doc.item

    # --- called by the panel -------------------------------------------------------------------------------
    def set_field(self, field: str, value: str):
        if field not in FIELDS:
            raise ValueError(f"unknown field {field!r}")
        if self.mode == "fill" and field not in self.fields():
            raise ValueError(f"{field} is locked for producers in this template (Design mode can change it)")
        if field == "team" and value and value not in self.job.get("teams", {}):
            raise ValueError(f"unknown team {value!r}")
        if self.item.get(field) == value:
            return
        self.doc.set_field(field, value)
        self._changed_at = time.monotonic()
        self._dirty = True
        self.revision += 1  # history and unsaved marker

    def open_item(self, index: int):
        if index != self.doc.index:
            self.doc.open_item(index)
            self._item_changed()

    def add_item(self):
        self.doc.add_item(keep=tuple(f for f in FIELDS if f not in self.fields()))
        self._item_changed()

    def delete_item(self):
        self.doc.delete_item()
        self._item_changed()

    def undo(self):
        if self.mode == "design":
            if self._t_done:
                label, before, after, _ = self._t_done.pop()
                self._t_undone.append((label, before, after, 0.0))
                self._set_template(before)
        elif self.doc.undo():
            self._item_changed()

    def redo(self):
        if self.mode == "design":
            if self._t_undone:
                label, before, after, _ = self._t_undone.pop()
                self._t_done.append((label, before, after, 0.0))
                self._set_template(after)
        elif self.doc.redo():
            self._item_changed()

    # --- Design mode ---------------------------------------------------------------------------------------
    def can_design(self) -> bool:
        return self.renderer is ue_scene  # the Blueprint can't move its parts

    def set_mode(self, mode: str):
        if mode not in ("fill", "design"):
            raise ValueError(f"unknown mode {mode!r}")
        if mode == "design" and not self.can_design():
            raise RuntimeError('Design mode needs "renderer": "scene" in config.json')
        if mode != self.mode:
            self.mode = mode
            self.guides = (None, None)
            self.revision += 1

    @property
    def template_unsaved(self) -> bool:
        return _dump(self.template) != self._t_saved

    def box(self, layer: str):
        """The selection box Design mode edits: the layer's owner, at the size it's drawn."""
        o = D.owner(self.template, layer)
        shown = self.layer_rect(o)
        return D.box(self.template, layer, shown[2] if shown else None)

    def begin_edit(self) -> str:
        """Start of a drag: returns the template as it was, for end_edit."""
        return _dump(self.template)

    def live_box(self, layer: str, b, guides=(None, None)):
        """Moves or resizes during a drag: refills the preview, adds no undo step yet."""
        D.set_box(self.template, layer, b)
        self.guides = guides
        self._template_changed()

    def end_edit(self, label: str, before: str):
        """End of a drag: one undo step if anything changed."""
        self.guides = (None, None)
        after = _dump(self.template)
        if after != before:
            self._t_done.append((label, before, after, time.monotonic()))
            self._t_undone.clear()
        self.revision += 1

    def set_box(self, layer: str, b, label: str):
        """One edit (a number field, a nudge) as its own undo step; nudges in quick succession merge."""
        before = _dump(self.template)
        D.set_box(self.template, layer, b)
        after = _dump(self.template)
        if after == before:
            return
        now = time.monotonic()
        last = self._t_done[-1] if self._t_done else None
        if label.startswith("Nudge") and last and last[0] == label and now - last[3] < NUDGE_MERGE_S and not self._t_undone:
            self._t_done[-1] = (label, last[1], after, now)
        else:
            self._t_done.append((label, before, after, now))
            self._t_undone.clear()
        self._template_changed()

    def nudge(self, layer: str, dx: float, dy: float):
        self.set_box(layer, D.moved(self.box(layer), dx, dy), f"Nudge {self.layer_name(D.owner(self.template, layer))}")

    def save_template(self):
        problems = TPL.validate(self.template, self.tokens)
        if problems:
            raise RuntimeError("template not saved: " + "; ".join(problems))
        text = json.dumps(self.template, indent=2, ensure_ascii=False) + "\n"
        self.template_path.write_text(text, encoding="utf-8")
        self._t_saved = _dump(self.template)
        self.revision += 1

    # --- Design mode: building -------------------------------------------------------------------------------
    def template_op(self, label: str, fn):
        """Runs fn on the template as one undo step; a result the template validator rejects is undone."""
        before = _dump(self.template)
        result = fn(self.template)
        problems = TPL.validate(self.template, self.tokens)
        if problems:
            self._set_template(before)
            raise ValueError("; ".join(problems))
        after = _dump(self.template)
        if after != before:
            self._t_done.append((label, before, after, time.monotonic()))
            self._t_undone.clear()
            self._template_changed()
        return result

    def add_layer(self, kind: str):
        if len(self.template["layers"]) >= D.MAX_LAYERS:
            raise RuntimeError(f"the editor shows up to {D.MAX_LAYERS} layers")
        lid = self.template_op(f"Add {D.KINDS[kind].lower()} layer",
                               lambda d: D.new_layer(d, kind, self.tokens, above=self.selected))
        self.select(lid)

    def delete_layer(self, layer: str) -> list[str]:
        gone = self.template_op(f"Delete {self.layer_name(layer)}", lambda d: D.delete_layer(d, layer))
        self.select(None)
        return gone

    def duplicate_layer(self, layer: str):
        if len(self.template["layers"]) >= D.MAX_LAYERS:
            raise RuntimeError(f"the editor shows up to {D.MAX_LAYERS} layers")
        shown = self.layer_rect(layer) or D.box(self.template, layer)
        lid = self.template_op(f"Duplicate {self.layer_name(layer)}", lambda d: D.duplicate_layer(d, layer, shown))
        self.select(lid)

    def restack(self, layer: str, direction: int):
        self.template_op(f"Move {self.layer_name(layer)} {'up' if direction > 0 else 'down'}",
                         lambda d: D.restack(d, layer, direction))

    def rename_layer(self, layer: str, name: str):
        old = self.layer_name(layer)
        self.template_op(f"Rename {old}", lambda d: D.rename(d, layer, name))

    def set_style(self, layer: str, key: str, value):
        what = {"fill": "colour", "color": "colour", "cornerRadius": "corners", "text": "text", "fixed": "text",
                "producerLocked": "producer lock"}.get(key, key)
        self.template_op(f"Set {what} of {self.layer_name(layer)}", lambda d: D.set_style(d, layer, key, value, self.tokens))

    def style(self, layer: str) -> dict:
        """{property: (choices, current value)} for the Style section."""
        return {k: (v, D.style_value(self.template, layer, k, self.tokens))
                for k, v in D.choices(self.template, layer, self.tokens).items()}

    def save_template_as(self, name: str):
        """Saves the template as templates/<name>.template.json and points the open job at it (save the job to
        keep that)."""
        name = name.strip().removesuffix(".template.json").removesuffix(".json")
        if not name or not all(c.isalnum() or c in "-_" for c in name):
            raise ValueError("template names may use letters, digits, - and _")
        self.template["id"] = name
        self.template_path = TPL.path_for(name)
        self.save_template()
        self.job["template"] = name
        self.revision += 1

    def save_template_version(self):
        """Keeps the saved file as templates/versions/<id>.v<version>.template.json, then saves this as the next
        version."""
        if self.template_path.is_file():
            old = TPL.load(self.template_path)
            keep = self.template_path.parent / "versions" / f"{old.get('id', self.template_path.stem)}.v{old.get('version', 1)}.template.json"
            keep.parent.mkdir(exist_ok=True)
            keep.write_text(self.template_path.read_text(encoding="utf-8"), encoding="utf-8")
            self.template["version"] = int(old.get("version", 1)) + 1
        self.save_template()

    def template_history(self):
        return [d[0] for d in self._t_done], [u[0] for u in reversed(self._t_undone)]

    def _set_template(self, dumped: str):
        self.template.clear()
        self.template.update(json.loads(dumped))
        self._template_changed()

    def _template_changed(self):
        self._layer = {l["id"]: l for l in self.template["layers"]}  # layers may have come or gone
        self.hidden &= set(self._layer)
        if self.selected not in self._layer:
            self.selected = None
        self._dirty, self._changed_at = True, 0.0  # refill straight away, even mid-drag
        self.revision += 1

    def job_files(self) -> list[str]:
        """Names (without .json) of the job files the editor can open and save."""
        return sorted(p.stem for p in self._job_root().glob("*.json"))

    def save(self, name: str = ""):
        """Saves the job, as name.json in the job folder if a name is given."""
        path = self._job_path_for(name) if name else self.doc.path
        self.doc.save(path)
        self.job_path = path
        self.revision += 1

    def export(self):
        """Saves the job (and the template, if Design mode changed it: renders read the saved file), then renders
        every item through stills.runner (PNG + layered PSD per item)."""
        if R._active:
            raise RuntimeError(f"render {R._active['id']} is still running")
        if self.template_unsaved:
            self.save_template()
        self.save()
        res = R.start_job(str(self.doc.path))
        if not res.get("ok"):
            raise RuntimeError(res.get("error", "export didn't start"))
        self.export_id = res["jobId"]
        self.revision += 1

    def export_state(self) -> dict | None:
        """The last export's record from stills.runner (state, items, outputDir), or None."""
        if not self.export_id:
            return None
        st = R.job_status(self.export_id)
        return st if st.get("ok") else None

    def _job_root(self) -> Path:
        return R.ROOT / self.config["jobRoot"]

    def _job_path_for(self, name: str) -> Path:
        name = name.strip().removesuffix(".json")
        if not name or not all(c.isalnum() or c in "-_ " for c in name):
            raise ValueError("file names may use letters, digits, spaces, - and _")
        return self._job_root() / f"{name}.json"

    def _item_changed(self):
        self._dirty, self._changed_at = True, 0.0  # fill straight away: nobody is typing
        self.fields_rev += 1
        self.revision += 1

    def layers(self) -> list[str]:
        """Layer ids top to bottom, as a layers panel lists them."""
        return [l["id"] for l in reversed(self.template["layers"])]

    def fields(self) -> list[str]:
        """The data fields to show: in Fill mode, those the template's unlocked layers use; in Design mode, every
        field a layer uses, so a designer can preview any of them."""
        doc = self.template
        if self.mode == "design":
            doc = {**doc, "layers": [{**l, "producerLocked": False} for l in doc["layers"]]}
        return [f["field"] for f in TPL.producer_fields(doc)]

    def field_labels(self) -> dict:
        doc = {**self.template, "layers": [{**l, "producerLocked": False} for l in self.template["layers"]]}
        return {f["field"]: f["label"] for f in TPL.producer_fields(doc)}

    def template_layer(self, layer: str) -> dict:
        return self._layer[layer]

    def layer_name(self, layer: str) -> str:
        return self._layer[layer].get("name", layer)

    def present(self) -> list[str]:
        return (self.report or {}).get("layers", [])

    def layer_rect(self, layer: str) -> tuple[float, float, float, float] | None:
        """(x, y, w, h) in canvas pixels; text layers use their ink box."""
        r = self.report or {}
        if layer not in self.present():
            return None
        v = r.get("rects", r).get(layer)  # Blueprint reports keep rects at the top level
        if self._layer[layer]["type"] == "text":
            rect = v["x"], v["top"], v["drawnWidth"], v["bottom"] - v["top"]
        else:
            rect = v["x"], v["y"], v["w"], v["h"]
        return self._edited(layer, rect)

    def _edited(self, layer, rect):
        """The drawn rect moved on by template edits the scene hasn't been refilled with yet, so the selection
        and hotspots follow a drag at once."""
        then = self._report_doc
        if then is None or then is self.template:
            return rect
        o = D.owner(self.template, layer)
        if not any(l["id"] == o for l in then["layers"]):
            return rect
        now_r, then_r = self._layer_of(self.template, o)["rect"], self._layer_of(then, o)["rect"]
        if layer != o:
            return rect[0] + now_r["x"] - then_r["x"], rect[1] + now_r["y"] - then_r["y"], rect[2], rect[3]
        w = now_r.get("w")
        if w is None:  # grows with text: the text's need is unknown until the refill
            auto = self._layer_of(self.template, o)["autoWidth"]
            old = self._layer_of(then, o).get("autoWidth", auto)
            w = min(max(rect[2] if rect[2] > old["min"] else auto["min"], auto["min"]), auto["max"])
        return now_r["x"], now_r["y"], w, now_r["h"]

    @staticmethod
    def _layer_of(doc, lid):
        return next(l for l in doc["layers"] if l["id"] == lid)

    def safe_rects(self) -> dict:
        sa = self.tokens["tokens"]["layout.safeArea"]["value"]
        out = {}
        for k in ("titleSafe", "actionSafe"):
            f = sa[k]
            out[k] = (CANVAS[0] * (1 - f) / 2, CANVAS[1] * (1 - f) / 2, CANVAS[0] * f, CANVAS[1] * f)
        return out

    def hit(self, x: float, y: float) -> str | None:
        """The topmost visible layer under a canvas pixel."""
        for layer in self.layers():
            rect = self.layer_rect(layer)
            if rect and layer not in self.hidden and rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]:
                return layer
        return None

    def select(self, layer: str | None):
        if layer is not None and layer not in self._layer:
            raise ValueError(f"unknown layer {layer!r}")
        if layer != self.selected:
            self.selected = layer
            self.revision += 1

    def set_visible(self, layer: str, visible: bool):
        if layer not in self._layer:
            raise ValueError(f"unknown layer {layer!r}")
        if (layer not in self.hidden) == visible:
            return
        (self.hidden.discard if visible else self.hidden.add)(layer)
        if self._gen is None and self.report:  # mid-fill, the fill applies it when it finishes
            self._apply_visibility()
            self._capture_frames = 2
        self.revision += 1

    def set_show_safe(self, on: bool):
        if on != self.show_safe:
            self.show_safe = on
            self.revision += 1

    def set_zoom(self, zoom: int):
        """Zoom relative to fit; zooming in centres on the selected layer if there is one."""
        if zoom not in ZOOMS:
            raise ValueError(f"zoom must be one of {ZOOMS}")
        if zoom > 1 and self.selected and self.layer_rect(self.selected):
            x, y, w, h = self.layer_rect(self.selected)
            self.center = (x + w / 2, y + h / 2)
        self.zoom = zoom
        self._clamp_center()
        self.revision += 1

    def step_zoom(self, direction: int):
        i = ZOOMS.index(self.zoom) + direction
        self.set_zoom(ZOOMS[max(0, min(len(ZOOMS) - 1, i))])

    def zoom_at(self, direction: int, view_pt: tuple[float, float]):
        """One zoom step that keeps the canvas point under view_pt (view pixels) where it is."""
        i = max(0, min(len(ZOOMS) - 1, ZOOMS.index(self.zoom) + direction))
        new = ZOOMS[i]
        if new == self.zoom:
            return
        vx, vy = view_pt[0] - CANVAS[0] / 2, view_pt[1] - CANVAS[1] / 2
        ax, ay = self.center[0] + vx / self.zoom, self.center[1] + vy / self.zoom  # the canvas point under it
        self.zoom = new
        self.center = (ax - vx / new, ay - vy / new)
        self._clamp_center()
        self.revision += 1

    def pan_to(self, center: tuple[float, float]):
        """Moves the view so this canvas pixel is in its middle (kept inside the canvas)."""
        old = self.center
        self.center = center
        self._clamp_center()
        if self.center != old:
            self.revision += 1

    def canvas_to_view(self, x: float, y: float) -> tuple[float, float]:
        """Where a canvas pixel lands in the view, in view pixels (the view is canvas-sized at fit)."""
        return (x - self.center[0]) * self.zoom + CANVAS[0] / 2, (y - self.center[1]) * self.zoom + CANVAS[1] / 2

    def _clamp_center(self):
        hw, hh = CANVAS[0] / 2 / self.zoom, CANVAS[1] / 2 / self.zoom
        self.center = (min(max(self.center[0], hw), CANVAS[0] - hw), min(max(self.center[1], hh), CANVAS[1] - hh))

    def _apply_visibility(self):
        self.renderer.apply_visibility(self.config, [l for l in self.present() if l not in self.hidden], self.job["template"])

    def teams(self) -> list[str]:
        return list(self.job.get("teams", {}))

    def tick(self):
        """Advance the session; cheap when nothing changed. Never raises: errors become the status."""
        try:
            self._tick()
        except Exception as e:  # keep the panel alive; show the problem instead
            self._gen = None
            self._set_status(f"error: {e}")

    def state(self) -> dict:
        r = self.report or {}
        return {
            "revision": self.revision, "status": self.status, "item": dict(self.item), "teams": self.teams(),
            "styleGuide": f"{self.tokens['styleGuide']['id']} v{self.tokens['styleGuide']['version']}",
            "textFits": r.get("textFits"), "insideTitleSafe": r.get("insideTitleSafe"),
            "checks": self.checks(), "selected": self.selected, "hidden": sorted(self.hidden), "present": self.present(),
            "zoom": self.zoom, "items": [dict(i) for i in self.doc.items], "index": self.doc.index,
            "history": self.doc.history(), "unsaved": self.doc.unsaved, "jobName": self.doc.path.stem,
            "openedAs": self.doc.opened_as, "layers": self.layers(),
            "layerNames": {l: self.layer_name(l) for l in self.layers()}, "templateName": self.template.get("name", ""),
            "mode": self.mode, "canDesign": self.can_design(), "templateUnsaved": self.template_unsaved,
            "templateHistory": self.template_history(), "templateFile": self.template_path.name,
            "fields": self.fields(), "fieldLabels": self.field_labels(),
        }

    def checks(self) -> list[tuple[str, str]]:
        """(severity, message) lines for the Checks panel: blocks first, then flags, then layout notes."""
        r = self.report or {}
        out = [(p.severity, p.message) for p in self.problems if p.severity == "block"]
        out += [(p.severity, f"{p.where}: {p.message}") for p in self.job_problems if p.severity == "block"]
        if r and not r.get("textFits"):
            out.append(("block", "text doesn't fit"))
        if r and not r.get("insideTitleSafe"):
            out.append(("flag", "graphic leaves title-safe"))
        out += [(p.severity, p.message) for p in self.problems if p.severity == "flag"]
        out += [(p.severity, f"{p.where}: {p.message}") for p in self.job_problems if p.severity == "flag"]
        out += [("note", n) for n in r.get("notes", [])]
        return out

    # --- internals ------------------------------------------------------------------------------------------
    def _set_status(self, s: str):
        if s != self.status:
            self.status = s
            self.revision += 1

    def _tick(self):
        if self._capture_frames:
            # A visibility change reaches the renderer a frame after it's made, so a capture straight away
            # still shows the old state. Capture again on the next ticks.
            self._capture_frames -= 1
            _capture()
        if R._active:  # a render job owns the template; re-apply this item once the job is done
            self._paused_for_render = True
            self._set_status(f"paused: render {R._active['id']} running")
            return
        if self._paused_for_render:
            self._paused_for_render, self._dirty = False, True
        if self._gen is not None:
            self._advance()
            return
        if self._dirty and time.monotonic() - self._changed_at >= SETTLE_S:
            self._dirty = False
            if self.doc.commit():  # a pause in typing closes one history step
                self.revision += 1
            self.problems = R._item_problems(self.item, self.tokens, self.fonts, self.team_problems, self.template)
            if any(p.severity == "block" for p in self.problems):
                self.report = None  # don't draw text the font can't show; the checks say why
                self.revision += 1
                self._set_status("blocked")
                return
            team = self.job.get("teams", {}).get(self.item.get("team"), {})
            problems = TPL.validate(self.template, self.tokens)
            if problems:
                raise RuntimeError("template: " + "; ".join(problems))
            self._fill_doc = copy.deepcopy(self.template)
            extra = {"doc": self._fill_doc} if self.renderer is ue_scene else {}
            self._gen = self.renderer.apply_steps(self.tokens, self.item, team, self.config, self.job["template"], **extra)
            self._wait = None
            self._set_status("updating")
            self._advance()

    def _advance(self):
        if self._wait is not None:
            ready = self._wait() if callable(self._wait) else time.monotonic() >= self._wait
            if not ready:
                return
        try:
            nxt = next(self._gen)
            self._wait = nxt if callable(nxt) else time.monotonic() + nxt
        except StopIteration as e:
            self._gen, self._wait = None, None
            self.report = e.value
            self._report_doc = self._fill_doc
            self._apply_visibility()
            _capture()
            self._capture_frames = 2
            self.revision += 1
            self._set_status("ready" if not self._dirty else "updating")


def _capture():
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
    cap = next((a for a in actors if a.get_actor_label() == CAPTURE_LABEL), None)
    if cap is None:
        raise RuntimeError(f"no {CAPTURE_LABEL} in the level")
    cap.capture_component2d.capture_scene()


def _dump(doc: dict) -> str:
    return json.dumps(doc, sort_keys=True)
