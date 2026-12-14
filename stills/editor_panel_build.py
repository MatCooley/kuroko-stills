"""Builds the Kuroko Stills Editor panel asset (EUW_KurokoStillsEditor). Re-runnable: deletes and recreates it.

Only layout and look live in the asset; all behaviour is in stills.editor_panel, so the widget needs no Blueprint graph.
Run inside the editor: import stills.editor_panel_build as b; b.build()
"""
import unreal

from . import design as D

FOLDER = "/Game/KurokoStills/Editor"
NAME = "EUW_KurokoStillsEditor"
PATH = f"{FOLDER}/{NAME}"
CANVAS_MATERIAL = f"{FOLDER}/M_StillsCanvas"

BG = unreal.LinearColor(0.010, 0.010, 0.011, 1)      # behind the canvas
SIDE = unreal.LinearColor(0.022, 0.022, 0.024, 1)    # properties column
LABEL = unreal.LinearColor(0.45, 0.45, 0.47, 1)
TEXT = unreal.LinearColor(0.85, 0.85, 0.86, 1)
ACCENT = unreal.LinearColor(0.25, 0.65, 1.0, 1)  # the open item in the items strip
W = None  # the widget editor subsystem; fetched in build()
# Item buttons, layer rows and layer hotspots are built into the asset as pools, because buttons made at runtime
# from Python don't keep their click bindings. stills.editor_panel maps them to the open job's items and the
# template's layers, and hides the unused ones.
MAX_ITEMS = 40
MAX_LAYERS = D.MAX_LAYERS  # layer rows list top to bottom; Hot_i covers the template's layer i (bottom to top)
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")  # Handle_k, as stills.design.HANDLES
PROPS = ("X", "Y", "W", "H")  # Design mode's number fields: Prop<k>
LAYER_TOOLS = (("AddText", "+ Text"), ("AddShape", "+ Shape"), ("AddImage", "+ Image"),
               ("DupLayer", "Duplicate"), ("DelLayer", "Delete"), ("LayerUp", "Up"), ("LayerDown", "Down"))
# Design mode's Style section: (row key, label, widget class, widget name). stills.editor_panel shows the rows that
# apply to the selected layer, with choices from the brand file only.
STYLE_ROWS = (("name", "Name", "EditableTextBox", "StyleName"), ("fill", "Colour", "ComboBoxString", "StyleFill"),
              ("font", "Type", "ComboBoxString", "StyleFont"), ("size", "Size px", "EditableTextBox", "StyleSize"),
              ("case", "Case", "ComboBoxString", "StyleCase"), ("align", "Align", "ComboBoxString", "StyleAlign"),
              ("cornerRadius", "Corners", "ComboBoxString", "StyleRadius"), ("text", "Shows", "ComboBoxString", "StyleShows"),
              ("fixed", "Text", "EditableTextBox", "StyleFixed"), ("producerLocked", "Producers", "CheckBox", "StyleLocked"))
STYLE_TEXT_FIELDS = tuple(r[3] for r in STYLE_ROWS if r[2] == "EditableTextBox")
PROBE_PX = 100000  # length of the hidden probe content (see CanvasProbeH below)
GRID = (16, 9)     # hover cells over the view (columns, rows); see CanvasGrid below
WHEEL_MULTIPLIER = 0.02
WHEEL_NOTCH = 0.64  # WheelCatcher's scroll per wheel notch at WHEEL_MULTIPLIER (measured)
WHEEL_PAD = 50     # slack above and below the canvas inside WheelCatcher, so it can scroll both ways
VARIABLES = ("Canvas", "CanvasButton", "Hotspots", "CanvasProbeH", "CanvasProbeV", "WheelCatcher", "WheelContent",
             *(f"GridCol_{i}" for i in range(GRID[0])),
             *(f"GridCell_{i}_{j}" for i in range(GRID[0]) for j in range(GRID[1])), "StyleText", "NameBox", "TitleBox", "TeamBox", "NameBoxLabel", "TitleBoxLabel", "TeamBoxLabel", "FieldsNote", "ChecksText", "StatusText", "Heading",
             "FillMode", "DesignMode", "FillModeLabel", "DesignModeLabel", "PropRow", "PropNote",
             *(f"Prop{k}" for k in PROPS), *(f"Handle_{k}" for k in range(len(HANDLES))),
             "SaveVersion", "LayerTools", "StyleBox", *(t[0] for t in LAYER_TOOLS),
             *(r[3] for r in STYLE_ROWS), *(f"StyleRow_{r[0]}" for r in STYLE_ROWS),
             "ZoomFit", "ZoomOut", "ZoomIn", "ZoomText", "SafeToggle", "SelText",
             "JobBox", "FileName", "SaveBtn", "UndoBtn", "RedoBtn", "ExportBtn", "ItemsList", "AddItem", "DeleteItem",
             "HistoryText", "OpenFolder") + tuple(
    f"{kind}_{i}" for i in range(MAX_ITEMS) for kind in ("ItemBtn", "ItemLabel")) + tuple(
    f"{kind}_{i}" for i in range(MAX_LAYERS) for kind in ("LayerEye", "LayerBtn", "LayerBg", "LayerLabel", "Hot"))
