"""What the page knows about the model: the catalog of technologies and resources, the demand, the reference values, the list of all parameters,
the flows of a technology and the reference layers. Read from the data files and from the lists built by build_all.py."""

import json
import re
import shutil
import time
import fingerprint
import layers
import schema
from config import CACHE_DIR, DATA, HERE, JOBS, RUNS_DIR


_CATALOG = {"mtime": None, "cat": None, "pool": None}


#: what some processes give out is a final good or a chemical (food, plastics, acetic acid...), not an energy carrier or a fuel
NON_ENERGY_PRODUCTS = {
    "ACETIC_ACID", "ACETONE", "BENZENE", "ETHYLENE", "FOOD", "PE", "PHENOL", "PROPYLENE", "PS", "STYRENE", "TOLUENE", "XYLENE",
}


def non_energy_products(cat):
    """Technologies whose only products (besides CO2) are such goods: they are left out of the interface (fuel production stays)."""
    out = set()
    for t, rows in flow_table().items():
        prods = {l for _y, l, v in rows if v > 0 and not l.startswith(("CO2", "GWP", "MOB_"))}
        if prods and prods <= NON_ENERGY_PRODUCTS:
            out.add(t)
    return out


def catalog():
    """(catalog, pool by kind): catalog.json is read again when it changes, so a rebuilt catalog needs no restart of the server."""
    f = HERE / "data" / "catalog.json"
    a = HERE / "data" / "allparams.json"
    m = (f.stat().st_mtime_ns, a.stat().st_mtime_ns if a.exists() else 0)
    if m != _CATALOG["mtime"]:
        cat = json.loads(f.read_text(encoding="utf8"))
        out = non_energy_products(cat)
        cat["technologies"] = [x for x in cat["technologies"] if x["id"] not in out]
        _CATALOG.update(
            mtime=m,
            cat=cat,
            pool={"tech": {x["id"]: x for x in cat["technologies"]}, "res": {x["id"]: x for x in cat["resources"]}},
        )
    return _CATALOG["cat"], _CATALOG["pool"]


_DIST = ("SD", "MD", "LD", "ELD")
#: costs and capacity factor are defined once for the whole vehicle (the base technology), not for each distance variant
_COST_ONCE = ("c_inv", "c_maint", "c_p", "ref_size")
#: parameters that every distance variant has with the same meaning: a change of the base applies to all variants
_SAME_FOR_VARIANTS = ("lifetime", "i_hurdle")


def variants_of(base):
    """The distance variants of a vehicle technology (CAR_EV -> CAR_EV_SD, _MD, _LD, _ELD), from the technology list of the model."""
    pool = catalog()[1]["tech"]
    return [f"{base}_{d}" for d in _DIST if f"{base}_{d}" in pool] if base in pool else []


def base_of(tech):
    for d in _DIST:
        if tech.endswith("_" + d) and tech[: -len(d) - 1] in catalog()[1]["tech"] and variants_of(tech[: -len(d) - 1]):
            return tech[: -len(d) - 1]
    return None


def tech_layers():
    """Main output layer of each technology (tech_layers.json, built by build_refvalues.py): tells the unit of its capacity (GW, Mpkm/h, Mtkm/h)."""
    f = HERE / "data" / "tech_layers.json"
    return json.loads(f.read_text(encoding="utf8")) if f.exists() else {}


def infrastructure():
    """Technologies that are infrastructure (grids, transformers, storage): left out of the installed-capacity charts. They are the model's
    INFRASTRUCTURE* and STORAGE_TECH sets (QC_data.dat) plus the transformers and grids by name."""
    f = HERE.parents[2] / "shared" / "data" / "QC_data.dat"
    txt = re.sub(r"#[^\n]*", "", f.read_text(encoding="utf8", errors="ignore"))
    out = set()
    for m in re.finditer(r"set\s+(?:INFRASTRUCTURE|STORAGE_TECH)\w*\s*:=\s*(.*?);", txt, re.S):
        out.update(m.group(1).split())
    out.update(t for t in tech_layers() if t.startswith("TRAFO") or t.endswith("_GRID"))
    return sorted(out)


