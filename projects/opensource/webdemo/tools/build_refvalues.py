"""Builds refvalues.json: the standard (reference) value of each cost and limit, per year, read from the data as the model loads it.
    python build_refvalues.py        (about 1 minute; needs ~1 GB of free memory while Julia reads the data)
The web page shows these values next to the field you edit and uses them as the default of "set to"."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # the webdemo folder
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE / "backend"))
from shared.utils import snapshot_julia_files  # noqa: E402
import schema  # noqa: E402

from find_julia import find_julia

JULIA = find_julia() or "julia"
PLAIN = ",".join(
    k for k in schema.let_params() if not schema.PARAMS[k].get("monthly")
)  # parameters read from the data (schema.py)
MONTHLY = ",".join(
    k for k in schema.let_params() if schema.PARAMS[k].get("monthly")
)  # one value per month: the average is dumped
SYSTEM = ",".join(schema.system_params())  # indexed by year or month only: shown as {key: value}
PKG = ROOT / "projects" / "opensource" / "EnergyScopeQC"
def put(vals, p, item, v):
    """vals[parameter][item] = value; the months of a monthly parameter (written name#month) go to vals["monthly"][name][item] = [12 values]."""
    if "#" in p:
        name, m = p.split("#")
        vals.setdefault("monthly", {}).setdefault(name, {}).setdefault(item, [None] * 12)[int(m) - 1] = v
    else:
        vals.setdefault(p, {})[item] = v


out = {}
sets = {"TECHNOLOGIES": set(), "MAIN_LAYER": set()}  # sets of the model as Julia computes them: build_catalog.py offers these technologies
with tempfile.TemporaryDirectory() as d:
    for year in (2020, 2025, 2030, 2035, 2040, 2045, 2050):
        lst, tsv, st = Path(d) / f"{year}.txt", Path(d) / f"{year}.tsv", Path(d) / f"{year}_sets.tsv"
        lst.write_text("\n".join(str(p) for p in snapshot_julia_files(year)), encoding="utf8")
        r = subprocess.run(
            [JULIA, f"--project={PKG}", str(HERE / "tools" / "dump_refvalues.jl"), str(year), str(lst), str(tsv), PLAIN, MONTHLY, str(st), SYSTEM],
            capture_output=True,
            text=True,
        )
        if r.returncode:
            sys.exit(f"Julia failed for {year}: {r.stderr[-600:]}")
        vals = {}
        for line in tsv.read_text(encoding="utf8").splitlines():
            p, y, item, v = line.split("\t")
            v = float(v)
            put(vals, p, item, None if v == float("inf") else v)  # None = no limit
        for line in st.read_text(encoding="utf8").splitlines():
            name, item = line.split("	")
            sets[name].add(item)
        out[str(year)] = vals
        print(year, {p: len(x) for p, x in vals.items()}, flush=True)
# the same values as the PATHWAY model loads them (its own data file overrides some: hurdle rate, discount rate, capacity limits...)
from shared.utils import pathway_julia_files  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    lst, tsv = Path(d) / "pathway.txt", Path(d) / "pathway.tsv"
    lst.write_text("\n".join(str(p) for p in pathway_julia_files()), encoding="utf8")
    r = subprocess.run(
        [JULIA, f"--project={PKG}", str(HERE / "tools" / "dump_refvalues_pathway.jl"), str(lst), str(tsv), PLAIN, MONTHLY, SYSTEM],
        capture_output=True,
        text=True,
    )
    if r.returncode:
        sys.exit(f"Julia failed for the pathway: {r.stderr[-600:]}")
    pw = {}
    for line in tsv.read_text(encoding="utf8").splitlines():
        p, y, item, v = line.split("	")
        v = float(v)
        put(pw.setdefault(y.replace("YEAR_", ""), {}), p, item, None if v == float("inf") else v)
    print("pathway", {y: {p: len(x) for p, x in vals.items()} for y, vals in pw.items() if y == "2030"}, flush=True)
(HERE / "data" / "refvalues_pathway.json").write_text(json.dumps(pw), encoding="utf8")
(HERE / "data" / "refvalues.json").write_text(json.dumps(out), encoding="utf8")
print("written", HERE / "data" / "refvalues.json")
main_layer = dict(x.split("|") for x in sets.pop("MAIN_LAYER"))  # technology -> its main output layer: gives its capacity unit (see static/js/results.js)
(HERE / "data" / "tech_layers.json").write_text(json.dumps(main_layer, sort_keys=True), encoding="utf8")
(HERE / "data" / "model_sets.json").write_text(json.dumps({k: sorted(v) for k, v in sets.items()}, indent=0), encoding="utf8")
print("written", HERE / "data" / "model_sets.json", {k: len(v) for k, v in sets.items()})
import fingerprint

fingerprint.stamp_built(
    "refvalues"
)  # records the data version this list was built from (the app warns when it falls behind)
