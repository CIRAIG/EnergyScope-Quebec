"""Step 3 - hurdle-rate sweep (validation of step 2): one technology gets the same i_hurdle on every year, full MILP, per emission scenario.

Usage (from anywhere):
  python -u step3_sweep.py                        # all default technologies, scenarios A B C, default rates
  python -u step3_sweep.py TIDAL PV_GROUND        # chosen technologies
  python -u step3_sweep.py TIDAL --scen A C --rates 0.06 0.03

Resumable: runs whose out/<run>/_Results.pkl exists are skipped.
Failed runs (usually the solver time limit) are printed as FAILED and listed in RETRY: they are rerun last
with a longer time limit.
"""
import argparse
import subprocess
import traceback

import common as c
import store

TIME_LIMIT, RETRY_TIME_LIMIT = 1800, 5400   # seconds per MILP
# Runs that hit TIME_LIMIT on a first pass (add to this set when a FAILED shows up).
RETRY = {('B', 'NEW_HYDRO_DAM', 0.015), ('C', 'NEW_HYDRO_DAM', 0.05),
         ('C', 'WIND_OFFSHORE', 0.015), ('A', 'DEC_HP_ELEC', 0.04)}


def build_jobs(techs, scens, rates):
    normal = [(s, t, r) for t in techs for s in scens for r in rates if (s, t, r) not in RETRY]
    retry = sorted(j for j in RETRY if j[0] in scens and j[1] in techs and j[2] in rates)
    return normal + retry


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('techs', nargs='*', default=c.TECHS)
    ap.add_argument('--scen', nargs='+', default=list(c.SCENARIOS), choices=list(c.SCENARIOS))
    ap.add_argument('--verbose', action='store_true', help='show the AMPL and Gurobi log (silent by default)')
    ap.add_argument('--rates', nargs='+', type=float, default=list(c.RATES))
    a = ap.parse_args()

    c.use_repo_root()
    from shared.utils import run_pathway
    c.DAT_DIR.mkdir(parents=True, exist_ok=True)
    meta = store.metadata()

    jobs = build_jobs(a.techs, a.scen, a.rates)
    for s, t, r in jobs:
        name = c.run_name(s, t, r)
        if (c.OUT / name / '_Results.pkl').exists():
            continue
        done = sum((c.OUT / c.run_name(*j) / '_Results.pkl').exists() for j in jobs)
        print(f'PROGRESS {done}/{len(jobs)} -> starting {name} (MILP, 3 to 30 min, silent unless --verbose)', flush=True)
        dat = c.DAT_DIR / f'{name}.dat'
        dat.write_text(f"let {{y in YEARS}} i_hurdle[y,'{t}'] := {r};\n")
        rel = lambda p: p.relative_to(c.ROOT).as_posix()
        extra = ([rel(c.NO_LIMIT_DAT)] if s in 'AB' else []) + [rel(dat)]
        limit = RETRY_TIME_LIMIT if (s, t, r) in RETRY else TIME_LIMIT
        try:
            run_pathway(name, verbose=a.verbose, N_year_opti=30, N_year_overlap=0, gwp_budget=(s == 'B'), extra_files=extra,
                        save_pkl=True, gurobi_extra=f'mipgap={c.MIPGAP} timelimit={limit}')
            store.add_sweep_run(s, t, r, meta)
        except Exception:
            print('FAILED', name)
            traceback.print_exc()
            store.add_sweep_run(s, t, r, meta, ok=False)
        # run_pathway rewrites this tracked file on every run
        subprocess.run(['git', 'restore', 'projects/pathway/model/PES_data_remaining_wnd.dat'], cwd=c.ROOT)
    print('ALLDONE', flush=True)


if __name__ == '__main__':
    main()
