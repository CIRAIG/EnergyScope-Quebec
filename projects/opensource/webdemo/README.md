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

- `launch.py`        starts the server and opens the window
- `server.py`        standard-library local server: validates the form, queues jobs, keeps the history in `jobs/`, serves the page and the dashboards
- `worker.py`        separate process holding Julia in memory; solves and summarizes
- `schema.py`        **what a user may change, described once** (costs, limits, transition settings, emission budgets, demand names). The server validates from it,
                     `scenario_text.py` writes the `my_changes.dat` lines from it, the page builds its forms, hints and the Guide from it
- `scenario_text.py` a validated scenario -> `my_changes.dat` text (pure functions, no Julia)
- `index.html`       the page's frame; `static/app.css` its style; `static/js/*.js` its code, one file per part (core, run-form, demand, run-launch, guide,
                     scenario, panel, history, results, app) plus `sens.js` and `tornado.js` for the analyses. No build step: edit and reload the page
- `fingerprint.py`, `xlsx.py`   version stamps of data and code; the Excel export
- `tests/`           automatic checks (`python -m unittest discover -s tests`, about a second, no Julia needed)

**Adding a parameter of the model** (indexed by year and item, like `c_inv`): add one entry to `PARAMS` in `schema.py` (its docstring shows how),
run `python build_refvalues.py` so the reference value is shown next to the field, then `python -m unittest discover -s tests`.

Reference runs are cached in `out/webdemo/cache/`. The cache records the version of the data and model code it was computed from and is recomputed
automatically when either is edited (`fingerprint.py`). The worker also reloads Julia by itself when the model code changed.
`catalog.json` and `refvalues.json` are built from the data (`python build_catalog.py`, `python build_refvalues.py`); the page warns when they fall behind
(`fingerprints.json` records the data version they were built from).

macOS and Linux: the launcher is written for them (browser and Julia search paths, desktop launcher) but has not been tested there yet.
On macOS, make the launchers executable once: `chmod +x start.sh Start-EnergyScope.command`.
