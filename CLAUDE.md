# Kuroko broadcast graphics suite: Claude Code brief

Read this file first. The "Current status" section says where we are and what comes next.

## Current status (2026-12-10)

- **Workspace:** `U:\Kuroko_Stills` holds the Stills code; work from a session opened there. Its `.mcp.json` points at the Unreal MCP (`unreal-mcp`, 5.9.0, port 8000), which answered a test connection on 2026-12-10.
- **Git:** `U:\Kuroko_Stills` is a local git repo (branch `main`, no remote yet). Commit at each working step. `renders\` and the producer page's `data\web_*.json` job files are ignored.
- **Next step: the rendering check.** Confirm the MCP tools load (`list_toolsets`, then `AgentSkillToolset.ListSkills`). Then use Python to render one frame with Movie Render Queue to a PNG with alpha, using a bare text actor on a transparent background. Also render separate element passes, to prove the layered PSD is possible. Report what worked and what didn't before building more.
- **Ask Mat first:** he hasn't yet approved editor changes in the Unreal project (a test level and a render preset). Get his go, and save the project before and after.
- **Done:** style token schema v0, validator, tests and a made-up sample brand, in `kuroko_core_tokens\`.
- **After that:** read `Kuroko_HANDOFF.md` (read only), then the lower-third template, the PSD stacking script, the guardrails and the trigger.

### Decisions so far

- **Headless first.** The core is one Python entry point: token file plus data in, PNG and PSD out. Clicking in the editor, the Remote Control API and the MCP all call that one function.
- **The token schema is the first piece of Kuroko Core.** It's versioned from the start and kept outside the Stills code, so other apps can read it.
- **Code and Unreal project stay in separate folders.** The Stills code reaches the project through the MCP or the command line, with the project path as a setting. A clean, dedicated `Kuroko_Stills` Unreal project comes later; the current one is a general test project.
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
| **Stills** | Style guide → UE template → Movie Render Queue → PNG / layered PSD | **Build first** |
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
