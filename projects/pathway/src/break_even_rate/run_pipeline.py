"""Whole break-even pipeline for some technologies, in one command.

  python run_pipeline.py TECH [TECH ...] [options]

Steps (all by default, in this order; choose with --steps):
  predict  step 1+2  forcing -> marginal cost -> break-even rate, per technology and phase   (MILP once per scenario, then ~10-60 s per pair)
  sweep    step 3    same hurdle rate on every phase, full MILP, 6 rates x scenarios          (3 to 30 min per run, finished runs are skipped)
  compare  step 4    predicted rate against the sweep, per technology
  report             tables in the terminal + dashboard.html (the dashboard also shows the predictions)

Options
  --scen C [A B]      scenarios: A no emission limit, B cumulative budget only, C yearly limits (default C)
  --steps predict compare report      run only these steps (e.g. skip the long sweep)
  --rates 0.06 0.03   hurdle rates of the sweep (default: 6, 5, 4, 3, 2, 1.5 %)
  --max-minutes 60    time budget of the forcing solves per scenario
  --verbose           show the AMPL / Gurobi log
  --dry-run           print the plan and the commands, run nothing
  --no-open           do not open the browser

Results: out/break_even/prediction.csv and sweep.csv (updated in place), out/break_even_graphs/dashboard.html.
Everything is resumable: rerunning the same command only does what is missing.
"""
import argparse
import subprocess
import sys

import common as c
import step3_sweep as sweep

STEPS = ['predict', 'sweep', 'compare', 'report']


def commands(a):
    py = [sys.executable, '-u']
    cmds = []
    if 'predict' in a.steps:
        for s in a.scen:
            cmds.append(('predict ' + s, py + ['step1_marginal_costs.py', *a.techs, '--scen', s, '--max-minutes', str(a.max_minutes)]
                         + (['--verbose'] if a.verbose else [])))
    if 'sweep' in a.steps:
        cmds.append(('sweep', py + ['step3_sweep.py', *a.techs, '--scen', *a.scen]
                     + (['--rates', *map(str, a.rates)] if a.rates else []) + (['--verbose'] if a.verbose else [])))
    if 'compare' in a.steps:
        for s in a.scen:
            cmds.append(('compare ' + s, py + ['step4_compare.py', '--scen', s, *a.techs]))
    if 'report' in a.steps:
        for s in a.scen:
            cmds.append(('table ' + s, py + ['show_table.py', *a.techs, '--scen', s, '--no-open']))
        cmds.append(('dashboard', py + ['plot_dashboard.py'] + (['--no-open'] if a.no_open else [])))
    return cmds


def plan(a):
    print(f'Technologies : {", ".join(a.techs)}')
    print(f'Scenarios    : {", ".join(a.scen)}')
    print(f'Steps        : {", ".join(a.steps)}')
    if 'predict' in a.steps:
        print(f'  predict: {len(a.scen)} MILP solve(s) (5 to 30 min each) + forcing solves (10 to 60 s per technology and phase)')
    if 'sweep' in a.steps:
        jobs = sweep.build_jobs(a.techs, a.scen, a.rates or c.RATES)
        todo = [j for j in jobs if not (c.OUT / c.run_name(*j) / '_Results.pkl').exists()]
        print(f'  sweep  : {len(todo)} run(s) to do out of {len(jobs)} (3 to 30 min each)')
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('techs', nargs='+')
    ap.add_argument('--scen', nargs='+', default=['C'], choices=list(c.SCENARIOS))
    ap.add_argument('--steps', nargs='+', default=STEPS, choices=STEPS)
    ap.add_argument('--rates', nargs='+', type=float)
    ap.add_argument('--max-minutes', type=float, default=60)
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--no-open', action='store_true')
    a = ap.parse_args()
    a.steps = [s for s in STEPS if s in a.steps]

    plan(a)
    cmds = commands(a)
    for name, cmd in cmds:
        print(f'=== {name}: {" ".join(cmd[2:])}', flush=True)
        if a.dry_run:
            continue
        if subprocess.run(cmd, cwd=c.HERE).returncode != 0:
            sys.exit(f'Step "{name}" failed; fix it and rerun the same command (finished work is kept).')
    if not a.dry_run:
        print(f'\nDone. Predictions: {c.OUT / "break_even/prediction.csv"}\n      Sweep      : {c.OUT / "break_even/sweep.csv"}'
              f'\n      Dashboard  : {c.GRAPHS / "dashboard.html"}')


if __name__ == '__main__':
    main()
