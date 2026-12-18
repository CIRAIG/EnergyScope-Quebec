"""Web server (standard library only): serves the pages, queues jobs, relays the worker's answers, keeps the history.
python server.py   ->   http://localhost:8000
"""

import calendar
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "backend"))  # the modules of the backend
import fingerprint
import layers
import schema
import xlsx
from config import CACHE_DIR, DATA, ID, JOBS, JOBS_DIR, Q, RUNS_DIR
from modeldata import LAYERS, allparams_body, catalog, demand_catalog, flow_layers, flow_table, infrastructure, layer_list, prune_layer_refs, tech_layers, variants_of
from modeldata import *  # noqa: F401,F403  (the page's data, also reached as server.X by the tests)
from validation import *  # noqa: F401,F403
from validation import TORNADO, _no_cells, descs_of, scenario_of, sweep_light, validate, validate_base, validate_cells, validate_layer, validate_sweep, validate_tornado, version_of

PORT = int(os.environ.get("PORT", 8000))


def _plotly_js():
    """plotly.min.js shipped with the installed plotly package (served locally: works offline)."""
    import plotly

    return Path(plotly.__file__).parent / "package_data" / "plotly.min.js"


PLOTLY = _plotly_js()


def clean(o):
    """json.dumps writes Infinity / NaN, which browsers cannot read: turn them into null (an infinite solver gap means "no bound")."""
    if isinstance(o, float):
        return o if o == o and o not in (float("inf"), float("-inf")) else None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


def dumps(o):
    return json.dumps(clean(o))


def clean_name(n):
    return re.sub(r"[<>&\"\x00-\x1f]", "", str(n or "")).strip()[:60]


def pick_folder(name, jid):
    """Folder of the dashboard of a pathway run: the name chosen by the user, made safe and unique, else run_<id>."""
    base = re.sub(
        r"[^A-Za-z0-9_-]+", "_", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    ).strip("_")[:40]
    if not base:
        return f"run_{jid}"
    taken = {j.get("folder") for j in JOBS.values()} | {"reference"} | {p.name for p in (RUNS_DIR).glob("*")}
    f, n = base, 2
    while f in taken:
        f, n = f"{base}_{n}", n + 1
    return f


SAFE_DIR = re.compile(r"^[A-Za-z0-9_-]{1,60}$")


def drop_dashboard(jid):
    f = JOBS.get(jid, {}).get("folder") or f"run_{jid}"
    if SAFE_DIR.match(f) and not f.startswith("reference"):
        shutil.rmtree(RUNS_DIR / f, ignore_errors=True)


def dash_label(jid, j):
    """How a run is called in the selector of the dashboards: its name, else a summary of its changes with its folder."""
    f = j.get("folder") or f"run_{jid}"
    if j.get("name"):
        return j["name"]
    d = descs_of(j)
    short = "Reference parameters" if not d else (d[0] if len(d) == 1 else f"{d[0]} (+{len(d) - 1} more)")
    if len(short) > 60:
        short = short[:57].rstrip() + "..."
    return f"{short} ({f})"


def gc_runs():
    """Remove the dashboards that belong to no run any more (a deleted run must not stay in the selector of the others)."""
    keep = {"reference"} | {(j.get("folder") or f"run_{i}") for i, j in JOBS.items()}
    for p in (RUNS_DIR).glob("*"):
        if p.is_dir() and p.name not in keep and not p.name.startswith("reference_L") and SAFE_DIR.match(p.name):
            shutil.rmtree(p, ignore_errors=True)


def dashboard_page(path):
    """A dashboard page with the list of runs of its selector made current: only runs that exist, named as in this site."""
    rel = path.relative_to(RUNS_DIR).parts
    own = rel[0]
    html = path.read_text(encoding="utf8")
    runs = [
        (i, j)
        for i, j in sorted(JOBS.items(), key=lambda kv: -kv[1].get("created", 0))
        if j.get("mode") == "pathway"
        and j.get("status") == "done"
        and (RUNS_DIR / (j.get("folder") or f"run_{i}") / "graphs" / "index.html").exists()
    ]
    names = [dash_label(i, j) for i, j in runs]
    labels = {}  # the selector shows the folder name of each run (short): the name given by the user, or run_<id>
    layered = sorted(p.name for p in RUNS_DIR.glob("reference_L*") if (p / "graphs" / "index.html").exists())  # references with a partner's layer
    cases = [c for c in ["reference"] + layered + [j.get("folder") or f"run_{i}" for i, j in runs] if c != own]

    def put(name, value, text):
        return re.sub(rf"^const {name} = .*$", lambda m: f"const {name} = {value};", text, count=1, flags=re.M)

    safe = lambda o: dumps(o).replace("</", "<" + chr(92) + "/")
    return put("CASELABELS", safe(labels), put("CASES", safe(cases), html))


