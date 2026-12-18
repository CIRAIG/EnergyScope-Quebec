"""Locates the Julia executable: JULIA environment variable, else PATH, else the usual install folders (juliaup or a manual install)."""

import glob
import os
import shutil
from pathlib import Path


def find_julia():
    env = os.environ.get("JULIA")
    if env and Path(env).is_file():
        return env
    exe = "julia.exe" if os.name == "nt" else "julia"
    home = Path.home()
    cands = [shutil.which("julia")] + [
        str(p)
        for p in (
            home / ".juliaup" / "bin" / exe,
            Path("/opt/homebrew/bin") / exe,
            Path("/usr/local/bin") / exe,
            home / ".local" / "bin" / exe,
        )
    ]
    for pat in (
        home / "julia" / "julia-*" / "bin",
        home / ".julia" / "juliaup" / "julia-*" / "bin",
        home / "AppData/Local/Programs/Julia-*/bin",
        Path("/Applications/Julia-*.app/Contents/Resources/julia/bin"),
        Path("/usr/local/julia*/bin"),
        Path("/opt/julia*/bin"),
    ):
        cands += sorted(glob.glob(str(pat / exe)), reverse=True)
    return next((c for c in cands if c and Path(c).is_file()), None)
