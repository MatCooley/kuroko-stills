# Draft: new "Current status" section for CLAUDE.md

Proposed replacement for the "Current status" section and its "Decisions so far" list. It hasn't been applied: Mat approves edits to CLAUDE.md.

---

## Current status (2026-12-14)

- **Workspace:** `U:\Kuroko_Stills` holds the Stills code; work from a session opened there. `.mcp.json` points at the Unreal MCP (`unreal-mcp`, port 8000). Unreal project: `U:\Kuroko_Stills_UE59\Kuroko_Stills.uproject`, level `/Game/KurokoStills/L_KurokoStills`.
- **Git:** local repo, branch `main`, no remote. Commit at each working step. `renders\` and `data\web_*.json` are ignored.
- **Phase 1 is built, and Design mode on top of it.** Phase 1 gate (a producer, unaided) not yet tested.

### What's built and working

- **Render:** `stills/runner.py` takes a job file (`data\*.json`: template, token file, items, teams). It fills a scene of actors built from the template (`templates\lower_third.template.json`, schema `kuroko.template/0`, via `stills/ue_scene.py`). It renders each item with Movie Render Queue: a PNG with alpha, plus one pass per layer. Output goes to `renders\out\<stamp>-<job>\`.
- **Layered PSD:** `stills/psd.py`, run with the Python in `config.json` `psdPython`, stacks the passes into a PSD with named, ordered layers.
- **Guardrails:** text fits (squeezes or stops), title-safe, brand colours only, licensed fonts and glyph coverage. A "Stop" problem blocks export.
- **Triggers:** Remote Control (port 30010, `kuroko_stills_doors` `start_job` / `job_status`; `tools\stills_trigger.py`). MCP toolset `kuroko_stills_doors.KurokoStillsToolset` (`render_job`, `get_job_status`). For renders use Remote Control, since MCP calls time out after about 2–3 minutes.
- **Kuroko Stills Editor** (Editor Utility Widget `EUW_KurokoStillsEditor`, built by `stills/editor_panel_build.py`, logic in `stills/editor_panel.py` and `editor_session.py`):
  - Fill mode: canvas preview, layers, checks, items, undo, history, Save & export.
  - Design mode: move, resize and snap; add, delete, duplicate, reorder and rename layers; brand-only styles; per-layer "Locked in Fill mode"; template Save as and New version (`templates\versions\`).
  - Plan and details are in `docs/design_mode_plan.md` (steps 1–5 done).
- **Producer page:** `web\server.py` serves http://127.0.0.1:8090/. It shows only the fields the template leaves unlocked, and renders through Remote Control.
- **Starting it:** `start_stills.cmd` starts Unreal, the page server and the page; `start_stills_editor.cmd` opens the editor panel.
- **Tokens:** schema v0, validator and the made-up sample brand `harbour-city-hawks` (v2) in `kuroko_core_tokens\`.
- **Tests:** `python -m unittest discover -s stills/tests -t .` (offline, no Unreal).

### Verified

- Renders after each Design mode step are pixel-identical to baseline `renders\out\20261211-121508-sample_lower_third` (18 PNGs, 3 PSDs). The compare script is in a session scratchpad: copy it into `tools\` if needed.
- A template with added layers rendered with all layers named in the PSD.
- The page hides locked fields (checked with Title locked), and the server ignores locked values.
- Canvas and toolbar take real mouse input; drag, snap and undo were checked with real input.

### Not verified

- **The Phase 1 gate:** a producer making a correct still unaided, in minutes.
- **The PSD success test in Photoshop itself.** Layers were only checked with `psd_tools`.
- **Real clicks on the editor's side column.** The Claude desktop window covered it, so those controls were tested by calling their events from Python.

### Known issues

- **Unsaved Design edits:** on 2026-12-11 Mat's own Design edits (plate and logo moved, 24 steps) and a test name edit were still unsaved in the open editor. If Unreal was closed since, they're gone; the template file on disk is the last saved one.
- **`BP_LowerThird`** is unused (`"renderer": "scene"`), but still in the level, hidden. Ask Mat before removing it.
- **The producer page always uses the sample job's template,** so templates made with Save as can only be used from the editor. Locked fields take the sample job's first item's value.
- **Text3D:** the first render at a new font size can differ at a few glyph edges, so compare against a warmed-up run.
- **Leftover names:** the C++ module, targets and `.sln` are still named `Test_ver_5_9`.

### Next steps

1. Run the Phase 1 gate with a producer, and open a PSD in Photoshop.
2. Add a template picker to the producer page, and per-template default values for locked fields.
3. Decide the open Design mode questions in `docs/design_mode_plan.md`: who gets Design mode, and whether brand tokens can lock positions.
4. Then Phase 2: a second template type (full-frame or score bug), the Templates app, or extracting Kuroko Core (needs Matt).

### Decisions so far

- **Headless first.** One Python entry point: token file plus data in, PNG and PSD out. The editor, Remote Control and the MCP all call it.
- **The token schema is the first piece of Kuroko Core.** It's versioned and kept outside the Stills code.
- **Code and Unreal project stay in separate folders,** with the project path as a setting.
- **Templates are layer documents** (`templates\*.template.json`). Rendering spawns one actor per layer (tagged `KS_Layer`, Outliner folder `KurokoStills/Scene`), with transient material instances, so no new assets.
- **The brand file decides what's allowed; the template decides where things go.** Design mode only offers brand values.
- **PSD success test:** the file opens in Photoshop with named, correctly ordered layers and alpha intact.

---

Also outdated elsewhere in CLAUDE.md: the suite table's Stills status could read "Phase 1 built". The "Ask Mat first" and "Next step: the rendering check" bullets are replaced by the section above.
