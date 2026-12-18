# EnergyScope Quebec: local interface

Runs entirely on your machine (nothing is sent online).

**Start:** double-click `Start-EnergyScope.bat` (Windows) or `Start-EnergyScope.command` (macOS), or run `./start.sh` (macOS / Linux), or `python launch.py`.
`python launch.py --shortcut` puts an ES-QC launcher (with the icon) on the desktop.
The interface opens in its own window. The power button (top right) stops the application.

Requirements: the repository installed in a Python environment (`pip install -e ".[julia]"` plus `pip install plotly`) and Julia
(found through the `JULIA` environment variable, the PATH, or the usual install folders).

What you can do: run a snapshot or a pathway with changed costs, limits, demand, emissions and transition settings; sensitivity and tornado analyses;
save a scenario to a file and open it again; export any result to Excel; keep the full `_Results.pkl` ("Save results"). The **Guide** page explains the reference scenario and every setting.
If you close the window during a calculation it keeps running: start ES-QC again to see it.

```
webdemo/
  launch.py  server.py          the two entry points (start.sh, Start-EnergyScope.bat / .command call launch.py)
  index.html                    the page's frame and the Guide text
  static/                       the page's style (app.css) and code (js/), no build step: edit and reload
  assets/                       the icon
  backend/                      the Python modules the server and the worker use
  data/                         lists built from the model's data (committed, rebuilt by tools/build_all.py)
  tools/                        what rebuilds those lists, and the icon
  tests/                        automatic checks
```

**`backend/`**
- `schema.py`        **what a user may change, described once** (costs, limits, transition settings, emission budgets, demand names). The server validates from it,
                     `scenario_text.py` writes the `my_changes.dat` lines from it, the page builds its forms, hints, budget cards and the Guide from it
- `validation.py`    the checks on what a user sends (scenario, sensitivity, tornado, layer); the server is the authority, the page repeats the main ones
                     while a form is filled (tests make sure they agree)
- `modeldata.py`     what the page knows about the model: catalog, demand, reference values, list of all parameters, flows, reference layers
- `config.py`        where the data is kept (`out/webdemo`) and the list of jobs
- `scenario_text.py` a validated scenario -> `my_changes.dat` text (pure functions, no Julia)
- `layers.py`        reference layers: your own values, saved between sessions (`out/webdemo/layers/`)
- `worker.py`        separate process holding Julia in memory; solves and summarizes
- `fingerprint.py`, `xlsx.py`, `find_julia.py`   version stamps of data and code; the Excel export; where Julia is

`server.py` (top level) is the standard-library local server: queues jobs, keeps the history in `jobs/`, serves the page and the dashboards, exports to Excel.

**`static/js/`**, no build step. Load order matters, it is the order of the `<script>` tags in `index.html`: `common.js` (shared helpers: month names, category order, chart
palette, year buttons, dialogs, button feedback), `picker.js` (choosing a technology: search, category, list), `sens.js` and `tornado.js` (the two analyses), `core.js` (state of the
jobs, routing), `run-form.js` (Calculation and Scenario steps), `demand.js`, `system.js`, `flows.js` (the Demand, Shares and Flows tabs, and the settings of the whole model), `layers.js`, `params.js` (Parameters page),
`run-launch.js`, `guide.js`, `scenario.js` (save / open a scenario), `notify.js`, `panel.js` (progress panel), `history.js`, `results.js`, `app.js` (start).

**`tests/`** (`python -m unittest discover -s tests`, about 15 seconds, no Julia needed). The browser tests (`test_ui.py`) need Edge or Chrome and `pip install websocket-client`;
without them they are skipped, so run with `-v` to see whether they ran.

**Lists built from the model's data** (`data/`, committed; the page warns when they fall behind): `catalog.json` (technologies and resources), `refvalues.json` and
`refvalues_pathway.json` (reference values), `allparams.json` (the Parameters page), `tech_layers.json`, `model_sets.json`, and `fingerprints.json` (the data version they were built from).
**After changing the data or the model, run `python tools/build_all.py`** (needs Julia), which rebuilds them in the right order, then the tests.

**Adding a parameter of the model** (indexed by year and item, like `c_inv`): add one entry to `PARAMS` in `schema.py` (its docstring shows how),
run `python tools/build_all.py` so the reference value is shown next to the field, then `python -m unittest discover -s tests`.

Reference runs are cached in `out/webdemo/cache/`. The cache records the version of the data and model code it was computed from and is recomputed
automatically when either is edited (`fingerprint.py`). The worker also reloads Julia by itself when the model code changed.

macOS and Linux: the launcher is written for them (browser and Julia search paths, desktop launcher) but has not been tested there yet.
On macOS, make the launchers executable once: `chmod +x start.sh Start-EnergyScope.command`.
