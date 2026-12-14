"""Kuroko Stills producer page: a local web server for filling in and rendering lower-thirds.

    python web\\server.py            then open http://127.0.0.1:8090/

Standard library only. Listens on 127.0.0.1 only. It serves the page, writes job files under
data\\, passes start_job / job_status to the running Unreal editor over Remote Control (the same
calls as tools\\stills_trigger.py), and serves renders\\out read-only (PNG, PSD, JSON).
The browser can't call Remote Control on 30010 itself (cross-origin), hence this proxy.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DATA = ROOT / "data"
OUT = ROOT / "renders" / "out"
BASE_JOB = DATA / "sample_lower_third.json"  # source of the token file, teams and default items
LIB = "/Game/Python/kuroko_stills_doors_PY.Default__KurokoStillsLib"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
MAX_ITEMS = 12
MAX_TEXT = 200
SERVED_TYPES = {".png": "image/png", ".psd": "image/vnd.adobe.photoshop", ".json": "application/json"}

RC_HOST = "127.0.0.1:30010"

sys.path.insert(0, str(ROOT))
from stills import preview as PV, template as TPL  # noqa: E402  (pure Python, no Unreal)

CONFIG = json.loads((ROOT / "stills" / "config.json").read_text(encoding="utf-8"))
FONT_TYPES = {".ttf": "font/ttf", ".otf": "font/otf"}


def rc_call(function, **params):
    body = json.dumps({"objectPath": LIB, "functionName": function, "parameters": params,
                       "generateTransaction": False}).encode()
    req = urllib.request.Request(f"http://{RC_HOST}/remote/object/call", data=body, method="PUT",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(json.loads(r.read())["ReturnValue"])
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"Remote Control refused the call ({e.code}): {e.read().decode(errors='replace')[:300]}"}
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        return {"ok": False, "unreachable": True,
                "error": f"Can't reach the Unreal editor's Remote Control API at {RC_HOST} ({e}). Is the editor running?"}


def load_base_job():
    return json.loads(BASE_JOB.read_text(encoding="utf-8-sig"))


TEMPLATES = ROOT / "templates"


def producer_fields(template):
    """Fields the template lets producers fill in; locked ones keep the sample job's value."""
    return TPL.producer_fields(TPL.load(TPL.path_for(template)))


def list_templates():
    """Saved templates (templates/*.template.json, not the kept versions), each with its producer fields.
    A file that doesn't load is left out rather than breaking the page."""
    out = []
    for f in sorted(TEMPLATES.glob("*.template.json")):
        tid = f.name[: -len(".template.json")]
        if not ID_RE.match(tid):
            continue
        try:
            doc = TPL.load(f)
            out.append({"id": tid, "name": doc.get("name", tid), "version": doc.get("version", 1),
                        "fields": TPL.producer_fields(doc)})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def setup_info():
    job = load_base_job()
    tokens = json.loads((BASE_JOB.parent / job["tokens"]).resolve().read_text(encoding="utf-8-sig"))
    return {
        "styleGuide": tokens["styleGuide"],
        "fonts": tokens.get("fonts", {}),
        "tokens": tokens["tokens"],
        "template": job["template"],
        "templates": list_templates(),
        "teams": {k: {"primary": v.get("primary"), "logo": v.get("logo")} for k, v in job.get("teams", {}).items()},
        "items": job["items"],
        "limits": {"maxItems": MAX_ITEMS, "maxText": MAX_TEXT},
        # the preview draws with the render's font files, served by index in /fonts/
        "fonts": [{"key": k, "url": f"/fonts/{i}"} for i, k in enumerate(CONFIG.get("fontFiles", {}))],
    }


