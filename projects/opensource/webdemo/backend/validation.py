"""Checks on what a user sends (a scenario, a sensitivity analysis, a tornado, a reference layer): each function refuses what the model cannot run and
returns the cleaned request. The page shows the same messages."""

import calendar
import json
import re
import fingerprint
import layers
import schema
from modeldata import ref_value
from modeldata import BUDGETS, DEMAND_PAIRS, LAYERS, LAYER_NAMES, NO_PCT, PARAMS, TRANSITION, _COST_ONCE, _SAME_FOR_VARIANTS, _ref_file, allparams_edit, base_of, catalog, flow_layers, flow_table, ref_f_max, unit_for, variants_of


def descs_of(j):
    p = j.get("params", {}) or {}
    return (
        list((p.get("carbon") or {}).get("descs", []))
        + [d["desc"] for d in p.get("demand", [])]
        + [t["desc"] for t in p.get("transition", [])]
        + [c["desc"] for c in p.get("changes", [])]
    )


def version_of(j):
    """The model version a run recorded when it started, and the files that changed since (None for runs made before this was recorded)."""
    prov = j.get("provenance")
    if not prov:
        return None
    return {"data": prov["data"], "code": prov["code"], "git": prov.get("git"), "changed": fingerprint.changed_since(prov)}


def _no_cells(p):
    """The parameters of a run without the (many) values of its reference layer: the lists of runs only need its name."""
    if p and p.get("layer"):
        p = dict(p, layer={k: v for k, v in p["layer"].items() if k != "cells"})
    return p
YEARS, FUTURE = schema.YEARS, schema.FUTURE  # a pathway scenario may only change FUTURE: 2020 and 2025 are historical


def validate_system(c, pathway):
    """A parameter of the whole system: a value for some years, or the 12 values of a monthly profile."""
    P = c["param"]
    spec = schema.PARAMS[P]
    label, unit, vmin, vmax = spec["label"], spec["unit"], spec.get("vmin", 0), spec.get("vmax", 1e7)
    assert c.get("op") == "set", "this parameter can only be set to a value"
    if spec["index"] == "month":
        vals = [float(x) for x in (c.get("values") or c["value"])]  # the page sends the 12 values as "value"
        assert len(vals) == 12 and all(0 <= x <= 1 for x in vals), "12 values between 0 and 1"
        tot = sum(vals)
        assert abs(tot - 1) < 0.01, f"the 12 values add up to {tot:.3f}, they must add up to 1"
        vals = [round(x / tot, 6) for x in vals]
        desc = f"{label[0].upper()}{label[1:]}: new monthly profile (Jan {vals[0]:.1%}, Jul {vals[6]:.1%}, Dec {vals[11]:.1%})"
        return {"param": P, "items": ["*"], "op": "set", "value": vals, "years": None, "desc": desc}
    assert pathway or not spec.get("pathway_only"), f"{label} only matters in a pathway run"
    v = float(c["value"])
    assert vmin <= v <= vmax, f"value: between {vmin:g} and {vmax:g} {unit}"
    years = None if spec.get("uniform") else c.get("years")  # a "uniform" parameter has one value for all years
    if years is not None:
        assert pathway, "years"
        years = sorted({int(y) for y in years})
        assert years and all(y in FUTURE for y in years), "2020 and 2025 are historical years: they cannot be changed"
        if len(years) == len(FUTURE):
            years = None
    desc = f"{label[0].upper()}{label[1:]}: set to {v:g}{'' if unit[0].isdigit() else ' ' + unit}" + (f" ({', '.join(map(str, years))})" if years else "")
    return {"param": P, "items": ["*"], "op": "set", "value": v, "years": years, "desc": desc}


