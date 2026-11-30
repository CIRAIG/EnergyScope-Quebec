"""
Prints a GitHub warning when an AMPL model file differs from the version the Julia port was last checked against.

Standard library only (used by .github/workflows/julia-port-outdated.yml). Never fails: it only informs.
The files are those recorded in mod_hashes.json (the `.mod` of the lists of shared/utils.py, see `model_files` in
`shared/julia_backend.py`); the fingerprint rule is that of `mod_fingerprints`.

usage: python projects/opensource/tests/check_mod_hashes.py
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REFERENCE = ROOT / "projects" / "opensource" / "EnergyScopeQC" / "data" / "mod_hashes.json"


def fingerprint(rel: str) -> str:
    text = (ROOT / rel).read_text(encoding="utf8", errors="replace").replace("\r\n", "\n").rstrip()
    return hashlib.sha256(text.encode("utf8")).hexdigest()


reference = json.loads(REFERENCE.read_text(encoding="utf8"))
changed = [f for f in reference if reference.get(f) != fingerprint(f)]

if changed:
    names = ", ".join(Path(f).name for f in changed)
    print(f"::warning title=Julia port may be out of date::The AMPL model changed ({names}) since the Julia version was last "
          "checked against it. See projects/opensource/MAINTENANCE.md.")
else:
    print("Julia port reference is up to date.")