def preview(payload):
    """The still for one row, laid out by the renderer's layout code (stills.preview); nothing is rendered."""
    base = load_base_job()
    if not isinstance(payload, dict) or not isinstance(payload.get("item"), dict):
        return 400, {"ok": False, "error": "send a template and an item"}
    known = {t["id"]: t for t in list_templates()}
    template = payload.get("template")
    if template not in known:
        return 400, {"ok": False, "error": f"unknown template {template!r}"}
    fields = [f["field"] for f in known[template]["fields"]]
    it = payload["item"]
    item = {f: str(it.get(f, ""))[:MAX_TEXT] for f in ("name", "title") if f in fields}
    item.update({f: base["items"][0][f] for f in ("name", "title") if f not in fields and f in base["items"][0]})
    team_key = it.get("team", "") if "team" in fields else base["items"][0].get("team", "")
    teams = base.get("teams", {})
    if team_key and team_key not in teams:
        return 400, {"ok": False, "error": f"unknown team {team_key!r}"}
    doc = TPL.load(TPL.path_for(template))
    tokens = json.loads((BASE_JOB.parent / base["tokens"]).resolve().read_text(encoding="utf-8-sig"))
    scene = PV.build(doc, tokens, item, teams.get(team_key, {}), CONFIG["fontFiles"], CONFIG.get("textShrinkFloor", 0.75))
    return 200, {"ok": True, **scene}


def check_items(items, teams, fields=("name", "title", "team")):
    """Shape checks only; the runner's guardrails decide what is on-brand."""
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        return f"send 1 to {MAX_ITEMS} items"
    seen = set()
    for n, it in enumerate(items, 1):
        if not isinstance(it, dict):
            return f"item {n} is not an object"
        iid = it.get("id", "")
        if not isinstance(iid, str) or not ID_RE.match(iid):
            return f"item {n}: ID must be 1-40 letters, digits, - or _"
        if iid in seen:
            return f"item {n}: ID {iid} is used twice"
        seen.add(iid)
        for f in [f for f in ("name", "title") if f in fields]:
            v = it.get(f, "")
            if not isinstance(v, str) or not v.strip():
                return f"item {iid}: {f} is empty"
            if len(v) > MAX_TEXT:
                return f"item {iid}: {f} is longer than {MAX_TEXT} characters"
        if "team" in fields and it.get("team", "") not in list(teams) + [""]:
            return f"item {iid}: unknown team {it.get('team')!r}"
    return None


def start_render(payload):
    base = load_base_job()
    items = payload.get("items") if isinstance(payload, dict) else None
    template = payload.get("template", base["template"]) if isinstance(payload, dict) else None
    known = {t["id"]: t for t in list_templates()}
    if template not in known:
        return 400, {"ok": False, "error": f"unknown template {template!r}"}
    fields = [f["field"] for f in known[template]["fields"]]
    err = check_items(items, base.get("teams", {}), fields)
    if err:
        return 400, {"ok": False, "error": err}
    locked = {f: base["items"][0][f] for f in ("name", "title", "team") if f not in fields and f in base["items"][0]}
    items = [{**{k: v for k, v in it.items() if k in fields or k == "id"}, **locked} for it in items]
    job = {
        "template": template,
        "tokens": base["tokens"],  # job files share data\, so the relative token path carries over
        "items": [{"id": it["id"], "name": it.get("name", "").strip(), "title": it.get("title", "").strip(),
                   **({"team": it["team"]} if it.get("team") else {})} for it in items],
        "teams": base.get("teams", {}),
        "createdBy": "web producer page",
    }
    stamp = time.strftime("%Y%m%d-%H%M%S")
    job_file = DATA / f"web_{stamp}.json"
    if job_file.exists():
        return 409, {"ok": False, "error": "a job was just sent; wait a second and try again"}
    job_file.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
    res = rc_call("start_job", job_path=f"data/{job_file.name}")
    if not res.get("ok"):
        job_file.unlink(missing_ok=True)  # refused jobs leave nothing behind in data\
        return (502 if res.get("unreachable") else 200), res
    res["jobFile"] = f"data/{job_file.name}"
    return 200, res


def out_url(path):
    """Absolute output path from the manifest -> /out/... URL, or None if it isn't under renders\\out."""
    if not path:
        return None
    try:
        rel = Path(path).resolve().relative_to(OUT)
    except ValueError:
        return None
    return "/out/" + urllib.parse.quote(rel.as_posix())