def save(jid):
    (JOBS_DIR / f"{jid}.json").write_text(dumps(JOBS[jid]), encoding="utf8")


def load_history():
    for f in sorted(JOBS_DIR.glob("*.json")):
        try:
            j = json.loads(f.read_text(encoding="utf8"))
        except ValueError:
            continue
        if j.get("status") in ("queued", "running") and j.get("kind") == "sweep" and j.get("steps_done"):
            j.update(
                status="paused",
                message="Interrupted (server or machine stopped): press Resume to continue",
                pause_requested=False,
            )  # finished runs were saved step by step
            f.write_text(dumps(j), encoding="utf8")
        if j.get("status") in (
            "queued",
            "running",
        ):  # the server stopped while this run was in progress: say so, do not lose it silently
            j.update(
                status="error",
                finished=time.time(),
                error="Interrupted: the server was restarted while this run was in progress. Launch it again.",
            )
            f.write_text(dumps(j), encoding="utf8")
        JOBS[f.stem] = j


def refvalues():
    """Standard value of each cost / limit (refvalues.json, built by build_refvalues.py) and the use of every resource in the reference runs."""
    f = HERE / "data" / "refvalues.json"
    out = {
        "values": json.loads(f.read_text(encoding="utf8")) if f.exists() else {},
        "use": {},
        "defaults": {k: p.get("ref_default") for k, p in schema.PARAMS.items() if p["kind"] == "let"},
    }
    fp = HERE / "data" / "refvalues_pathway.json"  # the values as the PATHWAY model loads them (its own data file overrides some)
    out["values_pathway"] = json.loads(fp.read_text(encoding="utf8")) if fp.exists() else {}
    try:
        txt = (HERE.parents[1] / "pathway" / "model" / "PES_data_pathway.dat").read_text(
            encoding="utf8", errors="ignore"
        )
        txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)  # commented-out blocks do not count
        out["transition"] = {
            m.group(1): float(m.group(2))
            for m in re.finditer(r"^\s*let\s+(limit_\w+|max_share_cost_phase)\s*:=\s*([-0-9.eE+]+)", txt, re.M)
        }
        # per-year values of the pathway data (not read by the snapshot dump): e.g. the carbon capture limit
        names = "|".join(k for k, p in schema.system_params().items() if p.get("pathway_only"))
        out["by_year"] = {}
        for k in schema.system_params():  # per-year values of the pathway model, as loaded
            for y, ps in out["values_pathway"].items():
                if k in ps and f"YEAR_{y}" in ps[k]:
                    out["by_year"].setdefault(k, {})[y] = ps[k][f"YEAR_{y}"]
        for m in re.finditer(r"^\s*let\s+(" + names + r")\s*\[\s*[\"']YEAR_(\d+)[\"']\s*\]\s*:=\s*([-0-9.eE+]+)", txt, re.M):
            out["by_year"].setdefault(m.group(1), {}).setdefault(m.group(2), float(m.group(3)))  # only when the pathway values are not built yet
    except OSError:
        out["transition"] = {}
        out["by_year"] = {}
    for c in (
        (CACHE_DIR).glob("base_*.json") if fingerprint.cache_state(CACHE_DIR) != "stale" else []
    ):  # a reference computed from older data or code is not shown
        if "_L" in c.stem:  # a reference computed with a layer: not the model's own reference
            continue
        try:
            b = json.loads(c.read_text(encoding="utf8"))
        except ValueError:
            continue
        if "use" in b:
            out["use"]["pathway" if c.stem == "base_pathway" else c.stem[5:]] = b["use"]
        if c.stem == "base_pathway" and "gwp_y" in b:
            out["pathway_emissions"] = {"yearly": b["gwp_y"], "total": b.get("gwp")}  # for the budget slider
    return out