def validate_change(c, pathway):
    if schema.PARAMS[c["param"]]["applies"] == "system":
        return validate_system(c, pathway)
    kind, label, unit = PARAMS[c["param"]]
    pool = catalog()[1][kind]
    scope = c["scope"]
    if scope == "item":
        assert c["target"] in pool
        items = [c["target"]]
        where = pool[c["target"]].get("label", c["target"])
        if kind == "tech":
            fam = variants_of(c["target"])
            if fam and c["param"] in _SAME_FOR_VARIANTS:
                items, where = items + fam, where + " (all distances)"
            elif fam and schema.PARAMS[c["param"]].get("flow"):
                with_flow = [t for t in fam if any(r[1] == c.get("flow") for r in flow_table().get(t, []))]
                assert with_flow, "this flow does not exist for the distance variants of this vehicle"
                items, where = with_flow, where + " (all distances)"
            elif base_of(c["target"]) and c["param"] in _COST_ONCE:
                raise AssertionError(
                    f"This cost is defined once for the whole vehicle: choose {pool[base_of(c['target'])].get('label')} instead of its distance variant."
                )
    elif scope == "sub":
        items = [i for i, x in pool.items() if x["group"] == c["group"] and x["sub"] == c["sub"]]
        where = f'all {c["sub"]} ({len(items)})'
    elif scope == "group":
        items = [i for i, x in pool.items() if x["group"] == c["group"]]
        where = f'all {c["group"]} ({len(items)})'
    else:
        raise AssertionError("scope")
    assert 0 < len(items) <= 200, "no item"
    op = c["op"]
    ops, vmin, vmax = schema.limits(c["param"])
    assert op in ops, "this parameter can only be " + ("set to a value" if ops == ("set",) else "multiplied")
    v = float(c["value"])
    assert 0 <= v <= 10 if op == "mult" else vmin <= v <= vmax, f"value: between {vmin:g} and {vmax:g} {unit}"
    flow = c.get("flow")
    if schema.PARAMS[c["param"]].get("flow"):
        assert scope == "item" and flow in flow_layers(), "a flow is changed for one technology and one layer"
    else:
        flow = None
    months = c.get("months")
    if months is not None:  # some months of a monthly parameter (a resource price)
        assert schema.PARAMS[c["param"]].get("monthly"), "months"
        months = sorted({int(m) for m in months})
        assert months and all(1 <= m <= 12 for m in months), "months: 1 to 12"
        if len(months) == 12:
            months = None
    years = c.get("years")
    if years is not None:
        assert pathway, "years"
        years = sorted({int(y) for y in years})
        assert years and all(y in FUTURE for y in years), "2020 and 2025 are historical years: they cannot be changed"
        if len(years) == len(FUTURE):
            years = None  # None = every year that can be changed (2030 to 2050 in a pathway)
    desc = (
        f"{label[0].upper()}{label[1:]} of {where}: "
        + (
            ("x" + f"{v:g}" + (" of the reference use" if c["param"].startswith("use_") else ""))
            if op == "mult"
            else f"set to {v:g} {unit_for(unit, items)}"
        )
        + (f" ({', '.join(map(str, years))})" if years else "")
        + (f" in {', '.join(calendar.month_abbr[m] for m in months)}" if months else "")
    )
    if flow:
        desc = desc.replace(" of ", f" in {flow} of ", 1)
    return {"param": c["param"], "items": items, "op": op, "value": v, "years": years, "months": months, "flow": flow, "desc": desc}


def validate_demand(items, pathway):
    """Multiplier on the demand of one end use, in one sector or in all of them; pathway: for chosen future years."""
    out = []
    assert len(items) <= 25, "too many demand changes"
    for c in items:
        layer, sector = c["layer"], c.get("sector") or None
        sectors = [s for l, s in DEMAND_PAIRS if l == layer and (sector is None or s == sector)]
        assert sectors, "demand"
        v = float(c["value"])
        assert 0 <= v <= 10, "value"
        years = c.get("years")
        if years is not None:
            assert pathway, "years"
            years = sorted({int(y) for y in years})
            assert years and all(
                y in FUTURE for y in years
            ), "2020 and 2025 are historical years: they cannot be changed"
            if len(years) == len(FUTURE):
                years = None
        desc = (
            f"Demand for {LAYER_NAMES.get(layer, layer.replace('_', ' ')).lower()} ({sector.lower() if sector else 'all sectors'}): x{v:g}"
            + (f" ({', '.join(map(str, years))})" if years else "")
        )
        out.append({"layer": layer, "sectors": sectors, "value": v, "years": years, "desc": desc})
    return out


