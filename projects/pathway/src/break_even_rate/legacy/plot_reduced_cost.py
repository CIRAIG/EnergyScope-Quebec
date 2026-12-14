"""Interactive visualisation of the reduced costs and break-even hurdle rates.

Reads out/<case_study>/_ReducedCost.pkl (written by reduced_cost.py) and writes
out/<case_study>/graphs/reduced_cost.html with
  1. technology x phase map of the reduced cost of F_new   [M$CAD/GW, log scale]
  2. technology x phase map of the break-even hurdle rate  [%]
  3. one technology at a time: break-even rate per phase against the current rate

Usage:  python plot_reduced_cost.py <case_study>
"""
import sys
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

OUT_DIR = Path(__file__).parent.parent / 'out'

INK = '#2b2b2b'
MUTED = '#6b6b6b'
GRID = '#e3e3e3'
ACCENT = '#1f5f99'
SELECTED_FILL = '#dcdcdc'     # selected in the solution
NO_SOLUTION_FILL = '#8a8a8a'  # not selected even at r = 0
SEQ = [[0.0, '#e8f0f8'], [0.5, '#6aa0cf'], [1.0, '#0f3f6b']]

STATUS_LABEL = {
    'selected': 'selected in the solution',
    'no_solution': 'not selected even at r = 0 %',
    'degenerate': 'no cost to force it in (tie)',
    'not_evaluated': 'not evaluated yet',
    'force_infeasible': 'forcing it in is infeasible',
    'no_capex_term': 'no investment cost term',
    'blocked': 'f_max = 0',
}


def _pivot(df, col):
    return df.pivot(index='tech', columns='phase', values=col)


def _order(df):
    """Technologies sorted by their smallest break-even gap (closest first)."""
    ok = df[df.status == 'ok']
    key = ok.groupby('tech').delta_r.min().abs()
    others = sorted(set(df.tech) - set(key.index))
    return list(key.sort_values().index) + others


def _heatmap(df, value, techs, phases, title, colorbar_title, fmt, log=False):
    z = _pivot(df, value).reindex(index=techs, columns=phases)
    status = _pivot(df, 'status').reindex(index=techs, columns=phases)
    shown = z.where(status == 'ok')
    if log:
        shown = np.log10(shown.where(shown > 0))
    raw = z.where(status == 'ok')

    custom = np.empty(z.shape, dtype=object)
    for i, t in enumerate(techs):
        for j, p in enumerate(phases):
            s = status.iloc[i, j]
            custom[i, j] = (f'{fmt(raw.iloc[i, j])}' if s == 'ok'
                            else STATUS_LABEL.get(s, str(s)))

    traces = [go.Heatmap(
        z=shown.values, x=phases, y=techs, colorscale=SEQ, customdata=custom,
        colorbar=dict(title=colorbar_title, thickness=12, len=0.5, y=0.75),
        hovertemplate='%{y}<br>phase %{x}<br>%{customdata}<extra></extra>',
        xgap=2, ygap=2)]
    for name, color in (('selected', SELECTED_FILL), ('no_solution', NO_SOLUTION_FILL)):
        mask = (status == name).astype(float).where(status == name)
        if mask.notna().any().any():
            traces.append(go.Heatmap(
                z=mask.values, x=phases, y=techs, colorscale=[[0, color], [1, color]],
                showscale=False, xgap=2, ygap=2, customdata=custom,
                hovertemplate='%{y}<br>phase %{x}<br>%{customdata}<extra></extra>'))
    return traces


def _tech_figure(df, techs, phases):
    fig = go.Figure()
    buttons = []
    per_tech = 2
    for k, t in enumerate(techs):
        d = df[df.tech == t].set_index('phase').reindex(phases)
        visible = (k == 0)
        fig.add_trace(go.Scatter(
            x=phases, y=100 * d.r_star, mode='lines+markers', name='break-even rate',
            line=dict(color=ACCENT, width=2), marker=dict(size=8, line=dict(color='white', width=2)),
            customdata=d[['rc', 'status']].values, visible=visible,
            hovertemplate='phase %{x}<br>break-even rate %{y:.2f} %<br>'
                          'marginal cost %{customdata[0]:.3g} M$CAD/GW<br>'
                          '%{customdata[1]}<extra></extra>'))
        fig.add_trace(go.Scatter(
            x=phases, y=100 * d.i_hurdle0, mode='lines', name='current rate',
            line=dict(color=MUTED, width=2, dash='dash'), visible=visible,
            hovertemplate='phase %{x}<br>current rate %{y:.2f} %<extra></extra>'))
        vis = [False] * (per_tech * len(techs))
        vis[per_tech * k] = vis[per_tech * k + 1] = True
        buttons.append(dict(label=t, method='update', args=[{'visible': vis}]))
    fig.update_layout(
        updatemenus=[dict(buttons=buttons, direction='down', x=0.0, y=1.18,
                          xanchor='left', showactive=True)],
        yaxis=dict(title='Hurdle rate [%]', rangemode='tozero', gridcolor=GRID),
        xaxis=dict(title='Installation phase', gridcolor=GRID),
        legend=dict(orientation='h', y=1.18, x=1.0, xanchor='right'),
        margin=dict(l=70, r=30, t=70, b=60), height=380,
        plot_bgcolor='white', font=dict(color=INK))
    return fig


