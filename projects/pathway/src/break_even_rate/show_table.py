"""Table of the forcing results: per technology and phase, the marginal cost (effective reduced cost) and the break-even rate.

Input  : out/break_even/prediction.csv (the results store, updated by step 1), or any break_even_rates.csv with --csv
Output : printed table + out/break_even/break_even_table.html (sortable by clicking a column header)

Columns
  status     selected: already in the solution | enters: has a break-even rate | never: not chosen even at 0 % | blocked: f_max = 0
  mc         marginal cost of forcing the technology in [M$/GW] (replaces the LP reduced cost, which is 0 when degenerate)
  r0         hurdle rate used in the run [%]
  r_star     break-even hurdle rate [%] (empty if never / not computed)
  gap_ratio  mc / (K * (tau0 - 1/L)); > 1 means not chosen even at a 0 % rate
  note       why r* is empty: already chosen / blocked / not forced / not chosen even at 0 %

Usage: python show_table.py [TECH ...] [--scen A|B|C] [--csv FILE] [--all] [--no-open]
  by default the 'selected' and 'blocked' rows are hidden; --all shows everything.
"""
import argparse
import html
import os
import webbrowser

import pandas as pd

import step2_break_even as s2
import store

COLS = [('scen', 'Scen'), ('tech', 'Technology'), ('phase', 'Phase'), ('status', 'Status'), ('F_new', 'F_new [GW]'),
        ('mc', 'Marginal cost [M$/GW]'), ('r0', 'r0 [%]'), ('r_star', 'r* [%]'), ('gap_ratio', 'gap ratio'), ('note', 'Note')]
FMT = {'F_new': '{:.3f}', 'mc': '{:.1f}', 'r0': '{:.2f}', 'r_star': '{:.2f}', 'gap_ratio': '{:.2f}'}


def prepare(df, techs=None, show_all=False):
    df = s2.add_note(df)
    if 'scen' not in df:
        df['scen'] = ''
    df['r0'] = df.i_hurdle0 * 100
    df['r_star'] = df.r_star * 100
    if techs:
        df = df[df.tech.isin(techs)]
    if not show_all:
        df = df[df.status.isin(['enters', 'never', 'no_cost_data'])]
    return df.sort_values(['scen', 'tech', 'phase'])[[k for k, _ in COLS]].reset_index(drop=True)


def to_html(t):
    head = ''.join(f'<th onclick="sortBy({i})">{html.escape(h)}</th>' for i, (_, h) in enumerate(COLS))
    rows = []
    for r in t.itertuples(index=False):
        cells = []
        for (k, _), v in zip(COLS, r):
            txt = '' if pd.isna(v) else (FMT[k].format(v) if k in FMT else str(v))
            cells.append(f'<td data-v="{"" if pd.isna(v) else v}">{html.escape(txt)}</td>')
        rows.append(f'<tr class="{r[3]}">{"".join(cells)}</tr>')
    return f"""<!doctype html><meta charset=utf-8><title>Break-even rates</title>
<style>body{{font:14px system-ui,sans-serif;margin:16px}}table{{border-collapse:collapse}}
th,td{{padding:4px 10px;border-bottom:1px solid #ddd;text-align:right}}th{{cursor:pointer;background:#f3f3f1}}
td:nth-child(-n+4),th:nth-child(-n+4){{text-align:left}}tr.never td{{color:#888}}tr.enters td:nth-child(8){{font-weight:600}}</style>
<h2>Forcing results: marginal cost and break-even rate</h2>
<p>Click a header to sort. r* is the hurdle rate at which the technology would enter the solution (first order).</p>
<table id=t><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<script>function sortBy(i){{const b=document.querySelector('#t tbody'),R=[...b.rows],d=b.dataset.d=b.dataset.d==i?'-1':i;
R.sort((x,y)=>{{const a=x.cells[i].dataset.v,c=y.cells[i].dataset.v,n=a!==''&&c!==''&&!isNaN(a)&&!isNaN(c);
return n?a-c:a.localeCompare(c)}});if(b.dataset.d=='-1')R.reverse();R.forEach(r=>b.appendChild(r))}}</script>"""


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('techs', nargs='*')
    ap.add_argument('--scen', choices=['A', 'B', 'C'])
    ap.add_argument('--csv', help='read this file instead of the results store')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--no-open', action='store_true')
    a = ap.parse_args()
    raw = pd.read_csv(a.csv) if a.csv else store.load_prediction()
    if a.scen:
        raw = raw[raw.scen == a.scen]
    t = prepare(raw, a.techs, a.all)
    print(t.to_string(index=False, na_rep='', formatters={k: f.format for k, f in FMT.items()}))
    out = os.path.join(os.path.dirname(os.path.abspath(a.csv)) if a.csv else str(store.STORE), 'break_even_table.html')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w', encoding='utf-8').write(to_html(t))
    print('->', out)
    if not a.no_open:
        webbrowser.open('file:///' + out.replace(os.sep, '/'))
