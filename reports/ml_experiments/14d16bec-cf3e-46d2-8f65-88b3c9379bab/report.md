# QuantMind Phase 5 ML Research Report

Experiment ID: `14d16bec-cf3e-46d2-8f65-88b3c9379bab`

## Scope and data boundary

Series: Treasury Bills Treasury average interest rate on outstanding debt, in percentage points. Modeled 248 observations, 2001-01-31 through 2021-08-31. The Phase 4 examined period from 2021-09 onward (62 observations) was excluded from all model fitting, selection, calibration and evaluation.
Treasury defines the published average rate as aggregate interest payments divided by total debt ([dataset documentation](https://fiscaldata.treasury.gov/datasets/average-interest-rates-treasury-securities/)). It is not a market yield, security price, investment return, or trading signal. `record_date` does not establish historical release time/vintage, so every result is retrospective development evidence, not a real-time forecast test.

## Methods

Target: next monthly Treasury Bills average debt-rate observation. At origin t, features use only values through t and predict t+1. Predictors are rate lags 0/1/2/3/6/12, first-difference lags 0/1/2/3/5/11, and trailing mean/sample standard deviation over 3/6/12 observations. No missing values are imputed. Ridge and Elastic Net standardization is inside a scikit-learn Pipeline and is fitted only on each expanding training fold.
Outer and inner folds predict monthly one step ahead over up to 12 months. Estimator and preprocessing are fitted at each fold's origin, then kept fixed within that fold; each new month's features use only observations known at that origin. The next fold refits with the expanded history. AR(2) is fit by least squares with an intercept and two lag coefficients, then frozen within the fold to match the ML models' refit cadence; Phase 4 re-estimated AR(2) monthly, so its scores are historical context and not a like-for-like comparison. For every outer fold, a distinct 24-month calibration interval is reserved immediately before the outer test window; model/parameter selection uses only earlier data. Within that earlier selection segment, expanding validation folds have a 72-month minimum initial history. The first outer test begins 2011-01-31; no observation at or after 2021-09 is used.
Models: persistence, 3/6/12-month moving averages, AR(2), Ridge, Elastic Net, constrained Random Forest, Gradient Boosting and HistGradientBoosting. MLP/LSTM were not implemented: the available supervised sample is only about 235 total rows and the earliest inner training folds are smaller; deep sequence models would not support meaningful comparison here.

## Model comparison

Candidate/configuration-level outer comparisons are exploratory development summaries. Because all pre-2021 history was previously examined in Phase 4, they are not an independent holdout and cannot establish prospective superiority.

| Model candidate/config | Nested inner MAE | Outer development MAE | Outer RMSE | n | Fold MAE range | Forecast SD | Mean |Δ forecast| | Selected folds | Complexity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| autoregressive:{"order":2} | 0.04207 | 0.02267 | 0.05525 | 128 | 0.00612–0.09701 | 0.78622 | 0.04646 | 11 | least-squares intercept and 2 lag coefficients; refit at each fold origin |
| elastic_net:{"alpha":0.001,"l1_ratio":0.8} | 0.04659 | 0.02525 | 0.05975 | 128 | 0.00502–0.12589 | 0.78938 | 0.04783 | 0 | 18 coefficients plus intercept; train-fold standardization |
| elastic_net:{"alpha":0.001,"l1_ratio":0.2} | 0.04558 | 0.02624 | 0.06166 | 128 | 0.00465–0.13513 | 0.78990 | 0.04888 | 0 | 18 coefficients plus intercept; train-fold standardization |
| ridge:{"alpha":0.1} | 0.04569 | 0.02641 | 0.06176 | 128 | 0.00578–0.13498 | 0.79030 | 0.04896 | 0 | 18 coefficients plus intercept; train-fold standardization |
| elastic_net:{"alpha":0.01,"l1_ratio":0.2} | 0.04865 | 0.02686 | 0.06050 | 128 | 0.00709–0.13067 | 0.78719 | 0.04823 | 0 | 18 coefficients plus intercept; train-fold standardization |
| ridge:{"alpha":1.0} | 0.04793 | 0.02751 | 0.06244 | 128 | 0.00476–0.13852 | 0.78920 | 0.04988 | 0 | 18 coefficients plus intercept; train-fold standardization |
| elastic_net:{"alpha":0.01,"l1_ratio":0.8} | 0.05117 | 0.02761 | 0.05773 | 128 | 0.01141–0.10709 | 0.78262 | 0.04486 | 0 | 18 coefficients plus intercept; train-fold standardization |
| ridge:{"alpha":10.0} | 0.08680 | 0.03837 | 0.06581 | 128 | 0.01683–0.13952 | 0.78147 | 0.05034 | 0 | 18 coefficients plus intercept; train-fold standardization |
| persistence:{} | 0.08174 | 0.04090 | 0.08385 | 128 | 0.00317–0.13667 | 0.78342 | 0.04119 | 0 | fixed rule; no learned parameters |
| elastic_net:{"alpha":0.1,"l1_ratio":0.2} | 0.09132 | 0.05289 | 0.07542 | 128 | 0.02135–0.11705 | 0.76151 | 0.04394 | 0 | 18 coefficients plus intercept; train-fold standardization |
| moving_average:{"window":3} | 0.15922 | 0.08051 | 0.15091 | 128 | 0.00514–0.28117 | 0.77987 | 0.04050 | 0 | fixed rule; no learned parameters |
| gradient_boosting:{"learning_rate":0.1,"max_depth":2,"min_samples_leaf":8,"n_estimators":50,"random_state":20261203} | 0.28079 | 0.08083 | 0.11196 | 128 | 0.01807–0.18239 | 0.77771 | 0.05534 | 0 | 50 trees, max_depth=2, min_leaf=8 |
| hist_gradient_boosting:{"early_stopping":false,"l2_regularization":1.0,"learning_rate":0.05,"max_iter":100,"max_leaf_nodes":3,"min_samples_leaf":15,"random_state":20261203} | 0.31913 | 0.08236 | 0.11083 | 128 | 0.03228–0.21271 | 0.74823 | 0.05661 | 0 | up to 100 boosting iterations; at most 3 leaves; min_leaf=15 |
| elastic_net:{"alpha":0.1,"l1_ratio":0.8} | 0.13546 | 0.08582 | 0.10704 | 128 | 0.03278–0.15863 | 0.73127 | 0.03937 | 0 | 18 coefficients plus intercept; train-fold standardization |
| random_forest:{"max_depth":3,"min_samples_leaf":8,"n_estimators":100,"random_state":20261203} | 0.43936 | 0.11762 | 0.15583 | 128 | 0.03778–0.20053 | 0.74778 | 0.04001 | 0 | 100 trees, max_depth=3, min_leaf=8 |
| moving_average:{"window":6} | 0.27341 | 0.13928 | 0.23996 | 128 | 0.00769–0.52153 | 0.77139 | 0.03983 | 0 | fixed rule; no learned parameters |
| gradient_boosting:{"learning_rate":0.1,"max_depth":1,"min_samples_leaf":8,"n_estimators":50,"random_state":20261203} | 0.36157 | 0.15228 | 0.17767 | 128 | 0.07110–0.30415 | 0.73623 | 0.05011 | 0 | 50 trees, max_depth=1, min_leaf=8 |
| hist_gradient_boosting:{"early_stopping":false,"l2_regularization":1.0,"learning_rate":0.05,"max_iter":50,"max_leaf_nodes":3,"min_samples_leaf":15,"random_state":20261203} | 0.48426 | 0.21021 | 0.24969 | 128 | 0.02347–0.47188 | 0.64400 | 0.04661 | 0 | up to 50 boosting iterations; at most 3 leaves; min_leaf=15 |
| random_forest:{"max_depth":2,"min_samples_leaf":8,"n_estimators":100,"random_state":20261203} | 0.54394 | 0.24608 | 0.30233 | 128 | 0.07139–0.45339 | 0.63955 | 0.03944 | 0 | 100 trees, max_depth=2, min_leaf=8 |
| moving_average:{"window":12} | 0.50409 | 0.24866 | 0.40145 | 128 | 0.01379–0.98212 | 0.74559 | 0.03752 | 0 | fixed rule; no learned parameters |
| gradient_boosting:{"learning_rate":0.03,"max_depth":2,"min_samples_leaf":8,"n_estimators":50,"random_state":20261203} | 0.61252 | 0.33881 | 0.38985 | 128 | 0.07684–0.65105 | 0.54552 | 0.03365 | 0 | 50 trees, max_depth=2, min_leaf=8 |
| gradient_boosting:{"learning_rate":0.03,"max_depth":1,"min_samples_leaf":8,"n_estimators":50,"random_state":20261203} | 0.89561 | 0.53974 | 0.61290 | 128 | 0.13163–1.06219 | 0.43252 | 0.02735 | 0 | 50 trees, max_depth=1, min_leaf=8 |

### Nested model-selection procedure

Nested selected-procedure outer windows: 11. Each row reports the model selected only on that fold's earlier inner validation period, then scored on its next outer window. AR(2) was repeatedly selected in this historical procedure; that does not establish stable economic regimes or usefulness for market-yield/asset-return prediction.

| Fold | Selected model | n | MAE | RMSE |
|---:|---|---:|---:|---:|
| 1 | autoregressive:{"order":2} | 12 | 0.01568 | 0.01725 |
| 2 | autoregressive:{"order":2} | 12 | 0.01154 | 0.01344 |
| 3 | autoregressive:{"order":2} | 12 | 0.01058 | 0.01253 |
| 4 | autoregressive:{"order":2} | 12 | 0.00795 | 0.00841 |
| 5 | autoregressive:{"order":2} | 12 | 0.01087 | 0.01718 |
| 6 | autoregressive:{"order":2} | 12 | 0.01374 | 0.01612 |
| 7 | autoregressive:{"order":2} | 12 | 0.02159 | 0.02761 |
| 8 | autoregressive:{"order":2} | 12 | 0.02332 | 0.02896 |
| 9 | autoregressive:{"order":2} | 12 | 0.02550 | 0.03287 |
| 10 | autoregressive:{"order":2} | 12 | 0.09701 | 0.16907 |
| 11 | autoregressive:{"order":2} | 8 | 0.00612 | 0.00769 |

### Errors by trailing rate regime

Regimes use only the preceding six observed monthly levels at each forecast origin and the existing descriptive ±0.25 percentage-point threshold. Counts are descriptive; they do not identify economic causes.

| Model | Trailing regime | n | MAE (pp) | RMSE (pp) |
|---|---|---:|---:|---:|
| autoregressive | falling | 14 | 0.09175 | 0.15830 |
| autoregressive | rising | 24 | 0.01997 | 0.02517 |
| autoregressive | stable | 90 | 0.01265 | 0.01660 |
| elastic_net | falling | 14 | 0.12358 | 0.17841 |
| elastic_net | rising | 24 | 0.02008 | 0.02430 |
| elastic_net | stable | 90 | 0.01274 | 0.01726 |

## Uncertainty calibration

Phase 4 recorded 47/62 (75.8%) coverage using a symmetric q90 of absolute validation residuals; model selection and interval calibration used the same validation window, which can make residual calibration optimistic after selection. The prior run did not preserve a pointwise test miss series in its registry metrics, so miss clustering or regime-conditional causes cannot be reconstructed from that artifact. Symmetry can also miss biased or skewed residuals. Phase 5 tests alternatives only on earlier development windows, reserving a separate past-only 24-month calibration segment for each outer fold. Its q90/asymmetric estimates remain noisy at n=24 and coverage points are serially dependent.

| Calibration method | Observed outer coverage | Mean width (pp) | Mean 90% interval score | Mean calibration bias (pp) | n |
|---|---:|---:|---:|---:|---:|
| gaussian_bias_adjusted_q90 | 0.844 (108/128) | 0.08429 | 0.25932 | -0.00750 | 128 |
| past_window_asymmetric_q90 | 0.750 (96/128) | 0.06430 | 0.25874 | -0.00750 | 128 |
| past_window_symmetric_q90 | 0.836 (107/128) | 0.08599 | 0.26319 | -0.00750 | 128 |

### Interval coverage by trailing rate regime

| Method | Regime | Coverage | n | Mean width (pp) |
|---|---|---:|---:|---:|
| gaussian_bias_adjusted_q90 | falling | 0.643 | 14 | 0.09914 |
| gaussian_bias_adjusted_q90 | rising | 0.833 | 24 | 0.07110 |
| gaussian_bias_adjusted_q90 | stable | 0.878 | 90 | 0.08550 |
| past_window_asymmetric_q90 | falling | 0.643 | 14 | 0.08506 |
| past_window_asymmetric_q90 | rising | 0.750 | 24 | 0.06179 |
| past_window_asymmetric_q90 | stable | 0.767 | 90 | 0.06174 |
| past_window_symmetric_q90 | falling | 0.643 | 14 | 0.08507 |
| past_window_symmetric_q90 | rising | 0.792 | 24 | 0.06482 |
| past_window_symmetric_q90 | stable | 0.878 | 90 | 0.09177 |

Intervals use separate past-window empirical residuals: symmetric q90 absolute errors; asymmetric 5th/95th residual offsets; and a normal-theory interval centered on mean calibration residual with ±1.645 sample SD. They are heuristic diagnostics, not split-conformal guarantees, calibrated probabilities, or distribution-free intervals. The final outer models are refit with the calibration observations, so the calibration residuals are not generated by an identical final fit. No interval method is tuned on the 2021-09 onward period.

## Champion–challenger

Reference: Phase 4 AR(2), a research benchmark only; no deployed champion exists.
ML evidence: {"ar2_inner_validation_mae_mean": 0.04207127512143027, "beats_ar2_on_inner_validation": false, "best_ml_candidate": {"family": "elastic_net", "params": {"alpha": 0.001, "l1_ratio": 0.2}}, "best_ml_inner_validation_mae_mean": 0.045580913364764115, "outer_scores_are_development_evidence": "All pre-2021 data was examined in Phase 4; none is an untouched holdout.", "reference": "Phase 4 AR(2) statistical benchmark (historically examined; research reference only)"}
Decision: no ML challenger proposed: no ML candidate beat AR(2) on inner-validation MAE. No model was automatically promoted. Promotion requires a validated experiment and explicit human approval; a prospective point-in-time evaluation is still needed.

## Failures, reproducibility and limitations

Candidate configurations attempted: 22; failures recorded: 0.
Seed: 20261203. Data SHA-256: `79a180bfb13cf8db7a61af048410153dd0dfc5a226498439f8cd9727c675b968`. Feature SHA-256: `0fe60a3df91c361b1dd2ec3165b4847aff6d1aba1fb55a7f041d33c9c0dc2959`. Versions: Python 3.12.0, NumPy 1.26.0, SciPy 1.13.1, scikit-learn 1.5.2, statsmodels 0.14.2.
All comparisons are one-series retrospective development evidence. They do not establish general predictive power, investability, yield forecasts, or trading utility.

- Treasury average debt interest rate is not a market yield, stock price, return, factor, or risk-free investment rate.
- The Phase 4 test period (2021-09 onward) was fully excluded. Earlier periods were already examined in Phase 4; nested outer scores are development evidence, not independent holdout results.
- Treasury record_date is not verified historical availability/vintage metadata; no prospective prediction claim is supported.
- Only one univariate monthly series is available. Correlated debt-category aggregates are not independent samples.
- The 24-month calibration windows yield noisy 90% tail quantiles; serial dependence and regime shifts limit coverage interpretation.
- Tree model performance is sensitive to a small sample; constrained configurations do not make the sample representative.

Research-only serialized artifact: `D:\QuantMind-AI\models\phase5\14d16bec-cf3e-46d2-8f65-88b3c9379bab\best_ml_research_model.joblib`
Artifact SHA-256: `6114fb7480ad78d50838fc15fa6caa056987445c134cf6cf3b7e8219a697aeb7`; load/prediction reproducibility check: `{'loaded_prediction_match': True, 'replay_input_sha256': '633c6444cc2e3b12884e84079db8abdbf6dc2a20447162ce2b597de15429f671', 'same_seed_refit_match': True, 'sample_predictions': 8}`.

Full JSON results: `D:\QuantMind-AI\reports\ml_experiments\14d16bec-cf3e-46d2-8f65-88b3c9379bab\experiment.json`.
Feature snapshot: `D:\QuantMind-AI\models\phase5\14d16bec-cf3e-46d2-8f65-88b3c9379bab\feature_snapshot.csv` (SHA-256 `1b1f1fc402fda767c47f202132a46eea28e509d2d4a8cbc6bc11ad9dd32c84f0`).
Replay sample: `D:\QuantMind-AI\models\phase5\14d16bec-cf3e-46d2-8f65-88b3c9379bab\artifact_replay_sample.json` (SHA-256 `633c6444cc2e3b12884e84079db8abdbf6dc2a20447162ce2b597de15429f671`).

## Independent review

- **Codex Quantitative Research Agent** — approved: Qualified methodological approval after cadence correction: AR(2) and candidate ML estimators are each fit once at the fold origin and held fixed for the fold. Nested selection chose AR(2) in all 11 outer folds; best ML inner MAE was worse. Retrospective Treasury debt-interest-rate evaluation only; no point-in-time data availability or market-return implication.
- **Codex Backtesting Agent** — approved: Qualified approval: audited date cutoff at 2021-09, 11 chronological outer folds, separate prior 24-month calibration segments, candidate selection strictly before calibration, and consistent fold-refit cadence across AR(2)/ML. The period was previously examined in Phase 4, so these scores are exploratory development evidence, not an untouched holdout or evidence of investment performance.

Registry review status: `validated`. Two distinct approvals are required for validation.
