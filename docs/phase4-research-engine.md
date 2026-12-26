# Phase 4 quantitative research engine

## Scope and dependency check

This engine analyzes Treasury Fiscal Data's monthly **average interest rate on outstanding debt**. It does not treat the target as a market yield, bond price, stock price, security return, risk-free investment rate, or tradable signal. The Treasury dataset's observation/publication date is not a verified historical availability timestamp and there are no point-in-time vintages; all model scores are retrospective methodological evaluations.

The environment already has Python 3.12, NumPy 1.26.0, Pandas, SciPy 1.13.1, scikit-learn, and statsmodels 0.14.2 available. Phase 4 uses NumPy, SciPy and statsmodels with Python's standard library. Pandas and scikit-learn are not required by this implementation. No dependency was installed.

## Methods

- **Descriptive statistics:** non-null rates by exact `security_desc`; arithmetic mean, median, sample standard deviation (`ddof=1`), extrema, monthly first differences, and OLS line against sequential month index. The line's ordinary regression p-value is reported with an autocorrelation caveat and is not robust/HAC adjusted.
- **Correlation:** pairwise Pearson coefficients for levels and month-to-month changes on exact shared monthly dates. Level correlation can be spurious under common trends; neither measure establishes causation. Component and aggregate rows overlap.
- **Autocorrelation:** lagged Pearson correlation at lags 1, 2, 3, 6, and 12, for levels and first differences.
- **Stationarity:** Augmented Dickey-Fuller with intercept and trend (`regression='ct'`) on levels, and intercept only (`'c'`) on differences, with AIC lag selection. Its null is a unit root. It does not resolve structural breaks, release timing, or data revisions.
- **Rate regimes:** trailing 6-observation endpoint change. Rising when `rate[t] - rate[t-5] > +0.25` percentage points; falling below `-0.25`; stable otherwise. The first five dates are unlabeled. This transparent descriptive threshold is not an economic regime estimate.
- **Forecast baselines:** persistence (last observed level); expanding historical mean; trailing means of 3, 6, and 12 observations; autoregression orders 1, 2, and 3 with intercept, fitted by least squares on expanding history. Every forecast is one step (one month) ahead using observations strictly before its target.
- **Evaluation:** fixed chronological 60/20/20 split. Candidate window/order is chosen on validation MAE; the final test is not used for selection. Forecasts within validation and test are expanding-origin walk-forward: after each target month is observed, it becomes available for the next origin. MAE and RMSE are in percentage points. No shuffling or imputation is used; the requested series must have consecutive nonmissing months.
- **Uncertainty:** symmetric half-width from the 90th percentile of absolute validation forecast errors, then measured on the test set. This is an empirical diagnostic, not a guaranteed interval; serial dependence and regime shifts can invalidate coverage.
- **Monte Carlo:** seeded block bootstrap of historical monthly first differences, resampling contiguous blocks of 3 months, 5,000 paths, 12-month horizon, anchored at the latest observed rate. It assumes historical changes are informative for scenarios. Paths are not clipped. This is scenario analysis, not a forecast or confidence interval.

## Experiment registry and review

`data/experiments/quantmind_experiments.sqlite3` is a project-local run registry. It records hypothesis, source and normalized dataset hashes, series, parameters/splits, metrics, failures, limitations, conclusions, report path, code hash, Python/library versions, seed, and run status. Each run also creates `reports/experiments/<uuid>/report.md` and `experiment.json`.

Runs begin `completed_unreviewed`. Reviews are stored separately. Two distinct reviewer approvals are required before registry status becomes `validated`; any rejection marks it rejected. Only validated runs can write a narrowly scoped lesson to the Phase 2 knowledge journal through the feedback CLI. A journal lesson includes the run ID and data hash and cannot become an unsourced general finance concept.

## CLI

```powershell
python scripts/quant_research.py run
python scripts/quant_research.py run --series "Treasury Notes" --seed 20261203
python scripts/quant_research.py list
python scripts/quant_research.py review <experiment-id> --reviewer "Codex Validation Agent" --verdict approved --notes "Review finding and scope"
python scripts/quant_research.py feedback <experiment-id> --knowledge-db data/knowledge/quantmind_knowledge.sqlite3 --lesson "Narrow, evidence-based lesson"
python -m unittest discover -s tests -v
```

Use distinct independent reviewers for the two review entries. Do not record feedback before the registry reaches `validated`.

## Initial real experiment

The first run analyzes Treasury Bills, 310 observations from 2001-01-31 to 2026-10-31. It found mean 1.9222%, median 1.2860%, sample level SD 1.8481 percentage points, and range 0.045%–6.059%. The full-period linear time slope was 0.001835 percentage points/month (`R²=0.0079`, conventional `p=0.1179`; p-value caveat above). Level autocorrelation at lag 1 was 0.9969; monthly-change autocorrelation at lag 1 was 0.9012. ADF did not reject the unit-root null on levels (`p=0.2123`) and rejected it on differences (`p=0.00067`) under the specified deterministic terms; these tests do not rule out structural breaks.

The six-observation regime rule classified 75 months rising, 74 falling, and 156 stable (305 labeled months). AR(2), selected on validation, had validation MAE 0.03473 percentage points versus persistence 0.07353. On the 62-month final test (2021-09 through 2026-10), AR(2) MAE/RMSE were 0.04192/0.05623 versus persistence 0.12098/0.18528. This is a narrow result for one series and one split; there is no uncertainty estimate for the MAE difference. The validation-calibrated nominal 90% interval covered 47/62 test observations (75.8%), showing weak test calibration.

The 5,000-path Monte Carlo block bootstrap (seed 20261203) produced 12-month final-level percentiles 2.572 (5th), 3.975 (median), and 5.314 (95th), anchored at 4.014%. These are scenario outputs, not predicted or tradable levels.

## Independent review and coordination

The seven Codex-native specialist roles were assigned for research and review. The final implementation and forecast comparison received two independent native-agent approvals from Validation and Backtesting, with qualifications: surface the interval undercoverage, do not call the AR-versus-persistence difference statistically significant, and restrict the result to this retrospective split. Risk Management also reviewed the Monte Carlo assumptions (advisory, not a registry approval): pooled historical changes may not represent future rate regimes; three-month blocks preserve only local dependence; structural breaks, parameter uncertainty, and plausible bounds are absent. Scenario percentiles are not calibrated probabilities or VaR.

Ruflo was used for supported work tracking: its existing seven-agent swarm was inspected and a Phase 4 task (`task-1796309088938-fta6kx`) was assigned to the seven registered specialist IDs and updated as work progressed. Ruflo did not execute agents or models; no Anthropic/API call was made. Codex-native reviews supplied the actual agent work.
