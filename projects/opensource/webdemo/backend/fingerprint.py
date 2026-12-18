"""Fingerprints of the model's data and code, so that nothing computed from an older version is reused silently:
the cached reference runs, and the lists built from the data (catalog.json, refvalues.json). Content is hashed (line endings
ignored), so touching a file or cloning the repository on another system changes nothing; editing it does."""

import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # the webdemo folder
ROOT = HERE.parents[2]
_MEMO = {}  # (path, mtime, size) -> hash of the content: a file is read again only when it changed


def _files(kind):
    if kind == "data":  # the data and the model equations, without the files that the AMPL runs write themselves
        generated = ("QC_set_snapshot.dat", "fix.mod")
        fs = [p for p in (ROOT / "shared").rglob("*") if p.suffix in (".dat", ".mod") and p.name not in generated]
        fs += [
            p
            for p in (ROOT / "projects" / "pathway" / "model").glob("*")
            if p.suffix in (".dat", ".mod") and p.name not in generated
        ]
    else:  # the code that computes the results
        os_ = ROOT / "projects" / "opensource"
        fs = list((os_ / "EnergyScopeQC" / "src").glob("*.jl")) + [
            os_ / "EnergyScopeQC" / "Project.toml",
            os_ / "python" / "esqc_run.py",
        ]
        fs += [ROOT / "shared" / n for n in ("utils.py", "julia_pathway.py", "julia_backend.py", "models.py")]
    # sorted on the text of the path: Windows would otherwise ignore the case, and the fingerprint would differ from macOS/Linux
    return sorted((p for p in fs if p.is_file()), key=lambda p: p.relative_to(ROOT).as_posix())


def _digest(p):
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key not in _MEMO:
        _MEMO[key] = hashlib.sha1(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return _MEMO[key]


def fp(kind):
    """kind: "data" or "code"."""
    h = hashlib.sha1()
    for p in _files(kind):
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(_digest(p).encode())
    return h.hexdigest()[:16]


def newest(kind):
    return max((p.stat().st_mtime for p in _files(kind)), default=0.0)


def current():
    return {"data": fp("data"), "code": fp("code")}


# ---- cache of the reference runs: cache/base_*.json and the reference dashboard are valid for one data + code version ----
def cache_state(cache_dir):
    """ "ok" (same version), "stale" (data or code changed), "empty" (nothing cached yet), "legacy" (cache written before fingerprints
    existed: accepted when newer than every data file)."""
    f = Path(cache_dir) / "fingerprint.json"
    bases = list(Path(cache_dir).glob("base_*.json"))
    if f.exists():
        try:
            saved = json.loads(f.read_text())
        except ValueError:
            saved = None
        return "ok" if saved == current() else "stale"
    if not bases:
        return "empty"
    return "legacy" if min(b.stat().st_mtime for b in bases) >= newest("data") else "stale"


def stamp_cache(cache_dir):
    (Path(cache_dir) / "fingerprint.json").write_text(json.dumps(current()))


# ---- lists built from the data (catalog.json, refvalues.json): fingerprints.json records the data version they were built from ----
SIDECAR = HERE / "data" / "fingerprints.json"


def stamp_built(name):
    d = json.loads(SIDECAR.read_text()) if SIDECAR.exists() else {}
    d[name] = fp("data")
    SIDECAR.write_text(json.dumps(d, indent=1))


def stale_built():
    """Names of the built lists that do not match the data any more (a list with no record is judged by its age)."""
    d = json.loads(SIDECAR.read_text()) if SIDECAR.exists() else {}
    out = []
    for name, fname in (("catalog", "catalog.json"), ("refvalues", "refvalues.json"), ("allparams", "allparams.json")):
        f = HERE / "data" / fname
        if name in d:
            bad = d[name] != fp("data")
        else:
            bad = f.exists() and f.stat().st_mtime < newest("data")
        if bad:
            out.append(fname)
    return out


# ---- provenance of a run: which version of the model produced it, and what changed since ----
def _git():
    """Short commit of the repository and whether files were modified since it (None when git is not available)."""
    try:
        run = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, timeout=10).stdout
        commit = run("rev-parse", "--short", "HEAD").strip()
        dirty = bool(run("status", "--porcelain", "--", "shared", "projects/pathway/model", "projects/opensource/EnergyScopeQC").strip())
        return {"commit": commit, "dirty": dirty} if commit else None
    except (OSError, subprocess.SubprocessError):
        return None


def _file_digests():
    return {p.relative_to(ROOT).as_posix(): _digest(p)[:10] for kind in ("data", "code") for p in _files(kind)}


def provenance():
    """What a run records about the model it used: fingerprints, the digest of each data / code file, and the git commit."""
    return {**current(), "files": _file_digests(), "git": _git()}


def changed_since(prov):
    """Files that differ from the version a run recorded (edited, added or removed), [] when the model is unchanged, None when the run recorded nothing."""
    if not prov or "files" not in prov:
        return None
    if prov.get("data") == fp("data") and prov.get("code") == fp("code"):
        return []
    now, then = _file_digests(), prov["files"]
    return sorted(k for k in set(now) | set(then) if now.get(k) != then.get(k))
