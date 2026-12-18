"""Worker: reads jobs (one JSON per line) on stdin, solves the model, writes one JSON result per line on stdout.
Runs in its own process so that Julia stays loaded in memory between jobs and never blocks the web server."""

import contextlib
import json
import os
import sys
import tempfile
import time
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # the webdemo folder
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "projects" / "opensource" / "python"))
from find_julia import find_julia  # noqa: E402


def _no_power_throttling():
    """Windows 10/11 may put a windowless background process in "efficiency mode" (low clock, efficiency cores): the solver then runs 3 to 4 times
    slower. The worker asks not to be throttled (no effect on other systems)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        st = _State(1, 1, 0)  # version 1, control EXECUTION_SPEED, state 0 = throttling off
        k.SetProcessInformation(
            k.GetCurrentProcess(), 4, ctypes.byref(st), ctypes.sizeof(st)
        )  # 4 = ProcessPowerThrottling
    except Exception:
        pass


_no_power_throttling()
if not os.environ.get("JULIA") and find_julia():
    os.environ["JULIA"] = find_julia()
import esqc_run as esqc  # noqa: E402
import fingerprint  # noqa: E402
import layers  # noqa: E402
from scenario_text import (
    changes_text,
    demand_text,
    transition_text,
    carbon_text,
)  # noqa: E402  (how a scenario is written as my_changes.dat)

DATA = Path(
    os.environ.get("ESQC_WEBDEMO_DATA") or HERE.parent / "out" / "webdemo"
)  # user results: outside the versioned code, git-ignored
CACHE = DATA / "cache"
CACHE.mkdir(parents=True, exist_ok=True)
PATHWAY_LIMIT = 300  # default [s], pathway only; the user can change it (p["limit"]). The best solution found is kept when it is reached
PATHWAY_REF_LIMIT = 1800  # the reference run is computed once, with more time
RUNS = DATA / "runs"  # dashboards: runs/<name>/graphs/index.html (served by the web server)
OUT = sys.stdout  # the protocol channel; everything the model prints goes to stderr


def summarize(r):
    cap = r.capacities()
    cap = cap[~cap.index.str.endswith("_STO")]  # storage units (GWh) would dwarf the GW bars
    res = r.tables["Annual_Res"].droplevel("year")
    res = res[res > 1].sort_values(ascending=False)
    return {
        "status": r.status,
        "cost": r.objective,
        "gwp": float(r.tables["TotalGWP"].iloc[0]),
        "seconds": r.seconds["total"],
        "solver_s": r.seconds.get("solver"),
        "cap": {k: float(v) for k, v in cap.head(10).items()},
        "res": {k: float(v) for k, v in res.head(8).items()},
        "cap_all": {k: float(v) for k, v in cap.items() if v > 1e-3},
        "use": {k: float(v) for k, v in r.tables["Annual_Res"].droplevel("year").items() if v > 1e-6},
    }


def save_pkl(name, data):
    """Full results of a run, kept in out/webdemo/results/<name>/_Results.pkl (plain pickle of a dict of tables)."""
    import pickle

    d = DATA / "results" / name
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "_Results.pkl", "wb") as f:
        pickle.dump(data, f)


def solve(year, changes=None, save=False):
    r = esqc.run_snapshot(year, changes=changes)
    if save:  # snapshot: all the model tables plus the run's context
        save_pkl(
            save,
            {
                "tables": dict(r.tables),
                "year": r.year,
                "status": r.status,
                "objective": r.objective,
                "seconds": r.seconds,
                "changes": r.changes,
            },
        )
    s = summarize(r)
    if r.year is not None:
        s["prod"] = safe_composition(r.tables, r.year)  # production mix by end-use category (snapshot results page)
    return s


def make_dashboard(results, name):
    """The project's full dashboard (plot_results: ~220 charts + navigation) for this run, in runs/<name>/graphs."""
    sys.path.insert(0, str(ROOT / "projects" / "pathway" / "src"))
    import plot_results

    plot_results._RUN_ROOTS.clear()
    plot_results._RUN_ROOTS["demo"] = str(RUNS)  # the dashboard compares the runs of this folder only
    plot_results.run(results, case_study=name, outdir=str(RUNS / name / "graphs"), auto_open=False)


