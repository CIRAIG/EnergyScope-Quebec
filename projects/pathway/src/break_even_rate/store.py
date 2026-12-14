"""Results store: two tidy CSV files in out/break_even/, updated in place (a rerun replaces its own rows only).

  prediction.csv  one row per (scen, tech, phase): step 1/2 results (mc, K, tau0, r_star, gap_ratio, status ...)
                  + run metadata. Key replaced on update: (scen, tech).
  sweep.csv       one row per (scen, tech, rate): step 3 results (capacity per year, cumulative emissions, cost, status)
                  + run metadata. Key replaced on update: (scen, tech, rate).

Metadata columns: date, git_commit, git_dirty (uncommitted changes in shared/ or the pathway model),
limit_elec_renovation, mipgap. Runs collected from old folders have these empty (unknown).

The heavy per-run folders (out/<run>/_Results.pkl) stay where they are; the tables are an index of them and can be
rebuilt:   python store.py collect [--force]
"""
import datetime
import re
import subprocess
import sys

import numpy as np
import pandas as pd

import common as c

STORE = c.OUT / 'break_even'
PRED = STORE / 'prediction.csv'
SWEEP = STORE / 'sweep.csv'
CAP_COLS = [f'cap_{y[-4:]}' for y in c.YEARS]


def metadata():
    """Settings of a run, to know later whether two results are comparable. Call BEFORE the run (it rewrites model files)."""
    def git(*args):
        return subprocess.run(['git', *args], cwd=c.ROOT, capture_output=True, text=True).stdout.strip()
    dat = (c.ROOT / 'projects/pathway/model/PES_data_pathway.dat').read_text(encoding='utf-8', errors='ignore')
    m = re.search(r'let\s+limit_elec_renovation\s*:=\s*([\d.eE+-]+)', dat)
    dirty = git('status', '--porcelain', '--', 'shared', 'projects/pathway/model')
    return dict(date=datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), git_commit=git('rev-parse', '--short', 'HEAD'),
                git_dirty=bool(dirty), limit_elec_renovation=float(m.group(1)) if m else np.nan, mipgap=c.MIPGAP)


def upsert(path, new, keys):
    """Add `new` rows to the CSV; existing rows with the same `keys` are replaced, all others are kept."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        old = pd.read_csv(path)
        newkeys = set(map(tuple, new[keys].values))
        old = old[[tuple(r) not in newkeys for r in old[keys].values]]
        new = pd.concat([old, new], ignore_index=True)
    new.to_csv(path, index=False)
    return new


# ---- prediction (steps 1-2)
def update_prediction(res, scen, meta, mip_s=np.nan, k_gap=np.nan):
    """res: output of step2.break_even (all technologies of one step-1 call)."""
    df = res.copy()
    df.insert(0, 'scen', scen)
    for k, v in meta.items():
        df[k] = v
    df['mip_s'], df['k_gap'] = mip_s, k_gap
    return upsert(PRED, df, ['scen', 'tech'])


def load_prediction(scen=None, techs=None):
    if not PRED.exists():
        sys.exit(f'No prediction stored yet ({PRED}). Run step 1 first: python step1_marginal_costs.py TECH --scen C')
    df = pd.read_csv(PRED)
    if scen:
        df = df[df.scen == scen]
    if techs:
        df = df[df.tech.isin(techs)]
    return df


# ---- sweep (step 3)
def sweep_row(scen, tech, rate, meta=None, ok=True):
    """One sweep.csv row from out/<run>/_Results.pkl (or a 'failed' row)."""
    folder = c.run_dir(scen, tech, rate)
    pkl = c.OUT / folder / '_Results.pkl'
    row = dict(scen=scen, tech=tech, rate=rate, run_dir=folder, status='ok' if ok else 'failed')
    if meta:
        row.update(meta)
    if not (ok and pkl.exists()):
        row['status'] = 'failed'
        return row
    res = pd.read_pickle(pkl)
    F = res['F_Mult']['F_Mult']
    row.update({k: round(float(F.get((y, tech), 0)), 4) for k, y in zip(CAP_COLS, c.YEARS)})
    row['gwp_Mt'] = round(float(res['GwpTransition'].iloc[0, 0]) / 1e3, 3)           # kt -> Mt
    row['cost_total'] = float(res['C_tot_capex'].sum().sum() + res['C_tot_opex'].sum().sum())  # model units
    if not meta:
        row['date'] = datetime.datetime.fromtimestamp(pkl.stat().st_mtime).strftime('%Y-%m-%d %H:%M')
    return row


def add_sweep_run(scen, tech, rate, meta, ok=True):
    return upsert(SWEEP, pd.DataFrame([sweep_row(scen, tech, rate, meta, ok)]), ['scen', 'tech', 'rate'])


def collect_sweep(force=False):
    """Index every finished sweep run folder not yet in sweep.csv (all of them with force=True)."""
    have = set()
    if SWEEP.exists() and not force:
        d = pd.read_csv(SWEEP)
        have = set(zip(d.scen, d.tech, d.rate.round(6)))
    rows = [sweep_row(s, t, r) for t in c.discover_techs() for s in c.SCENARIOS for r in c.RATES
            if (s, t, round(r, 6)) not in have and (c.OUT / c.run_dir(s, t, r) / '_Results.pkl').exists()]
    if rows:
        print(f'[store] indexing {len(rows)} new sweep runs...', flush=True)
        upsert(SWEEP, pd.DataFrame(rows), ['scen', 'tech', 'rate'])
    return pd.read_csv(SWEEP) if SWEEP.exists() else pd.DataFrame()


def load_runs(tech):
    """{scenario: [{'rate', 'cap' (GW per year in YEARS), 'gwp' (cumulative Mt)}]}, successful runs only."""
    d = collect_sweep()
    data = {}
    if d.empty:
        return data
    d = d[(d.tech == tech) & (d.status == 'ok')]
    for scen in c.SCENARIOS:
        rows = [dict(rate=r.rate, cap=[getattr(r, k) for k in CAP_COLS], gwp=r.gwp_Mt)
                for r in d[d.scen == scen].sort_values('rate', ascending=False).itertuples()]
        if rows:
            data[scen] = rows
    return data


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'collect':
        d = collect_sweep(force='--force' in sys.argv)
        print(len(d), 'sweep rows ->', SWEEP)
    else:
        print(__doc__)
