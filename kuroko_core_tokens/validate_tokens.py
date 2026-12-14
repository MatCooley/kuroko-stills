"""Validate a Kuroko style-token file (schema v0.1.0).

Standard library only, so the same file runs inside Unreal's embedded Python,
where jsonschema isn't installed. schema/style-tokens.v0.schema.json describes
the same structure for other apps; tests/test_validate.py checks the two agree
on the samples.

Usage:
    python validate_tokens.py path/to/brand.tokens.json [...]
Exit code 0 when every file is valid, 1 otherwise.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SCHEMA_VERSION = "0.1.0"
RASTER = (1920, 1080)

HEX = re.compile(r"^#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TOKEN_NAME = re.compile(r"^[a-z][a-zA-Z0-9]*(\.[a-z][a-zA-Z0-9]*)+$")

TOP_KEYS = {"$schema", "schemaVersion", "styleGuide", "raster", "sourceStills", "fonts", "tokens"}
COMMON_KEYS = {"type", "value", "locked", "source", "description"}
SOURCES = {"designer", "extracted", "default"}
CASES = {"none", "upper", "lower", "title"}


@dataclass
class Issue:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


class _Ctx:
    def __init__(self) -> None:
        self.issues: list[Issue] = []

    def err(self, path: str, msg: str) -> None:
        self.issues.append(Issue(path, msg))

    def keys(self, obj: dict, allowed: set, required: set, path: str) -> None:
        for k in sorted(required - obj.keys()):
            self.err(path, f"missing required field '{k}'")
        for k in sorted(obj.keys() - allowed):
            self.err(path, f"unknown field '{k}'")


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _weight_ok(v) -> bool:
    return _is_int(v) and 100 <= v <= 900 and v % 100 == 0


# --- per-type value checks: each returns an error message or None ---------

def _check_color(v):
    return None if isinstance(v, str) and HEX.match(v) else "must be a hex colour #RRGGBB or #RRGGBBAA"


def _check_typography(v, ctx: _Ctx, path: str, fonts: dict):
    if not isinstance(v, dict):
        ctx.err(path, "must be an object")
        return
    ctx.keys(v, {"family", "weight", "sizePx", "tracking", "case"}, {"family", "weight", "sizePx"}, path)
    fam, weight = v.get("family"), v.get("weight")
    if "weight" in v and not _weight_ok(weight):
        ctx.err(f"{path}.weight", "must be 100-900 in steps of 100")
    if "sizePx" in v and not (_is_num(v["sizePx"]) and v["sizePx"] > 0):
        ctx.err(f"{path}.sizePx", "must be a number > 0")
    if "tracking" in v and not _is_num(v["tracking"]):
        ctx.err(f"{path}.tracking", "must be a number")
    if "case" in v and v["case"] not in CASES:
        ctx.err(f"{path}.case", f"must be one of {sorted(CASES)}")
    # Guardrail: licensed fonts only.
    if isinstance(fam, str):
        if fam not in fonts:
            ctx.err(f"{path}.family", f"'{fam}' is not in fonts.licensed")
        elif _weight_ok(weight) and weight not in fonts[fam]:
            ctx.err(f"{path}.weight", f"{weight} is not a licensed weight of '{fam}' {sorted(fonts[fam])}")
    elif "family" in v:
        ctx.err(f"{path}.family", "must be a non-empty string")


def _check_dimension(v):
    return None if _is_num(v) and v >= 0 else "must be a number >= 0"


def _check_slug(v):
    return None if isinstance(v, str) and SLUG.match(v) else "must be a lowercase-hyphenated name"


def _check_safe_area(v, ctx: _Ctx, path: str):
    if not isinstance(v, dict):
        ctx.err(path, "must be an object")
        return
    ctx.keys(v, {"titleSafe", "actionSafe"}, {"titleSafe", "actionSafe"}, path)
    for k in ("titleSafe", "actionSafe"):
        if k in v and not (_is_num(v[k]) and 0 < v[k] <= 1):
            ctx.err(f"{path}.{k}", "must be a fraction in (0, 1]")
    t, a = v.get("titleSafe"), v.get("actionSafe")
    if _is_num(t) and _is_num(a) and t > a:
        ctx.err(path, "titleSafe must sit inside actionSafe (titleSafe <= actionSafe)")


def _check_motion(v, ctx: _Ctx, path: str):
    if not isinstance(v, dict):
        ctx.err(path, "must be an object")
        return
    ctx.keys(v, {"preset", "durationFrames"}, {"preset", "durationFrames"}, path)
    if "preset" in v and _check_slug(v["preset"]):
        ctx.err(f"{path}.preset", _check_slug(v["preset"]))
    if "durationFrames" in v and not (_is_int(v["durationFrames"]) and v["durationFrames"] >= 0):
        ctx.err(f"{path}.durationFrames", "must be an integer >= 0")


# --- token -----------------------------------------------------------------

EXTRA_KEYS = {
    "color": {"options"},
    "typography": {"options"},
    "dimension": {"options", "unit"},
    "choice": {"options"},
    "safeArea": set(),
    "motion": {"options"},
}


def _check_token(name: str, tok, ctx: _Ctx, fonts: dict) -> None:
    path = f"tokens.{name}"
    if not TOKEN_NAME.match(name):
        ctx.err(path, "token names are dot-separated camelCase, e.g. 'color.primary'")
    if not isinstance(tok, dict):
        ctx.err(path, "must be an object")
        return
    ttype = tok.get("type")
    if ttype not in EXTRA_KEYS:
        ctx.err(f"{path}.type", f"must be one of {sorted(EXTRA_KEYS)}")
        return
    required = {"type", "value"} | ({"unit"} if ttype == "dimension" else set())
    ctx.keys(tok, COMMON_KEYS | EXTRA_KEYS[ttype], required, path)

    if "locked" in tok and not isinstance(tok["locked"], bool):
        ctx.err(f"{path}.locked", "must be true or false")
    if "source" in tok and tok["source"] not in SOURCES:
        ctx.err(f"{path}.source", f"must be one of {sorted(SOURCES)}")
    if ttype == "dimension" and "unit" in tok and tok["unit"] != "px@1080":
        ctx.err(f"{path}.unit", "v0 supports only 'px@1080'")

    # Value.
    if "value" in tok:
        v, vpath = tok["value"], f"{path}.value"
        if ttype == "color":
            m = _check_color(v)
        elif ttype == "dimension":
            m = _check_dimension(v)
        elif ttype == "choice":
            m = _check_slug(v)
        else:
            m = None
            {"typography": lambda: _check_typography(v, ctx, vpath, fonts),
             "safeArea": lambda: _check_safe_area(v, ctx, vpath),
             "motion": lambda: _check_motion(v, ctx, vpath)}[ttype]()
        if m:
            ctx.err(vpath, m)

    # Options.
    if "options" not in tok:
        return
    opts, opath = tok["options"], f"{path}.options"
    if tok.get("locked") is True:
        # Locked tokens are the designer's call; the AI must never offer alternatives.
        ctx.err(opath, "a locked token can't have options")
    if not isinstance(opts, list) or len(opts) < 2:
        ctx.err(opath, "must be a list of at least 2 choices")
        return
    for i, o in enumerate(opts):
        ipath = f"{opath}[{i}]"
        if ttype == "color":
            m = _check_color(o)
        elif ttype == "dimension":
            m = _check_dimension(o)
        elif ttype in ("choice", "motion"):
            m = _check_slug(o)
        else:  # typography
            m = None
            _check_typography(o, ctx, ipath, fonts)
        if m:
            ctx.err(ipath, m)
    # Motion options list preset names; everything else lists whole values.
    current = tok.get("value", {}).get("preset") if ttype == "motion" and isinstance(tok.get("value"), dict) else tok.get("value")
    if ttype == "color" and isinstance(current, str):
        found = current.upper() in [o.upper() for o in opts if isinstance(o, str)]
    else:
        found = current in opts
    if "value" in tok and not found:
        ctx.err(f"{path}.value", "must be one of its options")


# --- document --------------------------------------------------------------

def validate(doc) -> list[Issue]:
    """Return every problem found; an empty list means the file is valid."""
    ctx = _Ctx()
    if not isinstance(doc, dict):
        ctx.err("$", "top level must be an object")
        return ctx.issues
    ctx.keys(doc, TOP_KEYS, {"schemaVersion", "styleGuide", "raster", "fonts", "tokens"}, "$")

    if "schemaVersion" in doc and doc["schemaVersion"] != SCHEMA_VERSION:
        ctx.err("schemaVersion", f"this validator reads {SCHEMA_VERSION}, got {doc['schemaVersion']!r}")

    sg = doc.get("styleGuide")
    if isinstance(sg, dict):
        ctx.keys(sg, {"id", "name", "version", "approvedBy", "approvedOn"}, {"id", "name", "version"}, "styleGuide")
        if "id" in sg and _check_slug(sg["id"]):
            ctx.err("styleGuide.id", _check_slug(sg["id"]))
        if "name" in sg and not (isinstance(sg["name"], str) and sg["name"]):
            ctx.err("styleGuide.name", "must be a non-empty string")
        if "version" in sg and not (_is_int(sg["version"]) and sg["version"] >= 1):
            ctx.err("styleGuide.version", "must be an integer >= 1")
    elif sg is not None:
        ctx.err("styleGuide", "must be an object")

    r = doc.get("raster")
    if isinstance(r, dict):
        ctx.keys(r, {"width", "height"}, {"width", "height"}, "raster")
        if (r.get("width"), r.get("height")) != RASTER:
            ctx.err("raster", "v0 pins every value to a 1920x1080 raster")
    elif r is not None:
        ctx.err("raster", "must be an object")

    if "sourceStills" in doc:
        ss = doc["sourceStills"]
        if not (isinstance(ss, list) and all(isinstance(s, str) and s for s in ss)):
            ctx.err("sourceStills", "must be a list of file names")

    fonts: dict[str, set] = {}
    f = doc.get("fonts")
    if isinstance(f, dict):
        ctx.keys(f, {"licensed"}, {"licensed"}, "fonts")
        lic = f.get("licensed")
        if not isinstance(lic, list) or not lic:
            ctx.err("fonts.licensed", "must list at least one licensed font")
        else:
            for i, entry in enumerate(lic):
                p = f"fonts.licensed[{i}]"
                if not isinstance(entry, dict):
                    ctx.err(p, "must be an object")
                    continue
                ctx.keys(entry, {"family", "weights", "licence"}, {"family", "weights"}, p)
                fam, ws = entry.get("family"), entry.get("weights")
                if not (isinstance(ws, list) and ws and all(_weight_ok(w) for w in ws)):
                    ctx.err(f"{p}.weights", "must be a non-empty list of weights 100-900")
                    ws = []
                if isinstance(fam, str) and fam:
                    if fam in fonts:
                        ctx.err(f"{p}.family", f"'{fam}' is listed twice")
                    fonts[fam] = set(ws)
                else:
                    ctx.err(f"{p}.family", "must be a non-empty string")
    elif f is not None:
        ctx.err("fonts", "must be an object")

    toks = doc.get("tokens")
    if isinstance(toks, dict):
        if not toks:
            ctx.err("tokens", "must hold at least one token")
        for name, tok in toks.items():
            _check_token(name, tok, ctx, fonts)
    elif toks is not None:
        ctx.err("tokens", "must be an object")

    return ctx.issues


def validate_file(path: str | Path) -> list[Issue]:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [Issue("$", f"not valid JSON: {e}")]
    return validate(doc)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    ok = True
    for p in argv:
        issues = validate_file(p)
        if issues:
            ok = False
            print(f"FAIL {p}")
            for i in issues:
                print(f"  {i}")
        else:
            print(f"OK   {p}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
