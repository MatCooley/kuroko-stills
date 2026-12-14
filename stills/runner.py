"""The one job entry point: a job file (tokens + data) in, PNG + layered PSD per item out. Runs inside Unreal.

    start_job("U:/Kuroko_Stills/data/sample_lower_third.json") -> {"ok": True, "jobId": "..."}
    job_status(job_id) -> {"state": "running" | "done" | "failed", "items": [...], ...}

Both the Remote Control door (stills.remote) and the MCP door call these. The work runs on editor
ticks (Slate post-tick), not asyncio, because a Remote Control call has no event loop driving it.
Steps are generators that yield either seconds to wait or a callable that returns True when ready.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

import unreal

from . import fontfile, ue_job, ue_scene, ue_template
from . import guardrails as G
from . import template as TPL

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "stills" / "config.json"

_jobs: dict[str, dict] = {}   # job id -> status record (also written to manifest.json)
_active: dict = {}            # the one running job: {"id", "gen", "wait"} and the tick handle


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _load_job(job_path: str, config: dict):
    jp = Path(job_path)
    if not jp.is_absolute():
        jp = ROOT / jp
    job_root = ROOT / config["jobRoot"]
    if not _inside(jp, job_root):
        raise ValueError(f"job files must be under {job_root}")
    if not jp.is_file():
        raise ValueError(f"no job file at {jp}")
    job = json.loads(jp.read_text(encoding="utf-8-sig"))
    tp = (jp.parent / job["tokens"]).resolve()
    if not _inside(tp, ROOT):
        raise ValueError(f"token file must be inside {ROOT}")
    tokens = json.loads(tp.read_text(encoding="utf-8-sig"))

    sys.path.insert(0, str(ROOT / "kuroko_core_tokens"))
    try:
        from validate_tokens import validate
    finally:
        sys.path.pop(0)
    errors = [str(i) for i in validate(tokens)]
    if errors:
        raise ValueError("token file fails validation: " + "; ".join(errors[:5]))

    if job.get("template") not in config["templates"] and not TPL.path_for(str(job.get("template"))).is_file():
        raise ValueError(f"unknown template {job.get('template')!r}")
    ids = [it.get("id", "") for it in job.get("items", [])]
    if not ids or any(not i or not i.replace("_", "").replace("-", "").isalnum() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("items need unique ids made of letters, digits, - and _")
    for it in job["items"]:
        if it.get("team") and it["team"] not in job.get("teams", {}):
            raise ValueError(f"item {it['id']}: unknown team {it['team']!r}")
    return jp, job, tokens


def _preflight(config: dict):
    if unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).is_in_play_in_editor():
        raise RuntimeError("Play in Editor is running; stop it first")
    if unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem).is_rendering():
        raise RuntimeError("Movie Render Queue is already rendering")


def _open_level(config: dict) -> str | None:
    """Make the Stills level the open one. Returns the level it replaced, or None if it was already open.
    Switching only happens with nothing unsaved, so a producer's render can never throw away someone's edits."""
    eds = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    current = eds.get_editor_world().get_outermost().get_name()
    if current == config["level"]:
        return None
    dirty = sorted({p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()}
                   | {p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()})
    if dirty:
        shown = ", ".join(dirty[:5]) + (f" and {len(dirty) - 5} more" if len(dirty) > 5 else "")
        raise RuntimeError(f"the editor is on {current} with unsaved changes ({shown}); save or discard them, "
                           f"or open {config['level']} yourself")
    if not unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(config["level"]) \
            or eds.get_editor_world().get_outermost().get_name() != config["level"]:
        raise RuntimeError(f"couldn't open the level {config['level']}")
    unreal.log(f"Kuroko Stills: opened {config['level']} (was {current})")
    return current


def _write_manifest(rec: dict):
    out = Path(rec["outputDir"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")


def start_job(job_path: str) -> dict:
    """Validate and queue a job. Never raises: returns {"ok": False, "error": ...} instead."""
    try:
        if _active:
            return {"ok": False, "error": f"job {_active['id']} is still running"}
        config = load_config()
        jp, job, tokens = _load_job(job_path, config)
        _preflight(config)
        job_problems, item_problems = _guardrails(job, tokens, config)
        blockers = [p for p in job_problems if p.severity == "block"]
        if blockers:
            return {"ok": False, "error": "guardrails: " + "; ".join(f"{p.where}: {p.message}" for p in blockers)}
        replaced = _open_level(config)  # last check: a refused job never changes the editor
        job_id = time.strftime("%Y%m%d-%H%M%S-") + jp.stem
        items = []
        for it in job["items"]:
            probs = item_problems.get(it["id"], [])
            blocked = [p.message for p in probs if p.severity == "block"]
            items.append({"id": it["id"], "state": "blocked" if blocked else "queued", "blockedBy": blocked,
                          "flags": [p.message for p in probs if p.severity == "flag"]})
        rec = {
            "jobId": job_id, "jobFile": str(jp), "state": "running", "error": None,
            "styleGuide": f"{tokens['styleGuide']['id']} v{tokens['styleGuide']['version']}",
            "outputDir": str(ROOT / config["outputRoot"] / job_id),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "finished": None,
            "guardrailFlags": [f"{p.where}: {p.message}" for p in job_problems],
            "levelOpened": f"opened {config['level']} (was {replaced})" if replaced else None,
            "items": items,
        }
        _jobs[job_id] = rec
        _write_manifest(rec)
        _active.update(id=job_id, gen=_job_steps(rec, job, tokens, config), wait=None,
                       tick=unreal.register_slate_post_tick_callback(_tick))
        unreal.log(f"Kuroko Stills: started job {job_id}")
        return {"ok": True, "jobId": job_id, "outputDir": rec["outputDir"]}
    except Exception as e:  # surfaced to the caller, not raised across Remote Control
        return {"ok": False, "error": str(e)}


def job_status(job_id: str = "") -> dict:
    """Status of one job, or of the latest one when job_id is empty."""
    if not job_id:
        if not _jobs:
            return {"ok": False, "error": "no jobs since the editor started"}
        job_id = list(_jobs)[-1]
    rec = _jobs.get(job_id)
    if rec is None:
        return {"ok": False, "error": f"unknown job {job_id}"}
    return {"ok": True, **rec}


def _font_problems(tokens: dict, config: dict):
    """Job-level font checks for every typography token and option. Returns (problems, {font key: FontInfo})."""
    probs, fonts = [], {}
    for key, tok in tokens["tokens"].items():
        if tok.get("type") != "typography":
            continue
        for i, v in enumerate([tok["value"]] + [o for o in tok.get("options", []) if o != tok["value"]]):
            fkey = f"{v['family']}/{v['weight']}"
            if fkey in fonts:
                continue
            if fkey not in config["fonts"]:
                sev = "block" if i == 0 else "flag"  # an option nobody has picked yet only needs flagging
                probs.append(G.Problem(sev, f"font {fkey}", "no UE font mapped in config.json 'fonts'"))
                continue
            info = ue_template.font_info(config["fonts"][fkey])
            fonts[fkey] = info
            probs += G.check_font_file(fkey, info, v["family"], v["weight"])
    return probs, fonts


def _team_problems(teams: dict, config: dict) -> dict:
    """{team id: problems}: team colours, and logo pixels (checked in one subprocess, so call this once per job)."""
    lim = config["broadcastSafe"]
    team_probs = {tid: G.check_team(tid, t, lim) for tid, t in teams.items()}
    logo_files = {}
    for tid, t in teams.items():
        tex = unreal.load_asset(t["logo"]) if t.get("logo") else None
        if t.get("logo") and tex is None:
            team_probs[tid].append(G.Problem("block", f"team {tid}", f"logo {t['logo']} not found"))
        elif tex is not None:
            src = tex.get_editor_property("asset_import_data").get_first_filename()
            if src and os.path.isfile(src):
                logo_files[tid] = src
            else:
                team_probs[tid].append(G.Problem("flag", f"team {tid}", f"logo source file {src!r} not found; pixels not checked"))
    if logo_files:
        res = subprocess.run([config["psdPython"], "-m", "stills.guardrails", "logos", *logo_files.values()], cwd=str(ROOT),
                             capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        if res.returncode != 0:
            raise RuntimeError("logo check failed: " + res.stderr.strip()[-300:])
        found = json.loads(res.stdout)
        for tid, path in logo_files.items():
            team_probs[tid] += [G.Problem(**p) for p in found.get(path, [])]
    return team_probs


def _item_problems(item: dict, tokens: dict, fonts: dict, team_probs: dict, template: dict) -> list:
    """An item's own problems: its team's, plus characters its fonts can't draw in the template's text layers.
    Cheap: fine to run on every edit."""
    probs = list(team_probs.get(item.get("team"), []))
    for layer, text, font_key, _ in TPL.text_jobs(template, tokens, item):
        info = fonts.get(font_key)
        if info:
            probs += G.check_glyphs(item["id"], layer, text, info)
    return probs


def _guardrails(job: dict, tokens: dict, config: dict):
    """Colour and font checks before anything renders. Returns (job-level problems, {item id: problems})."""
    job_probs = G.check_tokens(tokens, config["broadcastSafe"])
    font_probs, fonts = _font_problems(tokens, config)
    team_probs = _team_problems(job.get("teams", {}), config)
    template = TPL.load(TPL.path_for(job["template"]))
    return job_probs + font_probs, {it["id"]: _item_problems(it, tokens, fonts, team_probs, template) for it in job["items"]}


def _job_steps(rec: dict, job: dict, tokens: dict, config: dict):
    for entry, item in zip(rec["items"], job["items"]):
        if entry["state"] == "blocked":
            continue
        entry["state"] = "filling"
        _write_manifest(rec)
        team = job.get("teams", {}).get(item.get("team"), {})
        report = yield from ue_scene.renderer(config).apply_steps(tokens, item, team, config, job["template"])
        entry.update(state="rendering", textFits=report["textFits"], insideTitleSafe=report["insideTitleSafe"], notes=report["notes"])
        _write_manifest(rec)

        item_dir = os.path.join(rec["outputDir"], item["id"])
        yield from ue_job.render_steps(report, config, item_dir)

        entry["state"] = "building psd"
        _write_manifest(rec)
        log_path = os.path.join(item_dir, "psd_build.log")
        with open(log_path, "w", encoding="utf-8") as log:
            proc = subprocess.Popen([config["psdPython"], "-m", "stills.psd", item_dir], cwd=str(ROOT),
                                    stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            yield lambda: proc.poll() is not None
        if proc.returncode != 0:
            raise RuntimeError(f"PSD build failed for {item['id']} (see {log_path})")
        entry.update(state="done", png=os.path.join(item_dir, item["id"] + ".png"), psd=os.path.join(item_dir, item["id"] + ".psd"))
        _write_manifest(rec)


def _finish(state: str, error: str | None = None):
    rec = _jobs[_active["id"]]
    rec.update(state=state, error=error, finished=time.strftime("%Y-%m-%dT%H:%M:%S"))
    for e in rec["items"]:
        if e["state"] not in ("done", "blocked") and state == "failed":
            e["state"] = "failed" if e["state"] != "queued" else "skipped"
    _write_manifest(rec)
    unreal.unregister_slate_post_tick_callback(_active["tick"])
    _active.clear()
    (unreal.log if state == "done" else unreal.log_error)(f"Kuroko Stills: job {rec['jobId']} {state}" + (f": {error}" if error else ""))


def _tick(_delta):
    try:
        w = _active.get("wait")
        if isinstance(w, (int, float)):
            if time.monotonic() < w:
                return
        elif callable(w) and not w():
            return
        nxt = next(_active["gen"])
        _active["wait"] = time.monotonic() + nxt if isinstance(nxt, (int, float)) else nxt
    except StopIteration:
        _finish("done")
    except Exception as e:
        unreal.log_error(traceback.format_exc())
        _finish("failed", str(e))