def _prepare(df):
    """Add rc / gap_ratio, drop uninformative technologies; return df, phases, techs, selectable."""
    phases = sorted(df.phase.unique())
    # reduced costs of degenerate variables carry no information: a pair is only
    # shown if its marginal cost was evaluated by a forcing solve
    df['rc'] = df['cost_used']
    # saving on the CAPEX term if the hurdle rate went to 0 (tau -> 1/L); a ratio
    # above 1 means the technology is not selected even at r = 0
    max_saving = df.K * (df.tau0 - 1.0 / df.lifetime)
    df['gap_ratio'] = np.where(df.status.isin(['ok', 'no_solution']),
                               df.cost_used / max_saving, np.nan)
    df.loc[(df.status == 'degenerate') & df.mc.isna(), 'status'] = 'not_evaluated'

    # keep technologies with at least one evaluated pair
    informative = df.groupby('tech').status.apply(
        lambda s: s.isin(['ok', 'no_solution']).any())
    df = df[df.tech.isin(informative[informative].index)]
    techs = _order(df)
    selectable = [t for t in techs if (df[df.tech == t].status == 'ok').any()]

    return df, phases, techs, selectable


def build(case_study):
    folder = OUT_DIR / case_study
    df = pd.read_pickle(folder / '_ReducedCost.pkl')
    df, phases, techs, selectable = _prepare(df)

    height = max(420, 18 * len(techs) + 120)
    figs = []
    for value, title, cbar, fmt, log in (
        ('rc', 'Marginal cost of forcing new capacity in [M$CAD/GW]', 'log10(cost)',
         lambda v: f'{v:.3g} M$CAD/GW', True),
        ('r_star', 'Break-even hurdle rate [%]', '%',
         lambda v: f'{100 * v:.2f} %', False),
    ):
        data = df.copy()
        if value == 'r_star':
            data['r_star'] = 100 * data['r_star']
            fmt_pct = lambda v: f'{v:.2f} %'
            traces = _heatmap(data, value, techs, phases, title, cbar, fmt_pct, log)
        else:
            traces = _heatmap(data, value, techs, phases, title, cbar, fmt, log)
        fig = go.Figure(traces)
        fig.update_layout(
            title=dict(text=title, x=0.0, font=dict(size=15)),
            xaxis=dict(title='Installation phase', side='top'),
            yaxis=dict(autorange='reversed', tickfont=dict(size=10)),
            height=height, margin=dict(l=190, r=30, t=90, b=20),
            plot_bgcolor='white', font=dict(color=INK))
        figs.append(fig)
    gap = go.Figure(_heatmap(df.assign(status=df.status.where(
        df.status != 'no_solution', 'ok')), 'gap_ratio', techs, phases, '', 'ratio',
        lambda v: f'{v:.2f} x', log=True))
    gap.data[0].colorbar.update(tickvals=[-1, 0, 1], ticktext=['0.1', '1', '10'])
    gap.update_layout(
        title=dict(text='Cost gap relative to the maximum financing saving (1 = break-even at r = 0 %)',
                   x=0.0, font=dict(size=15)),
        xaxis=dict(title='Installation phase', side='top'),
        yaxis=dict(autorange='reversed', tickfont=dict(size=10)),
        height=height, margin=dict(l=190, r=30, t=90, b=20),
        plot_bgcolor='white', font=dict(color=INK))
    figs.append(gap)
    figs.append(_tech_figure(df, selectable, phases) if selectable else go.Figure())

    legend = ' | '.join(f'{k}: {v}' for k, v in STATUS_LABEL.items() if k in ('selected', 'no_solution'))
    html = [
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<title>Reduced costs - {case_study}</title>'
        '<style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:24px auto;'
        'padding:0 16px;color:#2b2b2b}h1{font-size:20px}h2{font-size:16px;margin-top:32px}'
        'p.note{color:#6b6b6b;font-size:13px;line-height:1.5}</style></head><body>',
        f'<h1>Reduced costs and break-even hurdle rates - {case_study}</h1>',
        '<p class="note">Technologies are sorted by their smallest distance to the current '
        'hurdle rate. Grey cells: light grey = selected in the solution, dark grey = not '
        'selected even at a 0 % hurdle rate (the gap is not an interest-rate question). '
        'Break-even rates are first-order estimates, exact while the optimal LP basis '
        'does not change. The cost is the objective increase per GW when the technology '
        'is forced into the solution (binaries fixed).</p>',
        '<h2>1. Marginal cost of forcing the technology in</h2>', figs[0].to_html(full_html=False, include_plotlyjs='directory'),
        '<h2>2. Break-even hurdle rate</h2>', figs[1].to_html(full_html=False, include_plotlyjs=False),
        '<h2>3. Distance to break-even at r = 0 %</h2>'
        '<p class="note">Below 1: the technology would enter at a positive rate (see map 2). '
        'Above 1: it stays out even with free capital; the value is how many times the '
        'cost excess exceeds the whole financing cost.</p>',
        figs[2].to_html(full_html=False, include_plotlyjs=False),
        '<h2>4. One technology</h2>', figs[3].to_html(full_html=False, include_plotlyjs=False),
        '</body></html>',
    ]
    out = folder / 'graphs'
    out.mkdir(parents=True, exist_ok=True)
    # to_html(include_plotlyjs='directory') does not copy the library itself
    from plotly.offline import get_plotlyjs
    (out / 'plotly.min.js').write_text(get_plotlyjs(), encoding='utf-8')
    path = out / 'reduced_cost.html'
    path.write_text('\n'.join(html), encoding='utf-8')
    print(f'[plot_reduced_cost] {path}')
    return path


