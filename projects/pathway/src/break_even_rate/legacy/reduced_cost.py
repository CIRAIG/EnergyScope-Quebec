"""Reduced costs and break-even hurdle rates of the technologies not selected.

For each technology i and installation phase p of the pathway model, this
module computes
  - rc      : reduced cost of F_new[p,i] [M$CAD/GW], from an LP re-solve with
              the binary variables fixed at their MILP-optimal values;
  - r_star  : hurdle rate at which i would enter the solution (first order).

Method
------
In the objective, F_new[p,i] has the CAPEX coefficient c = tau * K, where
tau = r (1+r)^L / ((1+r)^L - 1) is the annuity factor and K gathers the
discounted investment cost and the years of activity (K_crf below). A variable
at zero enters the basis when its reduced cost vanishes. With the value of the
technology to the system held constant:

    rc + dtau * K = 0   =>   dtau* = -rc / K,   tau(r*) = tau(r0) + dtau*

r* is obtained by inverting tau(r, L) numerically. The result is exact as long
as the optimal LP basis does not change, and an order of magnitude otherwise.

Reduced costs of degenerate variables are 0 whatever their competitiveness, so
the rate is computed from the marginal cost of forcing the technology in
(--force): the objective increase when F_new[p,i] >= eps, divided by eps.
This replaces rc in the formula above.

Usage
-----
    python reduced_cost.py <case_study> [--gwp-budget] [--n-year-opti 30]
                           [--force [TECH ...]] [--max-minutes 60]

Output: out/<case_study>/_ReducedCost.csv and _ReducedCost.pkl
"""
import os
import re
import sys
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

SRC_DIR = Path(__file__).parent.absolute()
PROJ_DIR = SRC_DIR.parent
REPO_DIR = PROJ_DIR.parent.parent
OUT_DIR = PROJ_DIR / 'out'
sys.path.insert(0, str(REPO_DIR))
sys.path.insert(0, str(PROJ_DIR / 'pylib'))
sys.path.insert(0, str(SRC_DIR))

F_TOL = 1e-6    # GW: F_new below this counts as "not selected"
RC_TOL = 1e-6   # M$CAD/GW: reduced cost below this counts as degenerate

# Coefficient of F_new[p_inst,i] in C_tot_capex, with tau factored out
# (mirrors investment_computation_CRF in PES_main.mod).
_K_CRF = """
param K_crf {p_inst in PHASE_WND union PHASE_UP_TO, i in TECHNOLOGIES} :=
    sum {p in PHASE_WND union PHASE_UP_TO union {"2015_2020"},
         y_start in PHASE_START[p], y_stop in PHASE_STOP[p],
         ys in PHASE_START[p_inst], ye in PHASE_STOP[p_inst] :
         years_active[i,p_inst,p] > 0}
        (actualisation_factor[p,y_start] + actualisation_factor[p,y_stop])
        * (c_inv[ys,i] + c_inv[ye,i]) * years_active[i,p_inst,p] / 4
        * (if i in GRIDS then l_grid_ext[i] * k_security[i] / n_stations[i] else 1);
"""

_QUERY = ("{p in PHASE_WND, i in TECHNOLOGIES, ys in PHASE_START[p], ye in PHASE_STOP[p]} "
          "(F_new[p,i], F_new[p,i].rc, K_crf[p,i], tau[ys,i], i_hurdle[ys,i], "
          "lifetime[ys,i], f_max[ye,i], F_new[p,i].ub)")


def tau(r, life):
    """Annuity factor (capital recovery factor)."""
    if r <= 0:
        return 1.0 / life
    return r * (1 + r) ** life / ((1 + r) ** life - 1)


def break_even_rate(tau_target, life):
    """Hurdle rate r >= 0 such that tau(r, life) = tau_target, or NaN if none."""
    if tau_target <= 1.0 / life:       # tau -> 1/L as r -> 0
        return np.nan
    return brentq(lambda r: tau(r, life) - tau_target, 1e-9, 10.0)


def _binary_variables():
    """Names of the binary variables declared in the model files."""
    pattern = re.compile(r'^\s*var\s+(\w+)[^;#]*\bbinary\b', re.M)
    names = []
    for mod in sorted((REPO_DIR / 'shared' / 'model').glob('*.mod')) + \
               sorted((PROJ_DIR / 'model').glob('*.mod')):
        names += pattern.findall(mod.read_text(encoding='utf-8', errors='ignore'))
    return sorted(set(names))


