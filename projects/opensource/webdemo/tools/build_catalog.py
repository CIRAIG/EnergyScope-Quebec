"""Builds catalog.json: the technologies and resources a user may change in the web demo, grouped in 3 levels
(group > subgroup > item). The technologies are those of the model (model_sets.json, written by build_refvalues.py), the grouping
comes from the sets of QC_data.dat.
    python build_refvalues.py   then   python build_catalog.py
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # the webdemo folder
sys.path.insert(0, str(HERE / "backend"))
import schema  # the parameters a user may change (which technologies are offered depends on them)

ROOT = HERE.parents[2]
MODEL_SETS = HERE / "data" / "model_sets.json"  # written by build_refvalues.py: the sets of the model, computed by Julia from the data
if not MODEL_SETS.exists():
    sys.exit("model_sets.json is missing: run build_refvalues.py first (it reads the data with Julia), then this script.")

txt = (ROOT / "shared/data/QC_data.dat").read_text(encoding="utf8", errors="ignore")
txt = re.sub(r"#[^\n]*", "", txt)
SETS = {}
for m in re.finditer(r"\bset\s+(\w+)\s*(?:\[\s*([^\]]*?)\s*\])?\s*:=\s*(.*?);", txt, re.S):
    SETS[(m.group(1), (m.group(2) or "").strip("'\" "))] = m.group(3).split()
S = lambda name, key="": SETS.get((name, key), [])

# a technology / resource is offered only if the data gives it a cost or a limit (otherwise changing it would do nothing)
used_t, used_r = set(), set()
files = list((ROOT / "shared/data/Techs").glob("QC_techs_*.dat")) + [ROOT / "shared/data/QC_data.dat"]
for f in files:
    for line in f.read_text(encoding="utf8", errors="ignore").splitlines():
        m = re.match(
            r"\s*let\s+("
            + "|".join(k for k in schema.let_params("tech") if schema.PARAMS[k]["tab"] in ("costs", "limits"))  # not the technical ones: every technology has a lifetime
            + r")\[\s*'YEAR_\d+'\s*,\s*'(\w+)'\s*\]\s*:=\s*([-\d.eE+]+|Infinity)",
            line,
        )
        if m and m.group(3) not in ("0", "0.0", "0.0000"):
            used_t.add(m.group(2))
        m = re.match(r"\s*let\s+(c_op|avail)\[\s*'YEAR_\d+'\s*,\s*'(\w+)'", line)
        if m:
            used_r.add(m.group(2))
# the distance variants of a vehicle (CAR_EV_SD, _MD, _LD, _ELD) are offered whenever the vehicle is: its costs sit on the vehicle, but a user
# may want a limit on one distance only (fewer cars on extra-long trips)
_VARIANT = re.compile(r"(.+)_(?:SD|MD|LD|ELD)$")
techs = sorted(
    t
    for t in set(json.loads(MODEL_SETS.read_text(encoding="utf8"))["TECHNOLOGIES"])
    if t in used_t or ((m := _VARIANT.fullmatch(t)) and m.group(1) in used_t)
)
all_res = S("RESOURCES")
ress = sorted(r for r in all_res if r in used_r)

pretty = (
    lambda s: s.replace("_", " ")
    .title()
    .replace("Ev", "EV")
    .replace("Hp", "HP")
    .replace("Pv", "PV")
    .replace("Dhn", "DHN")
    .replace("Ng", "NG")
    .replace("H2", "H2")
)

# ---- technologies -> (group, subgroup)
GROUPS = {}  # tech -> (group, subgroup)


def put(ts, grp, sub):
    for t in ts:
        GROUPS.setdefault(t, (grp, sub))


SIZE = {"SD": "short distance", "MD": "medium distance", "LD": "long distance", "ELD": "extra-long distance"}
for (name, key), ts in SETS.items():
    if name != "TECHNOLOGIES_OF_END_USES_TYPE":
        continue
    m = re.fullmatch(r"MOB_(PUBLIC|PRIVATE|FREIGHT)_(\w+)", key)
    if m:
        kind, rest = m.groups()
        put(
            ts,
            {
                "PUBLIC": "Mobility, public passenger",
                "PRIVATE": "Mobility, private passenger",
                "FREIGHT": "Mobility, freight",
            }[kind],
            SIZE.get(rest, rest.lower()).capitalize(),
        )
    elif key.startswith("ELECTRICITY"):
        put(
            ts,
            "Electricity",
            {
                "ELECTRICITY_EHV": "Extra-high voltage (generation)",
                "ELECTRICITY_HV": "High voltage",
                "ELECTRICITY_MV": "Medium voltage",
                "ELECTRICITY_LV": "Low voltage (distributed)",
            }.get(key, pretty(key)),
        )
    elif key.startswith("HEAT"):
        put(
            ts,
            "Heat",
            {
                "HEAT_HIGH_T": "High temperature (industry)",
                "HEAT_LOW_T_DHN": "Low temperature, district heating",
                "HEAT_LOW_T_DECEN": "Low temperature, decentralised",
            }.get(key, pretty(key)),
        )
    elif key in ("H2", "H2_SYNFUELS") or "H2" in key or "FUEL" in key or "NG" in key:
        put(ts, "Hydrogen, gas and fuels", pretty(key))
    else:
        put(ts, "Industry and materials", pretty(key))
put(S("STORAGE_TECH"), "Storage", "Thermal and hydro storage")
for nm, sub in (
    ("INFRASTRUCTURE_ELEC_STORAGE", "Electricity storage"),
    ("INFRASTRUCTURE_GAS_STORAGE", "Gas and hydrogen storage"),
    ("INFRASTRUCTURE_OTHER_STORAGE", "Other storage"),
):
    put(S(nm), "Storage", sub)
put(S("INFRASTRUCTURE_ELEC_GRID"), "Grids and infrastructure", "Electricity grid")
put(S("INFRASTRUCTURE_GAS_GRID"), "Grids and infrastructure", "Gas and hydrogen grid")
# the model's INFRASTRUCTURE set also holds production plants (electrolysis, gasification...): only what carries or converts a flow between
# networks is infrastructure here; the rest is grouped by what it produces (below)
put(["BATTERY"], "Storage", "Electricity storage")
put(
    [t for t in S("INFRASTRUCTURE") if t.endswith("_GRID") or t.startswith("TRAFO") or "_COMP_" in t or "_EXP_" in t or t in ("DHN", "HT_LT", "HT_LT_DEC")],
    "Grids and infrastructure",
    "Other infrastructure",
)
put(
    S("TECHNOLOGIES_OF_CC") + S("TECHNOLOGIES_OF_CCS") + S("TECHNOLOGIES_OF_CCU") + S("ENERGY_TECHNOLOGIES_WITH_CC"),
    "Carbon capture and storage",
    "Capture, use and storage",
)
FAM = [
    ("CAR_", "Cars"),
    ("SUV_", "SUVs"),
    ("BUS_", "Buses"),
    ("COACH_", "Coaches"),
    ("SCHOOLBUS_", "School buses"),
    ("LCV_", "Light commercial vehicles"),
    ("TRUCK_", "Trucks"),
    ("SEMI_", "Semi-trailers"),
    ("TRAIN_", "Trains"),
    ("COMMUTER_RAIL", "Trains"),
    ("TRAMWAY", "Trains"),
    ("PLANE_", "Planes"),
    ("BULK_CARRIER", "Ships"),
    ("CONTAINER", "Ships"),
    ("OIL_TANKER", "Ships"),
    ("FERRY", "Ships"),
]
KEYS = [
    ("Hydrogen, gas and fuels", "Electrolysis and fuel cells", ("ELECTROLYSIS", "FC", "FUEL_CELL", "H2")),
    ("Hydrogen, gas and fuels", "Natural gas and biogas", ("NG", "SNG", "BIOGAS", "GAS", "METHAN", "SMR", "ATR", "AN_DIG", "GASIF")),
    (
        "Hydrogen, gas and fuels",
        "Liquid fuels and refining",
        ("DIESEL", "GASOLINE", "JET", "FT", "REFIN", "ETOH", "MEOH", "METHANOL", "ETHANOL", "PYROLYSIS", "CROPS_TO", "TO_DIESEL", "DIRECT_USAGE"),
    ),
    (
        "Electricity",
        "Generation",
        ("PV_", "WIND", "HYDRO", "NUCLEAR", "CCGT", "TIDAL", "GEO", "COGEN", "BATTERY", "ELEC"),
    ),
    (
        "Heat",
        "Boilers, heat pumps and renovation",
        ("BOILER", "HP_", "HEAT", "RENOVATION", "SOLAR", "DEC_", "DHN", "FURNACE", "KILN"),
    ),
    (
        "Industry and materials",
        "Industrial processes",
        (
            "IND_",
            "STEEL",
            "CEMENT",
            "ALUM",
            "PAPER",
            "FOOD",
            "PLASTIC",
            "ETHYL",
            "BENZ",
            "STYR",
            "XYL",
            "TOLU",
            "PROPYL",
            "PHENOL",
            "PET",
            "PVC",
            "PP",
        ),
    ),
]
for t in techs:
    if t in GROUPS:
        continue
    f = next((lab for pre, lab in FAM if t.startswith(pre)), None)
    if f:
        # the vehicle itself (it carries the costs) goes with its distance variants, in "All distances"
        vs = [v for v in GROUPS if re.fullmatch(re.escape(t) + r"_(SD|MD|LD|ELD)", v)]
        GROUPS[t] = (GROUPS[vs[0]][0], "All distances") if vs else ("Mobility, vehicle families", f)
        continue
    if t.startswith("TRAFO") or t.endswith("_GRID"):
        GROUPS[t] = ("Grids and infrastructure", "Transformers and grids")
        continue
    k = next(((g, sb) for g, sb, kw in KEYS if any(w in t for w in kw)), None)
    GROUPS[t] = k or ("Other technologies", "Other")

# ---- resources -> group
RG = {}


def rput(rs, grp):
    for r in rs:
        RG.setdefault(r, grp)


rput(S("FOSSIL_FUELS") + ["LNG", "URANIUM", "COAL"], "Fossil fuels and uranium")
rput(
    S("BIO_FUELS")
    + ["WOOD", "WET_BIOMASS", "WASTE", "WASTE_BIO", "WASTE_FOS", "ETHANOL", "BIO_ETHANOL", "BIO_METHANOL", "METHANOL"],
    "Biofuels and biomass",
)
rput([r for r in ress if r.startswith("BIOMASS_")], "Biofuels and biomass")
rput([r for r in ress if r.startswith("RES_")], "Renewable flows")
rput(
    [r for r in ress if r.startswith("ELEC") or r.endswith("_S") or r.startswith("H2_")],
    "Electricity, hydrogen and imports",
)
rput(
    [
        r
        for r in ress
        if r.startswith(
            (
                "PE",
                "PET",
                "PVC",
                "PP",
                "PS",
                "ETHYL",
                "BENZ",
                "PROPYL",
                "STYR",
                "XYL",
                "TOLU",
                "ETHANE",
                "PHENOL",
                "ACET",
            )
        )
    ],
    "Chemicals and plastics",
)
rput([r for r in ress if r.startswith("CO2")], "Carbon")
for r in ress:
    RG.setdefault(r, "Other resources")

for t, (g, sb) in list(GROUPS.items()):  # electricity: group by kind of plant, not by voltage level
    if g != "Electricity":
        continue
    if t.startswith("TRAFO"):
        GROUPS[t] = ("Grids and infrastructure", "Transformers and grids")
    else:
        GROUPS[t] = (
            ("Electricity", "Thermal and other power plants")
            if "GAS" in t
            else (
                "Electricity",
                next(
                    (
                        lab
                        for kw, lab in (
                            ("HYDRO", "Hydro"),
                            ("WIND", "Wind"),
                            ("PV_", "Solar PV"),
                            ("NUCLEAR", "Nuclear"),
                            ("TIDAL", "Tidal and geothermal"),
                            ("GEO", "Tidal and geothermal"),
                        )
                        if kw in t
                    ),
                    "Thermal and other power plants",
                ),
            )
        )
# ---- real names: technology_dictionary.csv ("Long name"), with rules for the distance variants and a few hand-written names
import csv

DICT = {}
for r in list(csv.reader(open(ROOT / "shared/utilities/technology_dictionary.csv", encoding="utf-8-sig")))[1:]:
    if r and r[0].strip() and len(r) > 2 and r[2].strip():
        DICT[r[0].strip()] = r[2].strip()
DIST = {"_ELD": "extra-long distance", "_SD": "short distance", "_MD": "medium distance", "_LD": "long distance"}
MANUAL = {
    "HFO": "Heavy fuel oil",
    "CO2_E": "CO2 emitted",
    "RES_GEO": "Geothermal resource",
    "RES_HYDRO": "Hydro resource",
    "RES_SOLAR": "Solar resource",
    "RES_TIDAL": "Tidal resource",
    "RES_WIND_ONSHORE": "Onshore wind resource",
    "RES_WIND_OFFSHORE": "Offshore wind resource",
    "ELEC_EXPORT_EHV": "Electricity exports, extra-high voltage",
    "ELEC_EXPORT_HV": "Electricity exports, high voltage",
    "ELEC_EXPORT_MV": "Electricity exports, medium voltage",
    "ELEC_EXPORT_LV": "Electricity exports, low voltage",
}


def real_name(i):
    if i in MANUAL:
        return MANUAL[i]
    if i in DICT:
        return DICT[i]
    for s, lab in DIST.items():
        if i.endswith(s) and i[: -len(s)] in DICT:
            return f"{DICT[i[:-len(s)]]}, {lab}"
    return pretty(i)


cat = {"technologies": [], "resources": []}
for t in techs:
    g, s = GROUPS[t]
    cat["technologies"].append({"id": t, "name": real_name(t), "group": g, "sub": s})
for r in ress:
    cat["resources"].append({"id": r, "name": real_name(r), "group": RG[r], "sub": RG[r]})
from collections import Counter as _C

_n = _C(x["name"] for k in cat for x in cat[k])
for k in cat:
    for x in cat[k]:
        x["label"] = x["name"] if _n[x["name"]] == 1 else f'{x["name"]} ({x["id"]})'
for k in cat:
    cat[k].sort(key=lambda x: (x["group"], x["sub"], x["name"]))
(HERE / "data" / "catalog.json").write_text(json.dumps(cat, indent=1), encoding="utf8")

from collections import Counter

print(len(techs), "technologies,", len(ress), "resources")
for k in ("technologies", "resources"):
    print(k, Counter((x["group"], x["sub"]) for x in cat[k]).most_common())
print("techs left in 'Other':", [x["id"] for x in cat["technologies"] if x["group"] == "Other technologies"][:40])

import fingerprint

fingerprint.stamp_built(
    "catalog"
)  # records the data version this list was built from (the app warns when it falls behind)