def _bisection_section(files):
    """Predicted vs bisected entry rates; files = [(csv path, label), ...]."""
    d = pd.concat([pd.read_csv(f).assign(run=lab) for f, lab in files], ignore_index=True)
    e = d[d.enters_at_0].copy()
    e['label'] = e.tech + ' ' + e.phase.str[:4] + '-' + e.phase.str[-4:] + ' (' + e.run + ')'
    fig = go.Figure()
    fig.add_trace(go.Bar(x=e.label, y=100 * e.r_star_pred, name='first-order prediction',
                         marker_color=MUTED, hovertemplate='%{x}<br>predicted %{y:.2f} %<extra></extra>'))
    fig.add_trace(go.Bar(x=e.label, y=100 * e.r_bisect, name='bisection',
                         marker_color=ACCENT, hovertemplate='%{x}<br>bisection %{y:.2f} %<extra></extra>'))
    fig.update_layout(barmode='group', yaxis=dict(title='Entry hurdle rate [%]', gridcolor=GRID),
                      xaxis=dict(tickangle=-40), height=460, plot_bgcolor='white',
                      font=dict(color=INK), margin=dict(l=70, r=30, t=30, b=170),
                      legend=dict(orientation='h', y=1.08, x=1, xanchor='right'))
    # pairs predicted to stay out even at r = 0: confirmed or not
    n = d[d.r_star_pred.isna()]
    conf = {k: f'{int((~g.enters_at_0).sum())} of {len(g)} confirmed' for k, g in n.groupby('run')}
    odd = n[n.enters_at_0]
    note = ('Pairs with no predicted rate (not selected even at r = 0 %): '
            + '; '.join(f'{k}: {v}' for k, v in conf.items()) + '.')
    if len(odd):
        note += ' Exceptions, which enter at a very low rate: ' + ', '.join(
            f'{r.tech} {r.phase} ({r.run}, {100 * r.r_bisect:.2f} %)' for r in odd.itertuples()) + '.'
    return fig, note