def solve_pathway(changes, time_limit, name, job=None, budget=None, dashboard=True, save=False):
    from shared.utils import run_pathway
    from shared import julia_pathway

    julia_pathway.reset_window_meta()
    t0 = time.time()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        with contextlib.redirect_stdout(sys.stderr):
            try:
                r = run_pathway(
                    "web_demo",
                    backend="julia",
                    save_pkl=False,
                    plot=False,
                    extra_files=[str(changes)] if changes else None,
                    time_limit=time_limit,
                    accept_time_limit=True,
                    gwp_budget=budget if budget else False,
                )
            except RuntimeError as e:
                if "time limit" in str(e):
                    raise RuntimeError(
                        f"No feasible solution was found within {time_limit / 60:.0f} min. Increase the time limit "
                        f"(the pathway usually needs about 4 to 5 min to find a first good solution)."
                    ) from None
                raise
    meta = julia_pathway.last_window_meta()  # what the solver itself reported for the window
    hit = any("time limit reached" in str(x.message) for x in w) or "LIMIT" in meta.get("status", "")
    gap = float(meta["relative_gap"]) if meta.get("relative_gap") not in (None, "") else None
    if gap is not None and not (gap == gap and abs(gap) != float("inf")):
        gap = None  # an infinite gap means the solver has no bound yet
    if dashboard:
        if job:
            say(job, "Building the dashboard (about 1 to 2 min)...")
        with contextlib.redirect_stdout(sys.stderr):
            make_dashboard(r, name)
    if save:  # the whole results dictionary, loadable with pickle.load / pd.read_pickle
        save_pkl(name, dict(r))
    inv = r["C_inv_phase_tech"].groupby(level="Technologies").sum().iloc[:, 0]
    cap = r["F_Mult"].iloc[:, 0].xs("YEAR_2050", level=0)
    cap = cap[(cap > 1e-3) & (inv.reindex(cap.index).fillna(0) > 1e-6) & ~cap.index.str.endswith("_STO")].sort_values(
        ascending=False
    )
    yr = lambda s: {int(k[-4:]): float(v) for k, v in s.items()}
    return {
        "status": "time limit (best solution found)" if hit else "optimal",
        "run": name,
        "limit_hit": hit,
        "gap": gap,
        "solver_s": float(meta["t_solver"]) if meta.get("t_solver") else None,
        "solver_status": meta.get("status"),
        "limit_s": time_limit,
        "seconds": time.time() - t0,
        "cost": float(r["Transition_cost"].iloc[-1, 0]),
        "gwp": float(r["GwpTransition"].iloc[0, 0]),
        "cost_y": yr(r["TotalCost"].iloc[:, 0]),
        "gwp_y": yr(r["TotalGwp"]["TotalGWP"]),
        "cap": {k: float(v) for k, v in cap.head(10).items()},
        "cap_all": {k: float(v) for k, v in cap.items()},
        "prod": safe_composition(r, 2050),
        "prod_y": {y: safe_composition(r, y) for y in range(2030, 2051, 5)},
        "use": {
            int(y[-4:]): {k: float(v) for k, v in g.droplevel(0).items() if v > 1e-6}
            for y, g in r["Resources"].iloc[:, 0].groupby(level=0)
        },
    }


def refresh_cache(job):
    """The cached reference runs are valid for one version of the data and code: if either was edited since, they are dropped and recomputed."""
    import shutil

    st = fingerprint.cache_state(CACHE)
    if st == "stale":
        for f in CACHE.glob("base_*.json"):
            f.unlink()
        for f in RUNS.glob("reference*"):
            shutil.rmtree(f, ignore_errors=True)
        say(job, "The model or its data changed since the reference scenario was computed: it is recomputed (once)...")
    if st in ("stale", "empty", "legacy"):
        fingerprint.stamp_cache(CACHE)


def layer_of(p):
    """The reference layer of a run, when it has values (None = the model's own reference)."""
    lay = p.get("layer")
    return lay if lay and lay.get("cells") else None


def get_base(job, mode, year, needs_use, layer=None):
    """The reference run (cached on disk: computed once per version of the model and data; with a reference layer, once per version of the layer)."""
    refresh_cache(job)
    tag = f"_L{layer['hash']}" if layer else ""
    ref_dir = "reference" + tag  # dashboard folder of the pathway reference
    bf = CACHE / (f"base_{year}{tag}.json" if mode == "snapshot" else f"base_pathway{tag}.json")
    cached = json.loads(bf.read_text()) if bf.exists() else {}
    if (
        bf.exists()
        and (not needs_use or "use" in cached)
        and (mode != "snapshot" or "prod" in cached)
        and (mode == "snapshot" or (RUNS / ref_dir / "graphs" / "index.html").exists())
    ):
        base = json.loads(bf.read_text())
        base["cap"] = {
            k: v for k, v in base["cap"].items() if not k.endswith("_STO")
        }  # caches written before this filter existed
        for k in ("use", "cost_y", "gwp_y"):  # JSON turns the integer years into strings
            if mode == "pathway" and isinstance(base.get(k), dict):
                base[k] = {int(y): v for y, v in base[k].items()}
    else:
        say(
            job,
            f"Step 1: computing the reference run ({'year ' + str(year) if mode == 'snapshot' else 'pathway, about 5 min'})"
            + (f" with your reference layer '{layer['name']}'" if layer else "")
            + ", needed once"
            + (" (your change is relative to the reference use)" if needs_use and "use" not in cached else "")
            + "...",
        )
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "my_changes.dat"
            f.write_text(layers.text(layer["cells"], mode, year) if layer else "")
            base = (
                solve(year, f if layer else None)
                if mode == "snapshot"
                else solve_pathway(f if layer else None, PATHWAY_REF_LIMIT, ref_dir, job)
            )
        bf.write_text(json.dumps(base))
    return base