def _classify(row):
    if row.F_new > F_TOL:
        return 'selected'
    if row.f_max <= 0 or row.ub <= F_TOL:
        return 'blocked'            # f_max = 0 or F_new bounded at 0: not a cost question
    if row.K <= 0:
        return 'no_capex_term'
    if row.rc <= RC_TOL:
        return 'degenerate'         # tie with the selected solution
    return 'ok'


def _forced_marginal_costs(a, df, pairs, max_seconds, on_batch=None, batch=4):
    """Marginal cost of forcing F_new[p,i] >= eps, from LP re-solves.

    Unlike the reduced cost, this does not depend on the basis the solver
    stopped at (the reduced cost of a degenerate variable is 0 whatever its
    competitiveness). Returns {(phase, tech): (marginal_cost, eps)}.
    """
    import time
    # dual simplex: each solve restarts from the previous basis
    a.setOption('gurobi_options',
                a.getOption('gurobi_options').replace('method=2', 'method=1'))
    obj0 = a.getValue('TotalTransitionCost')
    idx = df.set_index(['phase', 'tech'])
    out, t0 = {}, time.time()
    for n, (p, t) in enumerate(pairs, 1):
        if time.time() - t0 > max_seconds:
            print(f'[reduced_cost] time budget reached after {n - 1} forcing solves',
                  flush=True)
            break
        f_max = idx.loc[(p, t), 'f_max']
        eps = min(0.5 * f_max, 1.0)
        a.eval(f"subject to probe_force: F_new['{p}','{t}'] >= {eps};")
        try:
            a.solve()
            ok = a.getValue('solve_result') == 'solved'
            mc = (a.getValue('TotalTransitionCost') - obj0) / eps if ok else np.nan
        finally:
            a.eval('delete probe_force;')
        out[(p, t)] = (mc, eps)
        if n % 10 == 0:
            print(f'[reduced_cost] forcing {n}/{len(pairs)} '
                  f'({time.time() - t0:.0f}s)', flush=True)
        if on_batch is not None and n % batch == 0:
            on_batch(out)
    if on_batch is not None:
        on_batch(out)
    return out


def compute_window(ampl_obj, force=None, max_seconds=3600, on_progress=None, batch=4):
    """Fix the binaries, re-solve as an LP and return a tidy DataFrame.

    on_progress : callable(DataFrame), called every `batch` forcing solves with
            the table assembled from the results so far.
    force : None            reduced costs only (unreliable when degenerate);
            'all'           forcing solve for every unselected candidate pair;
            list of (phase, tech) pairs or of tech names (all phases).
    """
    a = ampl_obj.ampl
    for name in _binary_variables():
        a.eval(f'fix {name};')
    # crossover=1 so that the LP returns basic (not interior) reduced costs
    opts = a.getOption('gurobi_options').replace('crossover=0', 'crossover=1')
    a.setOption('gurobi_options', opts)
    a.solve()
    status = a.getValue('solve_result')
    if status != 'solved':
        raise RuntimeError(f'[reduced_cost] LP re-solve returned: {status}')

    a.eval(_K_CRF)
    df = a.getData(_QUERY).toPandas().reset_index()
    df.columns = ['phase', 'tech', 'ys', 'ye', 'F_new', 'rc', 'K', 'tau0',
                  'i_hurdle0', 'lifetime', 'f_max', 'ub']
    df['status'] = df.apply(_classify, axis=1)
    df['mc'] = np.nan
    df['eps'] = np.nan

    base = df

    def assemble(res):
        df = base.copy()
        for (p, t), (mc, eps) in res.items():
            m = (df.phase == p) & (df.tech == t)
            df.loc[m, 'mc'] = mc
            df.loc[m, 'eps'] = eps
        done = df.mc.notna()
        # a forcing result replaces the reduced cost: ok if forcing costs money
        df.loc[done, 'status'] = np.where(df.loc[done, 'mc'] > RC_TOL, 'ok', 'degenerate')
        # forcing attempted but the LP did not solve (e.g. f_max reached)
        for (p, t), (mc, _) in res.items():
            if np.isnan(mc):
                df.loc[(df.phase == p) & (df.tech == t), 'status'] = 'force_infeasible'
        df['cost_used'] = np.where(done, df.mc, df.rc)
        df['dtau'] = np.where(df.status.isin(['ok']), -df.cost_used / df.K, np.nan)
        df['r_star'] = [
            break_even_rate(t + d, L) if not np.isnan(d) else np.nan
            for t, d, L in zip(df.tau0, df.dtau, df.lifetime)
        ]
        df.loc[df.status == 'ok', 'status'] = np.where(
            df.loc[df.status == 'ok', 'r_star'].isna(), 'no_solution', 'ok')
        df['delta_r'] = df.r_star - df.i_hurdle0
        return df

    res = {}
    if force is not None:
        cand = df[df.status.isin(['ok', 'degenerate'])]
        if force != 'all':
            techs = {x for x in force if isinstance(x, str)}
            pairs = {x for x in force if not isinstance(x, str)}
            cand = cand[cand.tech.isin(techs) |
                        [(p, t) in pairs for p, t in zip(cand.phase, cand.tech)]]
        # technology by technology, so finished technologies show all their phases
        cand = cand.sort_values(['tech', 'phase'])
        callback = (lambda r: on_progress(assemble(r))) if on_progress else None
        res = _forced_marginal_costs(a, df, list(zip(cand.phase, cand.tech)),
                                     max_seconds, callback, batch)
    return assemble(res)