def build_comparison(case_a, case_b, label_a, label_b, name, bisect=None):
    """Side-by-side gap ratio and per-technology break-even rates of two runs.

    bisect : optional [(csv path, label), ...] of bisection checks to append.
    """
    da, phases, _, _ = _prepare(pd.read_pickle(OUT_DIR / case_a / '_ReducedCost.pkl'))
    db, phases_b, _, _ = _prepare(pd.read_pickle(OUT_DIR / case_b / '_ReducedCost.pkl'))
    phases = sorted(set(phases) | set(phases_b))
    both = sorted(set(da.tech) & set(db.tech))
    key = pd.concat([da, db])[lambda d: d.tech.isin(both)].groupby('tech').gap_ratio.min()
    techs = list(key.sort_values().index)
    fig = make_subplots(rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.03,
                        subplot_titles=(label_a, label_b))
    for c, d in enumerate((da, db), 1):
        d = d.assign(status=d.status.where(d.status != 'no_solution', 'ok'))
        tr = _heatmap(d, 'gap_ratio', techs, phases, '', 'ratio',
                      lambda v: f'{v:.2f} x', log=True)
        tr[0].update(zmin=-1, zmax=1.5, showscale=(c == 2),
                     colorbar=dict(title='gap ratio', thickness=12, len=0.6,
                                   tickvals=[-1, 0, 1], ticktext=['0.1', '1', '10']))
        for t in tr:
            fig.add_trace(t, row=1, col=c)
    fig.update_yaxes(autorange='reversed', tickfont=dict(size=10))
    fig.update_xaxes(side='top')
    fig.update_layout(height=max(420, 20 * len(techs) + 140),
                      margin=dict(l=190, r=30, t=100, b=20),
                      plot_bgcolor='white', font=dict(color=INK))
    one = go.Figure()
    buttons = []
    for k, t in enumerate(techs):
        for d, lab, col in ((da, label_a, ACCENT), (db, label_b, '#c0562b')):
            x = d[d.tech == t].set_index('phase').reindex(phases)
            one.add_trace(go.Scatter(
                x=phases, y=x.gap_ratio, mode='lines+markers', name=lab,
                line=dict(color=col, width=2), visible=(k == 0),
                hovertemplate='phase %{x}<br>gap ratio %{y:.2f}<extra>' + lab + '</extra>'))
        vis = [False] * (2 * len(techs))
        vis[2 * k] = vis[2 * k + 1] = True
        buttons.append(dict(label=t, method='update', args=[{'visible': vis}]))
    one.add_hline(y=1, line=dict(color=MUTED, dash='dash'))
    one.update_layout(updatemenus=[dict(buttons=buttons, x=0, y=1.18, xanchor='left')],
                      yaxis=dict(title='Gap ratio (1 = break-even at r = 0 %)',
                                 type='log', gridcolor=GRID),
                      xaxis=dict(title='Installation phase'), height=380,
                      plot_bgcolor='white', font=dict(color=INK),
                      margin=dict(l=70, r=30, t=70, b=60),
                      legend=dict(orientation='h', y=1.18, x=1, xanchor='right'))
    html = ['<!doctype html><html><head><meta charset="utf-8">'
            f'<title>Reduced costs - {name}</title>'
            '<style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:24px auto;'
            'padding:0 16px;color:#2b2b2b}h1{font-size:20px}h2{font-size:16px;margin-top:32px}'
            'p.note{color:#6b6b6b;font-size:13px}</style></head><body>',
            f'<h1>Cost gap to competitiveness: {label_a} vs {label_b}</h1>',
            '<p class="note">Gap ratio = marginal cost of forcing the technology in, divided '
            'by the whole financing saving if the hurdle rate went to 0 %. Below 1: it would '
            'enter at a positive hurdle rate. Dark grey: not selected even at 0 %; light grey: '
            'selected.</p>',
            '<h2>1. Gap ratio by technology and phase</h2>',
            fig.to_html(full_html=False, include_plotlyjs='directory'),
            '<h2>2. One technology</h2>', one.to_html(full_html=False, include_plotlyjs=False),
            ]
    if bisect:
        bfig, bnote = _bisection_section(bisect)
        html += ['<h2>3. Check by bisection</h2>',
                 '<p class="note">Hurdle rate re-solved (LP, binaries fixed) from 0 % to the current '
                 'rate until the technology enters. Bars: first-order prediction against the '
                 'measured entry rate. Only the three technologies checked are shown. '
                 + bnote + '</p>', bfig.to_html(full_html=False, include_plotlyjs=False)]
    html += ['</body></html>']
    out = OUT_DIR / name / 'graphs'
    out.mkdir(parents=True, exist_ok=True)
    from plotly.offline import get_plotlyjs
    (out / 'plotly.min.js').write_text(get_plotlyjs(), encoding='utf-8')
    (out / 'comparison.html').write_text('\n'.join(html), encoding='utf-8')
    print(f'[plot_reduced_cost] {out / "comparison.html"}')