def validate_transition(items, pathway):
    out = {}
    assert len(items) <= len(TRANSITION), "too many transition settings"
    for t in items:
        assert pathway, "transition parameters only exist in a pathway"
        k = t["param"]
        lab, lo, hi = TRANSITION[k]
        v = float(t["value"])
        assert lo - 1e-9 <= v <= hi, f"{lab}: value out of range"
        what = f"{v:,g} M$CAD per phase" if k in NO_PCT else f"{round(v * 100, 2):g} %"
        out[k] = {"param": k, "value": v, "desc": f"{lab}: {what}"}
    return list(out.values())


def validate_carbon(c, pathway):
    """Carbon constraints: an optional cumulative budget (pathway) and emission caps by year."""
    c = c or {}
    out = {"budget": None, "caps": [], "descs": []}
    if c.get("budget") or c.get("budget_kt") is not None:
        assert pathway, "budget"
        if c.get("budget"):  # a preset (key of BUDGETS), as written by older scenario files
            assert c["budget"] in BUDGETS, "budget"
            kt, lab = BUDGETS[c["budget"]]
        else:  # any value, in kt CO2-eq (the page's slider)
            kt = float(c["budget_kt"])
            assert 1e4 <= kt <= 1e7, "budget value"
            kt = round(kt)
            lab = next((n for k, n in BUDGETS.values() if k == kt), "")
        out["budget"] = next((k for k, (v, _) in BUDGETS.items() if v == kt), "custom")
        out["budget_kt"] = kt
        out["descs"].append(f"Emission budget 2020-2050: {kt:,} kt CO2-eq" + (f" ({lab})" if lab else ""))
    caps = c.get("caps", [])
    assert len(caps) <= 10, "too many caps"
    for cap in caps:
        op = cap["op"]
        assert op in ("set", "mult", "none")
        years = cap.get("years")
        if pathway:
            years = sorted({int(y) for y in years})
            assert years and all(
                y in FUTURE for y in years
            ), "2020 and 2025 are historical years: they cannot be changed"
        else:
            assert years is None and op != "none", "snapshot cap"
        v = 0.0 if op == "none" else float(cap["value"])
        assert 0 <= v <= (10 if op == "mult" else 1e7), "value"
        what = (
            "no cap (removes the default cap)"
            if op == "none"
            else (f"x{v:g} of the reference emissions" if op == "mult" else f"{v:,g} kt CO2-eq")
        )
        desc = "Emission cap" + (f" {', '.join(map(str, years))}" if years else "") + f": {what}"
        out["caps"].append({"op": op, "value": v, "years": years, "desc": desc})
        out["descs"].append(desc)
    return out


_MINMAX = re.compile(r"_(min|max)(?=_|$)")


def check_share_pairs(changes, mode, year, layer):
    """A minimum share above its maximum cannot be met: refuse it (the values compared are those the run would use, layer included)."""
    cells = {(c["p"], c["k"][0]): c["v"] for c in (layer or {}).get("cells", []) if len(c["k"]) == 1}

    def value(param, y):
        v = None
        for c in changes:  # the last change that covers this year wins
            if c["param"] == param and y in (c["years"] or (FUTURE if mode == "pathway" else [y])):
                v = c["value"]
        if v is not None:
            return v
        if (param, f"YEAR_{y}") in cells:
            return cells[(param, f"YEAR_{y}")]
        table = (_ref_file("refvalues_pathway.json") or _ref_file("refvalues.json")) if mode == "pathway" else _ref_file("refvalues.json")
        r = table.get(str(y), {}).get(param, {}).get(f"YEAR_{y}")
        return schema.PARAMS[param]["ref_default"] if r is None else r

    for c in changes:
        p = c["param"]
        m = _MINMAX.search(p)
        if not (m and p.startswith("share_")):
            continue
        for y in c["years"] or (FUTURE if mode == "pathway" else [year]):
            lo, hi = (p, _MINMAX.sub("_max", p, count=1)) if m.group(1) == "min" else (_MINMAX.sub("_min", p, count=1), p)
            assert value(lo, y) <= value(hi, y) + 1e-9, (
                f"{schema.PARAMS[lo]['title']} ({value(lo, y):g}) is above {schema.PARAMS[hi]['title']} ({value(hi, y):g}) in {y}: "
                "the minimum cannot exceed the maximum"
            )


