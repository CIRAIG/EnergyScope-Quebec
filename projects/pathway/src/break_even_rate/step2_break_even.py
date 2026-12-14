"""Step 2 - break-even hurdle rate from marginal costs (no solver needed).

Input  : marginal_costs.csv written by step 1, one row per (phase, tech):
           phase, tech, F_new, mc, K, tau0, lifetime, f_max, i_hurdle0
           mc  = marginal cost of forcing the technology in [M$/GW]
           K   = CAPEX coefficient of F_new without the annuity factor, so that capex = tau * K * F_new
           tau0, i_hurdle0, lifetime = annuity factor, hurdle rate and lifetime used in the run
Output : break_even_rates.csv, same rows plus
           dtau      = -mc / K                 change of annuity factor that cancels the marginal cost
           r_star    = tau^-1(tau0 + dtau, L)  hurdle rate at which the technology enters (first order)
           gap_ratio = mc / (K * (tau0 - 1/L)) > 1 : not chosen even at a 0 % rate
           status    : selected | blocked | enters | never | no_cost_data
           note      : why r_star is empty (e.g. 'not chosen even at 0 % (gap ratio 2.27 > 1)')

The annuity factor is tau(r, L) = r (1+r)^L / ((1+r)^L - 1), tau -> 1/L as r -> 0.
First order: valid while the optimal basis and the binaries do not change; step 4 checks it against the sweep.

Usage: python step2_break_even.py marginal_costs.csv [-o break_even_rates.csv]
       python step2_break_even.py --self-test
"""
import argparse
import sys

import numpy as np
import pandas as pd
from scipy.optimize import brentq

F_TOL = 1e-6   # GW: F_new above this counts as selected


def tau(r, life):
    """Annuity factor (capital recovery factor)."""
    if r <= 0:
        return 1.0 / life
    return r * (1 + r) ** life / ((1 + r) ** life - 1)


def rate_from_tau(tau_target, life):
    """Rate r > 0 with tau(r, life) = tau_target; NaN if tau_target <= 1/life (needs r <= 0)."""
    if not tau_target > 1.0 / life:
        return np.nan
    return brentq(lambda r: tau(r, life) - tau_target, 1e-9, 10.0)


def add_note(df):
    """Column `note`: why r_star is empty (or a comment on it). Recomputed from status and gap_ratio."""
    df = df.copy()
    note = {'selected': 'already chosen at r0', 'blocked': 'blocked (f_max = 0)', 'no_cost_data': 'not forced (no marginal cost)',
            'enters': ''}
    df['note'] = df.status.map(note).fillna('')
    never = df.status == 'never'
    df.loc[never, 'note'] = [f'not chosen even at 0 % (gap ratio {g:.2f} > 1)' if g > 1 else f'no solution (gap ratio {g:.2f})'
                             for g in df.loc[never, 'gap_ratio']]
    return df


def break_even(df):
    """Add dtau, r_star, gap_ratio, delta_r and status to a marginal-cost table."""
    df = df.copy()
    df['dtau'] = -df.mc / df.K
    df['r_star'] = [rate_from_tau(t + d, L) if np.isfinite(d) else np.nan
                    for t, d, L in zip(df.tau0, df.dtau, df.lifetime)]
    df['gap_ratio'] = df.mc / (df.K * (df.tau0 - 1.0 / df.lifetime))
    df['delta_r'] = df.r_star - df.i_hurdle0
    status = np.select(
        [df.F_new > F_TOL, df.f_max <= 0, df.mc.isna(), df.r_star.notna()],
        ['selected', 'blocked', 'no_cost_data', 'enters'], default='never')
    df['status'] = status
    return add_note(df)


def by_technology(df):
    """Most favourable phase of each technology (highest r_star among 'enters', else its smallest gap_ratio)."""
    ok = df[df.status == 'enters']
    best = ok.loc[ok.groupby('tech').r_star.idxmax(), ['tech', 'phase', 'r_star', 'gap_ratio']]
    never = df[(df.status == 'never') & ~df.tech.isin(best.tech)]
    if len(never):
        nv = never.loc[never.groupby('tech').gap_ratio.idxmin(), ['tech', 'phase', 'r_star', 'gap_ratio']]
        best = pd.concat([best, nv])
    return best.sort_values('tech').reset_index(drop=True)


def self_test():
    # tau(0.06, 20) is the textbook 0.0872
    assert abs(tau(0.06, 20) - 0.087185) < 1e-5
    # inversion round trip
    for r in (0.005, 0.03, 0.06, 0.2):
        for L in (10, 25, 40):
            assert abs(rate_from_tau(tau(r, L), L) - r) < 1e-8
    assert np.isnan(rate_from_tau(1 / 25, 25))            # needs r = 0
    # a technology 20 % too expensive at 6 % enters at a lower rate
    L, r0, K = 25, 0.06, 1000.0
    mc = 0.2 * K * tau(r0, L)
    row = pd.DataFrame(dict(phase=['p'], tech=['T'], F_new=[0.0], mc=[mc], K=[K], tau0=[tau(r0, L)],
                            lifetime=[L], f_max=[10.0], i_hurdle0=[r0]))
    out = break_even(row).iloc[0]
    assert out.status == 'enters' and abs(tau(out.r_star, L) - 0.8 * tau(r0, L)) < 1e-9, out
    print('self-test ok')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('marginal_costs', nargs='?')
    ap.add_argument('-o', '--output', default='break_even_rates.csv')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        self_test()
        sys.exit()
    if not a.marginal_costs:
        ap.error('marginal_costs.csv required')
    res = break_even(pd.read_csv(a.marginal_costs))
    res.to_csv(a.output, index=False)
    print(res.status.value_counts().to_string())
    print(by_technology(res).round(4).to_string(index=False))
    print('->', a.output)
