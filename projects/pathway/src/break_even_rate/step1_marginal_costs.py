"""Step 1 - marginal cost of forcing each technology into the pathway solution (needs AMPL + Gurobi).

1. Solve the pathway MILP (scenario A, B or C, see common.py).
2. Fix every binary variable at its optimal value and re-solve as an LP.
3. For each (phase, technology) not selected: add F_new[phase, tech] >= eps, re-solve, and measure
       mc = (objective increase) / eps          [M$/GW]
   This replaces the LP reduced cost, which is 0 for degenerate variables whatever their competitiveness.
4. Export K (CAPEX coefficient of F_new without the annuity factor), tau0, lifetime ... for step 2.

Output (out/<run>/): marginal_costs.csv (input of step 2), then break_even_rates.csv (step 2 is run at the end).
Resumable: pairs already in marginal_costs.csv are not forced again (the MILP is solved again, 5 to 30 min).

Usage:
  python -u step1_marginal_costs.py TECH [TECH ...] [--scen A|B|C] [--max-minutes 60] [--run NAME]
  python -u step1_marginal_costs.py --all             # every candidate technology (slow: 10 to 60 s per pair)
Each forcing solve takes 10 to 60 s, so choose a list of technologies.
"""
import argparse
import re
import time

import numpy as np
import pandas as pd

import common as c
import store
import step2_break_even as s2

F_TOL = 1e-6
COLS = ['phase', 'tech', 'ys', 'ye', 'F_new', 'mc', 'eps', 'K', 'tau0', 'i_hurdle0', 'lifetime', 'f_max', 'ub']

# Coefficient of F_new[p_inst,i] in the CAPEX of the objective, annuity factor tau left out.
# MUST mirror investment_computation_CRF in model/PES_main.mod: check_K() below verifies it on every run.
K_CRF = """
param K_crf {p_inst in PHASE_WND union PHASE_UP_TO union {"2015_2020"}, i in TECHNOLOGIES} :=
    sum {p in PHASE_WND union PHASE_UP_TO union {"2015_2020"},
         y_start in PHASE_START[p], y_stop in PHASE_STOP[p],
         ys in PHASE_START[p_inst], ye in PHASE_STOP[p_inst] :
         years_active[i,p_inst,p] > 0}
        (actualisation_factor[p,y_start] + actualisation_factor[p,y_stop])
        * (c_inv[ys,i] + c_inv[ye,i]) * years_active[i,p_inst,p] / 4
        * (if i in GRIDS then l_grid_ext[i] * k_security[i] / n_stations[i] else 1);
"""
QUERY = ("{p in PHASE_WND, i in TECHNOLOGIES, ys in PHASE_START[p], ye in PHASE_STOP[p]} "
         "(F_new[p,i], K_crf[p,i], tau[ys,i], i_hurdle[ys,i], lifetime[ys,i], f_max[ye,i], F_new[p,i].ub)")


def binary_variables():
    """Names of the binary variables declared in the model files."""
    pattern = re.compile(r'^\s*var\s+(\w+)[^;#]*\bbinary\b', re.M)
    names = []
    for mod in sorted((c.ROOT / 'shared/model').glob('*.mod')) + sorted((c.ROOT / 'projects/pathway/model').glob('*.mod')):
        names += pattern.findall(mod.read_text(encoding='utf-8', errors='ignore'))
    return sorted(set(names))


def set_option(a, old, new):
    opts = a.getOption('gurobi_options')
    a.setOption('gurobi_options', opts.replace(old, new) if old in opts else f'{opts} {new}')


def check_K(a):
    """CAPEX of the objective vs sum(F_new * tau * K) over ALL installation phases (same scope as the model).
    They must match, otherwise K_CRF no longer mirrors investment_computation_CRF."""
    phases = 'PHASE_WND union PHASE_UP_TO union {"2015_2020"}'
    capex_model = a.getValue(f'sum {{p in {phases}}} C_inv_phase_CRF[p]')
    capex_k = a.getValue(f'sum {{p_inst in {phases}, i in TECHNOLOGIES, ys in PHASE_START[p_inst]}} '
                         'F_new[p_inst,i] * tau[ys,i] * K_crf[p_inst,i]')
    rel = abs(capex_model - capex_k) / max(abs(capex_model), 1.0)
    print(f'[step1] K check: model CAPEX {capex_model:.6g}, sum(F_new*tau*K) {capex_k:.6g}, relative gap {rel:.2e}', flush=True)
    if rel > 1e-4:
        print('[step1] WARNING: K_CRF does not reproduce the model CAPEX; the rates below are not reliable. '
              'Compare K_CRF with investment_computation_CRF in PES_main.mod.', flush=True)
    return rel