def check_public_share_fixed(changes, mode, year, layer):
    """The model computes the schoolbus transport as a quotient by the public short-distance share, which is linear only when that share is fixed:
    its minimum and its maximum must be equal, in every year (QC_es_main.jl, share_public_schoolbus_sd_3). Refused here rather than after the model is built."""
    if not any(c["param"] in _PUBLIC_SD for c in changes) and not layer:
        return
    cells = {(c["p"], c["k"][0]): c["v"] for c in (layer or {}).get("cells", []) if len(c["k"]) == 1}
    table = (_ref_file("refvalues_pathway.json") or _ref_file("refvalues.json")) if mode == "pathway" else _ref_file("refvalues.json")

    def value(param, y):
        v = None
        for c in changes:
            if c["param"] == param and y in (c["years"] or (FUTURE if mode == "pathway" else [y])):
                v = c["value"]
        if v is not None:
            return v
        if (param, f"YEAR_{y}") in cells:
            return cells[(param, f"YEAR_{y}")]
        r = table.get(str(y), {}).get(param, {}).get(f"YEAR_{y}")
        return schema.PARAMS[param]["ref_default"] if r is None else r

    for y in (YEARS if mode == "pathway" else [year]):
        lo, hi = value("share_mobility_public_min_sd", y), value("share_mobility_public_max_sd", y)
        assert abs(lo - hi) < 1e-9, (
            f"The public transport share for short distance must be fixed: its minimum ({lo:g}) and its maximum ({hi:g}) differ in {y}. "
            "The model computes the schoolbus transport from it. Set both to the same value."
        )


_PUBLIC_SD = ("share_mobility_public_min_sd", "share_mobility_public_max_sd")


def check_forced_zero(changes, mode, year):
    """A minimum share or production on a technology that cannot produce (maximum capacity 0) makes the model switch off its whole sector."""
    for c in changes:
        if c["param"] not in ("fmin_perc", "out_min") or c["op"] != "set" or c["value"] <= 0:
            continue
        for y in c["years"] or (FUTURE if mode == "pathway" else [year]):
            for it in c["items"]:
                raised = any(
                    x["param"] == "f_max" and x["op"] == "set" and x["value"] > 0 and it in x["items"] and y in (x["years"] or FUTURE)
                    for x in changes
                )
                assert raised or ref_f_max(y, it, mode) != 0, (
                    f"{it} cannot produce in {y}: its maximum capacity is 0, so a minimum on it cannot be met "
                    "(the model would shut down its whole sector). Raise its maximum capacity first, or choose another technology."
                )


def check_limit_order(changes, mode, year):
    """A minimum above its maximum (capacity or yearly production) cannot be met, and the model stops: refused here, for every technology the change reaches
    (a single one, a sub-category, a category), whether the value is set or multiplied. The values compared are those the run would use."""
    for lo_p, hi_p, what, base_unit in (("f_min", "f_max", "capacity", "GW"), ("out_min", "out_max", "production", "GWh")):

        def years(c):
            return c["years"] or (FUTURE if mode == "pathway" else [year])

        def value(param, it, y):
            v = ref_value(param, y, it, mode)  # the reference value, then the changes in the order they were made
            for x in changes:
                if x["param"] == param and it in x["items"] and y in years(x):
                    v = x["value"] if x["op"] == "set" else (None if v is None else v * x["value"])
            return v

        for c in changes:
            if c["param"] not in (lo_p, hi_p):
                continue
            for it in c["items"]:
                unit = unit_for(base_unit, [it])
                for y in years(c):
                    lo, hi = value(lo_p, it, y), value(hi_p, it, y)
                    if lo is None or hi is None or lo <= hi + 1e-9:
                        continue
                    assert c["param"] != hi_p, f"{it}, {y}: the maximum {what} ({hi:g} {unit}) is below the minimum {what} ({lo:g} {unit})."
                    assert False, f"{it}, {y}: the minimum {what} ({lo:g} {unit}) is above the maximum {what} ({hi:g} {unit})."


