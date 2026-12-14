"""Start a Kuroko Stills job in the running Unreal editor over the Remote Control HTTP API and wait for it.

    python tools/stills_trigger.py render data/sample_lower_third.json
    python tools/stills_trigger.py status [job id]

Standard library only. Exit code 0 = done, 1 = failed or refused, 2 = can't reach the editor.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

LIB = "/Game/Python/kuroko_stills_doors_PY.Default__KurokoStillsLib"  # defined in the UE project's Content/Python


def call(host, function, **params):
    body = json.dumps({"objectPath": LIB, "functionName": function, "parameters": params, "generateTransaction": False}).encode()
    req = urllib.request.Request(f"http://{host}/remote/object/call", data=body, method="PUT",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(json.loads(r.read())["ReturnValue"])
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"Remote Control refused the call ({e.code}): {e.read().decode(errors='replace')}"}


def summary(rec):
    lines = [f"job {rec['jobId']}: {rec['state']}" + (f" ({rec['error']})" if rec.get("error") else "")]
    lines += [f"  guardrail flag: {g}" for g in rec.get("guardrailFlags", [])]
    for it in rec["items"]:
        flags = []
        if it.get("textFits") is False:
            flags.append("TEXT DOESN'T FIT")
        if it.get("insideTitleSafe") is False:
            flags.append("OUTSIDE TITLE-SAFE")
        lines.append(f"  {it['id']:<12} {it['state'].upper() if it['state'] == 'blocked' else it['state']:<14} {' '.join(flags)}")
        for n in it.get("blockedBy", []) + it.get("flags", []) + it.get("notes", []):
            lines.append(f"      - {n}")
    if rec["state"] == "done":
        lines.append(f"output: {rec['outputDir']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1:30010")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("job", help="job file, relative to U:/Kuroko_Stills or absolute (must be under data/)")
    r.add_argument("--no-wait", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("job_id", nargs="?", default="")
    a = ap.parse_args()

    try:
        if a.cmd == "status":
            rec = call(a.host, "job_status", job_id=a.job_id)
        else:
            start = call(a.host, "start_job", job_path=a.job)
            if not start.get("ok"):
                print("refused:", start.get("error"))
                return 1
            print("started", start["jobId"])
            rec = call(a.host, "job_status", job_id=start["jobId"])
            while not a.no_wait and rec.get("state") == "running":
                time.sleep(2)
                rec = call(a.host, "job_status", job_id=start["jobId"])
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        print(f"can't reach the Unreal editor's Remote Control API at {a.host}: {e}")
        return 2
    if not rec.get("ok"):
        print("error:", rec.get("error"))
        return 1
    print(summary(rec))
    return 0 if rec["state"] in ("done", "running") else 1


if __name__ == "__main__":
    sys.exit(main())
