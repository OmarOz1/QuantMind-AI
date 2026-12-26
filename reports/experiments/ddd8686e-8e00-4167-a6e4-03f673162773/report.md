# QuantMind Phase 4 Research Report

Experiment ID: `ddd8686e-8e00-4167-a6e4-03f673162773`
Dataset: Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities
Series: Treasury Bills
Observations: 310 (2001-01-31 to 2026-10-31)

## Scope and interpretation

The selected series is Treasury's monthly average interest rate on outstanding debt. It is not a market yield, a security price, or an investment return. Forecast scores are retrospective methodological comparisons because historical release timestamps and vintage availability have not been verified.

## Descriptive findings

Mean 1.9222%, median 1.2860%, sample SD 1.8481 percentage points; observed range 0.045%–6.059%. The SD describes variation in rate levels, not return volatility.

Linear time trend: 0.001835 percentage points per month; R² 0.0079; conventional regression p-value 0.1179. This full-sample trend is descriptive, not a forecast or causal effect.

### Correlation

Pearson correlations for levels and monthly changes across Treasury Bills, Notes, Bonds, and Total Marketable are in the experiment JSON/registry metrics. Level correlations can be driven by shared trends; they are not causal. These categories overlap and should not be pooled.

### Autocorrelation and stationarity

Treasury Bills level autocorrelations: `{'1': 0.9969136046665531, '2': 0.988254689433704, '3': 0.9746093876114061, '6': 0.9093110922681863, '12': 0.70798782233576}`. First-difference autocorrelations: `{'1': 0.9011788169914938, '2': 0.8190252385141954, '3': 0.7481934035972877, '6': 0.574591930146877, '12': 0.2560773465843699}`. ADF with trend on levels: `{'statistic': -2.759228777857345, 'p_value': 0.21232175792754215, 'used_lags': 1, 'nobs': 308, 'critical_values': {'1%': -3.988467444427621, '5%': -3.424841350545853, '10%': -3.135486946179137}, 'null_hypothesis': 'unit root present', 'regression': 'ct'}`. ADF with constant on monthly changes: `{'statistic': -4.195678856563578, 'p_value': 0.0006700860288604692, 'used_lags': 0, 'nobs': 308, 'critical_values': {'1%': -3.45176116018037, '5%': -2.870970093607691, '10%': -2.571794416006072}, 'null_hypothesis': 'unit root present', 'regression': 'c'}`. ADF tests a unit-root null under specified deterministic terms; it does not settle structural breaks or data-vintage questions.

## Rate regimes

Regimes use a trailing six-observation window: rising if the end-to-start change exceeds +0.25 percentage points, falling below -0.25, and stable otherwise. Labels use information through their endpoint only. Counts: `{"rising": 75, "falling": 74, "stable": 156}`. This descriptive threshold is not an economic regime truth.

## Forecasting experiment

Hypothesis: A tuned autoregressive baseline will have lower one-step-ahead MAE than persistence for Treasury Bills average debt rates.
Models: persistence; expanding historical mean; trailing 3/6/12-month means; AR(1/2/3) by expanding-origin least squares. Each forecast is one month ahead; each origin uses only observations through the previous month. A 60/20/20 chronological split was used. Validation selected parameters; test was held out from that selection. Test scores (MAE/RMSE in percentage points):

| Model | Parameter chosen on validation | Test n | MAE | RMSE |
|---|---:|---:|---:|---:|
| persistence | None | 62 | 0.12098 | 0.18528 |
| historical_mean | None | 62 | 2.43668 | 2.64061 |
| moving_average | 3 | 62 | 0.23790 | 0.36284 |
| autoregressive | 2 | 62 | 0.04192 | 0.05623 |

Validation-selected model: autoregressive. Hypothesis result: `supported_on_validation_and_test`.

Uncertainty uses the 90th percentile of absolute validation errors as a symmetric interval half-width (0.06503 percentage points); test coverage was 0.758. This empirical interval is not guaranteed under serial dependence or regime change.

## Monte Carlo scenarios

A seeded block bootstrap (seed 20261203) resampled contiguous three-month blocks of historical Treasury Bills rate changes for 5,000 12-month paths, anchored at the latest observed rate 4.014%. Final-level quantiles: `{'p05': 2.571950000000001, 'p25': 3.4477500000000014, 'p50': 3.974999999999999, 'p75': 4.43, 'p95': 5.314100000000001}`. This is a historical-change scenario distribution, not a forecast, confidence interval, or yield estimate.

## Limitations and decision

- Treasury average interest rate is an average debt cost, not a market yield, bond price, stock price, return, or factor.
- record_date is documented as a publication date, but historical release timestamps and vintages were not verified; forecasts are retrospective methodology only.
- This experiment uses a current data snapshot and cannot establish what was available to a researcher at each historical date.
- Category rates can reflect legacy coupon and debt-composition changes; category aggregates overlap and Treasury total exclusions apply.
- No causal inference, market timing, trading, risk-free discounting, or investment-performance claim is made.

Descriptive patterns and retrospective baseline forecast scores are recorded. No model is approved as a real-time predictor because historical data availability/vintages are unverified.

Full machine-readable results: `D:\QuantMind-AI\reports\experiments\ddd8686e-8e00-4167-a6e4-03f673162773\experiment.json`.
Code SHA-256: `ce5bd392b208d3850c846eaf45b8c183549c3b26a6d78af499b654a523d83733`; processed data SHA-256: `79a180bfb13cf8db7a61af048410153dd0dfc5a226498439f8cd9727c675b968`.