def check_conflicts(changes):
    """Two changes that limit the same thing in two ways (schema.CONFLICTS) may not touch the same technology in the same year."""
    for i, a in enumerate(changes):
        other = schema.conflict_of(a["param"])
        for b in changes[i + 1 :]:
            if b["param"] != other:
                continue
            yrs = lambda c: set(c["years"] or FUTURE)
            both = set(a["items"]) & set(b["items"])
            assert not (both and yrs(a) & yrs(b)), (
                f"{PARAMS[a['param']][1]} and {PARAMS[b['param']][1]} cannot both be changed for {sorted(both)[0]}: "
                + schema.CONFLICT_NOTE
            )


YEAR_KEY = re.compile(r"^YEAR_(20[1-5]\d)$")


def validate_cells(cells):
    """The cells of a reference layer: known editable parameters, existing items, years of the model, values within bounds."""
    assert isinstance(cells, list) and len(cells) <= 20000, "too many values in a layer"
    edit, out = allparams_edit(), {}
    for c in cells:
        p, k, v = c["p"], c["k"], float(c["v"])
        assert p in edit, f"{p} cannot be part of a layer"
        shape = edit[p]["shape"]
        assert len(k) == {"year": 1, "item": 2, "item_month": 3, "flow": 3}[shape], f"{p}: wrong index"
        assert isinstance(k[0], str) and YEAR_KEY.match(k[0]), f"{p}: year"
        if shape != "year":
            kind = PARAMS[p][0]
            assert k[1] in catalog()[1][kind], f"{p}: unknown item {k[1]}"
        if shape == "flow":
            assert k[2] in flow_layers(), f"{p}: unknown layer {k[2]}"
        if shape == "item_month":
            k = [k[0], k[1], int(k[2])]
            assert 1 <= k[2] <= 12, f"{p}: month"
        _, lo, hi = schema.limits(p)
        assert v == v and abs(v) != float("inf") and lo <= v <= (hi if hi is not None else 1e12), f"{p}: value between {lo:g} and {hi:g}"
        out[(p, tuple(k))] = {"p": p, "k": list(k), "v": v}
    return sorted(out.values(), key=lambda c: (c["p"], [str(x) for x in c["k"]]))


def validate_layer(name):
    """The reference layer chosen for a run (None = the model's own reference): its name, fingerprint and cells, as saved on this computer."""
    if not name:
        return None
    d = LAYERS.read(name)
    cells = validate_cells(d["cells"])
    return {"name": d["name"], "hash": layers.digest(cells), "n": len(cells), "cells": cells} if cells else None


def validate(d):
    """Never trust the browser: only known parameters and items, within bounds."""
    mode = d["mode"]
    assert mode in ("snapshot", "pathway")
    year = int(d["year"])
    assert year in YEARS
    changes = d.get("changes", [])
    assert len(changes) <= 25, "too many changes"
    checked = [validate_change(c, mode == "pathway") for c in changes]
    check_conflicts(checked)
    check_forced_zero(checked, mode, year)
    check_limit_order(checked, mode, year)
    layer = validate_layer(d.get("layer"))
    check_share_pairs(checked, mode, year, layer)
    check_public_share_fixed(checked, mode, year, layer)
    p = {
        "changes": checked,
        "carbon": validate_carbon(d.get("carbon"), mode == "pathway"),
        "transition": validate_transition(d.get("transition", []), mode == "pathway"),
        "demand": validate_demand(d.get("demand", []), mode == "pathway"),
    }
    lim = float(d.get("limit_min", 5))
    assert 3 <= lim <= 60, "limit_min"
    p["limit"] = 60 * lim  # seconds, used by the pathway only
    p["save_results"] = bool(d.get("save_results"))  # keep the full _Results.pkl in out/webdemo/results/<run>/
    p["layer"] = layer
    return mode, year, p


def scenario_of(raw):
    """What the user asked for, as the page sent it (a validated copy): lets a past run be opened again in the form or saved as a scenario file."""
    keep = ("mode", "year", "limit_min", "carbon", "changes", "transition", "demand", "layer")
    return json.loads(json.dumps({k: raw[k] for k in keep if k in raw}))


