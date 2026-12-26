# QuantMind Phase 4 Research Report

Experiment ID: `03b1140c-86f5-4ef5-b1dc-32368b8fd51a`
Dataset: Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities
Series: Treasury Bills
Observations: 310 (2001-01-31 to 2026-10-31)

## Scope and interpretation

The selected series is Treasury's monthly average interest rate on outstanding debt. It is not a market yield, a security price, or an investment return. Forecast scores are retrospective methodological comparisons because historical release timestamps and vintage availability have not been verified.

## Descriptive findings

Mean 1.9222%, median 1.2860%, sample SD 1.8481 percentage points; observed range 0.045%–6.059%. The SD describes variation in rate levels, not return volatility.

Linear time trend: 0.001835 percentage points per month; R² 0.0079; conventional regression p-value 0.1179. This full-sample trend is descriptive, not a forecast or causal effect. Conventional regression p-value assumes a simple error structure; observed autocorrelation may invalidate it. No HAC correction or causal interpretation is claimed.

### Correlation

Pairwise Pearson correlations across Treasury Bills, Notes, Bonds, and Total Marketable:

| Pair | Level n | Level r | Monthly-change n | Monthly-change r |
|---|---:|---:|---:|---:|
| Treasury Bills vs Total Marketable | 308 | 0.670 | 305 | 0.806 |
| Treasury Bills vs Treasury Bonds | 310 | 0.041 | 309 | 0.108 |
| Treasury Bills vs Treasury Notes | 310 | 0.480 | 309 | 0.421 |
| Treasury Bonds vs Total Marketable | 308 | 0.719 | 305 | 0.281 |
| Treasury Notes vs Total Marketable | 308 | 0.961 | 305 | 0.720 |
| Treasury Notes vs Treasury Bonds | 310 | 0.802 | 309 | 0.321 |

Level correlations can be driven by shared trends; contemporaneous change correlations are not causal. These categories overlap and should not be pooled.

### Autocorrelation and stationarity

Treasury Bills level autocorrelations: `{'1': 0.9969136046665531, '12': 0.70798782233576, '2': 0.988254689433704, '3': 0.9746093876114061, '6': 0.9093110922681863}`. First-difference autocorrelations: `{'1': 0.9011788169914938, '12': 0.2560773465843699, '2': 0.8190252385141954, '3': 0.7481934035972877, '6': 0.574591930146877}`. ADF with trend on levels: `{'critical_values': {'1%': -3.988467444427621, '10%': -3.135486946179137, '5%': -3.424841350545853}, 'nobs': 308, 'null_hypothesis': 'unit root present', 'p_value': 0.21232175792754215, 'regression': 'ct', 'statistic': -2.759228777857345, 'used_lags': 1}`. ADF with constant on monthly changes: `{'critical_values': {'1%': -3.45176116018037, '10%': -2.571794416006072, '5%': -2.870970093607691}, 'nobs': 308, 'null_hypothesis': 'unit root present', 'p_value': 0.0006700860288604692, 'regression': 'c', 'statistic': -4.195678856563578, 'used_lags': 0}`. ADF tests a unit-root null under specified deterministic terms; it does not settle structural breaks or data-vintage questions.

## Rate regimes

Regimes use a trailing six-observation window: rising if the end-to-start change exceeds +0.25 percentage points, falling below -0.25, and stable otherwise. Labels use information through their endpoint only. Counts: `{"falling": 74, "rising": 75, "stable": 156}`. This descriptive threshold is not an economic regime truth.

## Forecasting experiment

Hypothesis: A tuned autoregressive baseline will have lower one-step-ahead MAE than persistence for Treasury Bills average debt rates.
Models: persistence; expanding historical mean; trailing 3/6/12-month means; AR(1/2/3) by expanding-origin least squares. Each forecast is one month ahead; each origin uses only observations through the previous month. Split: train 2001-01-31–2016-06-30 (n=186), validation 2016-07-31–2021-08-31 (n=62), test 2021-09-30–2026-10-31 (n=62). Validation selected parameters; test was held out from that selection. Validation and test scores (MAE/RMSE in percentage points):

