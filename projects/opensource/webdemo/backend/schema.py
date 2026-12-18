"""What a user may change, described once. The server validates from it, the worker writes the my_changes.dat lines from it, the page builds
its forms, hints, units and the Guide from it (the server puts public() into the page), and tools/build_refvalues.py reads the list of parameters to dump.

To offer a new model parameter indexed by [year, item], add ONE entry to PARAMS below:
    "co2_prod": dict(applies="res", tab="costs", title="CO2 of production", label="CO2 emissions of production", unit="kt CO2-eq/GWh",
                     op="mult", kind="let", ref_default=0, hint="Emissions released to produce one unit of the resource."),
then run `python tools/build_all.py` so the reference values show next to the field (the page reminds you when it is needed).
Fields: applies "tech" | "res"; tab (the tab of the form that offers it): "costs" | "limits" | "flows", and for a system parameter "costs" | "carbon" | "demand" | "shares"; op, the default way to change it: "mult" (multiply by) or "set" (set to);
kind "let" (a `let` on the model parameter) or "use" (a constraint on the yearly use of a resource: also give sign "<=" or ">=");
monthly True when the parameter has one value per month (c_op);
ops: the ways to change it that make sense (default both "mult" and "set"); vmin / vmax: the range of a value that is set (default 0 to 1e7); ref_default: the value when the data does not give one (None = no limit).
"""

YEARS = (2020, 2025, 2030, 2035, 2040, 2045, 2050)
FUTURE = (2030, 2035, 2040, 2045, 2050)  # a pathway scenario may only change these years: 2020 and 2025 are historical

