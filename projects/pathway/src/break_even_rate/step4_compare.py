"""Step 4 - compare the predicted break-even rates (step 2) with the sweep (full MILP, step3_sweep.py).

For each technology: r_star_pred = highest r_star over the phases (the sweep puts the same rate on every phase).
Sweep bracket: the technology is "present" at a swept rate if its capacity exceeds MIN_GW in some year.
  highest present rate r_hi and the next higher swept rate r_next (absent)  =>  r_hi <= r* < r_next.
The prediction is consistent when it falls in that bracket.

Usage: python step4_compare.py --scen A|B|C [--csv break_even_rates.csv] [-o comparison.csv]
(default input: the results store out/break_even/prediction.csv; output also printed)
Run the two with matching settings (same scenario, same limit_elec_renovation, same data) or the comparison is meaningless.
"""
import argparse

import numpy as np
import pandas as pd

import common as c
import store

MIN_GW = 0.01


def sweep_bracket(tech, scen):
    runs = store.load_runs(tech).get(scen, [])
    if not runs:
        return np.nan, np.nan, 0
    present = sorted(r['rate'] for r in runs if max(r['cap']) > MIN_GW)
    swept = sorted(r['rate'] for r in runs)
    if not present:
        return 0.0, swept[0], len(runs)                  # never present: r* < lowest swept rate
    hi = present[-1]
    higher = [r for r in swept if r > hi]
    return hi, (higher[0] if higher else np.inf), len(runs)


def compare(rates, scen):
    best = rates[rates.status == 'enters'].groupby('tech').r_star.max()
    rows = []
    for tech in sorted(set(rates.tech)):
        lo, up, n = sweep_bracket(tech, scen)
        pred = best.get(tech, np.nan)
        st = set(rates.status[rates.tech == tech])
        if n == 0:
            verdict = 'no sweep'
        elif not st & {'enters', 'never', 'selected'}:
            verdict = 'not evaluated in step 1'
        elif 'selected' in st:
            pred = rates.i_hurdle0[rates.tech == tech].iloc[0]       # already chosen at the base rate: r* >= r0
            verdict = 'consistent' if up > pred else 'pred too high'
        elif np.isnan(pred):
            verdict = 'consistent' if lo == 0.0 else 'pred never, sweep present'
        else:
            verdict = 'consistent' if lo <= pred < up else ('pred too low' if pred < lo else 'pred too high')
        rows.append(dict(tech=tech, r_star_pred=pred, sweep_present_from=lo, sweep_absent_from=up, n_sweep_runs=n, verdict=verdict))
    return pd.DataFrame(rows)


def settings_warning(pred, scen):
    """Warn when the prediction and the sweep were run with different settings."""
    if not store.SWEEP.exists() or 'limit_elec_renovation' not in pred:
        return
    sw = pd.read_csv(store.SWEEP)
    sw = sw[sw.scen == scen]
    for col in ('limit_elec_renovation', 'mipgap'):
        if col in sw and col in pred:
            a, b = set(pred[col].dropna().astype(str)), set(sw[col].dropna().astype(str))
            if a and b and a != b:
                print(f'WARNING: {col} differs between prediction {sorted(a)} and sweep {sorted(b)}: comparison may be misleading.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scen', required=True, choices=list(c.SCENARIOS))
    ap.add_argument('--csv', help='break_even_rates.csv to use instead of the results store')
    ap.add_argument('techs', nargs='*', help='only these technologies')
    ap.add_argument('-o', '--output', help='also write the comparison to this CSV')
    a = ap.parse_args()
    pred = pd.read_csv(a.csv) if a.csv else store.load_prediction(a.scen)
    if a.techs:
        pred = pred[pred.tech.isin(a.techs)]
    settings_warning(pred, a.scen)
    out = compare(pred, a.scen)
    if a.output:
        out.to_csv(a.output, index=False)
    print(out.round(4).to_string(index=False))