TOOLTIPS = {  # shortcuts are handled in stills.editor_panel (SHORTCUTS)
    "SaveBtn": "Save (Ctrl+S). Type a name first to save a copy.", "UndoBtn": "Undo (Ctrl+Z)",
    "RedoBtn": "Redo (Ctrl+Shift+Z or Ctrl+Y)", "ZoomFit": "Fit the canvas (Ctrl+0)", "ZoomIn": "Zoom in (Ctrl+=)",
    "ZoomOut": "Zoom out (Ctrl+-)", "SafeToggle": "Title-safe and action-safe lines (Ctrl+;)",
    "ItemsList": "Previous / next item: Page Up / Page Down", "CanvasButton": "Click a layer to select it; Esc clears. Wheel zooms. Zoomed in: drag, Space+drag or middle-drag to pan",
    "ExportBtn": "Saves the job, then renders a PNG and a layered PSD for every item",
    "FillMode": "Fill mode: type the data; the design stays locked",
    "SaveVersion": "Keeps the saved template as a numbered version in templates/versions, then saves this as the next version",
    "AddText": "Add a text layer above the selected layer", "AddShape": "Add a shape above the selected layer",
    "AddImage": "Add an image (the team logo) above the selected layer",
    "DupLayer": "Duplicate the selected layer", "DelLayer": "Delete the selected layer",
    "LayerUp": "Move the selected layer up (drawn in front)", "LayerDown": "Move the selected layer down (drawn behind)",
    "StyleLocked": "Producers can't change this layer in Fill mode",
    "DesignMode": "Design mode: drag layers to move them, drag the handles to resize, arrow keys nudge (Shift: 10 px). "
                  "Snaps to safe areas, the centre and other layers; hold Ctrl to place freely",
}
SELECTED = unreal.LinearColor(0.02, 0.12, 0.22, 1)
ROW = unreal.LinearColor(0.022, 0.022, 0.024, 1)


def _brush(color=None):
    b = unreal.SlateBrush()
    if color is None:
        b.set_editor_property("draw_as", unreal.SlateBrushDrawType.NO_DRAW_TYPE)
    else:
        b.set_editor_property("draw_as", unreal.SlateBrushDrawType.BOX)
        b.set_editor_property("tint_color", unreal.SlateColor(color))
    return b


def _button_style(normal=None, hovered=None, pressed=None, pad=0):
    st = unreal.ButtonStyle()
    for k, c in (("normal", normal), ("hovered", hovered), ("pressed", pressed), ("disabled", normal)):
        st.set_editor_property(k, _brush(c))
    st.set_editor_property("normal_padding", unreal.Margin(pad, pad, pad, pad))
    st.set_editor_property("pressed_padding", unreal.Margin(pad, pad, pad, pad))
    return st


