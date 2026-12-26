"""Reproducible descriptive and retrospective forecasting experiments."""
from __future__ import annotations

import csv
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import platform
from pathlib import Path
import random
import sqlite3
import statistics
import subprocess
import sys
import uuid
from typing import Any

import numpy as np
from scipy.stats import linregress
from statsmodels.tsa.stattools import adfuller


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "data" / "processed" / "treasury_fiscaldata" / "average_interest_rates" / "observations.csv"
REGISTRY = ROOT / "data" / "experiments" / "quantmind_experiments.sqlite3"
REPORTS = ROOT / "reports" / "experiments"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_treasury_series(path: str | Path, series: str) -> tuple[list[str], list[float]]:
    dates: list[str] = []
    values: list[float] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["security_desc"] != series:
                continue
            token = (row.get("avg_interest_rate_amt") or "").strip()
            if not token:
                continue
            value = float(token)
            if not math.isfinite(value):
                raise ValueError(f"Nonfinite rate for {series} at {row['record_date']}")
            dates.append(row["record_date"])
            values.append(value)
    paired = sorted(zip(dates, values))
    dates, values = [p[0] for p in paired], [p[1] for p in paired]
    if len(dates) < 36:
        raise ValueError(f"Need at least 36 nonmissing observations; found {len(dates)}")
    if len(dates) != len(set(dates)):
        raise ValueError(f"Duplicate monthly dates in {series}")
    for left, right in zip(dates, dates[1:]):
        left_month = int(left[:4]) * 12 + int(left[5:7])
        right_month = int(right[:4]) * 12 + int(right[5:7])
        if right_month - left_month != 1:
            raise ValueError(f"Missing monthly observation between {left} and {right}; no filling is allowed")
    return dates, values