PARAMS = {
    "c_inv": dict(
        applies="tech",
        tab="costs",
        title="Investment cost",
        label="investment cost",
        unit="M$/GW",
        op="mult",
        kind="let",
        ref_default=0,
        hint="Cost to install one unit of capacity.",
    ),
    "c_maint": dict(
        applies="tech",
        tab="costs",
        title="Maintenance cost",
        label="maintenance cost",
        unit="M$/GW/year",
        op="mult",
        kind="let",
        ref_default=0,
        hint="Yearly operation and maintenance cost per unit of capacity.",
    ),
    "c_op": dict(
        applies="res",
        tab="costs",
        title="Price",
        label="price",
        unit="M$/GWh",
        op="mult",
        kind="let",
        monthly=True,
        ref_default=0,
        hint="Price of the resource, all months.",
    ),
    "f_max": dict(
        applies="tech",
        tab="limits",
        title="Max installed capacity",
        label="max installed capacity",
        unit="GW",
        op="set",
        kind="let",
        ref_default=10000,
        hint="Upper limit on the installed capacity. 0 forbids the technology. A limit below what already exists can make the model infeasible.",
    ),
    "f_min": dict(
        applies="tech",
        tab="limits",
        title="Min installed capacity",
        label="min installed capacity",
        unit="GW",
        op="set",
        kind="let",
        ref_default=0,
        hint="Lower limit: forces at least this capacity to be installed.",
    ),
    "out_max": dict(
        applies="tech",
        tab="limits",
        title="Max annual production",
        label="max annual production",
        unit="GWh",
        op="set",
        kind="let",
        ref_default=None,
        hint="Upper limit on the energy the technology produces in a year. 0 forbids its use. Cannot be combined with the maximum share of the sector output (both limit the production).",
    ),
    "out_min": dict(
        applies="tech",
        tab="limits",
        title="Min annual production",
        label="min annual production",
        unit="GWh",
        op="set",
        kind="let",
        ref_default=0,
        hint="Forces the technology to produce at least this energy each year. Cannot be combined with the minimum share of the sector output.",
    ),
    "lifetime": dict(
        applies="tech",
        tab="costs",
        title="Lifetime",
        label="lifetime",
        unit="years",
        op="mult",
        kind="let",
        ref_default=20,
        vmin=1,
        vmax=100,
        hint="Years a unit works before it is replaced. A shorter life makes the yearly cost of the investment higher. In a pathway, the age of the units that already exist is fixed by the data.",
    ),
    "i_hurdle": dict(
        applies="tech",
        tab="costs",
        title="Hurdle rate",
        label="hurdle rate",
        unit="per year (0.04 = 4 %)",
        op="mult",
        kind="let",
        ref_default=0.04,
        vmin=0.0001,
        vmax=1,
        hint="Yearly rate used to spread the investment cost of this technology over its lifetime. It cannot be 0 (use 0.0001 for about 0 %).",
    ),
    "c_p": dict(
        applies="tech",
        tab="limits",
        title="Capacity factor (yearly)",
        label="yearly capacity factor",
        unit="0 to 1",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=1,
        vmin=0,
        vmax=1,
        hint="Largest share of the year the installed capacity can work at full power (0.3 = 30 %). 1 means no limit.",
    ),
    "fmax_perc": dict(
        applies="tech",
        tab="limits",
        title="Max share of its sector output",
        label="max share of its sector output",
        unit="0 to 1",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=1,
        vmin=0,
        vmax=1,
        hint="Largest share of the yearly output of its sector (e.g. all low-temperature heat) that this technology may supply. Cannot be combined with the maximum annual production. The sector is the group of technologies that supply the same type of energy (for medium-voltage electricity it includes the transformers).",
    ),
    "fmin_perc": dict(
        applies="tech",
        tab="limits",
        title="Min share of its sector output",
        label="min share of its sector output",
        unit="0 to 1",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0,
        vmin=0,
        vmax=1,
        hint="Smallest share of the yearly output of its sector that this technology must supply. Cannot be combined with the minimum annual production. The sector is the group of technologies that supply the same type of energy (for medium-voltage electricity it includes the transformers). A technology whose maximum capacity is 0 cannot meet a minimum.",
    ),
    "avail": dict(
        applies="res",
        tab="limits",
        title="Availability",
        label="availability",
        unit="GWh/year",
        op="mult",
        kind="let",
        ref_default=0,
        vmax=1e9,
        hint="Quantity of the resource that exists each year (the model cannot use more). Different from the limit on use: this is the physical supply.",
    ),
    "SDR": dict(
        applies="system",
        tab="costs",
        index="year",
        pathway_only=True,
        title="Social discount rate",
        uniform=True,  # one value for every year, historical ones included: the page offers no choice of years
        label="social discount rate",
        unit="per year (0.04 = 4 %)",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0.04,
        vmin=0,
        vmax=0.3,
        hint="Rate used to compare costs paid in different years. A higher rate makes later spending count for less. One value for all years. It only matters in a pathway.",
    ),
    "ccs_limit": dict(
        applies="system",
        tab="carbon",
        index="year",
        pathway_only=True,
        title="Carbon capture limit",
        label="carbon capture limit",
        unit="kt CO2-eq/year",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=None,
        vmin=0,
        vmax=1e7,
        hint="Largest quantity of CO2 that can be captured each year. The reference value of each year is shown below.",
    ),
    "heating_month": dict(
        applies="system",
        tab="demand",
        index="month",
        title="Space heating over the year",
        label="space heating over the year",
        unit="share of the year",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0,
        vmin=0,
        vmax=1,
        hint="Share of the yearly space-heating demand that falls in each month. The 12 values add up to 1.",
    ),
    "lighting_month": dict(
        applies="system",
        tab="demand",
        index="month",
        title="Lighting over the year",
        label="lighting over the year",
        unit="share of the year",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0,
        vmin=0,
        vmax=1,
        hint="Share of the yearly lighting demand that falls in each month. The 12 values add up to 1.",
    ),
    "cooling_month": dict(
        applies="system",
        tab="demand",
        index="month",
        title="Cooling over the year",
        label="cooling over the year",
        unit="share of the year",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0,
        vmin=0,
        vmax=1,
        hint="Share of the yearly space-cooling demand that falls in each month. The 12 values add up to 1.",
    ),
    "elec_export_month": dict(
        applies="system",
        tab="demand",
        index="month",
        title="Electricity export over the year",
        label="electricity export over the year",
        unit="share of the year",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0,
        vmin=0,
        vmax=1,
        hint="Share of the yearly electricity exports that falls in each month. The 12 values add up to 1.",
    ),
    "use_max": dict(
        applies="res",
        tab="limits",
        title="Max annual use",
        label="max annual use",
        unit="GWh/year",
        op="mult",
        kind="use",
        sign="<=",
        hint='Upper limit on the quantity of the resource used each year. "multiply by" is relative to the reference run (0.5 = half as much); "set to" is an absolute value; 0 removes the resource.',
    ),
    "use_min": dict(
        applies="res",
        tab="limits",
        title="Min annual use",
        label="min annual use",
        unit="GWh/year",
        op="mult",
        kind="use",
        sign=">=",
        hint='Forces the system to use at least this quantity each year ("multiply by" is relative to the reference run).',
    ),
}