def build():
    global W
    W = unreal.get_editor_subsystem(unreal.WidgetBlueprintEditorSubsystem)
    if unreal.EditorAssetLibrary.does_asset_exist(PATH):
        # Close the tab first (stills.editor_panel). A closed tab's widget lingers until GC, and deleting the
        # asset while it's loaded makes the editor warn that it couldn't unload the package.
        unreal.SystemLibrary.collect_garbage()
        unreal.EditorAssetLibrary.delete_asset(PATH)
    f = unreal.EditorUtilityWidgetBlueprintFactory()
    f.set_editor_property("parent_class", unreal.EditorUtilityWidget)
    bp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(NAME, FOLDER, unreal.EditorUtilityWidgetBlueprint, f)
    made = {}

    def add(cls, name, parent=None):
        info = W.create_and_add_widget(bp, cls, name, made[parent] if parent else None)
        w = info.get_editor_property("widget")
        if w is None:
            raise RuntimeError(f"couldn't add {name}")
        made[name] = w
        return w, info.get_editor_property("slot")

    def text(name, parent, s, size=10, color=TEXT, pad=(0, 0, 0, 0)):
        t, slot = add(unreal.TextBlock, name, parent)
        t.set_text(s)
        font = t.get_editor_property("font")
        font.set_editor_property("size", size)
        t.set_font(font)
        t.set_color_and_opacity(unreal.SlateColor(color))
        if hasattr(slot, "set_padding"):
            slot.set_padding(unreal.Margin(*pad))
        return t, slot

    def fill(slot):
        slot.set_size(unreal.SlateChildSize(1.0, unreal.SlateSizeRule.FILL))

    def middle(slot):
        slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_CENTER)

    def tool_button(name, label, parent="ToolRow"):
        b, slot = add(unreal.Button, name, parent)
        b.set_style(_button_style(unreal.LinearColor(0.05, 0.05, 0.055, 1), unreal.LinearColor(0.08, 0.08, 0.09, 1),
                                  unreal.LinearColor(0.03, 0.03, 0.035, 1), pad=2))
        slot.set_padding(unreal.Margin(0, 0, 4, 0))
        middle(slot)
        _, tslot = text(f"{name}Label", name, label, size=10)
        tslot.set_padding(unreal.Margin(8, 1, 8, 1))

    bg, _ = add(unreal.Border, "Background")
    bg.set_brush_color(BG)
    bg.set_padding(unreal.Margin(0, 0, 0, 0))
    add(unreal.HorizontalBox, "Columns", "Background")

    _, slot = add(unreal.VerticalBox, "LeftStack", "Columns")
    fill(slot)
    bar, _ = add(unreal.Border, "Toolbar", "LeftStack")
    bar.set_brush_color(SIDE)
    bar.set_padding(unreal.Margin(10, 6, 10, 6))
    bar.set_clipping(unreal.WidgetClipping.CLIP_TO_BOUNDS)  # a narrow tab cuts the toolbar off, not over the side
    add(unreal.HorizontalBox, "ToolRow", "Toolbar")
    tool_button("FillMode", "Fill")
    tool_button("DesignMode", "Design")
    _, slot = add(unreal.Spacer, "ToolGap0", "ToolRow")
    slot.set_padding(unreal.Margin(8, 0, 0, 0))
    job, slot = add(unreal.ComboBoxString, "JobBox", "ToolRow")
    font = job.get_editor_property("font")
    font.set_editor_property("size", 9)
    job.set_editor_property("font", font)
    slot.set_padding(unreal.Margin(0, 0, 6, 0))
    middle(slot)
    name, slot = add(unreal.EditableTextBox, "FileName", "ToolRow")
    name.set_hint_text("save as\u2026")
    slot.set_padding(unreal.Margin(0, 0, 4, 0))
    middle(slot)
    tool_button("SaveBtn", "Save")
    tool_button("SaveVersion", "New version")
    _, slot = add(unreal.Spacer, "ToolGap1", "ToolRow")
    slot.set_padding(unreal.Margin(8, 0, 0, 0))
    tool_button("UndoBtn", "Undo")
    tool_button("RedoBtn", "Redo")
    _, slot = add(unreal.Spacer, "ToolGap2", "ToolRow")
    slot.set_padding(unreal.Margin(8, 0, 0, 0))
    tool_button("ZoomFit", "Fit")
    tool_button("ZoomOut", "−")
    tool_button("ZoomIn", "+")
    _, slot = text("ZoomText", "ToolRow", "", size=9, color=LABEL, pad=(6, 0, 0, 0))
    middle(slot)
    _, slot = add(unreal.Spacer, "ToolGap", "ToolRow")
    fill(slot)
    safe, slot = add(unreal.CheckBox, "SafeToggle", "ToolRow")
    safe.set_is_checked(True)
    middle(slot)
    _, slot = text("SafeLabel", "ToolRow", "Safe areas", size=9, color=LABEL, pad=(4, 0, 0, 0))
    middle(slot)

    area, slot = add(unreal.Border, "CanvasArea", "LeftStack")
    fill(slot)
    area.set_brush_color(BG)
    area.set_padding(unreal.Margin(16, 16, 16, 16))
    area.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    area.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    add(unreal.Overlay, "CanvasAreaStack", "CanvasArea")
    # Python can't read a widget's on-screen size (FGeometry has no reflected fields), and panning needs it.
    # So two invisible scroll boxes fill the canvas area, each holding PROBE_PX of content: how far each can
    # scroll (get_scroll_offset_of_end) gives the area's width and height in Slate units.
    for name, orient, w, h in (("CanvasProbeH", unreal.Orientation.ORIENT_HORIZONTAL, PROBE_PX, 1),
                               ("CanvasProbeV", unreal.Orientation.ORIENT_VERTICAL, 1, PROBE_PX)):
        probe, slot = add(unreal.ScrollBox, name, "CanvasAreaStack")
        probe.set_orientation(orient)
        probe.set_scroll_bar_visibility(unreal.SlateVisibility.COLLAPSED)
        probe.set_visibility(unreal.SlateVisibility.HIT_TEST_INVISIBLE)
        slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
        slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
        content, _ = add(unreal.SizeBox, name + "Content", name)
        content.set_width_override(w)
        content.set_height_override(h)
    # Python can't receive mouse-wheel events either. The canvas sits inside this scroll box, so a wheel turn
    # over it scrolls the box by a fraction of a pixel; the panel reads that as a zoom step and scrolls back.
    wheel, slot = add(unreal.ScrollBox, "WheelCatcher", "CanvasAreaStack")
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    wheel.set_scroll_bar_visibility(unreal.SlateVisibility.COLLAPSED)
    wheel.set_consume_mouse_wheel(unreal.ConsumeMouseWheel.ALWAYS)
    wheel.set_wheel_scroll_multiplier(WHEEL_MULTIPLIER)
    wheel.set_animate_wheel_scrolling(False)
    wheel.set_allow_overscroll(False)
    content, slot = add(unreal.SizeBox, "WheelContent", "WheelCatcher")
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    content.set_height_override(800 + 2 * WHEEL_PAD)  # the panel sets it to the area's height + 2 * WHEEL_PAD
    scale, slot = add(unreal.ScaleBox, "CanvasScale", "WheelContent")
    slot.set_padding(unreal.Margin(0, WHEEL_PAD, 0, WHEEL_PAD))
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_CENTER)
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_CENTER)
    scale.set_stretch(unreal.Stretch.SCALE_TO_FIT)
    size, _ = add(unreal.SizeBox, "CanvasSize", "CanvasScale")
    size.set_width_override(1920)
    size.set_height_override(1080)
    stack, _ = add(unreal.Overlay, "CanvasStack", "CanvasSize")
    stack.set_clipping(unreal.WidgetClipping.CLIP_TO_BOUNDS)  # zoomed-in hotspots mustn't catch clicks outside
    cb, slot = add(unreal.Button, "CanvasButton", "CanvasStack")
    cb.set_style(_button_style())  # invisible: a click on empty canvas clears the selection
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    inner, slot = add(unreal.Overlay, "CanvasButtonStack", "CanvasButton")
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)  # a button centres its content by default
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    slot.set_padding(unreal.Margin(0, 0, 0, 0))
    canvas, slot = add(unreal.Image, "Canvas", "CanvasButtonStack")
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    # Wheel zoom follows the cursor, so the panel needs to know where the canvas is on screen; Python can't read
    # that. These invisible cells say which part of the view the cursor is over (is_hovered), and the panel
    # narrows the canvas's screen position down from many such samples. Clicks on them reach CanvasButton.
    grid, slot = add(unreal.HorizontalBox, "CanvasGrid", "CanvasButtonStack")
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    clear = unreal.LinearColor(0, 0, 0, 0)
    share = unreal.SlateChildSize()
    share.set_editor_property("value", 1.0)
    share.set_editor_property("size_rule", unreal.SlateSizeRule.FILL)
    for i in range(GRID[0]):
        col, slot = add(unreal.Border, f"GridCol_{i}", "CanvasGrid")
        col.set_brush_color(clear)
        col.set_padding(unreal.Margin(0, 0, 0, 0))
        slot.set_editor_property("size", share)
        slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
        add(unreal.VerticalBox, f"GridRows_{i}", f"GridCol_{i}")
        for j in range(GRID[1]):
            cell, slot = add(unreal.Border, f"GridCell_{i}_{j}", f"GridRows_{i}")
            cell.set_brush_color(clear)
            slot.set_editor_property("size", share)
    # One invisible button per layer, placed over it in canvas pixels (stills.editor_panel moves them with zoom).
    # Python can't read a widget's screen geometry, so clicks are hit-tested by Slate instead. Later children sit
    # on top, which matches the template's bottom-to-top layer order.
    hot, slot = add(unreal.CanvasPanel, "Hotspots", "CanvasStack")
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_FILL)
    slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_FILL)
    for i in range(MAX_LAYERS):
        b, _ = add(unreal.Button, f"Hot_{i}", "Hotspots")
        b.set_style(_button_style(None, unreal.LinearColor(1, 1, 1, 0.05), unreal.LinearColor(1, 1, 1, 0.08)))
    # Design mode's resize handles, over the hotspots. The canvas shader draws them; these only catch the press.
    cursors = {"n": "RESIZE_UP_DOWN", "s": "RESIZE_UP_DOWN", "e": "RESIZE_LEFT_RIGHT", "w": "RESIZE_LEFT_RIGHT",
               "nw": "RESIZE_SOUTH_EAST", "se": "RESIZE_SOUTH_EAST", "ne": "RESIZE_SOUTH_WEST", "sw": "RESIZE_SOUTH_WEST"}
    for k, h in enumerate(HANDLES):
        b, _ = add(unreal.Button, f"Handle_{k}", "Hotspots")
        b.set_style(_button_style())
        b.set_cursor(getattr(unreal.MouseCursor, cursors[h]))
        b.set_visibility(unreal.SlateVisibility.COLLAPSED)
    canvas.set_brush_from_material(unreal.load_asset(CANVAS_MATERIAL))

    items, _ = add(unreal.Border, "ItemsBar", "LeftStack")
    items.set_brush_color(SIDE)
    items.set_padding(unreal.Margin(10, 6, 10, 6))
    add(unreal.HorizontalBox, "ItemsRow", "ItemsBar")
    _, slot = text("ItemsLabel", "ItemsRow", "ITEMS", size=8, color=LABEL, pad=(0, 0, 10, 0))
    middle(slot)
    scroll, slot = add(unreal.ScrollBox, "ItemsScroll", "ItemsRow")
    scroll.set_orientation(unreal.Orientation.ORIENT_HORIZONTAL)
    fill(slot)
    add(unreal.HorizontalBox, "ItemsList", "ItemsScroll")
    for i in range(MAX_ITEMS):  # stills.editor_panel labels them and hides the unused ones
        b, slot = add(unreal.Button, f"ItemBtn_{i}", "ItemsList")
        b.set_style(_button_style(unreal.LinearColor(0.05, 0.05, 0.055, 1), unreal.LinearColor(0.08, 0.08, 0.09, 1),
                                  unreal.LinearColor(0.03, 0.03, 0.035, 1), pad=2))
        slot.set_padding(unreal.Margin(0, 0, 4, 0))
        _, tslot = text(f"ItemLabel_{i}", f"ItemBtn_{i}", "", size=9)
        tslot.set_padding(unreal.Margin(10, 1, 10, 1))
    _, slot = add(unreal.Spacer, "ItemsGap", "ItemsRow")
    slot.set_padding(unreal.Margin(8, 0, 0, 0))
    tool_button("AddItem", "+ Item", "ItemsRow")
    tool_button("DeleteItem", "Delete", "ItemsRow")

    side, _ = add(unreal.SizeBox, "SideSize", "Columns")
    side.set_width_override(340)
    sb, _ = add(unreal.Border, "SideBorder", "SideSize")
    sb.set_brush_color(SIDE)
    sb.set_padding(unreal.Margin(16, 14, 16, 14))
    # Everything but Export scrolls, so Design mode's longer Style section fits a short tab.
    add(unreal.VerticalBox, "SideOuter", "SideBorder")
    scroll, slot = add(unreal.ScrollBox, "SideScroll", "SideOuter")
    fill(slot)
    add(unreal.VerticalBox, "SideStack", "SideScroll")

    text("Heading", "SideStack", "Lower third", size=14)
    text("StyleText", "SideStack", "", size=9, color=LABEL, pad=(0, 2, 0, 14))
    for label, box in (("Name", "NameBox"), ("Title", "TitleBox")):
        text(f"{box}Label", "SideStack", label.upper(), size=8, color=LABEL, pad=(0, 6, 0, 3))
        add(unreal.EditableTextBox, box, "SideStack")
    text("TeamBoxLabel", "SideStack", "TEAM", size=8, color=LABEL, pad=(0, 6, 0, 3))
    team, _ = add(unreal.ComboBoxString, "TeamBox", "SideStack")
    font = team.get_editor_property("font")
    font.set_editor_property("size", 10)
    team.set_editor_property("font", font)
    note, _ = text("FieldsNote", "SideStack", "", size=9, color=LABEL, pad=(0, 6, 0, 0))
    note.set_auto_wrap_text(True)

    text("LayersLabel", "SideStack", "LAYERS", size=8, color=LABEL, pad=(0, 22, 0, 4))
    for i in range(MAX_LAYERS):
        rowbg, _ = add(unreal.Border, f"LayerBg_{i}", "SideStack")
        rowbg.set_brush_color(ROW)
        rowbg.set_padding(unreal.Margin(6, 2, 4, 2))
        add(unreal.HorizontalBox, f"LayerRow_{i}", f"LayerBg_{i}")
        eye, slot = add(unreal.CheckBox, f"LayerEye_{i}", f"LayerRow_{i}")
        eye.set_is_checked(True)
        middle(slot)
        btn, slot = add(unreal.Button, f"LayerBtn_{i}", f"LayerRow_{i}")
        btn.set_style(_button_style(None, unreal.LinearColor(1, 1, 1, 0.04), unreal.LinearColor(1, 1, 1, 0.08)))
        fill(slot)
        _, tslot = text(f"LayerLabel_{i}", f"LayerBtn_{i}", "", size=10)
        tslot.set_padding(unreal.Margin(6, 3, 6, 3))
        tslot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_LEFT)
    tools, slot = add(unreal.VerticalBox, "LayerTools", "SideStack")
    slot.set_padding(unreal.Margin(0, 6, 0, 0))
    for r, names in enumerate((LAYER_TOOLS[:3], LAYER_TOOLS[3:])):
        _, rslot = add(unreal.HorizontalBox, f"LayerToolRow{r}", "LayerTools")
        rslot.set_padding(unreal.Margin(0, 0, 0, 4))
        for name, label in names:
            tool_button(name, label, f"LayerToolRow{r}")
    text("SelText", "SideStack", "", size=9, color=LABEL, pad=(0, 6, 0, 0))
    row, slot = add(unreal.HorizontalBox, "PropRow", "SideStack")
    slot.set_padding(unreal.Margin(0, 6, 0, 0))
    for k in PROPS:
        _, lslot = text(f"Prop{k}Label", "PropRow", k, size=8, color=LABEL, pad=(0 if k == "X" else 8, 0, 4, 0))
        middle(lslot)
        box, bslot = add(unreal.EditableTextBox, f"Prop{k}", "PropRow")
        fill(bslot)
    note, _ = text("PropNote", "SideStack", "", size=9, color=LABEL, pad=(0, 4, 0, 0))
    note.set_auto_wrap_text(True)

    _, slot = add(unreal.VerticalBox, "StyleBox", "SideStack")
    text("StyleLabel", "StyleBox", "STYLE", size=8, color=LABEL, pad=(0, 18, 0, 4))
    for key, label, cls, name in STYLE_ROWS:
        _, rslot = add(unreal.HorizontalBox, f"StyleRow_{key}", "StyleBox")
        rslot.set_padding(unreal.Margin(0, 0, 0, 4))
        size, sslot = add(unreal.SizeBox, f"StyleLabelBox_{key}", f"StyleRow_{key}")
        size.set_width_override(70)
        middle(sslot)
        text(f"StyleLabel_{key}", f"StyleLabelBox_{key}", label, size=9, color=LABEL)
        w, wslot = add(getattr(unreal, cls), name, f"StyleRow_{key}")
        if cls == "ComboBoxString":
            f = w.get_editor_property("font")
            f.set_editor_property("size", 9)
            w.set_editor_property("font", f)
        if cls == "CheckBox":
            middle(wslot)
            _, tslot = text(f"{name}Text", f"StyleRow_{key}", "Locked in Fill mode", size=9, pad=(6, 0, 0, 0))
            middle(tslot)
        else:
            fill(wslot)

    text("ChecksLabel", "SideStack", "CHECKS", size=8, color=LABEL, pad=(0, 22, 0, 4))
    checks, _ = text("ChecksText", "SideStack", "", size=10)
    checks.set_auto_wrap_text(True)
    text("HistoryLabel", "SideStack", "HISTORY", size=8, color=LABEL, pad=(0, 22, 0, 4))
    hist, _ = text("HistoryText", "SideStack", "", size=9)
    hist.set_auto_wrap_text(True)
    ex, slot = add(unreal.Button, "ExportBtn", "SideOuter")
    ex.set_style(_button_style(unreal.LinearColor(0.02, 0.16, 0.36, 1), unreal.LinearColor(0.03, 0.22, 0.48, 1),
                               unreal.LinearColor(0.015, 0.12, 0.28, 1), pad=4))
    slot.set_padding(unreal.Margin(0, 12, 0, 8))
    _, tslot = text("ExportLabel", "ExportBtn", "Save & export", size=11)
    tslot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_CENTER)
    status, _ = text("StatusText", "SideOuter", "", size=9, color=LABEL)
    status.set_auto_wrap_text(True)
    b, slot = add(unreal.Button, "OpenFolder", "SideOuter")
    b.set_style(_button_style(unreal.LinearColor(0.05, 0.05, 0.055, 1), unreal.LinearColor(0.08, 0.08, 0.09, 1),
                              unreal.LinearColor(0.03, 0.03, 0.035, 1), pad=2))
    slot.set_padding(unreal.Margin(0, 6, 0, 0))
    slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_LEFT)
    _, tslot = text("OpenFolderLabel", "OpenFolder", "Open output folder", size=9)
    tslot.set_padding(unreal.Margin(8, 1, 8, 1))

    for n, tip in TOOLTIPS.items():
        made[n].set_tool_tip_text(tip)
    for n in VARIABLES:
        W.toggle_widget_as_variable(bp, made[n], True)
    if not W.compile_widget_blueprint(bp):
        raise RuntimeError("panel didn't compile")
    if not unreal.EditorAssetLibrary.save_asset(PATH, False):
        raise RuntimeError("panel didn't save")
    return PATH

