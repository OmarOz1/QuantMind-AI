# Phase 5: ML research engine

## Data boundary and interpretation

This phase models the Treasury Bills **average interest rate on outstanding debt** as a univariate monthly level series. Treasury defines the measure as aggregate interest payments divided by total debt ([official dataset documentation](https://fiscaldata.treasury.gov/datasets/average-interest-rates-treasury-securities/)). It is not a Treasury bill market yield, security return, trading target, or risk-free investment rate. The source says `record_date` is a publication date but the acquired snapshot does not provide historical release-time/vintage evidence. Results are retrospective research evidence only.

The Phase 4 examined test begins **2021-09-30**. Phase 5 excludes this date and every later observation from model fitting, feature selection, calibration, evaluation, and artifact training. Earlier periods were already used in Phase 4, so Phase 5's nested outer walk-forward results are development evidence rather than a fresh independent holdout. Independent validation requires a frozen system and future point-in-time observations.

## Feature and model methods

The target is the next monthly rate at `t+1`. A row at origin `t` contains rate lags 0/1/2/3/6/12; rate-change lags 0/1/2/3/5/11; and trailing 3/6/12-month means and sample standard deviations (ddof=1). Features use observations through `t`; no fill or future input is used. Standardization for Ridge and Elastic Net is in a scikit-learn Pipeline fit only on each chronological training fold. This follows scikit-learn's pipeline guidance for keeping learned transformations within the training fit, and expanding one-step splits preserve time order. See [Pipeline](https://scikit-learn.org/stable/modules/generated/sklearn.pipeline.Pipeline.html) and [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html).

Candidates include persistence, 3/6/12-month moving averages, AR(2), Ridge, Elastic Net, constrained Random Forest, Gradient Boosting, and constrained HistGradientBoosting. The grid and all attempts are recorded, including failures. Within each 12-month inner-validation or outer-evaluation fold, each learned estimator is fitted at the fold origin and kept fixed; its one-step features are refreshed from observations available at each month, and the estimator is retrained at the next expanding fold origin. AR(2) uses an intercept and two least-squares lag coefficients, fit and frozen on the same cadence. Phase 4 re-estimated AR(2) monthly, so Phase 4 MAEs are historical context and are not a like-for-like score comparison. This fold cadence bounds computation while preserving chronological evaluation. HistGradientBoosting is included as a required constrained comparison, not assumed suitable for this small dataset. The available 310 observations leave at most 248 before the excluded test, with about 235 supervised rows and smaller early training folds. MLP/LSTM were investigated but not implemented because this sample cannot support a meaningful comparison of their higher capacity; installed Torch/TensorFlow availability alone is not a justification.

## Nested evaluation and uncertainty

Each outer fold begins after at least 72 historical months and a 24-month calibration window. Candidate selection uses only expanding validation folds before that calibration segment. The selected configuration is scored on the next up-to-12-month outer window with one-step predictions and fold-level refits. A separate prior 24-month segment calibrates symmetric q90 absolute-residual, asymmetric 5th/95th residual, and bias-adjusted Gaussian ±1.645 standard-deviation intervals. These are past-window empirical heuristics, not split-conformal intervals: the final outer model is refit with the newly observed calibration period, so the calibration and outer model fits differ. Report coverage, average width, 90% interval score, calibration residual bias, per-fold and descriptive regime summaries. Twenty-four residuals make tail quantiles noisy; serially dependent coverage points do not support IID confidence claims.

Phase 4's interval covered 47/62 points (75.8%). Its registry/report records a symmetric q90 of validation absolute errors on the same validation window used for model selection. That reuse can make the calibration optimistic after selection. The prior artifact does not retain pointwise misses, so clustering and regime-specific causes cannot be reconstructed. Phase 5 tests alternatives only on pre-2021 development windows; it does not tune on the prior 2021–2026 test.

## Registry, artifacts and champion/challenger

The Phase 4 SQLite registry remains intact. Phase 5 adds `ml_model_attempts`, `ml_model_artifacts`, `ml_run_provenance`, and `ml_challenger_proposals`. A candidate/config attempt records parameters, per-fold metrics, failures, and complexity. The selected ML artifact and metadata record raw/processed/feature hashes, row-level origin and target dates, verified-availability flags, cutoff, target, seed, versions, feature schema, and artifact SHA-256. A saved replay sample records the exact input matrix and expected output; the runner verifies artifact loading and exact predictions after same-seed refitting.

AR(2) is retained as a research benchmark, not a deployed champion. A candidate that beats it on inner-validation MAE may be recorded as a pending challenger; no automatic promotion occurs. Promotion requires a registry-validated experiment (two distinct independent approvals) and an explicit human approver/note via the CLI. No model is promoted in this phase. A future prospective point-in-time test remains required even after that internal gate.

After independent review, record a narrow lesson with `feedback`; generic or trading claims are rejected by the Phase 2 feedback gate.

## CLI

```powershell
python scripts/quant_ml_research.py run
python scripts/quant_ml_research.py list
python scripts/quant_ml_research.py attempts <experiment-id>
python scripts/quant_ml_research.py review <experiment-id> --reviewer "Codex Validation Agent" --verdict approved --notes "Finding and limitation"
python scripts/quant_ml_research.py feedback <experiment-id> --knowledge-db data/knowledge/quantmind_knowledge.sqlite3 --lesson "Narrow, independently reviewed finding"
python scripts/quant_ml_research.py proposals
python scripts/quant_ml_research.py approve <proposal-id> --human-approver "Name" --approval-note "Explicit approval record"
python scripts/quant_ml_research.py verify-artifact <artifact-path> --sha256 <expected-sha256>
python -m unittest discover -s tests -v
```

Use distinct reviewers. `approve` is blocked until the experiment has two independent approvals. Neither validation nor human approval makes an unverified-vintage series suitable for real-time prediction.