def job_status(job_id):
    res = rc_call("job_status", job_id=job_id)
    if res.get("ok"):
        for it in res.get("items", []):
            it["pngUrl"] = out_url(it.get("png"))
            it["psdUrl"] = out_url(it.get("psd"))
        res["manifestUrl"] = out_url(str(Path(res.get("outputDir", "")) / "manifest.json")) if res.get("outputDir") else None
    return (502 if res.get("unreachable") else 200), res


class Handler(BaseHTTPRequestHandler):
    server_version = "KurokoStillsPage/0.1"

    def _host_ok(self):
        # Rejects DNS-rebinding: only requests addressed to this machine by loopback name.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = json.dumps(body, ensure_ascii=False).encode() if not isinstance(body, bytes) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"ok": False, "error": "bad host"})
        url = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(url.path)
        q = urllib.parse.parse_qs(url.query)
        try:
            if path in ("/", "/index.html"):
                return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/setup":
                return self._send(200, {"ok": True, **setup_info()})
            if path == "/api/status":
                job_id = q.get("job", [""])[0]
                if job_id and not re.match(r"^[A-Za-z0-9_-]{1,100}$", job_id):
                    return self._send(400, {"ok": False, "error": "bad job id"})
                return self._send(*job_status(job_id))
            if path.startswith("/out/"):
                return self._serve_out(path[len("/out/"):])
            if path.startswith("/fonts/"):
                files = list(CONFIG.get("fontFiles", {}).values())
                i = path[len("/fonts/"):]
                if i.isdigit() and int(i) < len(files) and Path(files[int(i)]).suffix.lower() in FONT_TYPES:
                    f = Path(files[int(i)])
                    return self._send(200, f.read_bytes(), FONT_TYPES[f.suffix.lower()])
            if path.startswith("/logos/"):
                name = path[len("/logos/"):]
                f = PV.LOGOS / name
                if re.match(r"^[A-Za-z0-9_-]{1,80}\.png$", name) and f.is_file():
                    return self._send(200, f.read_bytes(), "image/png")
        except Exception as e:  # keep the server up; report the problem to the page
            return self._send(500, {"ok": False, "error": f"server error: {e}"})
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {"ok": False, "error": "bad host"})
        # JSON-only POSTs force a CORS preflight from other sites, which this server never answers.
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._send(415, {"ok": False, "error": "send JSON"})
        route = urllib.parse.urlsplit(self.path).path
        if route not in ("/api/render", "/api/preview"):
            return self._send(404, {"ok": False, "error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64_000:
                return self._send(413, {"ok": False, "error": "request too large"})
            payload = json.loads(self.rfile.read(n) or b"{}")
            return self._send(*(preview(payload) if route == "/api/preview" else start_render(payload)))
        except UnicodeDecodeError:
            return self._send(400, {"ok": False, "error": "send text as UTF-8"})
        except json.JSONDecodeError:
            return self._send(400, {"ok": False, "error": "bad JSON"})
        except Exception as e:
            return self._send(500, {"ok": False, "error": f"server error: {e}"})

    def _serve_out(self, rel):
        target = (OUT / rel).resolve()
        try:
            target.relative_to(OUT)
        except ValueError:
            return self._send(404, {"ok": False, "error": "not found"})
        ctype = SERVED_TYPES.get(target.suffix.lower())
        if not ctype or not target.is_file():
            return self._send(404, {"ok": False, "error": "not found"})
        extra = {"Content-Disposition": f'attachment; filename="{target.name}"'} if target.suffix.lower() == ".psd" else None
        self._send(200, target.read_bytes(), ctype, extra)

    def log_message(self, fmt, *args):
        if "/api/status" not in self.path and "/api/preview" not in self.path:  # polling every 2 s would drown the log
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))


def main():
    global RC_HOST
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--rc-host", default=RC_HOST, help="Remote Control host:port (default %(default)s)")
    a = ap.parse_args()
    RC_HOST = a.rc_host
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"Kuroko Stills producer page: http://127.0.0.1:{a.port}/  (Remote Control at {RC_HOST}; Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