_CANVAS_VIEW_UV = """// Canvas UV under this point of the view: Zoom is relative to fit, CenterPx the canvas pixel at the view's middle.
return CenterPx.xy / float2(1920.0, 1080.0) + (UV - 0.5) / Zoom;"""

_CANVAS_SHADE = """// The preview texture holds the final colours sRGB-encoded once more than a normal texture, and its alpha is
// inverted (scene capture). Decode once and flip alpha, then show it over a checkerboard like an image editor.
float3 c = S.rgb;
float3 lin = (c <= 0.04045) ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4);
float a = 1.0 - S.a;
float2 cell = floor(UV * float2(Cells * 16.0 / 9.0, Cells));
float k = fmod(cell.x + cell.y, 2.0);
float3 col = lerp(pow(lerp(float3(0.30, 0.30, 0.30), float3(0.45, 0.45, 0.45), k), 2.2), lin, a);

// Overlays in canvas pixels. px is one screen pixel measured in canvas pixels, so lines stay 1-2 px wide.
float2 P = VUV * float2(1920.0, 1080.0);
float px = max(max(abs(ddx(P.x)), abs(ddy(P.y))), 0.001);
float h = px * 0.5;
float4 R; float2 lo; float2 hi; float m;
R = ActionSafe; lo = R.xy; hi = R.xy + R.zw;
m = (all(P >= lo - h) && all(P <= hi + h) && !(all(P >= lo + h) && all(P <= hi - h))) ? ShowSafe : 0.0;
col = lerp(col, float3(0.20, 0.45, 1.0), m * 0.6);
R = TitleSafe; lo = R.xy; hi = R.xy + R.zw;
m = (all(P >= lo - h) && all(P <= hi + h) && !(all(P >= lo + h) && all(P <= hi - h))) ? ShowSafe : 0.0;
col = lerp(col, float3(1.0, 0.50, 0.05), m * 0.75);

h = px;  // selection: 2 px outline and corner handles
R = Sel; lo = R.xy; hi = R.xy + R.zw;
m = (all(P >= lo - h) && all(P <= hi + h) && !(all(P >= lo + h) && all(P <= hi - h))) ? ShowSel : 0.0;
float hs = px * 4.0;
float2 dc = min(abs(P - lo), abs(P - hi));
m = max(m, (dc.x <= hs && dc.y <= hs) ? ShowSel : 0.0);
// Design mode: handles at the edge midpoints too, as boxes with a dark core so they read on any colour.
float2 mid = (lo + hi) * 0.5;
float2 dm = abs(P - mid);
float onEdgeMid = ((dm.x <= hs && dc.y <= hs) || (dm.y <= hs && dc.x <= hs)) ? 1.0 : 0.0;
float hb = max(m, onEdgeMid * ShowHandles * ShowSel);
float core = ((dc.x <= hs - 2.0 * px || dm.x <= hs - 2.0 * px) && (dc.y <= hs - 2.0 * px || dm.y <= hs - 2.0 * px)) ? ShowHandles : 0.0;
col = lerp(col, float3(0.05, 0.75, 1.0), hb);
col = lerp(col, float3(1.0, 1.0, 1.0), hb * core * ShowSel);
// Snap guides: Guides.xy are canvas lines, Guides.zw say whether each is shown.
m = max(abs(P.x - Guides.x) <= px * 0.5 ? Guides.z : 0.0, abs(P.y - Guides.y) <= px * 0.5 ? Guides.w : 0.0);
col = lerp(col, float3(1.0, 0.15, 0.75), m);
m = 0.0;
col = lerp(col, float3(0.05, 0.75, 1.0), m);
return col;"""