def light(j):
    """A job without its (large) result: what the history list needs."""
    d = {k: v for k, v in j.items() if k not in ("result", "provenance")}
    d["params"] = _no_cells(d.get("params"))
    d["version"] = version_of(j)
    if j.get("mode") == "pathway":
        d["dash_label"] = dash_label(j.get("id", ""), j)
    r = j.get("result")
    if r:
        d["summary"] = {
            "cost": r["mine"]["cost"],
            "gwp": r["mine"]["gwp"],
            "base_cost": r["base"]["cost"],
            "base_gwp": r["base"]["gwp"],
            "limit_hit": r["mine"].get("limit_hit", False),
            "seconds": r["mine"]["seconds"],
            "solver_s": r["mine"].get("solver_s"),
            "gap": r["mine"].get("gap"),
        }
    return d


WORKER = {"proc": None}


def start_worker():
    """(Re)starts the worker process; a reader thread relays its answers. Called at start-up and after a run is stopped."""
    w = subprocess.Popen(
        [sys.executable, str(HERE / "backend" / "worker.py")],
        env=dict(os.environ, ESQC_WEBDEMO_DATA=str(DATA)),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=open(DATA / "worker.log", "w"),
        text=True,
    )
    WORKER["proc"] = w
    WORKER["code_fp"] = fingerprint.fp("code")

    def reader():
        for line in w.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue  # noise on stdout
            if not isinstance(m, dict):
                continue
            j = JOBS.get(m.get("id"))
            if not j or j["status"] == "cancelled":
                continue
            if m.get("done"):
                paused = bool(
                    (m.get("result") or {}).get("paused")
                )  # a sweep that stopped between two runs at the user's request
                j.update(
                    status="error" if "error" in m else "paused" if paused else "done",
                    finished=time.time(),
                    **{k: m[k] for k in ("result", "error") if k in m},
                )
                if paused:
                    j["message"] = "Paused"
                save(m["id"])
            else:
                j.update(message=m["progress"], phase_started=time.time())
                if "step" in m:
                    j.setdefault("steps_done", []).append(m["step"])  # a sweep: results shown while it runs
                    save(m["id"])  # and kept on disk, so an interrupted analysis can be resumed
        if getattr(w, "intentional", False):
            return  # stopped on purpose (Stop button, quit)
        for jid, j in JOBS.items():  # the process ended by itself (crash, out of memory): do not leave the queue stuck
            if j["status"] == "running":
                j.update(
                    status="error",
                    finished=time.time(),
                    error="The calculation process stopped unexpectedly (most likely out of memory). Close other programs and try again; a pathway needs several GB of free memory.",
                )
                save(jid)
        time.sleep(1)
        start_worker()

    threading.Thread(target=reader, daemon=True).start()


def worker_loop():
    start_worker()
    while True:  # one job at a time: the queue is the point of the architecture
        jid = Q.get()
        if JOBS[jid]["status"] != "queued":
            continue  # cancelled while waiting
        if WORKER.get("code_fp") != fingerprint.fp(
            "code"
        ):  # the model code was edited: Julia and Python hold the old version in memory, so reload them
            w = WORKER["proc"]
            w.intentional = True
            w.kill()
            w.wait()
            start_worker()
        JOBS[jid].update(
            provenance=fingerprint.provenance(),  # the exact version of the model this run uses (the worker was just reloaded if the code changed)
            status="running",
            started=time.time(),
            phase_started=time.time(),
            message="Starting (Julia loads on the first job, 1-2 min)...",
        )
        save(jid)
        w = WORKER["proc"]
        try:
            w.stdin.write(
                dumps(
                    {
                        "id": jid,
                        "mode": JOBS[jid]["mode"],
                        "year": JOBS[jid]["year"],
                        "params": JOBS[jid]["params"],
                        "folder": JOBS[jid].get("folder"),
                        "kind": JOBS[jid].get("kind"),
                        "resume": JOBS[jid].get("resume_steps"),
                    }
                )
                + chr(10)
            )
            w.stdin.flush()
        except OSError:
            JOBS[jid].update(
                status="error", finished=time.time(), error="The calculation process was not running. Please try again."
            )
            save(jid)  # the worker's reader restarts it
        while JOBS[jid]["status"] == "running":
            threading.Event().wait(0.3)


