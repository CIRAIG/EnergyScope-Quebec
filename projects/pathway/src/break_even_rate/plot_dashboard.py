"""One-page dashboard over all finished sweep runs (all technologies, scenarios A/B/C).
Usage: python plot_dashboard.py [--no-open]   -> out/break_even_graphs/dashboard.html
Failed or missing runs are simply absent."""
import json
import sys

import pandas as pd

import common as c
import step2_break_even as step2
import store

data = {}
for tech in c.discover_techs():
    runs = store.load_runs(tech)
    if runs:
        data[tech] = runs


def predictions():
    """{tech: {scen: {r (max r* over phases, %, None if never), kind, gap, phases[...], metadata}}} from the results store."""
    if not store.PRED.exists():
        return {}
    df = step2.add_note(store.load_prediction())
    nn = lambda v: None if pd.isna(v) else float(v)
    out = {}
    for (scen, tech), g in df.groupby(['scen', 'tech']):
        enters, sel = g[g.status == 'enters'], g[g.status == 'selected']
        if len(sel):                      # chosen at the base rate in some phase: break-even is at least r0
            r, kind = sel.i_hurdle0.iloc[0] * 100, 'selected'
        elif len(enters):
            r, kind = enters.r_star.max() * 100, 'enters'   # most favourable phase
        else:
            r, kind = None, 'never'
        gap = nn(g.gap_ratio.min())
        out.setdefault(tech, {})[scen] = dict(
            r=r, kind=kind, gap=gap if gap is not None else 0,
            phases=[dict(phase=q.phase, status=q.status, note=q.note, mc=nn(q.mc), r_star=nn(q.r_star * 100), gap=nn(q.gap_ratio))
                    for q in g.sort_values('phase').itertuples()],
            date=g.date.iloc[0] if 'date' in g and pd.notna(g.date.iloc[0]) else None,
            lim=nn(g.limit_elec_renovation.iloc[0]) if 'limit_elec_renovation' in g else None,
            mipgap=str(g.mipgap.iloc[0]) if 'mipgap' in g else None)
    return out


c.write_plotly_js()
html = ((c.HERE / 'dashboard_template.html').read_text(encoding='utf-8')
        .replace('__DATA__', json.dumps(data)).replace('__PRED__', json.dumps(predictions())).replace('__YEARS__', json.dumps([y[-4:] for y in c.YEARS])))
path = c.GRAPHS / 'dashboard.html'
path.write_text(html, encoding='utf-8')
print(sum(len(v) for t in data.values() for v in t.values()), 'runs,', len(data), 'technologies ->', path)
if '--no-open' not in sys.argv:
    c.open_in_browser(path)
