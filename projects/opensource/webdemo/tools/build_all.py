"""Rebuilds every list the page reads from the model's data: catalog.json, refvalues.json (and refvalues_pathway.json), allparams.json.
Run it after changing the data or the model (the page warns when they are out of date):  python build_all.py"""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEPS = ("build_refvalues.py", "build_catalog.py", "build_allparams.py")  # refvalues first: it writes model_sets.json, which the catalog is built from

for step in STEPS:
    print(f"--- {step}", flush=True)
    if subprocess.run([sys.executable, str(HERE / step)], cwd=HERE.parent).returncode:
        sys.exit(f"{step} failed: the lists after it were not rebuilt")
print("All lists rebuilt.")
