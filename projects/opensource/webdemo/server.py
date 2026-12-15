"""Web server (standard library only): serves the pages, queues jobs, relays the worker's answers, keeps the history.
python server.py   ->   http://localhost:8000
"""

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
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fingerprint
import schema
import xlsx

PORT = int(os.environ.get("PORT", 8000))


def _plotly_js():
    """plotly.min.js shipped with the installed plotly package (served locally: works offline)."""
    import plotly

    return Path(plotly.__file__).parent / "package_data" / "plotly.min.js"


PLOTLY = _plotly_js()
# Everything a user produces (history, dashboards, cached reference runs, logs) lives outside the versioned code, in projects/opensource/out/webdemo (git-ignored)
DATA = Path(os.environ.get("ESQC_WEBDEMO_DATA") or HERE.parent / "out" / "webdemo")
DATA.mkdir(parents=True, exist_ok=True)
RUNS_DIR, CACHE_DIR = DATA / "runs", DATA / "cache"
RUNS_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)
JOBS_DIR = DATA / "jobs"
JOBS_DIR.mkdir(exist_ok=True)  # one JSON per finished job: the history survives a restart
JOBS, Q = {}, queue.Queue()
ID = re.compile(r"^[0-9a-f]{8}$")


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
    if SAFE_DIR.match(f) and f != "reference":
        shutil.rmtree(RUNS_DIR / f, ignore_errors=True)


def descs_of(j):
    p = j.get("params", {}) or {}
    return (
        list((p.get("carbon") or {}).get("descs", []))
        + [d["desc"] for d in p.get("demand", [])]
        + [t["desc"] for t in p.get("transition", [])]
        + [c["desc"] for c in p.get("changes", [])]
    )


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
        if p.is_dir() and p.name not in keep and SAFE_DIR.match(p.name):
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
    cases = [c for c in ["reference"] + [j.get("folder") or f"run_{i}" for i, j in runs] if c != own]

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
    f = HERE / "refvalues.json"
    out = {
        "values": json.loads(f.read_text(encoding="utf8")) if f.exists() else {},
        "use": {},
        "defaults": {k: p.get("ref_default") for k, p in schema.PARAMS.items() if p["kind"] == "let"},
    }
    try:
        txt = (HERE.parents[1] / "pathway" / "model" / "PES_data_pathway.dat").read_text(
            encoding="utf8", errors="ignore"
        )
        txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)  # commented-out blocks do not count
        out["transition"] = {
            m.group(1): float(m.group(2))
            for m in re.finditer(r"^\s*let\s+(limit_\w+|max_share_cost_phase)\s*:=\s*([-0-9.eE+]+)", txt, re.M)
        }
    except OSError:
        out["transition"] = {}
    for c in (
        (CACHE_DIR).glob("base_*.json") if fingerprint.cache_state(CACHE_DIR) != "stale" else []
    ):  # a reference computed from older data or code is not shown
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
    d = {k: v for k, v in j.items() if k != "result"}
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
        [sys.executable, str(HERE / "worker.py")],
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


_CATALOG = {"mtime": None, "cat": None, "pool": None}


def catalog():
    """(catalog, pool by kind): catalog.json is read again when it changes, so a rebuilt catalog needs no restart of the server."""
    f = HERE / "catalog.json"
    m = f.stat().st_mtime_ns
    if m != _CATALOG["mtime"]:
        cat = json.loads(f.read_text(encoding="utf8"))
        _CATALOG.update(
            mtime=m,
            cat=cat,
            pool={"tech": {x["id"]: x for x in cat["technologies"]}, "res": {x["id"]: x for x in cat["resources"]}},
        )
    return _CATALOG["cat"], _CATALOG["pool"]


#: what a user may change (schema.py): parameter -> (applies to, label, unit)
PARAMS = {k: (p["applies"], p["label"], p["unit"]) for k, p in schema.PARAMS.items()}
YEARS, FUTURE = schema.YEARS, schema.FUTURE  # a pathway scenario may only change FUTURE: 2020 and 2025 are historical
#: cumulative emission budgets 2020-2050 [kt CO2-eq]: key -> (value, IPCC scenario)
BUDGETS = {k: (b["kt"], b["note"]) for k, b in schema.BUDGETS.items()}