def handle(job):
    mode, year, p = job["mode"], job["year"], job["params"]
    if job.get("kind") == "sweep":
        return handle_sweep(job)
    layer = layer_of(p)
    base = get_base(job, mode, year, any(c["param"].startswith("use_") and c["op"] == "mult" for c in p["changes"]), layer)
    carbon = p.get("carbon") or {}
    if (
        not p["changes"]
        and not carbon.get("budget")
        and not carbon.get("caps")
        and not p.get("transition")
        and not p.get("demand")
    ):
        return {"mode": mode, "base": base, "mine": base}
    say(
        job,
        (
            "Solving with your changes..."
            if mode == "snapshot"
            else f"Reading data and building the model (about 1 min), then solving (solver limit {p['limit'] / 60:.0f} min)..."
        ),
    )
    with tempfile.TemporaryDirectory() as d:
        txt = (
            (layers.text(layer["cells"], mode, year) if layer else "")  # the values of the layer first: the changes below are relative to them
            + changes_text(p, base.get("use"), mode, year)
            + carbon_text(p, base, mode, year)
            + transition_text(p)
            + demand_text(p, mode, year)
        )
        f = Path(d) / "my_changes.dat"
        f.write_text(txt)
        mine = (
            solve(year, f, save=p.get("save_results", False) and f"snapshot_{year}_{job['id']}")
            if mode == "snapshot"
            else solve_pathway(
                f if txt.strip() else None,
                p.get("limit", PATHWAY_LIMIT),
                job.get("folder") or "run_" + job["id"],
                job,
                carbon.get("budget_kt"),
                save=p.get("save_results", False),
            )
        )
    return {"mode": mode, "base": base, "mine": mine, "changes": txt}


#: end-use categories shown in a sensitivity analysis (the project's own classification of technologies, as in the dashboard)
PROD_CATS = (
    "ELECTRICITY",
    "HEAT_LOW_T",
    "HEAT_HIGH_T",
    "MOB_PRIVATE",
    "MOB_PUBLIC",
    "MOB_FREIGHT",
    "INDUSTRY",
    "H2_SYNFUELS",
)


def safe_composition(r, year):
    try:
        return composition(r["Annual_Prod"], year)
    except Exception as e:
        print(f"composition: {type(e).__name__}: {e}", file=sys.stderr)
        return {}


def composition(ap, year):
    """Annual production of one year by end-use category and technology: {category: {technology: value}}.
    Energy categories in TWh/y, mobility in Gpkm/y or Gtkm/y; infrastructure and storage are left out."""
    import pandas as pd

    sys.path.insert(0, str(ROOT / "projects" / "pathway" / "src"))
    import plot_results as pr

    d = ap.copy().reset_index()
    d = d.iloc[:, :3]
    d.columns = ["Years", "Technologies", "Annual_Prod"]
    d = d[d["Years"] == f"YEAR_{year}"].copy()
    d["Annual_Prod"] = pd.to_numeric(d["Annual_Prod"], errors="coerce").fillna(0) / 1000
    d = d[
        ~d["Technologies"].str.contains(r"_COMP_|_EXP_|_GRID|TRAFO_|_RENOVATION|^LT_D|^HT_LT|DIRECT_USAGE")
    ]  # grids, compressors, heat recovery: infrastructure
    d["Category"] = d["Technologies"].apply(pr._fnew_category)
    d = pr._apply_mob_dist(d[d["Category"].isin(PROD_CATS)])  # one row per technology, distance variants merged
    d = d.groupby(["Category", "Technologies"])["Annual_Prod"].sum().reset_index()
    d = d[d["Annual_Prod"] > 1e-4]
    return {c: {t: float(v) for t, v in zip(g["Technologies"], g["Annual_Prod"])} for c, g in d.groupby("Category")}