#: what a user may change (schema.py): parameter -> (applies to, label, unit)
def unit_for(unit, items):
    """The unit of a parameter for these technologies: the schema gives it in GW and GWh, but the capacity of a carbon-capture technology is in kt CO2/h
    and a vehicle's in Mpkm/h or Mtkm/h (same rule as unitFor() in static/js/results.js). Technologies of several families: the schema's unit."""
    tl = tech_layers()
    fams = set()
    for it in items:
        layer = tl.get(it) or next((l for t, l in tl.items() if t.startswith(it + "_")), "")
        fams.add("co2" if layer.startswith("CO2") else "freight" if layer.startswith("MOB_FREIGHT") else "pass" if layer.startswith("MOB_") else "")
    base = {"co2": ("kt CO2", "kt CO2/h"), "freight": ("Mtkm", "Mtkm/h"), "pass": ("Mpkm", "Mpkm/h")}.get(fams.pop()) if len(fams) == 1 else None
    if not base:
        return unit
    return re.sub(r"/GWh", f"/({base[0]})", re.sub(r"/GW(?!h)", f"/({base[1]})", unit)).replace("GWh", base[0]).replace("GW", base[1])


PARAMS = {k: (p["applies"], p["label"], p["unit"]) for k, p in schema.PARAMS.items()}
#: cumulative emission budgets 2020-2050 [kt CO2-eq]: key -> (value, IPCC scenario)
BUDGETS = {k: (b["kt"], b["note"]) for k, b in schema.BUDGETS.items()}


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


_REFV = {}


def _ref_file(name):
    f = HERE / "data" / name
    if not f.exists():
        return {}
    m = f.stat().st_mtime_ns
    if _REFV.get(name, (None,))[0] != m:
        _REFV[name] = (m, json.loads(f.read_text(encoding="utf8")))
    return _REFV[name][1]


def ref_value(param, year, item, mode="snapshot"):
    """The reference value of a parameter of a technology (as the snapshot or the pathway model loads it); None when the data and the schema give no limit."""
    table = (_ref_file("refvalues_pathway.json") or _ref_file("refvalues.json")) if mode == "pathway" else _ref_file("refvalues.json")
    return table.get(str(year), {}).get(param, {}).get(item, schema.PARAMS[param]["ref_default"])


def ref_f_max(year, item, mode="snapshot"):
    """Maximum installed capacity of a technology in the reference data: as the snapshot or the pathway model loads it (the pathway data file
    overrides some), the model's default when the data gives none."""
    table = (_ref_file("refvalues_pathway.json") or _ref_file("refvalues.json")) if mode == "pathway" else _ref_file("refvalues.json")
    return table.get(str(year), {}).get("f_max", {}).get(item, schema.PARAMS["f_max"]["ref_default"])


# what the "All parameters" page may edit, per parameter: the interface edits one value of the form (year, item) or (year); the rest is shown read-only with the reason
_READONLY_WHY = {
    "layers_in_out": "Flows of each technology (efficiencies, inputs and outputs): an editor is planned.",
}
#: parameters that the model computes with or the pathway keeps for itself: hidden in the list unless asked for
_INTERNAL = {
    "years_active": "Internal bookkeeping of the pathway: which phases a technology is active.",
    "decom_allowed": "Internal bookkeeping of the pathway: which technologies may be decommissioned.",
    "remaining_years": "Internal bookkeeping of the pathway: remaining lifetime of the existing capacity.",
    "diff_2015_phase": "Internal: number of years between 2015 and each phase.",
    "t_phase": "Internal: length of a phase.",
    "max_inv_phase": "Internal: investment ceiling per phase.",
    "trl": "Technology readiness level, used to filter technologies, not by the optimisation itself.",
    "trl_min": "Technology readiness level, used to filter technologies.",
    "trl_max": "Technology readiness level, used to filter technologies.",
    "f_grid_ext": "Grid data: not modifiable from the interface.",
    "k_security": "Grid data: not modifiable from the interface.",
    "l_grid_ext": "Grid data: not modifiable from the interface.",
    "n_stations": "Grid data: not modifiable from the interface.",
}