def validate_change(c, pathway):
    kind, label, unit = PARAMS[c["param"]]
    pool = catalog()[1][kind]
    scope = c["scope"]
    if scope == "item":
        assert c["target"] in pool
        items = [c["target"]]
        where = pool[c["target"]].get("label", c["target"])
    elif scope == "sub":
        items = [i for i, x in pool.items() if x["group"] == c["group"] and x["sub"] == c["sub"]]
        where = f'all {c["sub"]} ({len(items)})'
    elif scope == "group":
        items = [i for i, x in pool.items() if x["group"] == c["group"]]
        where = f'all {c["group"]} ({len(items)})'
    else:
        raise AssertionError("scope")
    assert 0 < len(items) <= 200, "no item"
    op = c["op"]
    assert op in ("mult", "set")
    v = float(c["value"])
    assert 0 <= v <= (10 if op == "mult" else 1e7), "value"
    years = c.get("years")
    if years is not None:
        assert pathway, "years"
        years = sorted({int(y) for y in years})
        assert years and all(y in FUTURE for y in years), "2020 and 2025 are historical years: they cannot be changed"
        if len(years) == len(FUTURE):
            years = None  # None = every year that can be changed (2030 to 2050 in a pathway)
    desc = (
        f"{label[0].upper()}{label[1:]} of {where}: "
        + (
            ("x" + f"{v:g}" + (" of the reference use" if c["param"].startswith("use_") else ""))
            if op == "mult"
            else f"set to {v:g} {unit}"
        )
        + (f" ({', '.join(map(str, years))})" if years else "")
    )
    return {"param": c["param"], "items": items, "op": op, "value": v, "years": years, "desc": desc}


#: transition parameters of the pathway: name -> (label, minimum, maximum), from schema.py
TRANSITION = {k: (t["label"], t["min"], t["max"]) for k, t in schema.TRANSITION.items()}
NO_PCT = tuple(k for k, t in schema.TRANSITION.items() if t["unit"] != "pct")


#: end-use demands (shared/data/EUD): which (end use, sector) pairs exist, and their reference values [GWh/y or Mpkm/y or Mtkm/y] by year
EUD_DIR = HERE.parents[2] / "shared" / "data" / "EUD"
DEMAND_RE = re.compile(
    r"let\s+end_uses_demand_year\['YEAR_(\d+)','(\w+)','(\w+)'\]\s*:=\s*([-0-9.eE+]+)(?:\s*\*\s*([-0-9.eE+]+))?"
)


def load_demand():
    ref = {}
    for f in sorted(EUD_DIR.glob("QC_eud_20*.dat")):
        for m in DEMAND_RE.finditer(f.read_text(encoding="utf8", errors="ignore")):
            y, layer, sector, v, k = int(m.group(1)), m.group(2), m.group(3), float(m.group(4)), float(m.group(5) or 1)
            ref.setdefault(y, {})[(layer, sector)] = v * k
    return ref


DEMAND_REF = load_demand()
DEMAND_PAIRS = sorted({k for y in DEMAND_REF.values() for k in y})


def demand_catalog():
    return {
        "pairs": [list(k) for k in DEMAND_PAIRS],
        "ref": {str(y): {f"{l}|{s}": v for (l, s), v in d.items()} for y, d in DEMAND_REF.items()},
    }


LAYER_NAMES = schema.LAYERS


def validate_demand(items, pathway):
    """Multiplier on the demand of one end use, in one sector or in all of them; pathway: for chosen future years."""
    out = []
    assert len(items) <= 25, "too many demand changes"
    for c in items:
        layer, sector = c["layer"], c.get("sector") or None
        sectors = [s for l, s in DEMAND_PAIRS if l == layer and (sector is None or s == sector)]
        assert sectors, "demand"
        v = float(c["value"])
        assert 0 <= v <= 10, "value"
        years = c.get("years")
        if years is not None:
            assert pathway, "years"
            years = sorted({int(y) for y in years})
            assert years and all(
                y in FUTURE for y in years
            ), "2020 and 2025 are historical years: they cannot be changed"
            if len(years) == len(FUTURE):
                years = None
        desc = (
            f"Demand for {LAYER_NAMES.get(layer, layer.replace('_', ' ')).lower()} ({sector.lower() if sector else 'all sectors'}): x{v:g}"
            + (f" ({', '.join(map(str, years))})" if years else "")
        )
        out.append({"layer": layer, "sectors": sectors, "value": v, "years": years, "desc": desc})
    return out


