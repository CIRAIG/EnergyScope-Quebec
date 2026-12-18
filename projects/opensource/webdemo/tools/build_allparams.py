"""Builds allparams.json: every parameter of the pathway model with its value (the "All parameters" page).
Run it again when the data or the model change (the page tells you when it is out of date):  python build_allparams.py"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # the webdemo folder
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE / "backend"))
from find_julia import find_julia  # noqa: E402
from shared.utils import pathway_julia_files  # noqa: E402

PKG = HERE.parent / "EnergyScopeQC"
with tempfile.TemporaryDirectory() as d:
    lst, tsv = Path(d) / "files.txt", Path(d) / "all.tsv"
    lst.write_text("\n".join(str(p) for p in pathway_julia_files()), encoding="utf8")
    r = subprocess.run([find_julia(), f"--project={PKG}", str(HERE / "tools" / "dump_allparams.jl"), str(lst), str(tsv)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"Julia failed: {r.stderr[-800:]}")
    params, cur = {}, None
    for line in tsv.read_text(encoding="utf8").splitlines():
        a = line.split("\t")
        if a[0].startswith("#"):
            cur = params[a[0][1:]] = {"n": a[0][1:], "sets": [s for s in a[1].split("|")] if len(a) > 1 and a[1] else [], "rows": []}
            continue
        v = float(a[2])
        cur_p = params[a[0]]
        cur_p["rows"].append([*(int(x) if x.lstrip("-").isdigit() and len(x) < 3 else x for x in a[1].split("|")), v if v == v and abs(v) != float("inf") else None])
for p in params.values():  # years in order, then items, months as numbers
    p["rows"].sort(key=lambda r: [f"{x:03d}" if isinstance(x, int) else x for x in r[:-1]])
out = sorted(params.values(), key=lambda p: p["n"])
(HERE / "data" / "allparams.json").write_text(json.dumps({"params": out}, separators=(",", ":")), encoding="utf8")
import fingerprint  # noqa: E402

fingerprint.stamp_built("allparams")
print(f"{len(out)} parameters, {sum(len(p['rows']) for p in out)} values")