def allparams_edit():
    edit = {}
    for name, p in schema.PARAMS.items():
        if p.get("kind") != "let":
            continue
        shape = "year" if p["applies"] == "system" and p.get("index") == "year" else "item" if p["applies"] in ("tech", "res") else None
        if shape and p.get("monthly"):
            shape = "item_month"
        if shape and p.get("flow"):
            shape = "flow"
        if shape:
            edit[name] = {"shape": shape, "title": p["title"], "unit": p["unit"], "vmin": p.get("vmin", 0), "vmax": p.get("vmax"), "pathway_only": bool(p.get("pathway_only")), "uniform": bool(p.get("uniform"))}
    return edit


_ALLP = {"mtime": None, "body": b""}


def allparams_body():
    """allparams.json (every parameter of the pathway model, built by build_allparams.py) with the list of the editable ones in front."""
    f = HERE / "data" / "allparams.json"
    if not f.exists():
        return b'{"params":[],"edit":{},"why":{},"missing":true}'
    m = f.stat().st_mtime_ns
    if _ALLP["mtime"] != m:
        head = json.dumps({"edit": allparams_edit(), "why": {**_INTERNAL, **_READONLY_WHY}, "internal": sorted(_INTERNAL)}, separators=(",", ":"))
        _ALLP.update(mtime=m, body=(head[:-1] + "," + f.read_text(encoding="utf8")[1:]).encode("utf8"))
    return _ALLP["body"]


_FLOWL = {"mtime": None, "v": set()}


def flow_layers():
    """The layers a technology can have a flow in (those of the model's own layers_in_out table)."""
    f = HERE / "data" / "allparams.json"
    if f.exists() and _FLOWL["mtime"] != f.stat().st_mtime_ns:
        d = json.loads(f.read_text(encoding="utf8"))
        _FLOWL.update(mtime=f.stat().st_mtime_ns, v={r[2] for p in d["params"] if p["n"] == "layers_in_out" for r in p["rows"]})
    return _FLOWL["v"]


def flow_table():
    """layers_in_out of the model by technology: {tech: [[year, layer, value], ...]}."""
    f = HERE / "data" / "allparams.json"
    if f.exists() and _FLOWL.get("tmtime") != f.stat().st_mtime_ns:
        d = json.loads(f.read_text(encoding="utf8"))
        t = {}
        for p in d["params"]:
            if p["n"] == "layers_in_out":
                for y, tech, layer, v in p["rows"]:
                    t.setdefault(tech, []).append([int(y[5:]), layer, v])
        _FLOWL.update(tmtime=f.stat().st_mtime_ns, table=t)
    return _FLOWL.get("table", {})


LAYERS = layers.Store(DATA / "layers")
_REF_FILE = re.compile(r"^base_(\d{4}|pathway)_L([0-9a-f]{10})$")


def layer_list():
    """The layers with, for each, the calculations whose reference (the model with the layer) is already computed: runs on those start at once."""
    ok = fingerprint.cache_state(CACHE_DIR) != "stale"
    have = {}
    for f in CACHE_DIR.glob("base_*_L*.json") if ok else []:
        m = _REF_FILE.match(f.stem)
        if m:
            have.setdefault(m.group(2), []).append(m.group(1))
    return [dict(l, refs=sorted(have.get(l["hash"], []))) for l in LAYERS.names()]


def prune_layer_refs():
    """A layer that was edited has a new fingerprint: the reference computed for its old content will never be used again."""
    live = {l["hash"] for l in LAYERS.names()}
    for f in CACHE_DIR.glob("base_*_L*.json"):
        m = _REF_FILE.match(f.stem)
        if m and m.group(2) not in live:
            f.unlink(missing_ok=True)
    used = {(j.get("result") or {}).get("base", {}).get("run") for j in JOBS.values()}  # dashboards that an existing run compares with
    for p in RUNS_DIR.glob("reference_L*"):
        if p.is_dir() and p.name.split("_L")[-1] not in live and p.name not in used and time.time() - p.stat().st_mtime > 3600:
            shutil.rmtree(p, ignore_errors=True)