def validate_transition(items, pathway):
    out = {}
    assert len(items) <= len(TRANSITION), "too many transition settings"
    for t in items:
        assert pathway, "transition parameters only exist in a pathway"
        k = t["param"]
        lab, lo, hi = TRANSITION[k]
        v = float(t["value"])
        assert lo - 1e-9 <= v <= hi, f"{lab}: value out of range"
        what = f"{v:,g} M$CAD per phase" if k in NO_PCT else f"{round(v * 100, 2):g} %"
        out[k] = {"param": k, "value": v, "desc": f"{lab}: {what}"}
    return list(out.values())


def validate_carbon(c, pathway):
    """Carbon constraints: an optional cumulative budget (pathway) and emission caps by year."""
    c = c or {}
    out = {"budget": None, "caps": [], "descs": []}
    if c.get("budget") or c.get("budget_kt") is not None:
        assert pathway, "budget"
        if c.get("budget"):  # a preset (key of BUDGETS), as written by older scenario files
            assert c["budget"] in BUDGETS, "budget"
            kt, lab = BUDGETS[c["budget"]]
        else:  # any value, in kt CO2-eq (the page's slider)
            kt = float(c["budget_kt"])
            assert 1e4 <= kt <= 1e7, "budget value"
            kt = round(kt)
            lab = next((n for k, n in BUDGETS.values() if k == kt), "")
        out["budget"] = next((k for k, (v, _) in BUDGETS.items() if v == kt), "custom")
        out["budget_kt"] = kt
        out["descs"].append(f"Emission budget 2020-2050: {kt:,} kt CO2-eq" + (f" ({lab})" if lab else ""))
    caps = c.get("caps", [])
    assert len(caps) <= 10, "too many caps"
    for cap in caps:
        op = cap["op"]
        assert op in ("set", "mult", "none")
        years = cap.get("years")
        if pathway:
            years = sorted({int(y) for y in years})
            assert years and all(
                y in FUTURE for y in years
            ), "2020 and 2025 are historical years: they cannot be changed"
        else:
            assert years is None and op != "none", "snapshot cap"
        v = 0.0 if op == "none" else float(cap["value"])
        assert 0 <= v <= (10 if op == "mult" else 1e7), "value"
        what = (
            "no cap (removes the default cap)"
            if op == "none"
            else (f"x{v:g} of the reference emissions" if op == "mult" else f"{v:,g} kt CO2-eq")
        )
        desc = "Emission cap" + (f" {', '.join(map(str, years))}" if years else "") + f": {what}"
        out["caps"].append({"op": op, "value": v, "years": years, "desc": desc})
        out["descs"].append(desc)
    return out


def validate(d):
    """Never trust the browser: only known parameters and items, within bounds."""
    mode = d["mode"]
    assert mode in ("snapshot", "pathway")
    year = int(d["year"])
    assert year in YEARS
    changes = d.get("changes", [])
    assert len(changes) <= 25, "too many changes"
    p = {
        "changes": [validate_change(c, mode == "pathway") for c in changes],
        "carbon": validate_carbon(d.get("carbon"), mode == "pathway"),
        "transition": validate_transition(d.get("transition", []), mode == "pathway"),
        "demand": validate_demand(d.get("demand", []), mode == "pathway"),
    }
    lim = float(d.get("limit_min", 5))
    assert 3 <= lim <= 60, "limit_min"
    p["limit"] = 60 * lim  # seconds, used by the pathway only
    p["save_results"] = bool(d.get("save_results"))  # keep the full _Results.pkl in out/webdemo/results/<run>/
    return mode, year, p


