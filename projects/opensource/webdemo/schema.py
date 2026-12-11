"""What a user may change, described once. The server validates from it, the worker writes the my_changes.dat lines from it, the page builds
its forms, hints, units and the Guide from it (the server puts public() into the page), and build_refvalues.py reads the list of parameters to dump.

To offer a new model parameter indexed by [year, item], add ONE entry to PARAMS below:
    "co2_prod": dict(applies="res", tab="costs", title="CO2 of production", label="CO2 emissions of production", unit="kt CO2-eq/GWh",
                     op="mult", kind="let", ref_default=0, hint="Emissions released to produce one unit of the resource."),
then run `python build_refvalues.py` so the reference values show next to the field (the page reminds you when it is needed).
Fields: applies "tech" | "res"; tab "costs" | "limits"; op, the default way to change it: "mult" (multiply by) or "set" (set to);
kind "let" (a `let` on the model parameter) or "use" (a constraint on the yearly use of a resource: also give sign "<=" or ">=");
monthly True when the parameter has one value per month (c_op); ref_default: the value when the data does not give one (None = no limit).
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
        hint="Upper limit on the energy the technology produces in a year. 0 forbids its use.",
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
        hint="Forces the technology to produce at least this energy each year.",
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


def let_params(applies=None):
    """Names of the parameters written as a `let` (their reference values are read from the data)."""
    return [k for k, p in PARAMS.items() if p["kind"] == "let" and (applies is None or p["applies"] == applies)]


def public():
    """What the page needs (put into index.html by the server)."""
    return {
        "years": YEARS,
        "future": FUTURE,
        "budgets": BUDGETS,
        "layers": LAYERS,
        "params": [
            dict(
                name=k, **{f: v for f, v in p.items() if f in ("applies", "tab", "title", "unit", "op", "hint", "kind")}
            )
            for k, p in PARAMS.items()
        ],
        "transition": [dict(name=k, **{f: v for f, v in t.items() if f != "per_phase"}) for k, t in TRANSITION.items()],
    }