def build_quadrant(csv_free, csv_limited, name, threshold=0.04, refresh=None):
    """One point per technology: entry rate without (x) and with (y) emission limits.

    csv_free, csv_limited : lists of bisection CSVs (as written by the bisection runs).
    A technology's rate is its most favourable phase (highest entry rate).
    Technologies that do not enter even at r = 0 sit on the 'never' band.
    """
    def rates(files):
        d = pd.concat([pd.read_csv(f) for f in files if Path(f).exists()], ignore_index=True)
        d = d.drop_duplicates(['tech', 'phase'], keep='last')
        out = {}
        for t, g in d.groupby('tech'):
            e = g[g.enters_at_0]
            out[t] = (100 * e.r_bisect.max() if len(e) else None,
                      e.loc[e.r_bisect.idxmax(), 'phase'] if len(e) else '-', len(e), len(g))
        return out
    fr, lm = rates(csv_free), rates(csv_limited)
    techs = sorted(set(fr) | set(lm))
    NEVER, PEND = -0.7, 6.5
    def val(r, t):
        if t not in r:
            return PEND
        return r[t][0] if r[t][0] is not None else NEVER
    def txt(r, t):
        if t not in r:
            return 'not computed yet'
        v = f'{r[t][0]:.2f} % ({r[t][1]})' if r[t][0] is not None else 'never'
        return f'{v} [{r[t][2]}/{r[t][3]} phases enter]'
    fig = go.Figure()
    xs = [val(fr, t) for t in techs]
    ys = [val(lm, t) for t in techs]
    hover = [f'{t}<br>without limits: {txt(fr, t)}<br>with limits: {txt(lm, t)}' for t in techs]
    pending = [(t not in fr) or (t not in lm) for t in techs]
    fig.add_trace(go.Scatter(
        x=xs, y=ys, mode='markers+text', text=techs, textposition='top center',
        marker=dict(size=11, color=[('white' if q else ACCENT) for q in pending],
                    line=dict(color=[(MUTED if q else 'white') for q in pending], width=2)),
        hovertext=hover, hoverinfo='text', textfont=dict(size=10)))
    th = 100 * threshold
    fig.add_vline(x=th, line=dict(color=MUTED, dash='dash'))
    fig.add_hline(y=th, line=dict(color=MUTED, dash='dash'))
    fig.add_shape(type='line', x0=NEVER, y0=NEVER, x1=6, y1=6, line=dict(color=GRID))
    for x, y, txt in ((5.9, 5.9, 'competitive with or without limits'),
                      (-0.5, 5.9, 'only with emission limits'),
                      (5.9, -0.5, 'only without emission limits'),
                      (-0.5, -0.5, 'needs a very low rate in both')):
        fig.add_annotation(x=x, y=y, text=txt, showarrow=False, font=dict(color=MUTED, size=11),
                           xanchor='right' if x > 0 else 'left', yanchor='top' if y < 0 else 'bottom')
    ticks = dict(tickvals=[NEVER, 0, 1, 2, 3, 4, 5, 6, PEND], ticktext=['never', '0', '1', '2', '3', '4', '5', '6', 'pending'],
                 range=[NEVER - 0.4, PEND + 0.4], gridcolor=GRID)
    fig.update_layout(xaxis=dict(title='Entry hurdle rate without emission limits [%]', **ticks),
                      yaxis=dict(title='Entry hurdle rate with emission limits [%]', **ticks),
                      height=640, plot_bgcolor='white', font=dict(color=INK),
                      margin=dict(l=80, r=30, t=30, b=70), showlegend=False)
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ''
    html = ['<!doctype html><html><head><meta charset="utf-8">' + meta + '<title>Entry rate quadrants</title>'
            '<style>body{font-family:system-ui,sans-serif;max-width:1000px;margin:24px auto;'
            'padding:0 16px;color:#2b2b2b}h1{font-size:20px}p.note{color:#6b6b6b;font-size:13px}</style></head><body>',
            '<h1>Hurdle rate at which each technology enters the solution</h1>',
            '<p class="note">Current rate: 6 %. Each point is the most favourable installation phase of a '
            'technology, measured by bisection (LP with binaries fixed). Dashed lines: '
            f'{th:.0f} %, a reduction of {6 - th:.0f} points (a threshold of choice). '
            '"never": not selected even at a 0 % rate. Technologies computed under at least one condition '
            f'appear ({len(techs)} so far). Hollow points: only one condition computed so far.</p>',
            fig.to_html(full_html=False, include_plotlyjs='directory'), '</body></html>']
    out = OUT_DIR / name / 'graphs'
    out.mkdir(parents=True, exist_ok=True)
    from plotly.offline import get_plotlyjs
    (out / 'plotly.min.js').write_text(get_plotlyjs(), encoding='utf-8')
    (out / 'quadrant.html').write_text('\n'.join(html), encoding='utf-8')
    return out / 'quadrant.html'


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('case_study')
    build(ap.parse_args().case_study)