| Model | Parameter chosen on validation | Validation MAE | Test n | Test MAE | Test RMSE |
|---|---:|---:|---:|---:|---:|---:|
| autoregressive | 2 | 0.03473 | 62 | 0.04192 | 0.05623 |
| historical_mean | None | 0.82904 | 62 | 2.43668 | 2.64061 |
| moving_average | 3 | 0.14635 | 62 | 0.23790 | 0.36284 |
| persistence | None | 0.07353 | 62 | 0.12098 | 0.18528 |

Validation-selected model: autoregressive. AR-versus-persistence hypothesis result for this split: `supported_on_validation_and_test` (AR test MAE difference -0.07907 percentage points). This is not a significance test; there is no uncertainty estimate for the MAE difference, and the comparison covers one series and one final holdout.

Uncertainty uses the 90th percentile of absolute validation errors as a symmetric interval half-width (0.06503 percentage points); test coverage was 0.758 (47/62). The test coverage is below the nominal 90%; interval calibration is weak on this holdout. This empirical interval is not guaranteed under serial dependence or regime change.

## Monte Carlo scenarios

A seeded block bootstrap (seed 20261203) resampled contiguous three-month blocks of historical Treasury Bills rate changes for 5,000 12-month paths, anchored at the latest observed rate 4.014%. Final-level quantiles: `{'p05': 2.571950000000001, 'p25': 3.4477500000000014, 'p50': 3.974999999999999, 'p75': 4.43, 'p95': 5.314100000000001}`. This is a historical-change scenario distribution, not a forecast, confidence interval, or yield estimate.

## Limitations and decision

- Treasury average interest rate is an average debt cost, not a market yield, bond price, stock price, return, or factor.
- record_date is documented as a publication date, but historical release timestamps and vintages were not verified; forecasts are retrospective methodology only.
- This experiment uses a current data snapshot and cannot establish what was available to a researcher at each historical date.
- Category rates can reflect legacy coupon and debt-composition changes; category aggregates overlap and Treasury total exclusions apply.
- No causal inference, market timing, trading, risk-free discounting, or investment-performance claim is made.

Descriptive patterns and retrospective baseline forecast scores are recorded. No model is approved as a real-time predictor because historical data availability/vintages are unverified.

Full machine-readable results: `D:\QuantMind-AI\reports\experiments\03b1140c-86f5-4ef5-b1dc-32368b8fd51a\experiment.json`.
Code SHA-256: `be8cae3734a9f11271b28ee697e2c91afe068a27eab1ee08108c30763c91b447`; processed data SHA-256: `79a180bfb13cf8db7a61af048410153dd0dfc5a226498439f8cd9727c675b968`.

## Independent review

- **Codex Validation Agent** — approved: Independent review found no direct look-ahead or test tuning. AR(2) lower MAE than persistence on validation and test; conclusion remains one-series, one-split retrospective evidence only. Empirical 90% interval covered 47/62 (75.8%), below nominal, and no uncertainty estimate exists for MAE difference. Treasury point-in-time availability remains unverified.
- **Codex Backtesting Agent** — approved: Independent audit confirms chronological 186/62/62 splits and expanding-origin predictions use only prior observations; AR order selected on validation only. AR(2) MAE 0.03473 validation and 0.04192 test vs persistence 0.07353 and 0.12098. Support applies to this descriptive split only, not significance or general predictability; vintage availability unverified.

Registry review status: `validated`. Two distinct approvals are required for validation.

## Monte Carlo risk review (advisory)

Codex Risk Management reviewed the scenario assumptions; this was advisory and is not counted as a registry approval. Resampling pooled historical changes assumes they remain relevant across rate regimes. Three-month blocks retain only short local dependence; regime changes, structural breaks, parameter uncertainty, and economic bounds are not modeled. The scenario quantiles are not calibrated probabilities, tail-risk bounds, VaR, or rate forecasts. The input series remains a Treasury average debt financing rate, not a market yield or investment return.
