"""A validated scenario -> text in the my_changes.dat syntax (the same file a user would write by hand). Pure functions: no model, no Julia.
How each parameter is written comes from schema.py."""

import re
from pathlib import Path

import schema

ROOT = Path(__file__).resolve().parents[4]
FUTURE = list(schema.FUTURE)
NL = chr(10)


def changes_text(p, ref=None, mode="snapshot", year=None, tag="web"):
    """Costs and limits. ref: use of each resource in the reference run (snapshot: {res: GWh}; pathway: {year: {res: GWh}}), for limits relative to it."""
    L, n = [], 0
    for c in p["changes"]:
        P = c["param"]
        spec = schema.PARAMS[P]
        if spec["applies"] == "system":  # a value per year, or a profile of 12 months
            if spec["index"] == "month":
                L += [f"let {P}[{m}] := {v!r};" for m, v in enumerate(c["value"], 1)]
            else:
                for y in [None] if spec.get("uniform") else c["years"] or (FUTURE if mode == "pathway" else [None]):
                    L.append(f"let {P}[y] := {c['value']!r};".replace("[y]", "['YEAR_%d']" % y) if y else f"for {{y in YEARS}} {{ let {P}[y] := {c['value']!r}; }}")
            continue
        if spec["kind"] == "use":  # limit on the quantity used (a constraint on Annual_Res)
            sign = spec["sign"]
            for i in c["items"]:
                if c["op"] == "set":
                    for y in c["years"] or (FUTURE if mode == "pathway" else [None]):
                        n += 1
                        L.append(
                            f"subject to {tag}_use_{n} {{y in YEARS}}: Annual_Res[y,'{i}'] {sign} {c['value']!r};"
                            if y is None
                            else f"subject to {tag}_use_{n}: Annual_Res['YEAR_{y}','{i}'] {sign} {c['value']!r};"
                        )
                else:  # x the use of the reference run, year by year
                    yrs = c["years"] or ([year] if mode == "snapshot" else FUTURE)
                    for y in yrs:
                        r0 = (ref if mode == "snapshot" else ref[y]).get(i, 0.0)
                        n += 1
                        L.append(
                            f"subject to {tag}_use_{n}: Annual_Res['YEAR_{y}','{i}'] {sign} {round(c['value'] * r0, 6)!r};"
                        )
            continue
        monthly = spec.get("monthly")
        rhs = lambda ref: f"{ref} * {c['value']!r}" if c["op"] == "mult" else repr(c["value"])
        for i in c["items"]:
            for y in c["years"] or (FUTURE if mode == "pathway" else [None]):
                Y = "y" if y is None else f"'YEAR_{y}'"
                if monthly and c.get("months"):  # only some months: one statement each
                    for m in c["months"]:
                        key = f"[{Y},'{i}',{m}]"
                        stmt = f"let {P}{key} := {rhs(P + key)};"
                        L.append("for {y in YEARS} { " + stmt + " }" if y is None else stmt)
                    continue
                head = (
                    "for {y in YEARS" + (", m in PERIODS" if monthly else "") + "}"
                    if y is None
                    else ("for {m in PERIODS}" if monthly else "")
                )
                idx = f"[{Y},'{i}'" + (",m]" if monthly else "]")
                if c.get("flow"):
                    idx = f"[{Y},'{i}','{c['flow']}']"
                stmt = f"let {P}{idx} := {rhs(P + idx)};"
                L.append(f"{head} {{ {stmt} }}" if head else stmt)
    return NL.join(L) + NL


def demand_text(p, mode, year):
    """Demand multipliers -> `let` lines on end_uses_demand_year (only the (end use, sector) pairs that exist in the data of each year)."""
    L = []
    for d in p.get("demand", []):
        for y in d["years"] or (FUTURE if mode == "pathway" else [year]):
            f = ROOT / "shared" / "data" / "EUD" / f"QC_eud_{y}.dat"
            have = set(
                re.findall(
                    r"let end_uses_demand_year\['YEAR_%d','(\w+)','(\w+)'\]" % y,
                    f.read_text(encoding="utf8", errors="ignore"),
                )
            )
            for s in d["sectors"]:
                if (d["layer"], s) in have:
                    k = f"end_uses_demand_year['YEAR_{y}','{d['layer']}','{s}']"
                    L.append(f"let {k} := {k} * {d['value']!r};")
    return NL.join(L) + (NL if L else "")


def transition_text(p):
    """Transition parameters of the pathway (pace of renovation, spending per phase): plain `let` lines."""
    L = []
    for t in p.get("transition", []):
        phases = schema.TRANSITION[t["param"]].get("per_phase")
        if (
            phases
        ):  # a parameter indexed by phase: 2020_2025 and earlier are historical, only the phases that build 2030 to 2050 are written
            L += [f'let {t["param"]}["{ph}"] := {t["value"]!r};' for ph in phases]
        else:
            L.append(f"let {t['param']} := {t['value']!r};")
    return NL.join(L) + (NL if L else "")


def carbon_text(p, base, mode, year, tag="web"):
    """Emission caps by year -> text. Pathway: the model's own gwp_limit parameter. Snapshot: a constraint on TotalGWP."""
    L = []
    for n, cap in enumerate(p.get("carbon", {}).get("caps", []), 1):
        for y in cap["years"] or [year]:
            if cap["op"] == "none":
                v = "Infinity"
            elif cap["op"] == "set":
                v = repr(cap["value"])
            else:
                ref = base["gwp"] if mode == "snapshot" else base["gwp_y"].get(y, base["gwp_y"].get(str(y)))
                v = repr(round(cap["value"] * ref, 3))
            L.append(
                f"let gwp_limit['YEAR_{y}'] := {v};"
                if mode == "pathway"
                else f"subject to {tag}_gwp_{n}: TotalGWP['YEAR_{y}'] <= {v};"
            )
    return NL.join(L) + (NL if L else "")