def build_material():
    """Builds M_StillsCanvas (UI material): the preview texture, zoomed, with safe areas and the selection drawn on."""
    mel = unreal.MaterialEditingLibrary
    if unreal.EditorAssetLibrary.does_asset_exist(CANVAS_MATERIAL):
        unreal.EditorAssetLibrary.delete_asset(CANVAS_MATERIAL)
    m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(CANVAS_MATERIAL.rsplit("/", 1)[1], FOLDER, unreal.Material, unreal.MaterialFactoryNew())
    m.set_editor_property("material_domain", unreal.MaterialDomain.MD_UI)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    x = [-1600]

    def node(cls, y, **props):
        e = mel.create_material_expression(m, cls, x[0], y)
        for k, v in props.items():
            e.set_editor_property(k, v)
        return e

    def scalar(name, value, y):
        return node(unreal.MaterialExpressionScalarParameter, y, parameter_name=name, default_value=value)

    def vector(name, value, y):
        return node(unreal.MaterialExpressionVectorParameter, y, parameter_name=name, default_value=unreal.LinearColor(*value))

    def custom(code, out_type, names, y):
        e = node(unreal.MaterialExpressionCustom, y, code=code, output_type=out_type)
        ins = []
        for n in names:
            ci = unreal.CustomInput()
            ci.set_editor_property("input_name", n)
            ins.append(ci)
        e.set_editor_property("inputs", ins)
        return e

    def link(src, out, dst, inp):
        if not mel.connect_material_expressions(src, out, dst, inp):
            raise RuntimeError(f"couldn't connect {out!r} to {inp!r}")

    uv = node(unreal.MaterialExpressionTextureCoordinate, 0)
    zoom = scalar("Zoom", 1.0, 120)
    center = vector("CenterPx", (960, 540, 0, 0), 240)
    params = {
        "Cells": scalar("CheckerCells", 60.0, 400),
        "ShowSafe": scalar("ShowSafe", 1.0, 480),
        "TitleSafe": vector("TitleSafe", (96, 54, 1728, 972), 560),
        "ActionSafe": vector("ActionSafe", (67.2, 37.8, 1785.6, 1004.4), 720),
        "ShowSel": scalar("ShowSel", 0.0, 880),
        "Sel": vector("Sel", (0, 0, 0, 0), 960),
        "ShowHandles": scalar("ShowHandles", 0.0, 1120),
        "Guides": vector("Guides", (0, 0, 0, 0), 1200),
    }
    x[0] = -1200
    view_uv = custom(_CANVAS_VIEW_UV, unreal.CustomMaterialOutputType.CMOT_FLOAT2, ["UV", "CenterPx", "Zoom"], 0)
    link(uv, "", view_uv, "UV")
    link(center, "RGBA", view_uv, "CenterPx")
    link(zoom, "", view_uv, "Zoom")
    x[0] = -900
    tex = node(unreal.MaterialExpressionTextureSampleParameter2D, 0, parameter_name="Preview",
               texture=unreal.load_asset(f"{FOLDER}/RT_StillsPreview"))
    link(view_uv, "", tex, "UVs")
    x[0] = -400
    shade = custom(_CANVAS_SHADE, unreal.CustomMaterialOutputType.CMOT_FLOAT3, ["S", "UV", "VUV", *params], 0)
    link(tex, "RGBA", shade, "S")
    link(uv, "", shade, "UV")
    link(view_uv, "", shade, "VUV")
    for n, e in params.items():
        link(e, "RGBA" if isinstance(e, unreal.MaterialExpressionVectorParameter) else "", shade, n)
    if not mel.connect_material_property(shade, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError("couldn't connect the canvas output")
    mel.recompile_material(m)
    if not unreal.EditorAssetLibrary.save_asset(CANVAS_MATERIAL, False):
        raise RuntimeError("canvas material didn't save")
    return CANVAS_MATERIAL
