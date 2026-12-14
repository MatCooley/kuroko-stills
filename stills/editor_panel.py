"""Opens the Kuroko Stills Editor tab and connects its widgets to an editor_session.Session.

The panel asset (built by editor_panel_build) holds layout only; this module binds its widgets from Python and
drives the session from a Slate tick, so the behaviour stays in version-controlled code rather than a graph.
"""
from __future__ import annotations

import ctypes
import os
import time

import unreal

from . import design as D
from . import editor_panel_build as B
from . import editor_session as E

DEFAULT_JOB = "U:/Kuroko_Stills/data/sample_lower_third.json"
_SEVERITY = {"block": "Stop", "flag": "Flag", "note": "Note"}
EXPORT_POLL_S = 0.5
MESSAGE_S = 6.0      # how long an error or confirmation stays in the status line
HISTORY_LINES = 8

_panel: "Panel | None" = None

# Shortcuts. Python can't receive the panel's key events, so the tick reads the keyboard (Windows) while Unreal is
# the foreground app and focus is inside the panel. (ctrl, shift, virtual key) -> action name.
VK_LBUTTON, VK_MBUTTON, VK_SPACE = 0x01, 0x04, 0x20
SPACE_GRACE_S = 0.3     # clicks this soon after Space is released still count as part of the pan
DRAG_THRESHOLD_PX = 4   # screen pixels the mouse must move before a press on the canvas becomes a pan or a move
SNAP_PX = 6             # screen pixels within which a dragged edge or centre snaps
HANDLE_SLATE = 14       # resize handle hit size, in Slate units (logical pixels)
NUDGE_REPEAT = (0.35, 0.04)  # a held arrow key repeats after this delay, at this interval (seconds)
_VK = {"Z": 0x5A, "Y": 0x59, "S": 0x53, "0": 0x30, "=": 0xBB, "-": 0xBD, ";": 0xBA,
       "PGUP": 0x21, "PGDN": 0x22, "ESC": 0x1B, "CTRL": 0x11, "SHIFT": 0x10,
       "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28}
_ARROWS = {"LEFT": (-1, 0), "RIGHT": (1, 0), "UP": (0, -1), "DOWN": (0, 1)}
_TEXT_FIELDS = ("NameBox", "TitleBox", "FileName", *(f"Prop{k}" for k in B.PROPS), *B.STYLE_TEXT_FIELDS)
_STYLE_WIDGET = {r[0]: r[3] for r in B.STYLE_ROWS}
SHORTCUTS = {
    (True, False, "Z"): "undo", (True, True, "Z"): "redo", (True, False, "Y"): "redo",
    (True, False, "S"): "save", (True, False, "0"): "fit", (True, False, "="): "zoom_in", (True, False, "-"): "zoom_out",
    (True, False, ";"): "safe", (False, False, "PGUP"): "prev_item", (False, False, "PGDN"): "next_item",
    (False, False, "ESC"): "deselect",
}
TYPING_SAFE = {"save", "prev_item", "next_item"}  # work even while a text field has focus


def _on(delegate, fn):
    """Binds fn as the only handler. Reopening reuses the open tab's widgets, and handlers left from the
    previous panel would otherwise still run against its old session (an old Export, for one)."""
    delegate.clear()
    delegate.add_callable(fn)


def _session(job_path) -> E.Session:
    s = E.Session(job_path)
    if len(s.layers()) > B.MAX_LAYERS:
        raise RuntimeError(f"the template has {len(s.layers())} layers; the editor shows up to {B.MAX_LAYERS}")
    return s


class Panel:
    def __init__(self, job_path: str, session: E.Session | None = None):
        self.session = session or _session(job_path)  # an open session survives a rebuild of the panel asset
        eus = unreal.get_editor_subsystem(unreal.EditorUtilitySubsystem)
        self.widget, self.tab_id = eus.spawn_and_register_tab_and_get_id(unreal.load_asset(B.PATH))
        if self.widget is None:
            raise RuntimeError("couldn't open the Stills Editor tab")
        self.w = {n: self.widget.get_editor_property(n) for n in B.VARIABLES}
        self._shown = -1
        self._fields_shown = -1
        self._view = None
        self._filling = False          # True while code sets widgets, so their change events are ignored
        self._message, self._message_until = "", 0.0
        self._export_seen = None
        self._export_polled = 0.0
        self.mat = self.w["Canvas"].get_dynamic_material()
        self._keys_down: set[str] = set()
        self._wheel_armed = False
        self._origin: list | None = None   # possible screen positions of the view's top-left: [[x0, x1], [y0, y1]]
        self._origin_scale = 0.0           # screen px per view px when _origin was measured
        self._recent_mouse: list = []      # last few mouse positions (hover state can lag the mouse)
        self._conflicts = 0
        self._drag: dict | None = None
        self._edit_drag: dict | None = None  # Design mode move or resize in progress
        self._arrow_t: dict = {}             # arrow key -> (pressed at, last repeat)
        self._style_shown = None             # (layer, template) the Style section was last filled for
        self._style_choices: dict = {}       # Style property -> [(label, value)] as shown in its dropdown
        self._space_t = 0.0                # last time Space was held over the canvas (Space-drag pans)   # a pan in progress: mouse button, start mouse and view centre, moved?
        self._bind()
        self._fill_job_list()
        self._tick_handle = unreal.register_slate_post_tick_callback(self._tick)

    # --- wiring ----------------------------------------------------------------------------------------
    def _bind(self):
        w, s = self.w, lambda: self.session
        _on(w["NameBox"].on_text_changed, lambda t: self._edit("name", str(t)))
        _on(w["TitleBox"].on_text_changed, lambda t: self._edit("title", str(t)))
        _on(w["TeamBox"].on_selection_changed, lambda item, how: self._edit("team", str(item)))
        _on(w["ZoomFit"].on_clicked, lambda: s().set_zoom(1))
        _on(w["ZoomIn"].on_clicked, lambda: s().step_zoom(+1))
        _on(w["ZoomOut"].on_clicked, lambda: s().step_zoom(-1))
        _on(w["SafeToggle"].on_check_state_changed, lambda on: s().set_show_safe(bool(on)))
        _on(w["CanvasButton"].on_clicked, lambda: None if self._dragged() else s().select(None))  # empty canvas
        _on(w["CanvasButton"].on_pressed, lambda: self._start_drag(VK_LBUTTON))
        _on(w["FillMode"].on_clicked, lambda: self._do(lambda: s().set_mode("fill")))
        _on(w["DesignMode"].on_clicked, lambda: self._do(lambda: s().set_mode("design")))
        for k in range(len(B.HANDLES)):
            _on(w[f"Handle_{k}"].on_pressed, self._resize_starter(k))
        for k in B.PROPS:
            _on(w[f"Prop{k}"].on_text_committed, self._prop_committer(k))
        sel = lambda: s().selected
        _on(w["SaveVersion"].on_clicked, lambda: self._do(s().save_template_version, "saved a new version"))
        _on(w["AddText"].on_clicked, lambda: self._do(lambda: s().add_layer("text")))
        _on(w["AddShape"].on_clicked, lambda: self._do(lambda: s().add_layer("shape")))
        _on(w["AddImage"].on_clicked, lambda: self._do(lambda: s().add_layer("image")))
        _on(w["DupLayer"].on_clicked, lambda: sel() and self._do(lambda: s().duplicate_layer(sel())))
        _on(w["DelLayer"].on_clicked, self._delete_layer)
        _on(w["LayerUp"].on_clicked, lambda: sel() and self._do(lambda: s().restack(sel(), +1)))
        _on(w["LayerDown"].on_clicked, lambda: sel() and self._do(lambda: s().restack(sel(), -1)))
        _on(w["StyleName"].on_text_committed, lambda t, how: self._style_text("name", str(t)))
        _on(w["StyleSize"].on_text_committed, lambda t, how: self._style_text("size", str(t)))
        _on(w["StyleFixed"].on_text_committed, lambda t, how: self._style_text("fixed", str(t)))
        _on(w["StyleLocked"].on_check_state_changed, lambda on: self._style_set("producerLocked", bool(on)))
        for key in ("fill", "font", "case", "align", "cornerRadius", "text"):
            _on(w[_STYLE_WIDGET[key]].on_selection_changed, self._style_picker(key))
        for i in range(B.MAX_LAYERS):
            # Unreal checks a callable's argument count, default arguments included, so bind values by closure.
            # Pool slots resolve to a layer id when clicked: Hot_i is the template's layer i (bottom to top),
            # row i is the Layers list's row i (top to bottom).
            _on(w[f"Hot_{i}"].on_clicked, self._selector(self._hot_layer(i)))
            _on(w[f"Hot_{i}"].on_pressed, self._hot_presser(self._hot_layer(i)))
            _on(w[f"LayerBtn_{i}"].on_clicked, self._selector(self._row_layer(i)))
            _on(w[f"LayerEye_{i}"].on_check_state_changed, self._eye(self._row_layer(i)))
        _on(w["UndoBtn"].on_clicked, lambda: self._do(s().undo))
        _on(w["RedoBtn"].on_clicked, lambda: self._do(s().redo))
        _on(w["AddItem"].on_clicked, lambda: self._do(s().add_item))
        _on(w["DeleteItem"].on_clicked, lambda: self._do(s().delete_item))
        _on(w["SaveBtn"].on_clicked, self._save)
        _on(w["ExportBtn"].on_clicked, lambda: self._do(s().export, "export started"))
        _on(w["JobBox"].on_selection_changed, lambda item, how: self._open_job(str(item)))
        _on(w["OpenFolder"].on_clicked, self._open_folder)
        for i in range(B.MAX_ITEMS):
            _on(w[f"ItemBtn_{i}"].on_clicked, self._item_opener(i))

    def _hot_layer(self, i):
        return lambda: self._bottom_up()[i] if i < len(self._bottom_up()) else None

    def _row_layer(self, i):
        return lambda: self.session.layers()[i] if i < len(self.session.layers()) else None

    def _bottom_up(self):
        return self.session.layers()[::-1]

    def _selector(self, layer_of):
        return lambda: None if self._dragged() or layer_of() is None else self.session.select(layer_of())

    # --- Design mode: move, resize, nudge, number fields -------------------------------------------------
    def _hot_presser(self, layer_of):
        def press():
            s = self.session
            if s.mode != "design" or self._space_held() or layer_of() is None:
                self._start_drag(VK_LBUTTON)  # Fill mode, or Space held: a press on a layer may start a pan
                return
            s.select(layer_of())  # as in image editors, the press selects, so a drag moves what's under it
            self._start_edit("move", None)
        return press

    def _resize_starter(self, k):
        return lambda: None if self._space_held() else self._start_edit("resize", D.HANDLES[k])

    def _start_edit(self, kind, handle):
        s = self.session
        if not s.selected:
            return
        m = unreal.WidgetLayoutLibrary.get_mouse_position_on_platform()
        self._edit_drag = {"kind": kind, "handle": handle, "mouse": (m.x, m.y), "layer": s.selected,
                           "box": s.box(s.selected), "before": s.begin_edit(), "moved": False}

    def _design_drag(self):
        d = self._edit_drag
        if d is None:
            return
        s = self.session
        user32 = ctypes.windll.user32
        if not user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000:
            self._edit_drag = None  # released; the click that may follow is ignored if it moved (see _dragged)
            if d["moved"]:
                what = s.layer_name(D.owner(s.template, d["layer"]))
                self._do(lambda: s.end_edit(f"{'Move' if d['kind'] == 'move' else 'Resize'} {what}", d["before"]))
            return
        m = unreal.WidgetLayoutLibrary.get_mouse_position_on_platform()
        dx, dy = m.x - d["mouse"][0], m.y - d["mouse"][1]
        if not d["moved"] and max(abs(dx), abs(dy)) < DRAG_THRESHOLD_PX:
            return
        d["moved"] = True
        scale = self._screen_px_per_canvas_px()
        if scale <= 0:
            return
        dx, dy = dx / scale, dy / scale
        shift = bool(user32.GetAsyncKeyState(_VK["SHIFT"]) & 0x8000)
        free = bool(user32.GetAsyncKeyState(_VK["CTRL"]) & 0x8000)
        if d["kind"] == "move":
            if shift:  # along one axis only
                dx, dy = (dx, 0.0) if abs(dx) >= abs(dy) else (0.0, dy)
            b = D.moved(d["box"], dx, dy)
        else:
            b = D.resized(d["box"], d["handle"], dx, dy, keep_aspect=shift)
        guides = (None, None)
        if not free:
            xs, ys = self._snap_targets(d["layer"])
            tol = SNAP_PX / scale
            if d["kind"] == "move":
                b, gx, gy = D.snap_move(b, xs, ys, tol)
            else:
                b, gx, gy = D.snap_resize(b, d["handle"], xs, ys, tol)
            guides = (gx, gy)
        self._do(lambda: s.live_box(d["layer"], b, guides))

    def _snap_targets(self, layer):
        s = self.session
        moving = set(D.group(s.template, D.owner(s.template, layer)))
        others = [r for l in s.layers() if l not in moving and l not in s.hidden and (r := s.layer_rect(l))]
        return D.targets(E.CANVAS, list(s.safe_rects().values()), others)

    def _nudge_keys(self, down, tapped, shift):
        """Arrow keys move the selection in Design mode: 1 px, Shift 10 px; a held key repeats."""
        s = self.session
        now = time.monotonic()
        for key, (ux, uy) in _ARROWS.items():
            if key not in down and key not in tapped:
                self._arrow_t.pop(key, None)
                continue
            first = key not in self._arrow_t
            if first:
                self._arrow_t[key] = (now, now)
            else:
                t0, last = self._arrow_t[key]
                if now - t0 < NUDGE_REPEAT[0] or now - last < NUDGE_REPEAT[1]:
                    continue
                self._arrow_t[key] = (t0, now)
            if s.mode == "design" and s.selected and self._edit_drag is None:
                step = 10 if shift else 1
                self._do(lambda: s.nudge(s.selected, ux * step, uy * step))
            if key in tapped and key not in down:
                self._arrow_t.pop(key, None)

    def _delete_layer(self):
        s = self.session
        if not s.selected:
            return
        group = [l for l in D.group(s.template, s.selected)] if D.owner(s.template, s.selected) == s.selected else [s.selected]
        if len(group) > 1:
            others = ", ".join(s.layer_name(l) for l in group if l != s.selected)
            dlg = unreal.EditorDialog.show_message("Kuroko Stills", f"Delete {s.layer_name(s.selected)} and what sits on it "
                                                   f"({others})?", unreal.AppMsgType.YES_NO)
            if dlg != unreal.AppReturnType.YES:
                return
        self._do(lambda: s.delete_layer(s.selected))

    def _style_set(self, key, value):
        s = self.session
        if self._filling or not s.selected or s.mode != "design":
            return
        if key == "fill":  # one Colour row: shapes and accents have a fill, text has a colour
            key = "color" if s.template_layer(s.selected)["type"] == "text" else "fill"
        self._do(lambda: s.set_style(s.selected, key, value))
        self._style_shown = None  # refill from the template: a refused value shows the old one again

    def _style_picker(self, key):
        def picked(label, how):
            options = self._style_choices.get(key, [])
            value = next((v for l, v in options if l == str(label)), None)
            if value is not None:
                self._style_set(key, value)
        return picked

    def _style_text(self, key, text):
        s = self.session
        if self._filling or not s.selected or s.mode != "design":
            return
        if key == "name":
            self._do(lambda: s.rename_layer(s.selected, text))
            self._style_shown = None
        else:
            self._style_set(key, text)

    def _prop_committer(self, k):
        def commit(text, method):
            s = self.session
            if self._filling or not s.selected or s.mode != "design":
                return
            try:
                value = float(str(text).strip().replace("px", ""))
            except ValueError:
                self._note(f"{k} must be a number")
                self._shown = -1
                return
            b = list(s.box(s.selected))
            b["XYWH".index(k)] = value
            what = s.layer_name(D.owner(s.template, s.selected))
            self._do(lambda: s.set_box(s.selected, tuple(b), f"Set {k} of {what}"))
            self._shown = -1  # show the value as stored (rounded, clamped)
        return commit

    # --- panning ---------------------------------------------------------------------------------------
    def _start_drag(self, button):
        if self.session.zoom > 1:
            m = unreal.WidgetLayoutLibrary.get_mouse_position_on_platform()
            # With Space held the press is a pan from the start, so even a click without moving won't select.
            self._drag = {"button": button, "mouse": (m.x, m.y), "center": self.session.center,
                          "moved": self._space_held()}

    def _space_held(self) -> bool:
        return time.monotonic() - self._space_t < SPACE_GRACE_S

    def _dragged(self) -> bool:
        """True when the click that is ending belongs to a pan, so it mustn't also select. That includes the
        click a focused button fires when Space itself is released."""
        return (bool(self._drag and self._drag["moved"]) or bool(self._edit_drag and self._edit_drag["moved"])
                or self._space_held())

    def _watch_space(self):
        user32 = ctypes.windll.user32
        if not user32.GetAsyncKeyState(VK_SPACE) & 0x8000:
            return
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        typing = any(self.w[n].has_keyboard_focus() for n in _TEXT_FIELDS)
        if pid.value == os.getpid() and not typing and (self._canvas_hovered() or self._drag):
            self._space_t = time.monotonic()

    def _canvas_hovered(self) -> bool:
        return (self.w["CanvasButton"].is_hovered() or any(self.w[f"Hot_{i}"].is_hovered() for i in range(B.MAX_LAYERS))
                or any(self.w[f"Handle_{k}"].is_hovered() for k in range(len(B.HANDLES))))

    def _screen_px_per_canvas_px(self) -> float:
        """How many physical screen pixels one canvas pixel covers at the current zoom."""
        vw = B.PROBE_PX - self.w["CanvasProbeH"].get_scroll_offset_of_end()
        vh = B.PROBE_PX - self.w["CanvasProbeV"].get_scroll_offset_of_end()
        fit = min(vw / E.CANVAS[0], vh / E.CANVAS[1])  # the ScaleBox's scale, in Slate units per canvas pixel
        user32 = ctypes.windll.user32
        dpi = user32.GetDpiForWindow(user32.GetForegroundWindow()) / 96 or 1.0  # Slate units -> physical pixels
        return fit * dpi * self.session.zoom

    def _fit(self) -> float:
        """The ScaleBox's scale: Slate units per view unit (the view is canvas-sized)."""
        vw = B.PROBE_PX - self.w["CanvasProbeH"].get_scroll_offset_of_end()
        vh = B.PROBE_PX - self.w["CanvasProbeV"].get_scroll_offset_of_end()
        return min(vw / E.CANVAS[0], vh / E.CANVAS[1])

    def _wheel(self):
        """One zoom step per tick in which the wheel turned over the canvas (see WheelCatcher in the builder)."""
        wheel, content = self.w["WheelCatcher"], self.w["WheelContent"]
        vh = B.PROBE_PX - self.w["CanvasProbeV"].get_scroll_offset_of_end()
        height = round(vh) + 2 * B.WHEEL_PAD
        if vh > 0 and content.get_editor_property("height_override") != height:
            content.set_height_override(height)
        moved = wheel.get_scroll_offset() - B.WHEEL_PAD
        if not self._wheel_armed:  # it opens at 0, and can't reach WHEEL_PAD until laid out at full height
            wheel.set_scroll_offset(B.WHEEL_PAD)
            self._wheel_armed = abs(moved) < 1e-3
            return
        if abs(moved) < 1e-3:
            return
        wheel.set_scroll_offset(B.WHEEL_PAD)
        if ctypes.windll.user32.GetAsyncKeyState(0x02) & 0x8000:
            return  # a right-button drag scrolls a scroll box too; that isn't the wheel
        step = +1 if moved < 0 else -1
        notches = max(1, round(abs(moved) / B.WHEEL_NOTCH))  # several can arrive within one tick
        at = self._cursor_view()
        for _ in range(notches):
            self._do(lambda: self.session.zoom_at(step, at) if at else self.session.step_zoom(step))

    def _locate(self):
        """Narrows down where the view is on screen from which grid cell the cursor is over (see CanvasGrid)."""
        scale = self._screen_px_per_canvas_px() / self.session.zoom
        if scale <= 0:
            return
        if abs(scale - self._origin_scale) > 1e-3:
            self._origin, self._origin_scale = None, scale  # the panel was resized
        m = unreal.WidgetLayoutLibrary.get_mouse_position_on_platform()
        self._recent_mouse = (self._recent_mouse + [(m.x, m.y)])[-3:]
        col = next((i for i in range(B.GRID[0]) if self.w[f"GridCol_{i}"].is_hovered()), None)
        if col is None:
            return
        row = next((j for j in range(B.GRID[1]) if self.w[f"GridCell_{col}_{j}"].is_hovered()), None)
        if row is None:
            return
        cw, ch = E.CANVAS[0] / B.GRID[0], E.CANVAS[1] / B.GRID[1]
        xs, ys = [p[0] for p in self._recent_mouse], [p[1] for p in self._recent_mouse]
        # mouse = origin + view * scale, with view inside the hovered cell, for one of the recent mouse positions
        sample = [[min(xs) - (col + 1) * cw * scale, max(xs) - col * cw * scale],
                  [min(ys) - (row + 1) * ch * scale, max(ys) - row * ch * scale]]
        if self._origin is None:
            self._origin = sample
            return
        both = [[max(a[0], b[0]), min(a[1], b[1])] for a, b in zip(self._origin, sample)]
        if all(lo <= hi for lo, hi in both):
            self._origin, self._conflicts = both, 0
        else:
            self._conflicts += 1
            if self._conflicts >= 5:  # consistently elsewhere: the panel moved, so start again
                self._origin, self._conflicts = sample, 0

    def _cursor_view(self):
        """The cursor's position in view pixels, or None if the view's screen position isn't known yet."""
        if self._origin is None:
            return None
        m = unreal.WidgetLayoutLibrary.get_mouse_position_on_platform()
        ox, oy = ((lo + hi) / 2 for lo, hi in self._origin)
        return (m.x - ox) / self._origin_scale, (m.y - oy) / self._origin_scale

    def _pan(self):
        """Follows the mouse while a pan's button is held: the canvas point under the cursor stays under it."""
        user32 = ctypes.windll.user32
        if self._drag is None:
            # Middle-button drag over the canvas pans too, as in most image editors.
            if self.session.zoom > 1 and user32.GetAsyncKeyState(VK_MBUTTON) & 0x8000 and self._canvas_hovered():
                self._start_drag(VK_MBUTTON)
            return
        if not user32.GetAsyncKeyState(self._drag["button"]) & 0x8000:
            self._drag = None  # released; the button's click (if any) has already run
            return
        m = unreal.WidgetLayoutLibrary.get_mouse_position_on_platform()
        dx, dy = m.x - self._drag["mouse"][0], m.y - self._drag["mouse"][1]
        if not self._drag["moved"] and max(abs(dx), abs(dy)) < DRAG_THRESHOLD_PX:
            return
        self._drag["moved"] = True
        scale = self._screen_px_per_canvas_px()
        if scale > 0:
            cx, cy = self._drag["center"]
            self.session.pan_to((cx - dx / scale, cy - dy / scale))

    def _eye(self, layer_of):
        return lambda on: None if self._filling or layer_of() is None else self._do(
            lambda: self.session.set_visible(layer_of(), bool(on)))

    def _item_opener(self, index):
        return lambda: self._do(lambda: self.session.open_item(index))

    # --- actions ---------------------------------------------------------------------------------------
    def _do(self, fn, done_message=""):
        """Runs a panel action; a refusal shows in the status line instead of raising into Slate."""
        try:
            fn()
            if done_message:
                self._note(done_message)
        except Exception as e:
            self._note(str(e))

    def _note(self, message):
        self._message, self._message_until = message, time.monotonic() + MESSAGE_S
        self._shown = -1  # redraw the status line

    def _edit(self, field, value):
        if not self._filling:
            self._do(lambda: self.session.set_field(field, value))

    def _save(self):
        if self.session.mode == "design":  # Design mode edits the template, so Save saves the template
            s = self.session
            name = str(self.w["FileName"].get_text()).strip()
            if name:  # Save as: a new template file, which the open job then uses
                if (s.template_path.parent / f"{name}.template.json").is_file() and name != s.template_path.name.split(".")[0]:
                    dlg = unreal.EditorDialog.show_message("Kuroko Stills", f"Template {name} already exists. Replace it?",
                                                           unreal.AppMsgType.YES_NO)
                    if dlg != unreal.AppReturnType.YES:
                        return
                self._do(lambda: s.save_template_as(name), f"saved {name}.template.json; save the job to keep using it")
                self._filling = True
                self.w["FileName"].set_text("")
                self._filling = False
            else:
                self._do(s.save_template, f"saved {s.template_path.name}")
            return
        name = str(self.w["FileName"].get_text()).strip()
        if name and name != self.session.doc.path.stem and name in self.session.job_files():
            dlg = unreal.EditorDialog.show_message("Kuroko Stills", f"{name}.json already exists. Replace it?",
                                                   unreal.AppMsgType.YES_NO)
            if dlg != unreal.AppReturnType.YES:
                return
        self._do(lambda: self.session.save(name), "saved")
        self._filling = True
        self.w["FileName"].set_text("")
        self._filling = False
        self._fill_job_list()

    def _open_job(self, name):
        if self._filling or name == self.session.doc.path.stem:
            return
        unsaved = [w for w, u in ((self.session.doc.path.stem, self.session.doc.unsaved),
                                  (self.session.template_path.name, self.session.template_unsaved)) if u]
        if unsaved:
            dlg = unreal.EditorDialog.show_message("Kuroko Stills", f"{' and '.join(unsaved)} {'has' if len(unsaved) == 1 else 'have'} "
                                                   "unsaved changes. Open another job and lose them?", unreal.AppMsgType.YES_NO)
            if dlg != unreal.AppReturnType.YES:
                self._fill_job_list()  # put the dropdown back
                return
        path = str(self.session._job_root() / f"{name}.json")
        try:
            self.session = _session(path)
        except Exception as e:
            self._note(f"couldn't open {name}: {e}")
            self._fill_job_list()
            return
        self._shown = self._fields_shown = -1
        self._view = self._export_seen = None

    def _open_folder(self):
        st = self.session.export_state()
        if st and os.path.isdir(st["outputDir"]):
            os.startfile(st["outputDir"])

    def _shortcuts(self):
        user32 = ctypes.windll.user32
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        if pid.value != os.getpid() or not (self.widget.has_focused_descendants() or self.widget.has_any_user_focus()):
            self._keys_down.clear()
            self._arrow_t.clear()
            return
        state = {k: user32.GetAsyncKeyState(vk) for k, vk in _VK.items()}
        down = {k for k, st in state.items() if st & 0x8000}
        tapped = {k for k, st in state.items() if st & 0x0001}  # pressed and released since the last tick
        pressed, self._keys_down = (down - self._keys_down) | tapped, down
        ctrl, shift = bool({"CTRL"} & (down | tapped)), bool({"SHIFT"} & (down | tapped))
        typing = any(self.w[n].has_keyboard_focus() for n in _TEXT_FIELDS)
        for key in pressed:
            action = SHORTCUTS.get((ctrl, shift, key))
            if action and (not typing or action in TYPING_SAFE):  # a text field keeps its own undo, Esc and so on
                self._run(action)
        if typing or ctrl:
            self._arrow_t.clear()
        else:
            self._nudge_keys(down, tapped, shift)

    def _run(self, action):
        s = self.session
        n = len(s.doc.items)
        fn = {"undo": s.undo, "redo": s.redo, "save": self._save, "fit": lambda: s.set_zoom(1),
              "zoom_in": lambda: s.step_zoom(+1), "zoom_out": lambda: s.step_zoom(-1),
              "safe": self._toggle_safe,
              "prev_item": lambda: s.open_item((s.doc.index - 1) % n), "next_item": lambda: s.open_item((s.doc.index + 1) % n),
              "deselect": lambda: s.select(None)}[action]
        self._do(fn)

    def _toggle_safe(self):
        on = not self.session.show_safe
        self.session.set_show_safe(on)
        self._filling = True
        self.w["SafeToggle"].set_is_checked(on)
        self._filling = False

    # --- drawing ---------------------------------------------------------------------------------------
    def _tick(self, _dt):
        try:
            eus = unreal.get_editor_subsystem(unreal.EditorUtilitySubsystem)
            if not eus.does_tab_exist(self.tab_id):
                self.close()
                return
            self._shortcuts()
            self._watch_space()
            self._pan()
            self._design_drag()
            self._locate()
            self._wheel()
            self.session.tick()
            if self.session.fields_rev != self._fields_shown:
                self._fields_shown = self.session.fields_rev
                self._fill_fields()
            now = time.monotonic()
            if self.session.export_id and now - self._export_polled >= EXPORT_POLL_S:
                self._export_polled = now
                st = self.session.export_state()
                key = st and (st["state"], tuple(i["state"] for i in st["items"]))
                if key != self._export_seen:
                    self._export_seen = key
                    self._shown = -1
            if self._message and now > self._message_until:
                self._message = ""
                self._shown = -1
            if self.session.revision != self._shown:
                self._shown = self.session.revision
                self._show()
            self._update_view()
        except Exception as e:  # never let a Slate tick callback raise every frame
            unreal.log_error(f"Stills Editor: {e}")
            self.close()

    def _fill_fields(self):
        self._filling = True
        try:
            item = self.session.item
            self.w["NameBox"].set_text(item.get("name", ""))
            self.w["TitleBox"].set_text(item.get("title", ""))
            team = self.w["TeamBox"]
            team.clear_options()
            for t in self.session.teams():
                team.add_option(t)
            team.set_selected_option(item.get("team", ""))
            self._show_fields()
        finally:
            self._filling = False

    def _show_fields(self):
        """Fill mode shows only the fields the template's unlocked layers use, named after those layers."""
        s = self.session
        shown, labels = s.fields(), s.field_labels()
        for field, box in (("name", "NameBox"), ("title", "TitleBox"), ("team", "TeamBox")):
            vis = unreal.SlateVisibility.VISIBLE if field in shown else unreal.SlateVisibility.COLLAPSED
            self.w[box].set_visibility(vis)
            self.w[f"{box}Label"].set_visibility(vis)
            self.w[f"{box}Label"].set_text(labels.get(field, field.capitalize()).upper())
        locked = [labels.get(f, f) for f in labels if f not in shown]
        self.w["FieldsNote"].set_text(f"Locked by the template: {', '.join(locked)}" if locked else "")

    def _fill_job_list(self):
        self._filling = True
        try:
            box = self.w["JobBox"]
            box.clear_selection()  # else re-selecting the same name after clear_options leaves the box blank
            box.clear_options()
            for name in self.session.job_files():
                box.add_option(name)
            box.set_selected_option(self.session.doc.path.stem)
        finally:
            self._filling = False

    def _show(self):
        st = self.session.state()
        design = st["mode"] == "design"
        if design:
            self.w["StyleText"].set_text(f"{st['templateFile']}{' (unsaved)' if st['templateUnsaved'] else ''}  \u00b7  {st['styleGuide']}")
        else:
            self.w["StyleText"].set_text(f"{st['jobName']}{' (unsaved)' if st['unsaved'] else ''}  \u00b7  {st['styleGuide']}")
        for mode, name in (("fill", "FillMode"), ("design", "DesignMode")):
            self.w[f"{name}Label"].set_color_and_opacity(unreal.SlateColor(B.ACCENT if st["mode"] == mode else B.TEXT))
        self.w["DesignMode"].set_is_enabled(st["canDesign"])
        vis = lambda on: unreal.SlateVisibility.VISIBLE if on else unreal.SlateVisibility.COLLAPSED
        self.w["SaveVersion"].set_visibility(vis(design))
        self.w["LayerTools"].set_visibility(vis(design))
        self.w["FileName"].set_hint_text("save template as\u2026" if design else "save as\u2026")
        for name in ("DupLayer", "DelLayer", "LayerUp", "LayerDown"):
            self.w[name].set_is_enabled(bool(st["selected"]))
        checks = st["checks"]
        lines = [f"{_SEVERITY.get(sev, sev)}: {msg}" for sev, msg in checks]
        if not any(sev in ("block", "flag") for sev, _ in checks) and st["status"] == "ready":
            lines.insert(0, "All checks passed")
        self.w["ChecksText"].set_text("\n".join(lines))

        self._filling = True
        try:
            self.w["Heading"].set_text(st["templateName"])
            for i in range(B.MAX_LAYERS):
                if i >= len(st["layers"]):
                    self.w[f"LayerBg_{i}"].set_visibility(unreal.SlateVisibility.COLLAPSED)
                    continue
                layer = st["layers"][i]
                present = layer in st["present"]
                self.w[f"LayerBg_{i}"].set_visibility(unreal.SlateVisibility.VISIBLE)
                self.w[f"LayerBg_{i}"].set_brush_color(B.SELECTED if layer == st["selected"] else B.ROW)
                self.w[f"LayerLabel_{i}"].set_text(st["layerNames"][layer])
                self.w[f"LayerLabel_{i}"].set_color_and_opacity(unreal.SlateColor(B.TEXT if present else B.LABEL))
                self.w[f"LayerEye_{i}"].set_is_enabled(present)
                self.w[f"LayerEye_{i}"].set_is_checked(layer not in st["hidden"])
        finally:
            self._filling = False
        rect = self.session.layer_rect(st["selected"]) if st["selected"] else None
        self.w["SelText"].set_text(
            f"{st['layerNames'][st['selected']]}: x {rect[0]:.0f}  y {rect[1]:.0f}  \u00b7  {rect[2]:.0f} \u00d7 {rect[3]:.0f} px" if rect else "")

        self._show_props(st)
        self._show_style(st)
        self._show_fields()  # mode and producer locks change which fields show
        done, undone = st["templateHistory"] if design else st["history"]
        hist = ["Opened " + (st["templateFile"] if design else st["openedAs"])] + done
        lines = [("> " if i == len(hist) - 1 else "   ") + label for i, label in enumerate(hist)][-HISTORY_LINES:]
        lines += [f"   ({label} - undone)" for label in undone[:3]]
        self.w["HistoryText"].set_text("\n".join(lines))
        self.w["UndoBtn"].set_is_enabled(bool(done))
        self.w["RedoBtn"].set_is_enabled(bool(undone))
        self.w["DeleteItem"].set_is_enabled(len(st["items"]) > 1)

        self._show_items(st)
        self._show_status(st)

    def _show_props(self, st):
        """Design mode's X / Y / W / H fields for the selection's owner."""
        s = self.session
        show = st["mode"] == "design" and bool(st["selected"])
        vis = unreal.SlateVisibility.VISIBLE if show else unreal.SlateVisibility.COLLAPSED
        self.w["PropRow"].set_visibility(vis)
        self.w["PropNote"].set_visibility(vis)
        if not show:
            return
        b = s.box(st["selected"])
        o = D.owner(s.template, st["selected"])
        self._filling = True
        try:
            for k, v in zip(B.PROPS, b):
                if not self.w[f"Prop{k}"].has_keyboard_focus():  # don't overwrite what someone is typing
                    self.w[f"Prop{k}"].set_text(f"{v:.0f}")
        finally:
            self._filling = False
        notes = []
        if o != st["selected"]:
            notes.append(f"Moves with {st['layerNames'][o]}; these fields edit {st['layerNames'][o]}.")
        if D.width_is_min(s.template, st["selected"]):
            notes.append("Width grows with the text: W sets the minimum.")
        self.w["PropNote"].set_text(" ".join(notes))

    def _show_style(self, st):
        """Design mode's Style section: the rows that apply to the selected layer, with the brand's choices."""
        s = self.session
        show = st["mode"] == "design" and bool(st["selected"])
        self.w["StyleBox"].set_visibility(unreal.SlateVisibility.VISIBLE if show else unreal.SlateVisibility.COLLAPSED)
        if not show:
            self._style_shown = None
            return
        key = (st["selected"], E._dump(s.template))
        if key == self._style_shown:
            return
        self._style_shown = key
        layer, style = st["selected"], s.style(st["selected"])
        if "color" in style:
            style["fill"] = style.pop("color")
        type_locked = "case" in style and not style["case"][0]
        if type_locked:  # the brand fixes size and case: show them, greyed out
            cur = style["case"][1]
            style["case"] = ([(cur.capitalize(), cur)], cur)
        self._filling = True
        try:
            rows = {"name": True, **{k: True for k in style}}
            if "text" in style:
                rows["fixed"] = style["text"][1] == "fixed"
            for k, label, cls, name in B.STYLE_ROWS:
                on = rows.get(k, False)
                self.w[f"StyleRow_{k}"].set_visibility(unreal.SlateVisibility.VISIBLE if on else unreal.SlateVisibility.COLLAPSED)
            self.w["StyleName"].set_text(s.layer_name(layer))
            self._style_choices = {}
            for k in ("fill", "font", "case", "align", "cornerRadius", "text"):
                if k not in style:
                    continue
                options, current = style[k]
                box = self.w[_STYLE_WIDGET[k]]
                box.clear_selection()
                box.clear_options()
                for label, _ in options:
                    box.add_option(label)
                self._style_choices[k] = options
                box.set_selected_option(next((l for l, v in options if v == current), ""))
            if "size" in style:
                self.w["StyleSize"].set_text(f"{style['size'][1]:g}")
                self.w["StyleSize"].set_is_enabled(not type_locked)
                self.w["StyleCase"].set_is_enabled(not type_locked)
            if rows.get("fixed"):
                self.w["StyleFixed"].set_text(s.template_layer(layer)["text"])
            self.w["StyleLocked"].set_is_checked(bool(style["producerLocked"][1]))
        finally:
            self._filling = False

    def _show_items(self, st):
        items, n = st["items"], min(len(st["items"]), B.MAX_ITEMS)
        for i in range(B.MAX_ITEMS):
            btn = self.w[f"ItemBtn_{i}"]
            if i >= n:
                btn.set_visibility(unreal.SlateVisibility.COLLAPSED)
                continue
            btn.set_visibility(unreal.SlateVisibility.VISIBLE)
            label = self.w[f"ItemLabel_{i}"]
            label.set_text(items[i].get("name") or items[i]["id"])
            label.set_color_and_opacity(unreal.SlateColor(B.ACCENT if i == st["index"] else B.TEXT))
        if len(items) > B.MAX_ITEMS:
            self._message = f"the strip shows the first {B.MAX_ITEMS} of {len(items)} items"
            self._message_until = time.monotonic() + MESSAGE_S

    def _show_status(self, st):
        lines = [self._message] if self._message else []
        exp = self.session.export_state()
        running = exp and exp["state"] == "running"
        show_folder = False
        if exp:
            items = exp["items"]
            done = sum(i["state"] == "done" for i in items)
            blocked = sum(i["state"] == "blocked" for i in items)
            if exp["state"] == "running":
                current = next((i for i in items if i["state"] not in ("done", "blocked", "queued")), None)
                lines.append(f"Exporting {done}/{len(items) - blocked}" + (f": {current['id']} {current['state']}" if current else ""))
            elif exp["state"] == "done":
                lines.append(f"Exported {done} still{'s' if done != 1 else ''}" + (f", {blocked} blocked" if blocked else ""))
                show_folder = True
            else:
                lines.append(f"Export {exp['state']}: {exp.get('error') or ''}")
                show_folder = os.path.isdir(exp["outputDir"])
        if not running:  # while exporting, the session only says it's paused for the render
            lines.append(st["status"])
        self.w["StatusText"].set_text("\n".join(lines))
        self.w["OpenFolder"].set_visibility(unreal.SlateVisibility.VISIBLE if show_folder else unreal.SlateVisibility.COLLAPSED)
        self.w["ExportBtn"].set_is_enabled(not running)

    def _update_view(self):
        """Pushes zoom, safe areas and selection into the canvas material and moves the layer hotspots."""
        s = self.session
        rects = {l: s.layer_rect(l) for l in s.layers()[::-1]}  # bottom to top, as Hot_0.. are stacked
        sel = rects.get(s.selected) if s.selected and s.selected not in s.hidden else None
        design = s.mode == "design"
        own = s.box(s.selected) if design and sel else None
        if own:  # Design mode draws the box the handles resize: the owner's (the plate, for its text)
            sel = own
        view = (s.zoom, s.center, s.show_safe, s.selected, tuple(sorted(s.hidden)), tuple(rects.items()), s.mode,
                s.guides, self._fit())
        if view == self._view:
            return
        self._view = view
        m = self.mat
        m.set_scalar_parameter_value("Zoom", float(s.zoom))
        m.set_vector_parameter_value("CenterPx", unreal.LinearColor(s.center[0], s.center[1], 0, 0))
        m.set_scalar_parameter_value("ShowSafe", 1.0 if s.show_safe else 0.0)
        safe = s.safe_rects()
        m.set_vector_parameter_value("TitleSafe", unreal.LinearColor(*safe["titleSafe"]))
        m.set_vector_parameter_value("ActionSafe", unreal.LinearColor(*safe["actionSafe"]))
        m.set_scalar_parameter_value("ShowSel", 1.0 if sel else 0.0)
        m.set_vector_parameter_value("Sel", unreal.LinearColor(*(sel or (0, 0, 0, 0))))
        m.set_scalar_parameter_value("ShowHandles", 1.0 if own else 0.0)
        gx, gy = s.guides
        m.set_vector_parameter_value("Guides", unreal.LinearColor(gx or 0.0, gy or 0.0, float(gx is not None), float(gy is not None)))
        fit = self._fit()
        size = HANDLE_SLATE / fit if fit > 0 else 0.0  # view units, so the handle is the same size on screen at any zoom
        for k, pt in enumerate(D.handle_points(own) if own and size else []):
            h = self.w[f"Handle_{k}"]
            h.set_visibility(unreal.SlateVisibility.VISIBLE)
            slot = h.get_editor_property("slot")
            x, y = s.canvas_to_view(*pt)
            slot.set_position(unreal.Vector2D(x - size / 2, y - size / 2))
            slot.set_size(unreal.Vector2D(size, size))
        if not (own and size):
            for k in range(len(B.HANDLES)):
                self.w[f"Handle_{k}"].set_visibility(unreal.SlateVisibility.COLLAPSED)
        self.w["ZoomText"].set_text("Fit" if s.zoom == 1 else f"{s.zoom}\u00d7 fit  \u00b7  drag to pan")
        hand = unreal.MouseCursor.GRAB_HAND if s.zoom > 1 else unreal.MouseCursor.DEFAULT
        self.w["CanvasButton"].set_cursor(hand)
        for i in range(len(rects), B.MAX_LAYERS):
            self.w[f"Hot_{i}"].set_visibility(unreal.SlateVisibility.COLLAPSED)
        for i, (layer, r) in enumerate(rects.items()):
            hot = self.w[f"Hot_{i}"]
            if r is None or layer in s.hidden:
                hot.set_visibility(unreal.SlateVisibility.COLLAPSED)
                continue
            hot.set_visibility(unreal.SlateVisibility.VISIBLE)
            hot.set_cursor(unreal.MouseCursor.CARDINAL_CROSS if design else unreal.MouseCursor.DEFAULT)
            slot = hot.get_editor_property("slot")
            x, y = s.canvas_to_view(r[0], r[1])
            slot.set_position(unreal.Vector2D(x, y))
            slot.set_size(unreal.Vector2D(r[2] * s.zoom, r[3] * s.zoom))

    def close(self):
        global _panel
        if self._tick_handle is not None:
            unreal.unregister_slate_post_tick_callback(self._tick_handle)
            self._tick_handle = None
        if _panel is self:
            _panel = None


def open_editor(job_path: str = DEFAULT_JOB, session: E.Session | None = None) -> Panel:
    """Opens (or reopens) the Stills Editor tab on a job file, or on a session that is already open."""
    global _panel
    if _panel is not None:
        _panel.close()
    _panel = Panel(job_path, session)
    return _panel


def open_from_menu(job_path: str = DEFAULT_JOB):
    """For the Tools menu: shows why the editor can't open instead of only logging it."""
    try:
        open_editor(job_path)
    except Exception as e:
        unreal.EditorDialog.show_message("Kuroko Stills", f"Couldn't open the Stills Editor:\n{e}", unreal.AppMsgType.OK)