def cancel(jid):
    """Stops a queued job (just dropped from the queue) or a running one (the worker is killed and restarted:
    the solver cannot be interrupted cleanly, and the next run reloads Julia)."""
    j = JOBS[jid]
    was = j["status"]
    j.update(status="cancelled", finished=time.time(), message="Stopped by the user")
    if was == "running":
        w = WORKER["proc"]
        w.intentional = True
        w.kill()
        w.wait()
        start_worker()
        drop_dashboard(jid)  # partial dashboard
    save(jid)


SEEN = {"t": time.time()}  # last request from a page: the application quits by itself when no page is open any more
DISK_LIMIT_GB = float(os.environ.get("ESQC_WEBDEMO_DISK_WARN_GB", 10))
_DISK = {"t": 0, "gb": 0.0}


_STALE = {"t": 0, "v": []}


def stale_lists():
    """Lists built from the data (catalog.json, refvalues.json) that no longer match it: a developer changed the data and did not rebuild them."""
    if time.time() - _STALE["t"] > 30:
        _STALE["v"] = fingerprint.stale_built()
        _STALE["t"] = time.time()
    return _STALE["v"]


def export_sheets(jid, j):
    """The results of a finished run (or analysis) as sheets of an Excel file: [(sheet name, [header, row, ...])]."""
    r = j["result"]
    sw = j.get("kind") == "sweep"
    path = j["mode"] == "pathway"
    info = [
        ["Field", "Value"],
        ["Run", j.get("name") or jid],
        ["Calculation", "Pathway 2020-2050" if path else f"Snapshot {j['year']}"],
        ["Started", time.strftime("%Y-%m-%d %H:%M", time.localtime(j.get("created", 0)))],
    ]
    prov = j.get("provenance")
    if prov:
        g = prov.get("git") or {}
        info.append(["Model version (data / code)", f"{prov['data']} / {prov['code']}"])
        info.append(["Git commit", (g.get("commit") or "unknown") + (" (with uncommitted changes)" if g.get("dirty") else "")])
        ch = fingerprint.changed_since(prov)
        info.append(["Model changed since this run", ("yes: " + ", ".join(ch)) if ch else "no"])
    if sw:
        info.append(["Analysis", r.get("what", "")])
        rows = [["Value", "Description", "Status", "Cost (M$CAD)", "Emissions (kt CO2-eq)", "Seconds"]] + [
            [s.get("value"), s.get("desc"), s.get("status"), s.get("cost"), s.get("gwp"), s.get("seconds")]
            for s in r["steps"]
        ]
        techs = sorted({t for s in r["steps"] for t in (s.get("cap") or {})})
        cap = [["Technology (GW)"] + [f"{s.get('value'):g}" for s in r["steps"]]] + [
            [t] + [(s.get("cap") or {}).get(t) for s in r["steps"]] for t in techs
        ]
        return [("Run info", info), ("Steps", rows), ("Capacities", cap)]
    b, m = r["base"], r["mine"]

    def pct(a, c):
        return None if not a else 100 * (c / a - 1)

    info += [
        ["Solver status", m.get("status")],
        ["Solver time (s)", m.get("solver_s") if m.get("solver_s") is not None else m.get("seconds")],
        ["Relative gap", m.get("gap")],
    ]
    summary = [
        ["Indicator", "Reference", "This run", "Change (%)"],
        ["Transition cost (M$CAD)" if path else "Total cost (M$CAD)", b["cost"], m["cost"], pct(b["cost"], m["cost"])],
        [
            "Cumulated emissions (kt CO2-eq)" if path else "Emissions (kt CO2-eq)",
            b["gwp"],
            m["gwp"],
            pct(b["gwp"], m["gwp"]),
        ],
    ]
    scen = [["Change made to the reference scenario"]] + [[d] for d in descs_of(j)]
    if not descs_of(j):
        scen.append(["None: this is the reference scenario"])
    both = lambda k: sorted(set(b.get(k) or {}) | set(m.get(k) or {}))
    capk = "cap_all" if "cap_all" in b and "cap_all" in m else "cap"
    cap = [
        [
            ("Capacity in 2050 (GW)" if path else "Installed capacity (GW)")
            + ("" if capk == "cap_all" else ", 10 largest only"),
            "Reference",
            "This run",
        ]
    ] + sorted(
        ([t, (b.get(capk) or {}).get(t), (m.get(capk) or {}).get(t)] for t in both(capk)), key=lambda x: -(x[2] or 0)
    )
    sheets = [("Run info", info), ("Summary", summary), ("Scenario", scen), ("Capacities", cap)]
    if path:
        ys = sorted({int(y) for y in list(b["cost_y"]) + list(m["cost_y"])})
        g = lambda d, y: (d.get(y) if y in d else d.get(str(y)))
        sheets.append(
            (
                "Yearly",
                [
                    [
                        "Year",
                        "Cost, reference (M$CAD)",
                        "Cost, this run",
                        "Emissions, reference (kt CO2-eq)",
                        "Emissions, this run",
                    ]
                ]
                + [[y, g(b["cost_y"], y), g(m["cost_y"], y), g(b["gwp_y"], y), g(m["gwp_y"], y)] for y in ys],
            )
        )
        use = lambda d, y: (g(d.get("use") or {}, y) or {})
        rows = [["Year", "Resource (GWh)", "Reference", "This run"]]
        for y in ys:
            ub, um = use(b, y), use(m, y)
            rows += [[y, k, ub.get(k), um.get(k)] for k in sorted(set(ub) | set(um))]
        if len(rows) > 1:
            sheets.append(("Resource use", rows))
        pb, pm = b.get("prod_y") or {}, m.get("prod_y") or {}
        rows = [["Year", "Category", "Technology", "Unit", "Reference", "This run"]]
        for y in ys:
            cb, cm = g(pb, y) or {}, g(pm, y) or {}
            for c in sorted(set(cb) | set(cm)):
                unit = "Gtkm" if c == "MOB_FREIGHT" else "Gpkm" if c.startswith("MOB") else "TWh"
                tb, tm = cb.get(c, {}), cm.get(c, {})
                rows += [[y, c, t, unit, tb.get(t), tm.get(t)] for t in sorted(set(tb) | set(tm))]
        if len(rows) > 1:
            sheets.append(("Production", rows))
    else:
        rows = [["Resource (GWh)", "Reference", "This run"]] + [
            [k, (b.get("use") or b.get("res") or {}).get(k), (m.get("use") or m.get("res") or {}).get(k)]
            for k in sorted(set(b.get("use") or b.get("res") or {}) | set(m.get("use") or m.get("res") or {}))
        ]
        sheets.append(("Resource use", rows))
    return sheets


