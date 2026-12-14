"""Render one filled template with Movie Render Queue: the full graphic, then one pass per layer.
Runs inside Unreal. render_steps is a generator driven by stills.runner: it yields a callable that
returns True once the current render has finished.
"""
from __future__ import annotations

import json
import os
import re

import unreal

from . import ue_scene


def render_steps(report: dict, config: dict, out_dir: str):
    rid = report["id"]
    tasks = [("all", rid, out_dir)]
    tasks += [(layer, f"{rid}_{layer}", os.path.join(out_dir, "layers")) for layer in report["layers"]]
    os.makedirs(os.path.join(out_dir, "layers"), exist_ok=True)
    with open(os.path.join(out_dir, rid + ".report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    subsystem = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
    show = ue_scene.renderer(config).show_layer
    try:
        for layer, name, folder in tasks:
            show(report, config, layer)
            queue = subsystem.get_queue()
            for j in list(queue.get_jobs()):
                if j.get_editor_property("job_name").startswith("KS_"):
                    queue.delete_job(j)
            if queue.get_jobs():
                raise RuntimeError("the render queue holds jobs Kuroko Stills didn't make; not touching them")
            job = unreal.MoviePipelineEditorLibrary.create_job_from_sequence(queue, unreal.load_asset(config["sequence"]))
            job.set_editor_property("job_name", "KS_" + name)
            job.set_configuration(unreal.load_asset(config["renderPreset"]))
            out = job.get_configuration().find_setting_by_class(unreal.MoviePipelineOutputSetting)
            out.set_editor_property("output_directory", unreal.DirectoryPath(folder.replace("\\", "/")))
            # Without {frame_number} MRQ warns "Files may be overwritten" in the Message Log on every render.
            # It's one frame, so the numbered file is renamed back to name.png below.
            out.set_editor_property("file_name_format", name + ".{frame_number}")

            result = {}
            executor = unreal.MoviePipelinePIEExecutor(subsystem)
            executor.on_executor_finished_delegate.add_callable_unique(lambda ex, ok: result.setdefault("ok", ok))
            subsystem.render_queue_with_executor_instance(executor)
            yield lambda: "ok" in result
            if not result["ok"]:
                raise RuntimeError(f"Movie Render Queue failed on {name}")
            numbered = [f for f in os.listdir(folder) if re.fullmatch(re.escape(name) + r"\.\d+\.png", f)]
            if len(numbered) != 1:
                raise RuntimeError(f"render finished but found {len(numbered)} frames for {name} (expected one)")
            os.replace(os.path.join(folder, numbered[0]), os.path.join(folder, name + ".png"))
    finally:
        show(report, config, "all")
