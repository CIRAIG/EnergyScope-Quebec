# Break-even hurdle rate of a technology

Question: how low must the hurdle rate (`i_hurdle`) of a technology be for the pathway model to build it?

The method has two parts: a fast **prediction** from the marginal cost of forcing the technology in (steps 1-2),
and a **validation** by a full-MILP sweep over hurdle rates (step 3), compared in step 4.

## Quick start

Requirements: the repository installed in a virtual environment (`pip install -e .` from the repository root,
then `pip install plotly scipy pandas amplpy`), AMPL with a licence, and Gurobi.

```
cd projects/pathway/src/break_even_rate
python run_pipeline.py DEC_BOILER_WOOD                       # everything, scenario C
python run_pipeline.py DEC_BOILER_WOOD PV_GROUND --scen C A  # several technologies / scenarios
python run_pipeline.py PV_GROUND --steps predict report      # prediction only (no long sweep)
python run_pipeline.py PV_GROUND --dry-run                   # show the plan, run nothing
```

The scripts can be launched from any folder. Everything is resumable: rerun the same command and only what is missing is done.
Output goes to `projects/pathway/out/` (git-ignored). Open `out/break_even_graphs/dashboard.html` to see the results.

Scenarios: **A** no emission limit, **B** cumulative budget only, **C** yearly limits (model default).

## The method

**Prediction (steps 1-2).** The CAPEX of a technology in the objective is `tau * K * F_new`, with `tau = r (1+r)^L / ((1+r)^L - 1)`
the annuity factor and `K` the rest (investment cost, discounting, years of activity).
1. Solve the pathway MILP, fix every binary at its optimal value, re-solve as an LP.
2. For each (phase, technology) not selected: force `F_new >= eps` and measure the marginal cost `mc = (objective increase) / eps` [M$/GW].
   This replaces the LP reduced cost, which is 0 for degenerate variables whatever their competitiveness.
3. `dtau = -mc / K`, then invert the annuity factor: `tau(r*, L) = tau(r0, L) + dtau`.
   `gap_ratio = mc / (K (tau0 - 1/L))`; above 1 the technology is not chosen even at a 0 % rate.

First order: exact while the optimal basis and the binaries do not change. `K` is rebuilt in AMPL (`K_CRF` in `step1`) and
checked on every run against the model CAPEX (`K check` line; the relative gap must be below 1e-4).

**Validation (steps 3-4).** One technology gets the same `i_hurdle` on every year (6, 5, 4, 3, 2, 1.5 %), full MILP.
The technology is "present" at a rate if its capacity exceeds 0.01 GW in some year; the highest present rate and the next
absent one bracket the true break-even rate. The prediction (highest r* over the phases) is consistent if it falls in that bracket.

## Scripts

| Script | Input | Output |
|---|---|---|
| `run_pipeline.py TECH...` | technologies, options | runs the steps below in order |
| `step1_marginal_costs.py TECH... --scen C` | model data | `out/mc_<scen>/marginal_costs.csv`, `break_even_rates.csv` (working files, resumable), and updates `out/break_even/prediction.csv` |
| `step2_break_even.py FILE.csv` | `marginal_costs.csv` | `break_even_rates.csv` (r*, gap_ratio, status); run by step 1 at the end. `--self-test` checks the formulas |
| `step3_sweep.py TECH... --scen C [--rates ...]` | model data | `out/rcg_<scen>_<TECH>_r<rate>/_Results.pkl` per run, and updates `out/break_even/sweep.csv` |
| `step4_compare.py --scen C [TECH...]` | the two tables above | comparison printed (and `-o file.csv`) |
| `show_table.py [TECH...] [--scen C] [--all]` | `prediction.csv` | table in the terminal + `out/break_even/break_even_table.html` (sortable) |
| `plot_dashboard.py` | `sweep.csv`, `prediction.csv` | `out/break_even_graphs/dashboard.html` |
| `store.py collect [--force]` | run folders | rebuilds `sweep.csv` from the `_Results.pkl` files |
| `common.py` | | settings: paths, rates, scenarios, MILP gap (edit here) |

## Results store

`out/break_even/prediction.csv`: one row per (scen, tech, phase): `mc`, `eps`, `K`, `tau0`, `lifetime`, `r_star`, `gap_ratio`, `status`
(`selected`, `enters`, `never`, `blocked`, `no_cost_data`), plus metadata. Rerunning a technology replaces its rows only.

`out/break_even/sweep.csv`: one row per (scen, tech, rate): capacity 2020-2050 [GW], cumulative emissions [Mt], total cost, `status` (`ok`/`failed`), plus metadata.

Metadata: `date`, `git_commit`, `git_dirty`, `limit_elec_renovation`, `mipgap`. Compare a prediction and a sweep only if these match
(step 4 warns otherwise). The heavy `_Results.pkl` stay in their run folders; the tables are an index that `store.py collect` can rebuild.

## Dashboard

Views: technology detail (capacity vs rate, one curve per scenario), compare technologies, **prediction by phase** (heatmap of r* per technology and phase),
table. The checkbox "Show predicted rate" draws the predicted rate as a dashed line on the sweep charts.

## Pitfalls

- Do not run two runs in parallel: memory pressure kills runs.
- `run_pathway` rewrites the tracked file `model/PES_data_remaining_wnd.dat`; the scripts restore it with `git restore` after each run. If a run is killed, restore it by hand.
- A run that hits the time limit raises "Infeasible" in `run_pathway` (not a true infeasibility). It is recorded as `failed`; add it to `RETRY` in `step3_sweep.py` to rerun it last with a longer limit.
- The prediction (step 1) and the sweep (step 3) use the same MILP gap (`common.MIPGAP`) and the same data; change one and rerun both.
- `limit_elec_renovation` (shared electric renovation budget per phase) can create artificial links between technologies when saturated (0.5 in `PES_data_pathway.dat` for these runs).
- `TotalCost` in a pkl is a per-year series: total cost = `C_tot_capex.sum().sum() + C_tot_opex.sum().sum()`.
- Technologies blocked in the model (`f_max = 0`, e.g. `IND_HP_ELEC`) have no break-even rate.
- Under Windows, a process in "efficiency mode" can run 2-3 times slower: check in Task Manager that `python`, `ampl` and `gurobi` are not in efficiency mode.

`legacy/` holds the first implementation of the prediction (`reduced_cost.py`, `plot_reduced_cost.py`); it is not maintained.

## Status

The analysis is not finished; this folder documents the method and the tooling.