#: pathway transition parameters (PES_data_pathway.dat). unit "pct": a share stored as a fraction, shown as a percentage; min / max are fractions.
#: per_phase: a parameter indexed by phase, written once for each of these phases.
TRANSITION = {
    "limit_LT_renovation": dict(
        title="Low-temperature heat",
        label="Low-temperature heat: share of the demand that can change technology per phase",
        help="Share of the heating demand (buildings) that can change technology in one 5-year phase.",
        unit="pct",
        min=0,
        max=10,
        sens_label="Pace of change: low-temperature heat",
        sens_unit="% of the demand per 5-year phase",
    ),
    "limit_HT_renovation": dict(
        title="High-temperature heat",
        label="High-temperature heat: share of the demand that can change technology per phase",
        help="Same limit for industrial high-temperature heat.",
        unit="pct",
        min=0,
        max=10,
        sens_label="Pace of change: high-temperature heat",
        sens_unit="% of the demand per 5-year phase",
    ),
    "limit_elec_renovation": dict(
        title="Electricity supply",
        label="Electricity supply: share that can change technology per phase",
        help="Share of the electricity supply that can change technology in one phase.",
        unit="pct",
        min=0,
        max=10,
        sens_label="Pace of change: electricity supply",
        sens_unit="% per 5-year phase",
    ),
    "limit_pass_mob_changes": dict(
        title="Passenger mobility",
        label="Passenger mobility: share that can change technology per phase",
        help="Share of passenger transport that can change technology in one phase.",
        unit="pct",
        min=0,
        max=10,
        sens_label="Pace of change: passenger mobility",
        sens_unit="% per 5-year phase",
    ),
    "limit_freight_changes": dict(
        title="Freight mobility",
        label="Freight mobility: share that can change technology per phase",
        help="Share of freight transport that can change technology in one phase.",
        unit="pct",
        min=0,
        max=10,
        sens_label="Pace of change: freight mobility",
        sens_unit="% per 5-year phase",
    ),
    "max_share_cost_phase": dict(
        title="Spending per phase",
        label="Largest share of the total transition cost in one phase",
        help="Largest share of the whole transition cost that a single 5-year phase can represent. Six phases need at least 16.7 % each on average.",
        unit="pct",
        min=1 / 6,
        max=1,
        sens_label="Largest share of the transition cost in one phase",
        sens_unit="% of the total (at least 16.7)",
    ),
    "max_inv_phase": dict(
        title="Investment per phase",
        label="Maximum investment per phase",
        help="Maximum investment in each 5-year phase, from 2025-2030 to 2045-2050.",
        unit="M$CAD per phase",
        min=0,
        max=1e7,
        per_phase=("2025_2030", "2030_2035", "2035_2040", "2040_2045", "2045_2050"),
        sens_label="Maximum investment per phase",
        sens_unit="M$CAD per phase",
    ),
}

