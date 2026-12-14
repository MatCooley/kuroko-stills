# Stills Editor: Design mode plan

Draft for Mat, 2026-12-11.

**Status:** step 1 is done (2026-12-11). Renders run from `templates/lower_third.template.json` through `stills/ue_scene.py` (config `"renderer": "scene"`), pixel-identical to the Blueprint. **Step 2 is done (2026-12-11):** the editor panel fills through the same scene; its layer rows, eye toggles, canvas hotspots and font checks come from the template (pools of 16 rows and hotspots in the panel asset). `BP_LowerThird` is now unused unless `"renderer": "blueprint"` is set. **Step 3 is done (2026-12-11):** a Fill / Design switch; in Design mode, drag a layer to move it (Shift: one axis), eight handles resize (Shift on a corner keeps proportions), arrow keys nudge (Shift: 10 px), X / Y / W / H fields; snapping to safe areas, the canvas edges and centre, and other layers (Ctrl places freely), with guides drawn in the canvas shader. Text lines and the accent move with their plate. A grow-with-text plate's W is its minimum width. The template has its own undo history and Save; Export saves it first. Edit maths in `stills/design.py`. **Step 4 is done (2026-12-11):** add text, shape and image layers; delete (a shape takes its accent and text lines, after a confirm), duplicate, reorder, rename; a Style section offering only brand values (colour tokens or the team colour, type tokens, corner-radius tokens; size and case only where the type token isn't locked; alignment and fixed or bound text for standalone text); "Locked in Fill mode" per layer (stored, enforced in step 5); Save as a new template (the open job then uses it) and New version (old copy kept in `templates/versions/`). New text layers stand alone in their own box and fit it like the name does. **Step 5 is done (2026-12-11):** a layer marked "Locked in Fill mode" takes its data field away from producers. The editor's Fill mode and the producer page show only the fields unlocked layers use (labelled with the layer's name; Team only if an unlocked layer shows a team logo or colour). The session refuses edits to locked fields; the page server ignores them and uses the sample job's value; new items copy locked values from the open item.

## Goal

Keep today's editor as **Fill mode**: producers fill in data and the brand stays locked. Add **Design mode**: designers edit the template itself, with the basics of a layer-based image editor. A switch in the toolbar moves between the two. We copy the workflow, not the look, of Photoshop and similar apps.

## Why the engine has to change first

The lower-third is a calculation today. `layout.compute` works out the logo, plate, accent and the two text lines from about ten `layout.lowerThird.*` tokens. `BP_LowerThird` has exactly those five parts. There is no list of layers to move, add or delete. So step 1 turns the template into a **layer document** and makes Unreal build the scene from it.

## The layer document (`templates/<name>.template.json`)

- **Header:** `schema: "kuroko.template/0"`, canvas size (1920 × 1080), and a pointer to the brand token file.
- **`layers`:** listed bottom to top, which is also the PSD order. Each layer has:
  - `id`, `name`, `type` (`shape`, `image` or `text`), `visible`;
  - `rect` (x, y, w, h in px at 1080);
  - `producerLocked`: whether producers can edit it in Fill mode.
- **Style** points at tokens rather than holding raw values. For example: `fill: "color.surface"` or `"team.primary"`, `font: "type.name"`, `cornerRadius: "shape.cornerRadius"`. Pickers only offer what the brand file allows, so a designed template stays on-brand.
- **Bindings** carry the data: a text layer can hold `"{name}"` or `"{title}"`, and an image layer can hold `"{team.logo}"`. Fill mode fills these in.
- **Fit:** a text layer shrinks to fit its width, down to 75%, then squeezes. This is today's rule, applied per layer.
- **Grow with text:** a shape can take its width from text layers (`autoWidth: {fitTo, padding, min, max}`). This keeps today's behaviour, where the plate widens with the name.
- **Brand tokens stay the brand:** colours, fonts, sizes and safe areas. Positions move into the template. A migration script writes today's lower-third as the first template, using the current `layout.lowerThird.*` values.

## Steps

### 1. Layer document and a scene built from it (largest, riskiest)
- Format, validator and unit tests, plus migration of the lower-third.
- New `ue_scene.py` that spawns one actor per layer in `L_KurokoStills`, replacing the fixed Blueprint. It reuses today's plane, text, material and measuring code.
- Layer passes and the PSD come from the layer list, so any template gets a layered PSD.
- **Gate:** re-render the sample job's three stills and compare them with today's renders. They must match within one colour level. The PSDs must have the same layer names and order.
- **Unreal changes I'll ask you about first:** new actors in the level and possibly a new material. I'll save before and after, and keep `BP_LowerThird` until the gate passes.

### 2. Editor and runner on the new engine (Fill mode as today)
- The editor reads the template. The layer list, hotspots and checks come from the document, not the fixed five layers. Hotspots become a prebuilt pool (for example 32), like the item buttons.
- The runner, Remote Control door, MCP toolset and producer page keep working unchanged.

### 3. Design mode: arrange
- A Fill / Design switch in the toolbar.
- **Move:** drag the selected layer, or nudge with the arrow keys (1 px, Shift for 10 px).
  - In Design mode, a drag on a layer moves it. Space-drag and middle-drag still pan.
- **Resize:** eight handles around the selection.
- **Snapping** to the title-safe and action-safe lines, the canvas centre, and other layers' edges and centres. Guides are drawn in the canvas shader.
- **Properties panel:** x, y, w and h number fields. Every change is one undo step.

### 4. Design mode: build
- Add a text, image or rectangle layer. Delete, duplicate, reorder and rename layers.
- Per-layer style: fill from the palette or team colours, font from the licensed type tokens, size, case, alignment, corner radius.
- Bindings: choose which data field a layer shows, and set `producerLocked`.
- Save the template as a new file or a new version. Jobs name their template.

### 5. Fill mode reads templates everywhere
- The producer web page and the editor show only the fields that the template's unlocked layers bind.

## Guardrails, per layer
Every visible layer is checked for:
- text fit;
- title-safe position;
- colours from tokens only, which the brand validator already checks for broadcast safety;
- licensed fonts only.

Design mode shows problems live. Export still refuses a "Stop" problem.

## Not in scope
Masks, effects, blend modes, pen and vector tools, free colour pickers, multiple artboards, animation.

## Risks
- **Many text layers:** Text3D rebuilds a frame later, so more of them means slower previews. Step 1 measures this.
- **Small resize handles:** clicks are hit-tested by invisible buttons, since Python can't read widget geometry. Handles have to be big enough to grab at every zoom level.
- **Mouse and keyboard:** Python can't receive these events directly. The panel polls them, which works for move, nudge and pan, as already shown.
- **Renders could shift:** step 1 can change existing renders, so its gate is a pixel comparison against today's output.

## Decisions for Mat
1. **Who gets Design mode?** Proposed: a visible switch for now, with a PIN or role later, like Kuroko's companion page.
2. **Positions move from locked brand tokens into the template.** Is that right, or should the brand file be able to lock positions too?
3. **Scope:** this goes past Phase 1 as written in CLAUDE.md. Go ahead now, or after something else?