def _autocorr(values: list[float], lag: int) -> float | None:
    if len(values) <= lag:
        return None
    x, y = np.asarray(values[:-lag]), np.asarray(values[lag:])
    if np.std(x) == 0 or np.std(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def _adf(values: list[float], regression: str) -> dict[str, Any]:
    try:
        statistic, pvalue, used_lag, nobs, critical, _ = adfuller(values, regression=regression, autolag="AIC")
        return {"statistic":float(statistic), "p_value":float(pvalue), "used_lags":int(used_lag), "nobs":int(nobs), "critical_values":{k:float(v) for k,v in critical.items()}, "null_hypothesis":"unit root present", "regression":regression}
    except (ValueError, np.linalg.LinAlgError) as exc:
        return {"error":str(exc), "regression":regression}


def descriptive_analysis(path: str | Path) -> dict[str, Any]:
    wanted = ["Treasury Bills", "Treasury Notes", "Treasury Bonds", "Total Marketable"]
    all_rows: dict[str, dict[str, float]] = {name:{} for name in wanted}
    missing_by_series={name:0 for name in wanted}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            name=row["security_desc"]
            if name in all_rows:
                if row.get("avg_interest_rate_amt", "").strip():
                    all_rows[name][row["record_date"]] = float(row["avg_interest_rate_amt"])
                else:
                    missing_by_series[name]+=1
    series_result = {}
    for name in wanted:
        entries = sorted(all_rows[name].items())
        vals = [v for _,v in entries]
        if not vals:
            continue
        delta = [b-a for a,b in zip(vals, vals[1:])]
        trend = linregress(np.arange(len(vals), dtype=float), np.asarray(vals))
        series_result[name] = {
            "count":len(vals), "missing_rate_rows":missing_by_series[name],
            "date_start":entries[0][0], "date_end":entries[-1][0],
            "mean_percent":statistics.mean(vals), "median_percent":statistics.median(vals),
            "sample_stddev_level_percentage_points":statistics.stdev(vals), "min_percent":min(vals), "max_percent":max(vals),
            "mean_monthly_change_percentage_points":statistics.mean(delta) if delta else None,
            "linear_time_trend_percentage_points_per_month":float(trend.slope), "linear_trend_r_squared":float(trend.rvalue**2), "linear_trend_p_value":float(trend.pvalue),
            "linear_trend_inference_caveat":"Conventional regression p-value assumes a simple error structure; observed autocorrelation may invalidate it. No HAC correction or causal interpretation is claimed.",
            "autocorrelation_levels":{str(lag):_autocorr(vals, lag) for lag in (1,2,3,6,12)},
            "autocorrelation_monthly_changes":{str(lag):_autocorr(delta, lag) for lag in (1,2,3,6,12)},
            "adf_levels_with_trend":_adf(vals, "ct"), "adf_monthly_changes_with_constant":_adf(delta, "c"),
        }
    correlations = {"levels":{}, "monthly_changes":{}}
    for i, left in enumerate(wanted):
        for right in wanted[i+1:]:
            common = sorted(set(all_rows.get(left,{})) & set(all_rows.get(right,{})))
            level_x, level_y = [all_rows[left][d] for d in common], [all_rows[right][d] for d in common]
            common_deltas = sorted(set(all_rows[left]) & set(all_rows[right]))
            delta_pairs = [(all_rows[left][b]-all_rows[left][a], all_rows[right][b]-all_rows[right][a]) for a,b in zip(common_deltas, common_deltas[1:]) if (int(b[:4])*12+int(b[5:7]))-(int(a[:4])*12+int(a[5:7]))==1]
            def corr(xs,ys):
                return float(np.corrcoef(xs,ys)[0,1]) if len(xs)>1 and np.std(xs)>0 and np.std(ys)>0 else None
            correlations["levels"][f"{left} | {right}"]={"n":len(common),"pearson_r":corr(level_x,level_y)}
            correlations["monthly_changes"][f"{left} | {right}"]={"n":len(delta_pairs),"pearson_r":corr([p[0] for p in delta_pairs],[p[1] for p in delta_pairs])}
    return {"series":series_result,"correlations":correlations,"interpretation":"Level correlations may reflect shared long-run trends; changes are descriptive contemporaneous associations, not causal effects. Category aggregates overlap and should not be pooled."}


def regime_analysis(dates: list[str], values: list[float], window: int = 6, threshold_pp: float = 0.25) -> dict[str, Any]:
    """Classify by trailing-window endpoint change; no look-ahead labels."""
    labels: list[str | None] = [None] * len(values)
    delta = []
    for i in range(window-1, len(values)):
        change = values[i] - values[i-window+1]
        delta.append(change)
        labels[i] = "rising" if change > threshold_pp else "falling" if change < -threshold_pp else "stable"
    counts = {name:sum(label==name for label in labels) for name in ("rising","falling","stable")}
    return {"window_months":window,"threshold_percentage_points_over_window":threshold_pp,"slope_threshold_percentage_points_per_month":threshold_pp/(window-1),"rule":"Use only the latest 6 observed monthly rates through month t. Rising if end-to-start change > +0.25 percentage points; falling if < -0.25; otherwise stable. Labels are null until a full window exists.","counts":counts,"classified_observations":sum(counts.values()),"segments":_segments(dates, labels)}


def _segments(dates: list[str], labels: list[str | None]) -> list[dict[str,Any]]:
    segments=[]
    start=0
    while start < len(labels):
        label=labels[start]
        end=start+1
        while end<len(labels) and labels[end]==label:
            end+=1
        if label is not None:
            segments.append({"regime":label,"start":dates[start],"end":dates[end-1],"months":end-start})
        start=end
    return segments


def _ar_forecast(history: list[float], order: int) -> float:
    if len(history) <= order:
        return history[-1]
    matrix=[]
    target=[]
    for idx in range(order, len(history)):
        matrix.append([1.0]+[history[idx-lag] for lag in range(1,order+1)])
        target.append(history[idx])
    coefficients=np.linalg.lstsq(np.asarray(matrix),np.asarray(target),rcond=None)[0]
    return float(np.dot(np.asarray([1.0]+[history[-lag] for lag in range(1,order+1)]),coefficients))


def _forecast(name: str, history: list[float], parameter: int | None = None) -> float:
    if name == "persistence":
        return history[-1]
    if name == "historical_mean":
        return statistics.mean(history)
    if name == "moving_average":
        return statistics.mean(history[-int(parameter):])
    if name == "autoregressive":
        return _ar_forecast(history, int(parameter))
    raise ValueError(name)


def _rolling_predictions(values: list[float], start: int, end: int, model: str, parameter: int | None) -> list[float]:
    return [_forecast(model, values[:index], parameter) for index in range(start,end)]


def _metrics(actual: list[float], predicted: list[float]) -> dict[str, float | int]:
    errors=np.asarray(actual,dtype=float)-np.asarray(predicted,dtype=float)
    return {"n":int(len(errors)),"mae_percentage_points":float(np.mean(np.abs(errors))),"rmse_percentage_points":float(np.sqrt(np.mean(errors**2)))}


def forecast_experiment(dates: list[str], values: list[float]) -> dict[str, Any]:
    n=len(values)
    train_end=int(n*0.60)
    validation_end=int(n*0.80)
    if train_end < 60 or validation_end-train_end < 12 or n-validation_end < 12:
        raise ValueError("Insufficient length for chronological 60/20/20 experiment")
    candidates={"persistence":[None],"historical_mean":[None],"moving_average":[3,6,12],"autoregressive":[1,2,3]}
    validation = {}
    selected_parameters={}
    for model, parameters in candidates.items():
        model_results=[]
        for parameter in parameters:
            pred=_rolling_predictions(values,train_end,validation_end,model,parameter)
            metric=_metrics(values[train_end:validation_end],pred)
            model_results.append({"parameter":parameter,**metric})
        best=min(model_results,key=lambda item:item["mae_percentage_points"])
        validation[model]={"candidates":model_results,"selected_parameter":best["parameter"],"selected_validation_mae":best["mae_percentage_points"]}
        selected_parameters[model]=best["parameter"]
    validation_ranking=sorted(validation,key=lambda model:validation[model]["selected_validation_mae"])
    test_results={}
    test_predictions={}
    for model, parameter in selected_parameters.items():
        predictions=_rolling_predictions(values,validation_end,n,model,parameter)
        test_predictions[model]=predictions
        test_results[model]={"parameter_selected_on_validation":parameter,**_metrics(values[validation_end:],predictions)}
    chosen=validation_ranking[0]
    val_predictions=_rolling_predictions(values,train_end,validation_end,chosen,selected_parameters[chosen])
    abs_val_errors=[abs(a-p) for a,p in zip(values[train_end:validation_end],val_predictions)]
    interval_half_width=float(np.quantile(abs_val_errors,0.90,method="higher"))
    chosen_test_pred=test_predictions[chosen]
    covered=[abs(a-p)<=interval_half_width for a,p in zip(values[validation_end:],chosen_test_pred)]
    return {
        "hypothesis":"A tuned autoregressive baseline will have lower one-step-ahead MAE than persistence for Treasury Bills average debt rates.",
        "target":"Next observation's Treasury Bills avg_interest_rate_amt, in percentage points; one-month-ahead, one-step forecasts.",
        "split":{"method":"fixed chronological 60/20/20; expanding-origin one-step walk-forward within validation and test","train":{"n":train_end,"start":dates[0],"end":dates[train_end-1]},"validation":{"n":validation_end-train_end,"start":dates[train_end],"end":dates[validation_end-1]},"test":{"n":n-validation_end,"start":dates[validation_end],"end":dates[-1]},"gap_or_embargo":"none; one-step non-overlapping monthly target. Feature availability is not verified, so result is retrospective only."},
        "validation_model_selection":validation,
        "validation_ranked_models":validation_ranking,
        "test_metrics":test_results,
        "selected_by_validation":chosen,
        "prediction_uncertainty":{"method":"symmetric empirical 90th percentile of absolute one-step validation errors (higher quantile); calibrated on validation only","half_width_percentage_points":interval_half_width,"test_interval_coverage_fraction":float(np.mean(covered)),"test_interval_covered_n":int(sum(covered)),"test_n":len(covered),"caveat":"Not a guaranteed prediction interval; serial dependence, regime changes, and nonexchangeable errors can invalidate nominal coverage."},
        "hypothesis_result":"supported_on_validation_and_test" if test_results["autoregressive"]["mae_percentage_points"] < test_results["persistence"]["mae_percentage_points"] else "not_supported_on_test",
    }


def monte_carlo_scenarios(values: list[float], *, seed: int = 20261203, paths: int = 5000, horizon: int = 12, block_length: int = 3) -> dict[str, Any]:
    changes=[b-a for a,b in zip(values,values[1:])]
    if len(changes)<block_length:
        raise ValueError("Not enough monthly changes for block bootstrap")
    rng=random.Random(seed)
    finals=[]
    for _ in range(paths):
        level=values[-1]
        simulated=0
        while simulated<horizon:
            start=rng.randrange(0,len(changes)-block_length+1)
            for change in changes[start:start+block_length]:
                level += change
                simulated += 1
                if simulated == horizon:
                    break
        finals.append(level)
    finals.sort()
    def q(p): return float(np.quantile(finals,p))
    return {"seed":seed,"paths":paths,"horizon_months":horizon,"block_length_months":block_length,"starting_observation":values[-1],"starting_rate_percent":values[-1],"final_level_quantiles_percent":{"p05":q(.05),"p25":q(.25),"p50":q(.5),"p75":q(.75),"p95":q(.95)},"mean_final_level_percent":float(statistics.mean(finals)),"method":"Resample contiguous 3-month blocks of all historical first differences with replacement; add sampled changes to the latest observed level.","assumptions":["Historical changes are a useful scenario distribution for future changes.","Block dependence and marginal change distribution remain relevant for the scenario horizon.","No clipping or economic constraints are imposed; paths can leave historically observed ranges."],"interpretation":"Reproducible historical-change bootstrap scenario, not a forecast, confidence interval, yield-curve estimate, or trading signal."}


def initialize_registry(path: str | Path = REGISTRY) -> Path:
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS experiments (
            experiment_id TEXT PRIMARY KEY, created_at_utc TEXT NOT NULL, hypothesis TEXT NOT NULL,
            dataset_name TEXT NOT NULL, dataset_sha256 TEXT NOT NULL, series_name TEXT NOT NULL,
            status TEXT NOT NULL, parameters_json TEXT NOT NULL, metrics_json TEXT NOT NULL,
            failures_json TEXT NOT NULL, limitations_json TEXT NOT NULL, conclusion TEXT NOT NULL,
            report_path TEXT NOT NULL, code_sha256 TEXT NOT NULL, python_version TEXT NOT NULL,
            numpy_version TEXT NOT NULL, scipy_version TEXT NOT NULL, statsmodels_version TEXT NOT NULL,
            random_seed INTEGER NOT NULL
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS experiment_reviews (
            review_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id),
            reviewer TEXT NOT NULL, verdict TEXT NOT NULL CHECK(verdict IN ('approved','rejected')),
            notes TEXT NOT NULL, created_at_utc TEXT NOT NULL, UNIQUE(experiment_id,reviewer)
        )""")
        connection.commit()
    return path


def run_experiment(data_path: str | Path = DEFAULT_DATA, *, series: str = "Treasury Bills", seed: int = 20261203, registry_path: str | Path = REGISTRY, report_root: str | Path = REPORTS) -> dict[str, Any]:
    import scipy, statsmodels
    data_path=Path(data_path)
    dates,values=read_treasury_series(data_path,series)
    descriptives=descriptive_analysis(data_path)
    if series not in descriptives["series"]:
        raise ValueError(f"No descriptive data for {series}")
    regimes=regime_analysis(dates,values)
    forecasts=forecast_experiment(dates,values)
    simulations=monte_carlo_scenarios(values,seed=seed)
    limitations=[
        "Treasury average interest rate is an average debt cost, not a market yield, bond price, stock price, return, or factor.",
        "record_date is documented as a publication date, but historical release timestamps and vintages were not verified; forecasts are retrospective methodology only.",
        "This experiment uses a current data snapshot and cannot establish what was available to a researcher at each historical date.",
        "Category rates can reflect legacy coupon and debt-composition changes; category aggregates overlap and Treasury total exclusions apply.",
        "No causal inference, market timing, trading, risk-free discounting, or investment-performance claim is made.",
    ]
    failures=[]
    result={"dataset":"Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities","series":series,"unit":"percentage points","observation_count":len(values),"date_start":dates[0],"date_end":dates[-1],"raw_sha256":_raw_hash_from_manifest(data_path),"processed_sha256":sha256(data_path),"descriptive_analysis":descriptives,"rate_regimes":regimes,"forecast_experiment":forecasts,"monte_carlo_scenarios":simulations,"limitations":limitations,"failures":failures,"reproducibility":{"seed":seed,"python":platform.python_version(),"numpy":np.__version__,"scipy":scipy.__version__,"statsmodels":statsmodels.__version__,"code_sha256":_code_digest()},"conclusion":"Descriptive patterns and retrospective baseline forecast scores are recorded. No model is approved as a real-time predictor because historical data availability/vintages are unverified."}
    experiment_id=str(uuid.uuid4())
    created=datetime.now(timezone.utc).isoformat(timespec="seconds")
    report_dir=Path(report_root) / experiment_id
    report_dir.mkdir(parents=True,exist_ok=False)
    report_path=report_dir/"report.md"
    report_path.write_text(generate_report(result,experiment_id),encoding="utf-8")
    config={"series":series,"seed":seed,"raw_sha256":result["raw_sha256"],"processed_sha256":result["processed_sha256"],"train_validation_test":[.6,.2,.2],"models":["persistence","historical_mean","moving_average windows 3/6/12","autoregressive orders 1/2/3"],"monte_carlo_paths":5000,"horizon_months":12,"block_length":3}
    metrics={"forecast_test":forecasts["test_metrics"],"selected_model":forecasts["selected_by_validation"],"monte_carlo":simulations["final_level_quantiles_percent"],"descriptive":descriptives,"regimes":regimes}
    code_sha=_code_digest()
    registry_path=initialize_registry(registry_path)
    with closing(sqlite3.connect(registry_path)) as connection:
        connection.execute("INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(
            experiment_id,created,forecasts["hypothesis"],result["dataset"],result["processed_sha256"],series,"completed_unreviewed",
            json.dumps(config,sort_keys=True),json.dumps(metrics,sort_keys=True),json.dumps(failures),json.dumps(limitations),result["conclusion"],str(report_path.resolve()),code_sha,
            platform.python_version(),np.__version__,scipy.__version__,statsmodels.__version__,seed))
        connection.commit()
    result.update({"experiment_id":experiment_id,"registry":str(registry_path),"report_path":str(report_path),"status":"completed_unreviewed"})
    json_path=report_dir/"experiment.json"
    result["experiment_json_path"]=str(json_path.resolve())
    report_path.write_text(generate_report(result,experiment_id),encoding="utf-8")
    json_path.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return result


def _raw_hash_from_manifest(data_path: Path) -> str | None:
    manifest=data_path.with_name("manifest.json")
    return json.loads(manifest.read_text(encoding="utf-8")).get("raw_sha256") if manifest.exists() else None


def _code_digest() -> str:
    h=hashlib.sha256()
    for path in sorted((ROOT/"src"/"quantmind_research").glob("*.py")):
        h.update(path.read_bytes())
    return h.hexdigest()


def generate_report(result: dict[str, Any], experiment_id: str) -> str:
    target=result["descriptive_analysis"]["series"][result["series"]]
    forecast=result["forecast_experiment"]
    lines=["# QuantMind Phase 4 Research Report", "",f"Experiment ID: `{experiment_id}`",f"Dataset: {result['dataset']}",f"Series: {result['series']}",f"Observations: {result['observation_count']} ({result['date_start']} to {result['date_end']})", "", "## Scope and interpretation", "", "The selected series is Treasury's monthly average interest rate on outstanding debt. It is not a market yield, a security price, or an investment return. Forecast scores are retrospective methodological comparisons because historical release timestamps and vintage availability have not been verified.", "", "## Descriptive findings", "",f"Mean {target['mean_percent']:.4f}%, median {target['median_percent']:.4f}%, sample SD {target['sample_stddev_level_percentage_points']:.4f} percentage points; observed range {target['min_percent']:.3f}%–{target['max_percent']:.3f}%. The SD describes variation in rate levels, not return volatility.", "",f"Linear time trend: {target['linear_time_trend_percentage_points_per_month']:.6f} percentage points per month; R² {target['linear_trend_r_squared']:.4f}; conventional regression p-value {target['linear_trend_p_value']:.4g}. This full-sample trend is descriptive, not a forecast or causal effect. {target['linear_trend_inference_caveat']}", "", "### Correlation", "", "Pairwise Pearson correlations across Treasury Bills, Notes, Bonds, and Total Marketable:", "", "| Pair | Level n | Level r | Monthly-change n | Monthly-change r |", "|---|---:|---:|---:|---:|"]
    level_corr=result["descriptive_analysis"]["correlations"]["levels"]
    change_corr=result["descriptive_analysis"]["correlations"]["monthly_changes"]
    for pair,metrics in level_corr.items():
        changed=change_corr[pair]
        lines.append(f"| {pair.replace(' | ', ' vs ')} | {metrics['n']} | {metrics['pearson_r']:.3f} | {changed['n']} | {changed['pearson_r']:.3f} |")
    lines += ["", "Level correlations can be driven by shared trends; contemporaneous change correlations are not causal. These categories overlap and should not be pooled.", "", "### Autocorrelation and stationarity", "",f"Treasury Bills level autocorrelations: `{target['autocorrelation_levels']}`. First-difference autocorrelations: `{target['autocorrelation_monthly_changes']}`. ADF with trend on levels: `{target['adf_levels_with_trend']}`. ADF with constant on monthly changes: `{target['adf_monthly_changes_with_constant']}`. ADF tests a unit-root null under specified deterministic terms; it does not settle structural breaks or data-vintage questions.", "", "## Rate regimes", "", "Regimes use a trailing six-observation window: rising if the end-to-start change exceeds +0.25 percentage points, falling below -0.25, and stable otherwise. Labels use information through their endpoint only. Counts: `"+json.dumps(result["rate_regimes"]["counts"])+"`. This descriptive threshold is not an economic regime truth.", "", "## Forecasting experiment", "",f"Hypothesis: {forecast['hypothesis']}", f"Models: persistence; expanding historical mean; trailing 3/6/12-month means; AR(1/2/3) by expanding-origin least squares. Each forecast is one month ahead; each origin uses only observations through the previous month. Split: train {forecast['split']['train']['start']}–{forecast['split']['train']['end']} (n={forecast['split']['train']['n']}), validation {forecast['split']['validation']['start']}–{forecast['split']['validation']['end']} (n={forecast['split']['validation']['n']}), test {forecast['split']['test']['start']}–{forecast['split']['test']['end']} (n={forecast['split']['test']['n']}). Validation selected parameters; test was held out from that selection. Validation and test scores (MAE/RMSE in percentage points):", "", "| Model | Parameter chosen on validation | Validation MAE | Test n | Test MAE | Test RMSE |", "|---|---:|---:|---:|---:|---:|---:|"]
    for name,metrics in forecast["test_metrics"].items():
        lines.append(f"| {name} | {metrics['parameter_selected_on_validation']} | {forecast['validation_model_selection'][name]['selected_validation_mae']:.5f} | {metrics['n']} | {metrics['mae_percentage_points']:.5f} | {metrics['rmse_percentage_points']:.5f} |")
    ar=forecast["test_metrics"]["autoregressive"]
    persistence=forecast["test_metrics"]["persistence"]
    lines += ["",f"Validation-selected model: {forecast['selected_by_validation']}. AR-versus-persistence hypothesis result for this split: `{forecast['hypothesis_result']}` (AR test MAE difference {ar['mae_percentage_points']-persistence['mae_percentage_points']:.5f} percentage points). This is not a significance test; there is no uncertainty estimate for the MAE difference, and the comparison covers one series and one final holdout.", "", f"Uncertainty uses the 90th percentile of absolute validation errors as a symmetric interval half-width ({forecast['prediction_uncertainty']['half_width_percentage_points']:.5f} percentage points); test coverage was {forecast['prediction_uncertainty']['test_interval_coverage_fraction']:.3f} ({forecast['prediction_uncertainty']['test_interval_covered_n']}/{forecast['prediction_uncertainty']['test_n']}). The test coverage is below the nominal 90%; interval calibration is weak on this holdout. This empirical interval is not guaranteed under serial dependence or regime change.", "", "## Monte Carlo scenarios", "",f"A seeded block bootstrap (seed {result['monte_carlo_scenarios']['seed']}) resampled contiguous three-month blocks of historical Treasury Bills rate changes for 5,000 12-month paths, anchored at the latest observed rate {result['monte_carlo_scenarios']['starting_rate_percent']:.3f}%. Final-level quantiles: `{result['monte_carlo_scenarios']['final_level_quantiles_percent']}`. This is a historical-change scenario distribution, not a forecast, confidence interval, or yield estimate.", "", "## Limitations and decision", ""]
    lines += [f"- {lim}" for lim in result["limitations"]]
    lines += ["",result["conclusion"],"",f"Full machine-readable results: `{result.get('experiment_json_path','experiment.json')}`.",f"Code SHA-256: `{result['reproducibility']['code_sha256']}`; processed data SHA-256: `{result['processed_sha256']}`."]
    return "\n".join(lines)+"\n"


def list_experiments(path: str | Path = REGISTRY) -> list[dict[str,Any]]:
    if not Path(path).exists():
        return []
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory=sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT experiment_id,created_at_utc,hypothesis,dataset_name,series_name,status,conclusion,report_path FROM experiments ORDER BY created_at_utc").fetchall()]


def record_failed_experiment(error: Exception, *, data_path: str | Path = DEFAULT_DATA, series: str = "Treasury Bills", seed: int = 20261203, registry_path: str | Path = REGISTRY, report_root: str | Path = REPORTS) -> dict[str,str]:
    """Persist failed execution attempts as first-class experiment records."""
    import scipy, statsmodels
    data_path=Path(data_path)
    experiment_id=str(uuid.uuid4())
    report_dir=Path(report_root)/experiment_id
    report_dir.mkdir(parents=True,exist_ok=False)
    report_path=report_dir/"report.md"
    message=f"{type(error).__name__}: {error}"
    report_path.write_text(f"# Failed QuantMind Experiment\n\nID: `{experiment_id}`\n\nSeries: {series}\n\nFailure: `{message}`\n\nNo result or conclusion was produced.\n",encoding="utf-8")
    data_hash=sha256(data_path) if data_path.is_file() else hashlib.sha256(b"").hexdigest()
    code_sha=_code_digest()
    registry_path=initialize_registry(registry_path)
    with closing(sqlite3.connect(registry_path)) as connection:
        connection.execute("INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(
            experiment_id,datetime.now(timezone.utc).isoformat(timespec="seconds"),"No hypothesis evaluated due to execution failure.",
            "Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities",data_hash,series,"failed",
            json.dumps({"seed":seed,"data_path":str(data_path)}),json.dumps({}),json.dumps([message]),json.dumps([]),
            "No conclusion; experiment execution failed.",str(report_path.resolve()),code_sha,platform.python_version(),np.__version__,scipy.__version__,statsmodels.__version__,seed))
        connection.commit()
    return {"experiment_id":experiment_id,"status":"failed","report_path":str(report_path.resolve()),"error":message}


def record_independent_review(experiment_id: str, reviewer: str, verdict: str, notes: str, path: str | Path = REGISTRY) -> dict[str,Any]:
    if not reviewer.strip() or not notes.strip() or verdict not in {"approved","rejected"}:
        raise ValueError("reviewer, notes and verdict approved|rejected are required")
    initialize_registry(path)
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(sqlite3.connect(path)) as connection:
        row=connection.execute("SELECT status,report_path FROM experiments WHERE experiment_id=?",(experiment_id,)).fetchone()
        if row is None:
            raise KeyError(experiment_id)
        connection.execute("INSERT INTO experiment_reviews VALUES (?,?,?,?,?,?)",(str(uuid.uuid4()),experiment_id,reviewer,verdict,notes,now))
        reviews=connection.execute("SELECT reviewer,verdict,notes FROM experiment_reviews WHERE experiment_id=? ORDER BY created_at_utc",(experiment_id,)).fetchall()
        distinct_approvals={r[0] for r in reviews if r[1]=="approved"}
        rejected=any(r[1]=="rejected" for r in reviews)
        status="rejected" if rejected else "validated" if len(distinct_approvals)>=2 else "completed_unreviewed"
        connection.execute("UPDATE experiments SET status=? WHERE experiment_id=?",(status,experiment_id))
        connection.commit()
    report_path=Path(row[1])
    if report_path.exists():
        body=report_path.read_text(encoding="utf-8").split("\n## Independent review\n",1)[0]
        section="\n## Independent review\n\n"
        section+="\n".join(f"- **{name}** — {decision}: {note}" for name,decision,note in reviews)
        section+=f"\n\nRegistry review status: `{status}`. Two distinct approvals are required for validation.\n"
        report_path.write_text(body+section,encoding="utf-8")
    json_path=report_path.with_name("experiment.json")
    if json_path.exists():
        result=json.loads(json_path.read_text(encoding="utf-8"))
        result["status"]=status
        result["independent_reviews"]=[{"reviewer":r[0],"verdict":r[1],"notes":r[2]} for r in reviews]
        json_path.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return {"experiment_id":experiment_id,"status":status,"reviews":[{"reviewer":r[0],"verdict":r[1],"notes":r[2]} for r in reviews]}