def validate_base(d, mode, year):
    """The scenario a sensitivity or tornado analysis starts from (None = the reference scenario): same checks as a normal run."""
    sc = d.get("scenario")
    if not sc:
        return None
    _, _, p = validate(dict(sc, mode=mode, year=year, limit_min=5))
    cb = p["carbon"]
    if not (p["changes"] or p["transition"] or p["demand"] or cb["caps"] or cb["budget"]):
        return None
    return {k: p[k] for k in ("changes", "carbon", "transition", "demand")} | {"descs": descs_of({"params": p})}


def sweep_light(j):
    """A sweep without its result and finished steps: what the list of analyses needs."""
    d = {k: v for k, v in j.items() if k not in ("result", "steps_done", "provenance")}
    d["params"] = _no_cells(d.get("params"))
    d["version"] = version_of(j)
    d["n_done"] = len(j.get("result", {}).get("steps", [])) if j.get("result") else len(j.get("steps_done", []))
    return d


def validate_sweep(d):
    """One parameter varied over several values, everything else at the reference. Each step is a normal, validated change:
    a model parameter, an emission cap, or (pathway) a transition parameter."""
    mode = d["mode"]
    assert mode in ("snapshot", "pathway")
    pathway = mode == "pathway"
    year = int(d["year"])
    assert year in YEARS
    c = d["change"]
    kind = c.get("kind", "param")
    values = sorted({round(float(v), 6) for v in d["values"]})
    assert 2 <= len(values) <= 9, "between 2 and 9 different values"
    lim = float(d.get("limit_min", 5))
    assert 3 <= lim <= 60, "limit_min"
    if kind == "carbon":
        op = c["op"]
        assert op in ("mult", "set")
        yrs = (list(FUTURE) if c.get("years") == "all" else [2050]) if pathway else None
        steps = []
        for v in values:
            cb = validate_carbon({"caps": [{"op": op, "value": v, "years": yrs}]}, pathway)
            steps.append({"value": v, "desc": cb["descs"][0], "change": None, "carbon": cb, "transition": []})
        what = "Emission cap" + (
            (" in 2050" if yrs == [2050] else " every year 2030-2050") if pathway else f" in {year}"
        )
        return (
            mode,
            year,
            {
                "steps": steps,
                "limit": 60 * lim,
                "what": what,
                "op": op,
                "param": "carbon_" + op,
                "changes": [],
                "carbon": {},
                "transition": [],
            },
        )
    if kind == "transition":
        assert pathway and c["param"] in TRANSITION, "transition parameter"
        k = c["param"]
        steps = []
        for v in values:
            tr = validate_transition([{"param": k, "value": v}], True)
            steps.append(
                {
                    "value": v,
                    "desc": tr[0]["desc"],
                    "change": None,
                    "carbon": {"caps": [], "descs": []},
                    "transition": tr,
                }
            )
        return (
            mode,
            year,
            {
                "steps": steps,
                "limit": 60 * lim,
                "what": TRANSITION[k][0],
                "op": "set" if k in NO_PCT else "pct",
                "param": k,
                "changes": [],
                "carbon": {},
                "transition": [],
            },
        )
    assert c["param"] in PARAMS and c["op"] in ("mult", "set")
    steps = [{"value": v, "change": validate_change(dict(c, value=v, years=None), pathway)} for v in values]
    for st in steps:
        st["desc"] = st["change"]["desc"]
    what = steps[0]["desc"].split(": ")[0]  # e.g. "Investment cost of Onshore wind"
    return (
        mode,
        year,
        {
            "steps": steps,
            "limit": 60 * lim,
            "what": what,
            "op": c["op"],
            "param": c["param"],
            "changes": [],
            "carbon": {},
            "transition": [],
        },
    )