def scenario_of(raw):
    """What the user asked for, as the page sent it (a validated copy): lets a past run be opened again in the form or saved as a scenario file."""
    keep = ("mode", "year", "limit_min", "carbon", "changes", "transition", "demand")
    return json.loads(json.dumps({k: raw[k] for k in keep if k in raw}))


def validate_base(d, mode, year):
    """The scenario a sensitivity or tornado analysis starts from (None = the reference scenario): same checks as a normal run."""
    sc = d.get("scenario")
    if not sc:
        return None
    _, _, p = validate(dict(sc, mode=mode, year=year, limit_min=5))
    cb = p["carbon"]
    if not (p["changes"] or p["transition"] or p["demand"] or cb["caps"] or cb["budget"]):
        return None
    return {k: p[k] for k in ("changes", "carbon", "transition", "demand")} | {"descs": descs_of({"params": p})}


def sweep_light(j):
    """A sweep without its result and finished steps: what the list of analyses needs."""
    d = {k: v for k, v in j.items() if k not in ("result", "steps_done")}
    d["n_done"] = len(j.get("result", {}).get("steps", [])) if j.get("result") else len(j.get("steps_done", []))
    return d


def validate_sweep(d):
    """One parameter varied over several values, everything else at the reference. Each step is a normal, validated change:
    a model parameter, an emission cap, or (pathway) a transition parameter."""
    mode = d["mode"]
    assert mode in ("snapshot", "pathway")
    pathway = mode == "pathway"
    year = int(d["year"])
    assert year in YEARS
    c = d["change"]
    kind = c.get("kind", "param")
    values = sorted({round(float(v), 6) for v in d["values"]})
    assert 2 <= len(values) <= 9, "between 2 and 9 different values"
    lim = float(d.get("limit_min", 5))
    assert 3 <= lim <= 60, "limit_min"
    if kind == "carbon":
        op = c["op"]
        assert op in ("mult", "set")
        yrs = (list(FUTURE) if c.get("years") == "all" else [2050]) if pathway else None
        steps = []
        for v in values:
            cb = validate_carbon({"caps": [{"op": op, "value": v, "years": yrs}]}, pathway)
            steps.append({"value": v, "desc": cb["descs"][0], "change": None, "carbon": cb, "transition": []})
        what = "Emission cap" + (
            (" in 2050" if yrs == [2050] else " every year 2030-2050") if pathway else f" in {year}"
        )
        return (
            mode,
            year,
            {
                "steps": steps,
                "limit": 60 * lim,
                "what": what,
                "op": op,
                "param": "carbon_" + op,
                "changes": [],
                "carbon": {},
                "transition": [],
            },
        )
    if kind == "transition":
        assert pathway and c["param"] in TRANSITION, "transition parameter"
        k = c["param"]
        steps = []
        for v in values:
            tr = validate_transition([{"param": k, "value": v}], True)
            steps.append(
                {
                    "value": v,
                    "desc": tr[0]["desc"],
                    "change": None,
                    "carbon": {"caps": [], "descs": []},
                    "transition": tr,
                }
            )
        return (
            mode,
            year,
            {
                "steps": steps,
                "limit": 60 * lim,
                "what": TRANSITION[k][0],
                "op": "set" if k in NO_PCT else "pct",
                "param": k,
                "changes": [],
                "carbon": {},
                "transition": [],
            },
        )
    assert c["param"] in PARAMS and c["op"] in ("mult", "set")
    steps = [{"value": v, "change": validate_change(dict(c, value=v, years=None), pathway)} for v in values]
    for st in steps:
        st["desc"] = st["change"]["desc"]
    what = steps[0]["desc"].split(": ")[0]  # e.g. "Investment cost of Onshore wind"
    return (
        mode,
        year,
        {
            "steps": steps,
            "limit": 60 * lim,
            "what": what,
            "op": c["op"],
            "param": c["param"],
            "changes": [],
            "carbon": {},
            "transition": [],
        },
    )