class ReducedCostCollector:
    """Callable for run_pathway(post_solve=...); accumulates one frame per window."""

    def __init__(self, force=None, max_seconds=3600, case_study=None, batch=4):
        self.frames = []
        self.force, self.max_seconds = force, max_seconds
        self.case_study, self.batch = case_study, batch

    def _publish(self, df):
        """Write the partial table and refresh the HTML (never fails the run)."""
        try:
            folder = OUT_DIR / self.case_study
            df.to_pickle(folder / '_ReducedCost.pkl')
            df.to_csv(folder / '_ReducedCost.csv', index=False)
            import plot_reduced_cost
            plot_reduced_cost.build(self.case_study)
        except Exception as e:
            print(f'[reduced_cost] HTML refresh skipped: {e}', flush=True)

    def __call__(self, ampl_obj, window_index):
        publish = self._publish if (self.case_study and len(self.frames) == 0) else None
        df = compute_window(ampl_obj, self.force, self.max_seconds, publish, self.batch)
        df['window'] = window_index
        self.frames.append(df)
        print(f'[reduced_cost] window {window_index + 1}: '
              f'{(df.status == "ok").sum()} technology-phase pairs with a break-even rate',
              flush=True)

    def result(self):
        out = pd.concat(self.frames, ignore_index=True)
        # a phase kept by several windows (overlap): keep the latest
        out = out.drop_duplicates(['phase', 'tech'], keep='last')
        return out.drop(columns='window').reset_index(drop=True)


def run(case_study, *, N_year_opti=30, N_year_overlap=0, gwp_budget=False,
        extra_files=None, save=True, force=None, max_seconds=3600, batch=4):
    """Run the pathway model and return the reduced-cost table."""
    from shared.utils import run_pathway
    folder = OUT_DIR / case_study
    folder.mkdir(parents=True, exist_ok=True)
    collector = ReducedCostCollector(force, max_seconds, case_study, batch)
    run_pathway(case_study, N_year_opti=N_year_opti, N_year_overlap=N_year_overlap,
                gwp_budget=gwp_budget, extra_files=extra_files, post_solve=collector)
    table = collector.result()
    if save:
        folder = OUT_DIR / case_study
        folder.mkdir(parents=True, exist_ok=True)
        table.to_csv(folder / '_ReducedCost.csv', index=False)
        table.to_pickle(folder / '_ReducedCost.pkl')
        print(f'[reduced_cost] saved in {folder}')
    return table


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('case_study')
    ap.add_argument('--gwp-budget', action='store_true')
    ap.add_argument('--n-year-opti', type=int, default=30)
    ap.add_argument('--n-year-overlap', type=int, default=0)
    ap.add_argument('--force', nargs='*', default=None, metavar='TECH',
                    help='forcing solves: no value = all candidates, else these technologies')
    ap.add_argument('--max-minutes', type=float, default=60,
                    help='time budget of the forcing solves')
    ap.add_argument('--batch', type=int, default=4,
                    help='forcing solves between two refreshes of the HTML')
    args = ap.parse_args()
    force = None if args.force is None else ('all' if not args.force else args.force)
    run(args.case_study, N_year_opti=args.n_year_opti,
        N_year_overlap=args.n_year_overlap, gwp_budget=args.gwp_budget,
        force=force, max_seconds=60 * args.max_minutes, batch=args.batch)