# ---- EXPERIMENTAL: tornado diagram (one-at-a-time variation of several parameter families by +/- x %).
#: id -> (label, parameter, kind of item, group, sub)
TORNADO = {
    "inv_hydro": ("Investment cost: hydropower", "c_inv", "tech", "Electricity", "Hydro"),
    "inv_wind": ("Investment cost: wind", "c_inv", "tech", "Electricity", "Wind"),
    "inv_pv": ("Investment cost: solar PV", "c_inv", "tech", "Electricity", "Solar PV"),
    "inv_thermal": (
        "Investment cost: thermal and other power plants",
        "c_inv",
        "tech",
        "Electricity",
        "Thermal and other power plants",
    ),
    "inv_heat_lt_dec": (
        "Investment cost: low-temperature heat, decentralised",
        "c_inv",
        "tech",
        "Heat",
        "Low temperature, decentralised",
    ),
    "inv_heat_lt_dh": (
        "Investment cost: low-temperature heat, district heating",
        "c_inv",
        "tech",
        "Heat",
        "Low temperature, district heating",
    ),
    "inv_heat_ht": (
        "Investment cost: high-temperature heat (industry)",
        "c_inv",
        "tech",
        "Heat",
        "High temperature (industry)",
    ),
    "inv_veh_private": ("Investment cost: private vehicles", "c_inv", "tech", "Mobility, private passenger", "All distances"),
    "inv_veh_public": ("Investment cost: public transport vehicles", "c_inv", "tech", "Mobility, public passenger", "All distances"),
    "inv_veh_freight": ("Investment cost: freight vehicles", "c_inv", "tech", "Mobility, freight", "All distances"),
    "inv_ccs": ("Investment cost: carbon capture and storage", "c_inv", "tech", "Carbon capture and storage", None),
    "inv_storage": ("Investment cost: storage", "c_inv", "tech", "Storage", None),
    "op_fossil": ("Price: fossil fuels and uranium", "c_op", "res", "Fossil fuels and uranium", None),
    "op_bio": ("Price: biofuels and biomass", "c_op", "res", "Biofuels and biomass", None),
    "op_elec": ("Price: electricity, hydrogen and imports", "c_op", "res", "Electricity, hydrogen and imports", None),
    "op_chem": ("Price: chemicals and plastics", "c_op", "res", "Chemicals and plastics", None),
    "maint_elec": ("Maintenance cost: power plants", "c_maint", "tech", "Electricity", None),
    "maint_heat": ("Maintenance cost: heat", "c_maint", "tech", "Heat", None),
}


def validate_tornado(d):
    """entries: preset families ({"preset": id}) and/or any model parameter chosen like in the sensitivity page ({param, scope, target | group})."""
    mode = d["mode"]
    assert mode in ("snapshot", "pathway")
    pathway = mode == "pathway"
    year = int(d["year"])
    assert year in YEARS
    entries = d["entries"]
    assert len(entries) >= 2, "choose at least 2 parameters"
    pct = float(d.get("pct", 20))
    assert 5 <= pct <= 50, "variation between 5 and 50 %"
    lim = float(d.get("limit_min", 5))
    assert 3 <= lim <= 60, "limit_min"
    steps = []
    for k, e in enumerate(entries):
        if "preset" in e:
            label, param, kind, group, sub = TORNADO[e["preset"]]
            base = {"param": param, "scope": "sub" if sub else "group", "group": group, "sub": sub}
        else:
            assert e["param"] in PARAMS and e["scope"] in ("item", "group", "sub"), "parameter"
            base = {
                "param": e["param"],
                "scope": e["scope"],
                "target": e.get("target"),
                "group": e.get("group"),
                "sub": e.get("sub") if e["scope"] == "sub" else None,
            }
            label = None
        for side, v in (("low", round(1 - pct / 100, 6)), ("high", round(1 + pct / 100, 6))):
            ch = validate_change(dict(base, op="mult", value=v, years=None), pathway)
            steps.append(
                {
                    "value": v,
                    "desc": ch["desc"],
                    "change": ch,
                    "id": f"e{k}",
                    "label": label or ch["desc"].split(": ")[0],
                    "side": side,
                }
            )
    return (
        mode,
        year,
        {
            "steps": steps,
            "limit": 60 * lim,
            "what": f"Tornado: {len(entries)} parameters, -{pct:g} % / +{pct:g} %",
            "op": "mult",
            "param": "tornado",
            "pct": pct,
            "tornado": True,
            "changes": [],
            "carbon": {},
            "transition": [],
        },
    )