def scenario_txt(sc, base, mode, year):
    """The base scenario of an analysis as my_changes.dat text (constraint names differ from those of the varied parameter)."""
    return (
        changes_text(sc, base.get("use"), mode, year, tag="base")
        + carbon_text(sc, base, mode, year, tag="base")
        + transition_text(sc)
        + demand_text(sc, mode, year)
    )


def handle_sweep(job):
    """One parameter over several values: every step is a normal run (no dashboard), results sent one by one.
    With a base scenario, the reference of the analysis is that scenario (solved first) and every step adds its change on top of it."""
    mode, year, p = job["mode"], job["year"], job["params"]
    n = len(p["steps"])
    sc = p.get("scenario")
    needs_use = (p["param"].startswith("use_") and p["op"] == "mult") or bool(
        sc and any(c["param"].startswith("use_") and c["op"] == "mult" for c in sc["changes"])
    )
    layer = layer_of(p)
    ref = get_base(job, mode, year, needs_use, layer)
    base, pre, budget = ref, (layers.text(layer["cells"], mode, year) if layer else ""), None
    if sc:
        pre += scenario_txt(sc, ref, mode, year)
        budget = (sc.get("carbon") or {}).get("budget_kt")
        say(job, "Computing the starting scenario of the analysis...")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "my_changes.dat"
            f.write_text(pre)
            base = (
                solve(year, f)
                if mode == "snapshot"
                else solve_pathway(f, p["limit"], "sweep_" + job["id"], None, budget, dashboard=False)
            )
    resume = list(job.get("resume") or [])  # runs already finished before a pause
    steps = list(resume)
    paused = False
    flag = CACHE / f"pause_{job['id']}"
    for i, st in enumerate(p["steps"], 1):
        if i <= len(resume):
            continue
        if i > len(resume) + 1 and flag.exists():
            paused = True
            break  # the user asked for a pause: stop between two runs
        v, ch = st["value"], st.get("change")
        say(
            job,
            f"Value {i} of {n} ({v:g}): "
            + (
                "solving..."
                if mode == "snapshot"
                else f"reading data, building the model, solving (solver limit {p['limit'] / 60:.0f} min)..."
            ),
        )
        row = {"value": v, "desc": st.get("desc") or ch["desc"]}
        for k in ("id", "label", "side"):  # tornado steps carry which parameter and which side
            if k in st:
                row[k] = st[k]
        if p.get("tornado"):
            row["base"] = {"cost": base["cost"], "gwp": base["gwp"]}
        try:
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "my_changes.dat"
                f.write_text(
                    pre
                    + changes_text({"changes": [ch] if ch else []}, ref.get("use"), mode, year)
                    + carbon_text({"carbon": st.get("carbon") or {}}, ref, mode, year)
                    + transition_text(st)
                )
                if mode == "snapshot":
                    r = esqc.run_snapshot(year, changes=f)
                    s = summarize(r)
                    cap = r.capacities()
                    cap = cap[(~cap.index.str.endswith("_STO")) & (cap > 1e-3)]
                    row.update(
                        status=s["status"],
                        cost=s["cost"],
                        gwp=s["gwp"],
                        seconds=s["seconds"],
                        cap={k: float(x) for k, x in cap.items()},
                        res=s["use"],
                    )
                    row["prod"] = composition(r.tables["Annual_Prod"], year)
                else:
                    s = solve_pathway(f, p["limit"], "sweep_" + job["id"], None, budget, dashboard=False)
                    row.update(
                        status=s["status"],
                        limit_hit=s["limit_hit"],
                        gap=s["gap"],
                        cost=s["cost"],
                        gwp=s["gwp"],
                        seconds=s["seconds"],
                        cap=s["cap_all"],
                        cost_y=s["cost_y"],
                        gwp_y=s["gwp_y"],
                        prod=s["prod"],
                        prod_y=s["prod_y"],
                    )
        except Exception as e:
            row.update(status="failed", error=f"{type(e).__name__}: {e}"[:300])
        steps.append(row)
        print(json.dumps({"id": job["id"], "progress": f"Value {i} of {n} done", "step": row}), file=OUT, flush=True)
    out = {
        "kind": "sweep",
        "mode": mode,
        "year": year,
        "param": p["param"],
        "op": p["op"],
        "what": p["what"],
        "steps": steps,
        "base": {k: base.get(k) for k in ("cost", "gwp", "cap")},
    }
    if paused:
        out["paused"] = True
    flag.unlink(missing_ok=True)
    return out


def say(job, msg):
    print(json.dumps({"id": job["id"], "progress": msg}), file=OUT, flush=True)


for line in sys.stdin:
    job = json.loads(line)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            res = handle(job)
        out = {"id": job["id"], "done": True, "result": res}
    except Exception as e:
        out = {"id": job["id"], "done": True, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(out), file=OUT, flush=True)