def data_gb():
    """Size of the results folder [GB], recomputed at most once a minute."""
    if time.time() - _DISK["t"] > 60:
        _DISK["gb"] = sum(f.stat().st_size for f in DATA.rglob("*") if f.is_file()) / 1e9
        _DISK["t"] = time.time()
    return _DISK["gb"]


def idle_watch(minutes):
    """Quit when no page has talked to the server for `minutes` and no run is queued or running (set by launch.py only)."""
    while True:
        time.sleep(20)
        busy = any(j["status"] in ("queued", "running") for j in JOBS.values())
        if not busy and time.time() - SEEN["t"] > 60 * minutes:
            quit_now()


def bye_watch():
    """The page announced it is closing (beacon on pagehide). Wait a little: a reload or another open page talks to the server again and
    cancels this; otherwise quit, unless a run is queued or running (the idle watch then quits once it is over)."""
    t0 = time.time()
    time.sleep(20)
    if SEEN["t"] > t0:
        return
    if not any(j["status"] in ("queued", "running") for j in JOBS.values()):
        quit_now()


def quit_now():
    w = WORKER.get("proc")
    if w and w.poll() is None:
        w.intentional = True
        w.kill()
    os._exit(0)


def index_page():
    """index.html with the schema (what the user may change, schema.py) written into it: the page needs it before anything else runs."""
    html = (HERE / "index.html").read_text(encoding="utf8")
    return html.replace(chr(34) + "__SCHEMA__" + chr(34), dumps(schema.public()).replace("</", "<" + chr(92) + "/"), 1)


