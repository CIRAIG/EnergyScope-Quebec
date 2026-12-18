"""Reference layers: your own values for the model, kept on this computer between sessions.

A layer is a list of cells, each one value of one parameter: {"p": "c_inv", "k": ["YEAR_2030", "CAR_EV"], "v": 650.0}. It is applied on top of the
model data before the scenario of a run, so a multiplier of the scenario is relative to the value of the layer, and the comparison "reference"
of the run is the model with the layer. Files: <data folder>/layers/<name>.json.
"""

import hashlib
import json
import re
import time
from pathlib import Path

NL = chr(10)


def slug(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "")).strip("_")[:40]


def digest(cells):
    """Short fingerprint of the content: names the cached reference run of a layer, and tells two versions of it apart."""
    d = json.dumps(sorted(([c["p"], c["k"], c["v"]] for c in cells), key=json.dumps), separators=(",", ":"))
    return hashlib.sha1(d.encode()).hexdigest()[:10]


class Store:
    def __init__(self, folder):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)

    def path(self, name):
        s = slug(name)
        assert s, "a layer needs a name (letters, digits, - or _)"
        return self.dir / f"{s}.json"

    def names(self):
        out = []
        for f in sorted(self.dir.glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf8"))
                out.append({"name": d["name"], "n": len(d["cells"]), "modified": d.get("modified"), "hash": digest(d["cells"])})
            except (ValueError, KeyError):
                continue
        return out

    def read(self, name):
        f = self.path(name)
        assert f.exists(), f"no layer called {name}"
        return json.loads(f.read_text(encoding="utf8"))

    def save(self, name, cells):
        f = self.path(name)
        old = json.loads(f.read_text(encoding="utf8")) if f.exists() else {}
        d = {"name": " ".join(str(name).split())[:40], "created": old.get("created", time.time()), "modified": time.time(), "cells": cells}
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf8")
        tmp.replace(f)
        return d

    def delete(self, name):
        self.path(name).unlink(missing_ok=True)


def text(cells, mode, year=None):
    """`let` lines of a layer. A snapshot only reads the year it computes; a pathway reads every year of the data."""
    L = []
    for c in cells:
        if mode == "snapshot" and c["k"][0] != f"YEAR_{year}":
            continue
        L.append(f"let {c['p']}[" + ",".join(f"'{x}'" if isinstance(x, str) else str(x) for x in c["k"]) + f"] := {c['v']!r};")
    return NL.join(L) + (NL if L else "")
