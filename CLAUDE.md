# Kuroko broadcast graphics suite: Claude Code brief

Read this file first. The "Current status" section says where we are and what comes next.

## Current status (2026-12-14)

- **Workspace:** `U:\Kuroko_Stills` holds the Stills code; work from a session opened there. `.mcp.json` points at the Unreal MCP (`unreal-mcp`, port 8000). Unreal project: `U:\Kuroko_Stills_UE59\Kuroko_Stills.uproject`, level `/Game/KurokoStills/L_KurokoStills`.
- **Git:** branch `main`, remote `origin` = https://github.com/MatCooley/kuroko-stills (private). Commit at each working step and push after each commit. If a push fails, stop and tell Mat: no force-push, no rewriting pushed history. `renders\` and `data\web_*.json` are ignored.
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

- Renders after each Design mode step were pixel-identical to the v1 baseline `renders\out\20261211-121508-sample_lower_third` (18 PNGs, 3 PSDs). On 2026-12-14 Mat's Friday draft became lower third v2 (v1 kept in `templates\versions\`); the current baseline is `renders\out\20261214-115840-sample_lower_third`. `renders\` isn't in git, so baselines exist only on this PC. Compare runs with `tools\compare_renders.py OLD NEW` (run with config `psdPython`).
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

## Who and what

- I'm Mat. I work in broadcast technical operations: Unreal Engine for broadcast, Vizrt (Trio, Pilot, Piero) and studio automation.
- **Kuroko is a personal project**, not part of my job or any employer's work. Don't use employer branding, style guides or assets; sample brands are made up.
- My mate Matt built **Kuroko · Show Control +**, a UE 5.7 editor plugin that runs an LED volume / video wall: modules, a Data Hub, DATA templates (EXECUTE / UPDATE / CONTINUE / OUT), a PIN-protected companion web page, an HTTP API, a show log and as-run export.
- Goal: grow this into a **suite of UE broadcast graphics apps on one shared core** (Kuroko Core), using an open-core model: free local tools, paid hosted services.

## The suite

| App | What it is | Status |
| --- | --- | --- |
| Kuroko Core | Module system, Data Hub, HTTP / companion layer, show log, permissions: the shared base | Planned (inside the wall plugin today) |
| Wall | LED volume / video wall control | Exists (Kuroko 3.63) |
| Templates | Pilot Edge-style: producers fill a template in a browser, preview, send to the engine | Planned |
| **Stills** | Style guide → UE template → Movie Render Queue → PNG / layered PSD | **Phase 1 built** (gate not yet tested) |
| Preview | UE 5.9 web build (Wasm / WebGPU) for in-browser previews | Future |
| AI layer | Kuroko commands as an Unreal MCP toolset | Planned |

## Phase 1: Stills proof of concept (what we build now)

Gate: a producer makes a correct, on-brand still in minutes, without help.

1. **Style tokens:** a JSON schema for a style guide (colours, type, shape, layout, safe areas), with `locked` and `options` per token.
2. **One template:** a lower-third in UE (plate, NAME, TITLE, team logo), every style parameter exposed, driven by the token file plus data.
3. **Render:** a Python step that fills the template and renders one frame with Movie Render Queue to PNG with alpha (Project Settings: enable alpha channel support in post processing).
4. **Layered PSD:** render each element as its own pass (plate, text, logo), then a Python script stacks them into a PSD with named layers.
5. **Guardrails:** text fits (stress test with long names), title-safe, broadcast-safe colour, licensed fonts only.
6. **Trigger:** start a render through the Unreal MCP or the Remote Control API, not by hand.

Out of scope for phase 1: live playout, web preview, AI style extraction, paid services.

## Environment

- Windows, PowerShell 5.1, work PC, no admin. Use `npm.cmd` not `npm`.
- Unreal: UE 5.9 MegaJam Preview (launcher build). Unreal project `U:\Kuroko_Stills_UE59\Kuroko_Stills.uproject` (moved from `U:\Unreal_Directory_EDIT\Test_ver_5_9` on 2026-12-10; the `.uproject` is renamed but the C++ code module, targets and `.sln` are still called `Test_ver_5_9`).
- Unreal MCP is connected through `.mcp.json` (`http://127.0.0.1:8000/mcp`). It exposes discovery tools: use `list_toolsets`, `describe_toolset`, then `call_tool`. Check `AgentSkillToolset.ListSkills` for project skills before unfamiliar work.
- Kuroko source is in `U:\Kuroko_Showcontrol+` (UE 5.7, Windows only). **Read it for reference; don't change it** unless I ask. Its `Kuroko_HANDOFF.md` explains the architecture, house rules and HTTP API.

## Reference docs (Claude Docs, readable with the Claude Docs connector)

- Business case: https://claude.ai/artifact/B345xNnRsgt51piK4mHwga
- Design doc (AI style guide → UE pipeline, still output, architecture): https://claude.ai/artifact/CgyTgjxRrcEqVrykVK2xin
- Suite model spreadsheet: https://claude.ai/artifact/Xg2weAdfqdG5QT7twv3cx9

## How I like to work

- Ask before installs, packaging, converting a project, or bulk asset changes. Save the project before and after editor changes.
- Read MCP tool results: treat anything that isn't an explicit success as a stop.
- Plain, direct answers. Show me a plan before big changes.
- Comment only non-obvious decisions. List anything you couldn't verify.

## Open before going commercial

- Ownership between Mat and Matt (who built Kuroko · Show Control +), and a licence for the open-core split (what's free and open, what's paid).
- UE EULA and Fab terms for a commercial suite.
- Copying the look of Vizrt Trio or Pilot (trade dress, vendor EULAs): follow the operator workflow rather than cloning the interface.
- The ArtCraft facts in `artcraft_business_model_and_broadcast_architecture_discussion.md` are unchecked (they come from another AI chat): verify them before citing them in the business case.
