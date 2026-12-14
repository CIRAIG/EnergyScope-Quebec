"""Shared settings for the break-even-rate sweep (paths, scenarios, rates, run naming, result loading)."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]                      # repository root
OUT = ROOT / 'projects/pathway/out'         # run outputs (git-ignored)
GRAPHS = OUT / 'break_even_graphs'
DAT_DIR = OUT / 'break_even_dat'            # generated per-run .dat files

# Scenarios = emission policy under which the sweep is run.
#   A: no emission constraint        B: cumulative budget only        C: yearly limits only (model default)
SCENARIOS = {'A': 'A - no emission limit', 'B': 'B - cumulative budget only', 'C': 'C - yearly limits only'}
NO_LIMIT_DAT = HERE / 'no_emission_limit.dat'   # sets gwp_limit = Infinity on every year (used by A and B)

RATES = (0.06, 0.05, 0.04, 0.03, 0.02, 0.015)   # hurdle rates swept, applied to every year of one technology
MIPGAP = '1e-6'                                  # same MILP gap for the prediction run (step 1) and the sweep (step 3)
YEARS = [f'YEAR_{y}' for y in range(2020, 2055, 5)]

# Technologies swept by default. Any technology name of the model works from the command line.
TECHS = ['NEW_WIND_ONSHORE', 'NEW_HYDRO_DAM', 'NEW_HYDRO_RIVER', 'PV_GROUND', 'WIND_OFFSHORE', 'TIDAL',
         'DEC_HP_ELEC', 'DHN_HP_ELEC', 'DHN_DEEP_GEO', 'DEC_SOLAR', 'IND_BOILER_WOOD', 'IND_BOILER_BIOGAS']


def run_name(scen, tech, rate):
    return f'rcg_{scen}_{tech}_r{rate:g}'


def run_dir(scen, tech, rate):
    """Output folder name of a run. PV_ROOF was run first, under other names."""
    if tech == 'PV_ROOF':
        if scen == 'C':
            return f'rcf3_PV_ROOF_r{rate:g}_lim0.5' if rate in (0.06, 0.015) else f'rcf4_PV_ROOF_r{rate:g}'
        return f'rcf5_{scen}_PV_ROOF_r{rate:g}'
    return run_name(scen, tech, rate)


def discover_techs():
    """Technologies that have at least one finished sweep run (folders rcg_<scen>_<TECH>_r<rate>), plus PV_ROOF (legacy names)."""
    import re
    found = set()
    for d in OUT.glob('rcg_*_r*'):
        m = re.fullmatch(r'rcg_[ABC]_(.+)_r[\d.]+', d.name)
        if m and (d / '_Results.pkl').exists():
            found.add(m.group(1))
    if (OUT / 'rcf5_A_PV_ROOF_r0.06' / '_Results.pkl').exists():
        found.add('PV_ROOF')
    return sorted(found)


def write_plotly_js():
    """Copy plotly.min.js next to the HTML pages (they load it locally)."""
    from plotly.offline import get_plotlyjs
    GRAPHS.mkdir(parents=True, exist_ok=True)
    (GRAPHS / 'plotly.min.js').write_text(get_plotlyjs(), encoding='utf-8')


def open_in_browser(path):
    import webbrowser
    webbrowser.open('file:///' + os.path.abspath(path).replace(os.sep, '/'))


def use_repo_root():
    """The model code expects to run from the repository root."""
    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