class MarginalCostCollector:
    """post_solve callback of run_pathway: fix binaries, solve the LP, force each candidate, write the CSV."""

    def __init__(self, techs, csv_path, max_seconds):
        self.techs, self.csv_path, self.max_seconds = techs, csv_path, max_seconds
        self.table = None
        self.k_gap = np.nan

    def __call__(self, ampl_obj, window_index):
        a = ampl_obj.ampl
        print('[step1] MILP solved. Fixing the binaries and re-solving as an LP...', flush=True)
        for name in binary_variables():
            a.eval(f'fix {name};')
        set_option(a, 'crossover=0', 'crossover=1')   # basic solution at the LP optimum
        a.solve()
        if a.getValue('solve_result') != 'solved':
            raise RuntimeError(f"[step1] LP re-solve returned: {a.getValue('solve_result')}")

        a.eval(K_CRF)
        df = a.getData(QUERY).toPandas().reset_index()
        df.columns = ['phase', 'tech', 'ys', 'ye', 'F_new', 'K', 'tau0', 'i_hurdle0', 'lifetime', 'f_max', 'ub']
        print('[step1] LP solved.', flush=True)
        self.k_gap = check_K(a)
        df['mc'] = np.nan
        df['eps'] = np.nan
        if self.techs != 'all':
            df = df[df.tech.isin(self.techs)]
        df = df.reset_index(drop=True)

        done = self._previous()
        cand = df[(df.F_new <= F_TOL) & (df.f_max > 0) & (df.ub > F_TOL) & (df.K > 0)].sort_values(['tech', 'phase'])
        print(f'[step1] {len(cand)} (phase, technology) pairs to force, {len(done)} already in the CSV.', flush=True)
        set_option(a, 'method=2', 'method=1')         # dual simplex: warm start between forcing solves
        obj0 = a.getValue('TotalTransitionCost')
        t0, n = time.time(), 0
        for i, row in cand.iterrows():
            key = (row.phase, row.tech)
            if key in done:
                df.loc[i, ['mc', 'eps']] = done[key]
                continue
            if time.time() - t0 > self.max_seconds:
                print('[step1] time budget reached; rerun the same command to continue', flush=True)
                break
            eps = min(0.5 * row.f_max, 1.0)
            a.eval(f"subject to probe_force: F_new['{row.phase}','{row.tech}'] >= {eps};")
            try:
                a.solve()
                ok = a.getValue('solve_result') == 'solved'
                mc = (a.getValue('TotalTransitionCost') - obj0) / eps if ok else np.nan
            finally:
                a.eval('delete probe_force;')
            df.loc[i, ['mc', 'eps']] = [mc, eps]
            n += 1
            print(f'[step1] {n}/{len(cand)} {row.tech} {row.phase}: mc = {mc:.4g} ({time.time() - t0:.0f}s)', flush=True)
            if n % 4 == 0:
                self._write(df)
        self.table = self._write(df)

    def _write(self, df):
        """Write the CSV, keeping the rows of technologies from earlier calls (same run folder)."""
        out = df[COLS]
        if self.csv_path.exists():
            old = pd.read_csv(self.csv_path)
            out = pd.concat([old[~old.tech.isin(out.tech)], out], ignore_index=True)
        out.to_csv(self.csv_path, index=False)
        return out

    def _previous(self):
        if not self.csv_path.exists():
            return {}
        old = pd.read_csv(self.csv_path)
        old = old[old.mc.notna()]
        return {(r.phase, r.tech): (r.mc, r.eps) for r in old.itertuples()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('techs', nargs='*')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--scen', default='C', choices=list(c.SCENARIOS))
    ap.add_argument('--max-minutes', type=float, default=60, help='time budget of the forcing solves')
    ap.add_argument('--verbose', action='store_true', help='show the AMPL and Gurobi log (silent by default)')
    ap.add_argument('--run', help='output folder name (default mc_<scen>)')
    a = ap.parse_args()
    if not a.techs and not a.all:
        ap.error('give technologies or --all')

    c.use_repo_root()
    from shared.utils import run_pathway
    name = a.run or f'mc_{a.scen}'
    folder = c.OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    csv = folder / 'marginal_costs.csv'
    collector = MarginalCostCollector('all' if a.all else a.techs, csv, 60 * a.max_minutes)
    extra = [c.NO_LIMIT_DAT.relative_to(c.ROOT).as_posix()] if a.scen in 'AB' else None
    meta = store.metadata()
    print(f'[step1] Solving the MILP for scenario {a.scen} (5 to 30 min, silent unless --verbose)...', flush=True)
    t0 = time.time()
    try:
        run_pathway(name, verbose=a.verbose, N_year_opti=30, N_year_overlap=0, gwp_budget=(a.scen == 'B'),
                    extra_files=extra, post_solve=collector, gurobi_extra=f'mipgap={c.MIPGAP} timelimit=3600')
    finally:
        import subprocess  # run_pathway rewrites this tracked file on every run
        subprocess.run(['git', 'restore', 'projects/pathway/model/PES_data_remaining_wnd.dat'], cwd=c.ROOT)
    res = s2.break_even(collector.table)
    res.to_csv(folder / 'break_even_rates.csv', index=False)
    store.update_prediction(res, a.scen, meta, mip_s=round(time.time() - t0), k_gap=collector.k_gap)
    print(f'[step1] stored in {store.PRED}')
    print(res.status.value_counts().to_string())
    print(s2.by_technology(res).round(4).to_string(index=False))
    print('->', folder)


if __name__ == '__main__':
    main()