class H(BaseHTTPRequestHandler):
    def local_only(self):
        """Refuses requests that do not come from our own page: a web site open in the same browser could otherwise send POSTs to
        localhost (shut down, delete, start runs), and a rebinding trick could read the data. Host and Origin must be this machine.
        """
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        origin = self.headers.get("Origin")
        ok = host in ("localhost", "127.0.0.1", "::1") and (
            not origin or re.fullmatch(r"http://(localhost|127\.0\.0\.1)(:\d+)?", origin)
        )
        if not ok:
            self.send("forbidden", "text/plain", 403)
        return ok

    def send(self, body, ctype="application/json", code=200):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self.local_only():
            return
        SEEN["t"] = time.time()
        path = self.path.split("?")[0]
        if path == "/":
            self.send(index_page(), "text/html; charset=utf-8")
        elif path == "/schema":
            self.send(dumps(schema.public()))
        elif path in ("/assets/icon.png", "/favicon.ico"):
            self.send((HERE / "assets" / "icon.png").read_bytes(), "image/png")
        elif path == "/plotly.min.js":
            self.send(PLOTLY.read_bytes(), "application/javascript")
        elif path == "/ping":
            self.send(dumps({"ok": True}))
        elif path == "/status":
            self.send(
                dumps(
                    {
                        "data_gb": round(data_gb(), 2),
                        "limit_gb": DISK_LIMIT_GB,
                        "warn": data_gb() > DISK_LIMIT_GB,
                        "folder": str(DATA),
                        "stale": stale_lists(),
                    }
                )
            )
        elif path.startswith("/export/") and path.endswith(".xlsx"):
            jid = path[8:-5]
            j = JOBS.get(jid)
            if not ID.match(jid) or not j or j["status"] not in ("done", "paused") or not j.get("result"):
                return self.send("nothing to export", "text/plain", 404)
            name = (
                re.sub(
                    r"[^A-Za-z0-9_-]+",
                    "_",
                    unicodedata.normalize("NFKD", j.get("name") or f"{j['mode']}_{j['year']}")
                    .encode("ascii", "ignore")
                    .decode(),
                ).strip("_")[:40]
                or "run"
            )
            body = xlsx.workbook(export_sheets(jid, j))
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            self.send_header("Content-Disposition", f'attachment; filename="ESQC_{name}_{jid}.xlsx"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/catalog":
            self.send(dumps(dict(catalog()[0], layers=tech_layers(), infra=infrastructure())))
        elif path == "/layers":
            self.send(dumps(layer_list()))
        elif path.startswith("/layers/"):
            try:
                self.send(dumps(LAYERS.read(urllib.parse.unquote(path[8:]))))
            except Exception as e:
                self.send(dumps({"error": str(e)}), code=404)
        elif path.startswith("/flows/"):
            t = urllib.parse.unquote(path[7:])
            rows = flow_table().get(t) or next((flow_table()[v] for v in variants_of(t) if flow_table().get(v)), [])  # a vehicle: its first distance variant
            self.send(dumps({"rows": rows, "layers": sorted(flow_layers()), "variants": variants_of(t)}))
        elif path == "/allparams":
            self.send(allparams_body(), "application/json")
        elif path == "/refvalues":
            self.send(dumps(refvalues()))
        elif path == "/jobs":
            self.send(
                dumps(
                    sorted(
                        (light(dict(j, id=i)) for i, j in JOBS.items() if j.get("kind") != "sweep"),
                        key=lambda j: -j.get("created", 0),
                    )
                )
            )
        elif path == "/sweeps":
            self.send(
                dumps(
                    sorted(
                        (
                            sweep_light(dict(j, id=i))
                            for i, j in JOBS.items()
                            if j.get("kind") == "sweep" and not j["params"].get("tornado")
                        ),
                        key=lambda j: -j.get("created", 0),
                    )
                )
            )
        elif path == "/tornados":
            self.send(
                dumps(
                    sorted(
                        (
                            sweep_light(dict(j, id=i))
                            for i, j in JOBS.items()
                            if j.get("kind") == "sweep" and j["params"].get("tornado")
                        ),
                        key=lambda j: -j.get("created", 0),
                    )
                )
            )
        elif path == "/demand":
            self.send(dumps(demand_catalog()))
        elif path == "/tornado_items":
            self.send(dumps([{"id": k, "label": v[0]} for k, v in TORNADO.items()]))
        elif path.startswith(
            "/static/"
        ):  # the page's scripts and stylesheet (static/): re-read at every request, so an edit shows on reload
            root = (HERE / "static").resolve()
            f = (root / path[8:]).resolve()
            if root in f.parents and f.is_file():
                self.send(
                    f.read_bytes(),
                    {".js": "application/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}.get(
                        f.suffix, "application/octet-stream"
                    ),
                )
            else:
                self.send("not found", "text/plain", 404)
        elif path.startswith("/runs/"):  # dashboards written by the worker
            root = (RUNS_DIR).resolve()
            f = (root / path[6:].lstrip("/")).resolve()
            if root in f.parents and f.is_file() and f.name == "index.html" and f.parent.name == "graphs":
                self.send(dashboard_page(f).encode(), "text/html; charset=utf-8")
            elif root in f.parents and f.is_file():
                self.send(f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            else:
                self.send("not found", "text/plain", 404)
        elif path.startswith("/job/"):
            j = JOBS.get(path[5:])
            self.send(dumps(dict(j, id=path[5:]) if j else {"status": "unknown"}), code=200 if j else 404)
        else:
            self.send("not found", "text/plain", 404)

    def do_POST(self):
        if not self.local_only():
            return
        SEEN["t"] = time.time()
        if self.path == "/run":
            try:
                raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mode, year, p = validate(raw)
            except Exception as e:
                return self.send(dumps({"error": f"invalid input: {e}"}), code=400)
            jid = uuid.uuid4().hex[:8]
            name = clean_name(raw.get("name"))
            JOBS[jid] = {
                "status": "queued",
                "mode": mode,
                "year": year,
                "params": p,
                "created": time.time(),
                "message": f"{Q.qsize()} job(s) ahead",
                "name": name,
                "folder": pick_folder(name, jid) if mode == "pathway" else None,
                "request": scenario_of(raw),
            }
            save(jid)
            Q.put(jid)
            self.send(dumps({"id": jid, "folder": JOBS[jid]["folder"]}))
        elif self.path in ("/layers/save", "/layers/delete"):
            try:
                raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                name = clean_name(raw["name"])
                if self.path.endswith("delete"):
                    LAYERS.delete(name)
                else:
                    LAYERS.save(name, validate_cells(raw["cells"]))
                prune_layer_refs()
            except Exception as e:
                return self.send(dumps({"error": f"{type(e).__name__}: {e}"}), code=400)
            self.send(dumps(layer_list()))
        elif self.path == "/validate":  # a scenario file loaded in the page: check it without running it
            try:
                raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                validate(raw)
            except Exception as e:
                return self.send(dumps({"error": f"{type(e).__name__}: {e}"}), code=400)
            self.send(dumps({"ok": True}))
        elif self.path == "/sweep":
            try:
                raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mode, year, p = validate_sweep(raw)
                p["scenario"] = validate_base(raw, mode, year)
                p["layer"] = validate_layer(raw.get("layer"))
            except Exception as e:
                return self.send(dumps({"error": f"invalid input: {e}"}), code=400)
            jid = uuid.uuid4().hex[:8]
            JOBS[jid] = {
                "status": "queued",
                "kind": "sweep",
                "mode": mode,
                "year": year,
                "params": p,
                "created": time.time(),
                "message": f"{Q.qsize()} job(s) ahead",
                "name": clean_name(raw.get("name")),
                "folder": None,
            }
            save(jid)
            Q.put(jid)
            self.send(dumps({"id": jid}))
        elif self.path == "/tornado":
            try:
                raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mode, year, p = validate_tornado(raw)
                p["scenario"] = validate_base(raw, mode, year)
                p["layer"] = validate_layer(raw.get("layer"))
            except Exception as e:
                return self.send(dumps({"error": f"invalid input: {e}"}), code=400)
            jid = uuid.uuid4().hex[:8]
            JOBS[jid] = {
                "status": "queued",
                "kind": "sweep",
                "mode": mode,
                "year": year,
                "params": p,
                "created": time.time(),
                "message": f"{Q.qsize()} job(s) ahead",
                "name": clean_name(raw.get("name")),
                "folder": None,
            }
            save(jid)
            Q.put(jid)
            self.send(dumps({"id": jid}))
        elif self.path == "/bye":  # beacon sent when the page is closed (only the launcher's server obeys)
            self.send(dumps({"ok": True}))
            if os.environ.get("ESQC_AUTOQUIT"):
                SEEN["t"] = time.time() - 0.001
                threading.Thread(target=bye_watch, daemon=True).start()
        elif self.path == "/shutdown":  # "Quit" button: stop the worker and the server
            busy = [i for i, j in JOBS.items() if j["status"] in ("queued", "running")]
            if busy and self.headers.get("X-Force") != "1":
                return self.send(dumps({"error": "busy", "jobs": len(busy)}), code=409)
            self.send(dumps({"ok": True}))

            def bye():
                time.sleep(0.3)
                quit_now()

            threading.Thread(target=bye, daemon=True).start()
        elif self.path.startswith("/rerun/"):  # a new run with exactly the same (already validated) settings
            jid = self.path[7:]
            j = JOBS.get(jid)
            if not ID.match(jid) or not j or j["status"] not in ("done", "error", "cancelled"):
                return self.send(dumps({"error": "cannot rerun"}), code=400)
            nid = uuid.uuid4().hex[:8]
            sweep = j.get("kind") == "sweep"
            new = {
                "status": "queued",
                "mode": j["mode"],
                "year": j["year"],
                "params": json.loads(json.dumps(j["params"])),
                "created": time.time(),
                "message": f"{Q.qsize()} job(s) ahead",
                "name": j.get("name", ""),
                "folder": None,
                "request": j.get("request"),
            }
            if sweep:
                new["kind"] = "sweep"
            elif j["mode"] == "pathway":
                new["folder"] = pick_folder(new["name"], nid)
            JOBS[nid] = new
            save(nid)
            Q.put(nid)
            self.send(dumps({"id": nid, "sweep": sweep}))
        elif self.path.startswith("/rename/"):
            jid = self.path[8:]
            if not ID.match(jid) or jid not in JOBS:
                return self.send(dumps({"error": "unknown run"}), code=400)
            try:
                JOBS[jid]["name"] = clean_name(
                    json.loads(self.rfile.read(int(self.headers["Content-Length"]))).get("name")
                )
            except Exception as e:
                return self.send(dumps({"error": f"invalid input: {e}"}), code=400)
            save(jid)
            self.send(dumps({"ok": True, "name": JOBS[jid]["name"]}))
        elif self.path.startswith("/cancel/"):
            jid = self.path[8:]
            if not ID.match(jid) or JOBS.get(jid, {}).get("status") not in ("queued", "running", "paused"):
                return self.send(dumps({"error": "cannot cancel"}), code=400)
            cancel(jid)
            self.send(dumps({"ok": True}))
        elif self.path.startswith("/pause/"):  # a sweep stops after the run in progress; its finished runs are kept
            jid = self.path[7:]
            j = JOBS.get(jid)
            if not ID.match(jid) or not j or j.get("kind") != "sweep" or j["status"] != "running":
                return self.send(dumps({"error": "cannot pause"}), code=400)
            (CACHE_DIR / f"pause_{jid}").write_text("1")
            j.update(pause_requested=True, message="Pausing after the run in progress...")
            save(jid)
            self.send(dumps({"ok": True}))
        elif self.path.startswith("/resume/"):
            jid = self.path[8:]
            j = JOBS.get(jid)
            if not ID.match(jid) or not j or j["status"] != "paused":
                return self.send(dumps({"error": "cannot resume"}), code=400)
            (CACHE_DIR / f"pause_{jid}").unlink(missing_ok=True)
            done = list((j.get("result") or {}).get("steps") or j.get("steps_done") or [])
            j.pop("result", None)
            j.pop("pause_requested", None)
            j.update(status="queued", resume_steps=done, steps_done=done, message=f"{Q.qsize()} job(s) ahead")
            save(jid)
            Q.put(jid)
            self.send(dumps({"ok": True}))
        elif self.path.startswith("/delete/"):
            jid = self.path[8:]
            if not ID.match(jid) or JOBS.get(jid, {}).get("status") not in ("done", "error", "cancelled", "paused"):
                return self.send(dumps({"error": "cannot delete"}), code=400)
            drop_dashboard(jid)
            JOBS.pop(jid)
            (JOBS_DIR / f"{jid}.json").unlink(missing_ok=True)
            gc_runs()
            self.send(dumps({"ok": True}))
        else:
            self.send("not found", "text/plain", 404)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer.allow_reuse_address = (
        os.name != "nt"
    )  # Windows: SO_REUSEADDR would let several servers share one port
    httpd = ThreadingHTTPServer(
        ("127.0.0.1", PORT), H
    )  # bound first: a second copy stops here, before it starts a worker
    load_history()
    gc_runs()
    threading.Thread(target=worker_loop, daemon=True).start()
    if os.environ.get("ESQC_AUTOQUIT"):
        threading.Thread(target=idle_watch, args=(float(os.environ["ESQC_AUTOQUIT"]),), daemon=True).start()
    print(f"EnergyScope-Quebec demo on http://localhost:{PORT}  (Ctrl+C to stop)")
    httpd.serve_forever()