# ---- EXPERIMENTAL: tornado diagram (one-at-a-time variation of several parameter families by +/- x %).
#: id -> (label, parameter, kind of item, group, sub)
TORNADO = {
    "inv_hydro": ("Investment cost: hydropower", "c_inv", "tech", "Electricity", "Hydro"),
    "inv_wind": ("Investment cost: wind", "c_inv", "tech", "Electricity", "Wind"),
    "inv_pv": ("Investment cost: solar PV", "c_inv", "tech", "Electricity", "Solar PV"),
    "inv_thermal": (
        "Investment cost: thermal and other power plants",
        "c_inv",
        "tech",
        "Electricity",
        "Thermal and other power plants",
    ),
    "inv_heat_lt_dec": (
        "Investment cost: low-temperature heat, decentralised",
        "c_inv",
        "tech",
        "Heat",
        "Low temperature, decentralised",
    ),
    "inv_heat_lt_dh": (
        "Investment cost: low-temperature heat, district heating",
        "c_inv",
        "tech",
        "Heat",
        "Low temperature, district heating",
    ),
    "inv_heat_ht": (
        "Investment cost: high-temperature heat (industry)",
        "c_inv",
        "tech",
        "Heat",
        "High temperature (industry)",
    ),
    "inv_veh": ("Investment cost: vehicles", "c_inv", "tech", "Mobility, vehicle families", None),
    "inv_ccs": ("Investment cost: carbon capture and storage", "c_inv", "tech", "Carbon capture and storage", None),
    "inv_storage": ("Investment cost: storage", "c_inv", "tech", "Storage", None),
    "op_fossil": ("Price: fossil fuels and uranium", "c_op", "res", "Fossil fuels and uranium", None),
    "op_bio": ("Price: biofuels and biomass", "c_op", "res", "Biofuels and biomass", None),
    "op_elec": ("Price: electricity, hydrogen and imports", "c_op", "res", "Electricity, hydrogen and imports", None),
    "op_chem": ("Price: chemicals and plastics", "c_op", "res", "Chemicals and plastics", None),
    "maint_elec": ("Maintenance cost: power plants", "c_maint", "tech", "Electricity", None),
    "maint_heat": ("Maintenance cost: heat", "c_maint", "tech", "Heat", None),
}


def validate_tornado(d):
    """entries: preset families ({"preset": id}) and/or any model parameter chosen like in the sensitivity page ({param, scope, target | group})."""
    mode = d["mode"]
    assert mode in ("snapshot", "pathway")
    pathway = mode == "pathway"
    year = int(d["year"])
    assert year in YEARS
    entries = d["entries"]
    assert len(entries) >= 2, "choose at least 2 parameters"
    pct = float(d.get("pct", 20))
    assert 5 <= pct <= 50, "variation between 5 and 50 %"
    lim = float(d.get("limit_min", 5))
    assert 3 <= lim <= 60, "limit_min"
    steps = []
    for k, e in enumerate(entries):
        if "preset" in e:
            label, param, kind, group, sub = TORNADO[e["preset"]]
            base = {"param": param, "scope": "sub" if sub else "group", "group": group, "sub": sub}
        else:
            assert e["param"] in PARAMS and e["scope"] in ("item", "group", "sub"), "parameter"
            base = {
                "param": e["param"],
                "scope": e["scope"],
                "target": e.get("target"),
                "group": e.get("group"),
                "sub": e.get("sub") if e["scope"] == "sub" else None,
            }
            label = None
        for side, v in (("low", round(1 - pct / 100, 6)), ("high", round(1 + pct / 100, 6))):
            ch = validate_change(dict(base, op="mult", value=v, years=None), pathway)
            steps.append(
                {
                    "value": v,
                    "desc": ch["desc"],
                    "change": ch,
                    "id": f"e{k}",
                    "label": label or ch["desc"].split(": ")[0],
                    "side": side,
                }
            )
    return (
        mode,
        year,
        {
            "steps": steps,
            "limit": 60 * lim,
            "what": f"Tornado: {len(entries)} parameters, -{pct:g} % / +{pct:g} %",
            "op": "mult",
            "param": "tornado",
            "pct": pct,
            "tornado": True,
            "changes": [],
            "carbon": {},
            "transition": [],
        },
    )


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
            self.send(dumps(catalog()[0]))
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