#: cumulative emission budgets 2020-2050 [kt CO2-eq] (IPCC): key -> value and wording
BUDGETS = {
    "67": dict(kt=883428, note="limits warming to 2 C with a 67 % probability", short="2 °C, 67 %"),
    "83": dict(kt=691000, note="limits warming to 2 C with an 83 % probability", short="2 °C, 83 %"),
}

#: names of the end-use demands (layers of the model)
LAYERS = {
    "ELECTRICITY_LV": "Electricity, low voltage",
    "ELECTRICITY_MV": "Electricity, medium voltage",
    "ELECTRICITY_HV": "Electricity, high voltage",
    "ELECTRICITY_EHV": "Electricity, extra-high voltage",
    "ELECTRICITY_EHV_EXPORT": "Electricity export",
    "HEAT_HIGH_T": "Heat, high temperature",
    "HEAT_LOW_T_HW": "Heat, hot water",
    "HEAT_LOW_T_SH": "Heat, space heating",
    "HEAT_LOW_T_SC": "Cooling, space cooling",
    "LIGHTING": "Lighting",
    "MOBILITY_PASSENGER_SD": "Passenger mobility, short distance",
    "MOBILITY_PASSENGER_MD": "Passenger mobility, medium distance",
    "MOBILITY_PASSENGER_LD": "Passenger mobility, long distance",
    "MOBILITY_PASSENGER_ELD": "Passenger mobility, extra-long distance",
    "MOBILITY_FREIGHT_SD": "Freight, short distance",
    "MOBILITY_FREIGHT_MD": "Freight, medium distance",
    "MOBILITY_FREIGHT_LD": "Freight, long distance",
    "MOBILITY_FREIGHT_ELD": "Freight, extra-long distance",
}


#: pairs of parameters that limit the same thing in two ways: a scenario may use only one of each pair for a given technology and year


# ---- shares of the mobility and heat systems: a value per year, between 0 and 1. A minimum and a maximum for each ----
_DIST = {"sd": "short distance", "md": "medium distance", "ld": "long distance", "eld": "extra-long distance"}
_SHARES = [  # (name stem, what it is a share of, distances)
    ("share_mobility_public_{b}_{d}", "Public transport share of passenger mobility, {d}", _DIST),
    ("share_public_rail_{b}_{d}", "Rail share of public transport, {d}", _DIST),
    ("share_public_air_{b}_{d}", "Air share of public transport, {d}", {k: _DIST[k] for k in ("ld", "eld")}),
    ("share_public_schoolbus_{b}_{d}", "Schoolbus share of public transport, {d}", {"sd": _DIST["sd"]}),
    ("share_private_suv_{b}_{d}", "SUV share of private road mobility, {d}", _DIST),
    ("share_freight_rail_{b}_{d}", "Rail share of freight, {d}", {k: _DIST[k] for k in ("ld", "eld")}),
    ("share_freight_air_{b}_{d}", "Air share of freight, {d}", {"eld": _DIST["eld"]}),
    ("share_freight_maritime_{b}_{d}", "Maritime share of freight, {d}", {"eld": _DIST["eld"]}),
]
for _stem, _what, _ds in _SHARES:
    for _b, _bw in (("min", "minimum"), ("max", "maximum")):
        for _d, _dw in _ds.items():
            PARAMS[_stem.format(b=_b, d=_d)] = dict(
                applies="system",
                tab="shares",
                index="year",
                group="Mobility and heat shares",
                title=f"{_what.format(d=_dw)}, {_bw}",
                label=f"{_bw} {_what.format(d=_dw)[0].lower() + _what.format(d=_dw)[1:]}",
                unit="0 to 1",
                op="set",
                ops=("set",),
                kind="let",
                ref_default=0 if _b == "min" else 1,
                vmin=0,
                vmax=1,
                hint="A share between 0 and 1 of the transport demand. Set the minimum and the maximum to the same value to fix it."
                + (" For this one it is required: the model computes the schoolbus transport from it, so the minimum and the maximum must be equal in every year." if _stem.startswith("share_mobility_public_") and _d == "sd" else ""),
            )
