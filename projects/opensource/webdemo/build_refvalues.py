"""Builds refvalues.json: the standard (reference) value of each cost and limit, per year, read from the data as the model loads it.
    python build_refvalues.py        (about 1 minute; needs ~1 GB of free memory while Julia reads the data)
The web page shows these values next to the field you edit and uses them as the default of "set to"."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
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
PKG = ROOT / "projects" / "opensource" / "EnergyScopeQC"
out = {}
sets = {"TECHNOLOGIES": set()}  # sets of the model as Julia computes them: build_catalog.py offers these technologies
with tempfile.TemporaryDirectory() as d:
    for year in (2020, 2025, 2030, 2035, 2040, 2045, 2050):
        lst, tsv, st = Path(d) / f"{year}.txt", Path(d) / f"{year}.tsv", Path(d) / f"{year}_sets.tsv"
        lst.write_text("\n".join(str(p) for p in snapshot_julia_files(year)), encoding="utf8")
        r = subprocess.run(
            [JULIA, f"--project={PKG}", str(HERE / "dump_refvalues.jl"), str(year), str(lst), str(tsv), PLAIN, MONTHLY, str(st)],
            capture_output=True,
            text=True,
        )
        if r.returncode:
            sys.exit(f"Julia failed for {year}: {r.stderr[-600:]}")
        vals = {}
        for line in tsv.read_text(encoding="utf8").splitlines():
            p, y, item, v = line.split("\t")
            v = float(v)
            vals.setdefault(p, {})[item] = None if v == float("inf") else v  # None = no limit
        for line in st.read_text(encoding="utf8").splitlines():
            name, item = line.split("	")
            sets[name].add(item)
        out[str(year)] = vals
        print(year, {p: len(x) for p, x in vals.items()}, flush=True)
(HERE / "refvalues.json").write_text(json.dumps(out), encoding="utf8")
print("written", HERE / "refvalues.json")
(HERE / "model_sets.json").write_text(json.dumps({k: sorted(v) for k, v in sets.items()}, indent=0), encoding="utf8")
print("written", HERE / "model_sets.json", {k: len(v) for k, v in sets.items()})
import fingerprint

fingerprint.stamp_built(
    "refvalues"
)  # records the data version this list was built from (the app warns when it falls behind)