for _k, _t, _w in (
    ("bulk_carrier", "Bulk carriers", "bulk carriers"),
    ("container", "Container ships", "container ships"),
    ("oil_tanker", "Oil tankers", "oil tankers"),
):
    PARAMS[f"share_freight_maritime_{_k}"] = dict(
        applies="system",
        tab="shares",
        index="year",
        group="Mobility and heat shares",
        title=f"{_t} share of maritime freight",
        label=f"{_w} share of maritime freight",
        unit="0 to 1",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0,
        vmin=0,
        vmax=1,
        hint="Share of the maritime freight carried by this type of ship.",
    )
for _b, _bw in (("min", "minimum"), ("max", "maximum")):
    PARAMS[f"share_heat_dhn_{_b}"] = dict(
        applies="system",
        tab="shares",
        index="year",
        group="Mobility and heat shares",
        title=f"District heating share of low-temperature heat, {_bw}",
        label=f"{_bw} district heating share of low-temperature heat",
        unit="0 to 1",
        op="set",
        ops=("set",),
        kind="let",
        ref_default=0 if _b == "min" else 1,
        vmin=0,
        vmax=1,
        hint="Share of the low-temperature heat supplied by district heating networks.",
    )


# the flows of a technology (layers_in_out): what it takes in (negative) and gives out (positive) per unit of its main output, for each layer
PARAMS["layers_in_out"] = dict(
    applies="tech",
    tab="flows",
    flow=True,
    title="Flow of a technology",
    label="flow",
    unit="per unit of main output",
    op="set",
    kind="let",
    ref_default=0,
    vmin=-1000000,
    vmax=1000000,
    hint="What a technology takes in (negative) and gives out (positive) in each layer, per unit of its main output. The efficiency is the energy given out divided by the energy taken in.",
)

CONFLICTS = (("out_max", "fmax_perc"), ("out_min", "fmin_perc"))
CONFLICT_NOTE = "both limit the production of the technology: use only one of them"


def conflict_of(name):
    """The parameter that cannot be changed together with this one (None if it has none)."""
    return next((b if a == name else a for a, b in CONFLICTS if name in (a, b)), None)


def system_params():
    """Parameters that apply to the whole system (indexed by year or by month only)."""
    return {k: p for k, p in PARAMS.items() if p["applies"] == "system"}


def let_params(applies=None):
    """Names of the parameters written as a `let` (their reference values are read from the data)."""
    return [
        k
        for k, p in PARAMS.items()
        if p["kind"] == "let" and p["applies"] != "system" and not p.get("flow") and (applies is None or p["applies"] == applies)
    ]


def public():
    """What the page needs (put into index.html by the server)."""
    return {
        "conflicts": [list(c) for c in CONFLICTS],
        "years": YEARS,
        "future": FUTURE,
        "budgets": BUDGETS,
        "layers": LAYERS,
        "params": [
            dict(
                name=k, **{f: v for f, v in p.items() if f in ("applies", "tab", "title", "unit", "op", "ops", "vmin", "vmax", "hint", "kind", "index", "pathway_only", "monthly", "group", "flow", "uniform")}
            )
            for k, p in PARAMS.items()
        ],
        "transition": [dict(name=k, **{f: v for f, v in t.items() if f != "per_phase"}) for k, t in TRANSITION.items()],
    }


def limits(name):
    """(allowed ways to change it, smallest and largest value that can be set) for a parameter."""
    p = PARAMS[name]
    return p.get("ops", ("mult", "set")), p.get("vmin", 0), p.get("vmax", 1e7)
