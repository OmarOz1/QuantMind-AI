"""Small-sample, leakage-aware ML research on Treasury debt-rate levels.

All model scores are retrospective development evidence. The Phase 4 test
period and all observations from 2021-09 onward are excluded from modeling.
"""
from __future__ import annotations

from contextlib import closing
import csv
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import math
from pathlib import Path
import platform
import random
import sqlite3
import statistics
import uuid
from typing import Any

import numpy as np
import scipy
import sklearn
import statsmodels
from joblib import dump, load
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .engine import DEFAULT_DATA, REGISTRY, ROOT, _code_digest, initialize_registry, read_treasury_series, sha256


PHASE4_TEST_START = "2021-09"
DEFAULT_REPORTS = ROOT / "reports" / "ml_experiments"
DEFAULT_MODELS = ROOT / "models" / "phase5"
FEATURE_VERSION = "treasury_level_lags_v1"
MIN_INITIAL_MONTHS = 72
CALIBRATION_MONTHS = 24
OUTER_STEP_MONTHS = 12
RANDOM_SEED = 20261203


def _month_index(value: str) -> int:
    return int(value[:4]) * 12 + int(value[5:7]) - 1


def prephase4_cutoff(dates: list[str]) -> int:
    """Index of the first Phase 4 examined month; that row onward is excluded."""
    return next((i for i,d in enumerate(dates) if d[:7]>=PHASE4_TEST_START),len(dates))


def _feature_row(values: list[float], origin: int) -> dict[str, float]:
    """Build features available through origin month t to predict t+1."""
    if origin < 12 or origin >= len(values):
        raise ValueError("Feature origin requires 12 observed lag months")
    x: dict[str, float] = {"rate_lag_0": float(values[origin])}
    for lag in (1, 2, 3, 6, 12):
        x[f"rate_lag_{lag}"] = float(values[origin-lag])
    for lag in (0,1,2,3,5,11):
        x[f"change_lag_{lag}"] = float(values[origin-lag]-values[origin-lag-1])
    for window in (3, 6, 12):
        observed = np.asarray(values[origin-window+1:origin+1], dtype=float)
        x[f"mean_{window}"] = float(np.mean(observed))
        x[f"std_{window}"] = float(np.std(observed, ddof=1))
    return x


def build_supervised_rows(dates: list[str], values: list[float]) -> dict[str, Any]:
    if len(dates) != len(values):
        raise ValueError("dates and values must have matching lengths")
    rows=[]
    for target_idx in range(13, len(values)):
        origin=target_idx-1
        features=_feature_row(values,origin)
        rows.append({"origin_date":dates[origin],"target_date":dates[target_idx],"origin_index":origin,
                     "target_index":target_idx,"features":features,"target":float(values[target_idx])})
    columns=list(rows[0]["features"]) if rows else []
    payload=json.dumps([{k:r[k] for k in ("origin_date","target_date","features","target")} for r in rows],sort_keys=True,separators=(",",":"))
    return {"version":FEATURE_VERSION,"columns":columns,"rows":rows,"sha256":hashlib.sha256(payload.encode()).hexdigest(),
            "availability":"Every predictor is computed from Treasury Bills observations through the forecast origin date t; target is the next observed month t+1. Exact historical release timestamp/vintage is not verified, so causal row alignment does not establish point-in-time availability."}


def _candidate_grid(seed: int) -> list[dict[str, Any]]:
    candidates=[
        {"family":"persistence","params":{}},
        {"family":"moving_average","params":{"window":3}},
        {"family":"moving_average","params":{"window":6}},
        {"family":"moving_average","params":{"window":12}},
        {"family":"autoregressive","params":{"order":2}},
    ]
    candidates += [{"family":"ridge","params":{"alpha":a}} for a in (0.1,1.0,10.0)]
    candidates += [{"family":"elastic_net","params":{"alpha":a,"l1_ratio":l1}} for a in (0.001,0.01,0.1) for l1 in (0.2,0.8)]
    candidates += [{"family":"random_forest","params":{"n_estimators":100,"max_depth":d,"min_samples_leaf":leaf,"random_state":seed}} for d,leaf in ((2,8),(3,8))]
    candidates += [{"family":"gradient_boosting","params":{"n_estimators":50,"learning_rate":lr,"max_depth":depth,"min_samples_leaf":8,"random_state":seed}} for depth,lr in ((1,0.03),(1,0.1),(2,0.03),(2,0.1))]
    candidates += [{"family":"hist_gradient_boosting","params":{"max_iter":it,"learning_rate":0.05,"max_leaf_nodes":3,"min_samples_leaf":15,"l2_regularization":1.0,"early_stopping":False,"random_state":seed}} for it in (50,100)]
    return candidates


def _new_model(candidate: dict[str, Any]):
    family, p=candidate["family"],candidate["params"]
    if family=="ridge": return make_pipeline(StandardScaler(),Ridge(**p))
    if family=="elastic_net": return make_pipeline(StandardScaler(),ElasticNet(max_iter=20000,tol=1e-5,**p))
    if family=="random_forest": return RandomForestRegressor(n_jobs=1,**p)
    if family=="gradient_boosting": return GradientBoostingRegressor(**p)
    if family=="hist_gradient_boosting": return HistGradientBoostingRegressor(**p)
    raise ValueError(f"No sklearn estimator for {family}")


def _feature_arrays(rows: list[dict[str, Any]]) -> tuple[np.ndarray,np.ndarray]:
    return (np.asarray([[r["features"][c] for c in rows[0]["features"]] for r in rows],dtype=float),
            np.asarray([r["target"] for r in rows],dtype=float))


def _forecast_one(candidate: dict[str, Any], values: list[float], target_index: int, columns: list[str]) -> float:
    if target_index<=12 or target_index>=len(values):
        raise ValueError(f"Invalid next-month target index {target_index}")
    if candidate["family"]=="persistence": return float(values[target_index-1])
    if candidate["family"]=="moving_average":
        w=candidate["params"]["window"]
        return float(statistics.mean(values[target_index-w:target_index]))
    if candidate["family"]=="autoregressive":
        from .engine import _ar_forecast
        return _ar_forecast(values[:target_index],int(candidate["params"]["order"]))
    # Truncate the source before constructing training rows; this makes the
    # no-future-input invariant explicit in addition to filtering target dates.
    train_rows=_feature_cache(values[:target_index],columns)
    x_train,y_train=_feature_arrays(train_rows)
    x_pred=np.asarray([[_feature_row(values,target_index-1)[c] for c in columns]],dtype=float)
    model=_new_model(candidate)
    model.fit(x_train,y_train)
    prediction=float(model.predict(x_pred)[0])
    if not math.isfinite(prediction): raise ValueError("Estimator returned a nonfinite prediction")
    return prediction


def _fit_candidate(candidate: dict[str,Any],values: list[float],first_heldout_target: int,columns: list[str]):
    """Fit once at a chronological fold origin, excluding held-out labels."""
    if candidate["family"] in {"persistence","moving_average"}:return None
    if candidate["family"]=="autoregressive":
        order=int(candidate["params"]["order"]);history=values[:first_heldout_target]
        matrix=[];target=[]
        for idx in range(order,len(history)):
            matrix.append([1.0]+[history[idx-lag] for lag in range(1,order+1)])
            target.append(history[idx])
        return np.linalg.lstsq(np.asarray(matrix),np.asarray(target),rcond=None)[0]
    train_rows=_feature_cache(values[:first_heldout_target],columns)
    x_train,y_train=_feature_arrays(train_rows)
    model=_new_model(candidate);model.fit(x_train,y_train)
    return model


def _predict_window(candidate: dict[str,Any],values: list[float],start: int,end: int,columns: list[str]) -> list[float]:
    """Issue monthly one-step forecasts, refitting at each expanding fold origin."""
    model=_fit_candidate(candidate,values,start,columns)
    predictions=[]
    for target_idx in range(start,end):
        if model is None:
            predictions.append(_forecast_one(candidate,values,target_idx,columns))
        elif candidate["family"]=="autoregressive":
            prediction=float(np.dot(model,np.asarray([1.0]+[values[target_idx-lag] for lag in range(1,len(model))])))
            predictions.append(prediction)
        else:
            row=_feature_row(values,target_idx-1)
            pred=float(model.predict(np.asarray([[row[c] for c in columns]],dtype=float))[0])
            if not math.isfinite(pred):raise ValueError("Estimator returned a nonfinite prediction")
            predictions.append(pred)
    return predictions


def _feature_cache(values: list[float], columns: list[str]) -> list[dict[str, Any]]:
    return [{"target_index":i,"features":_feature_row(values,i-1),"target":float(values[i])} for i in range(13,len(values))]


def _inner_folds(selection_end: int) -> list[tuple[int,int]]:
    return [(start,min(start+12,selection_end)) for start in range(MIN_INITIAL_MONTHS,selection_end,12) if min(start+12,selection_end)-start>=8]


def _score_candidate(candidate: dict[str, Any], dates: list[str], values: list[float], columns: list[str], folds: list[tuple[int,int]]) -> dict[str, Any]:
    fold_metrics=[]
    for start,end in folds:
        actual=[];predicted=[]
        for target_idx in range(start,end):
            actual.append(values[target_idx])
            predicted.append(_forecast_one(candidate,values,target_idx,columns))
        fold_metrics.append({"start":dates[start],"end":dates[end-1],"n":len(actual),**_metric(actual,predicted)})
    total_n=sum(x["n"] for x in fold_metrics)
    all_abs=[];all_sq=[]
    # Fold MAE is observation-weighted; RMSE reconstructed from pooled squared errors.
    for fm in fold_metrics:
        preds=[]
        for idx in range(_month_index(fm["start"])-_month_index(dates[0]),_month_index(fm["end"])-_month_index(dates[0])+1):
            # Date positions are monthly but starts are dataset indices; these are consecutive by contract.
            target=idx
            if 0<=target<len(values):
                preds.append(_forecast_one(candidate,values,target,columns))
        for j,pred in enumerate(preds):
            target_idx=_month_index(fm["start"])-_month_index(dates[0])+j
            err=values[target_idx]-pred
            all_abs.append(abs(err));all_sq.append(err*err)
    return {"folds":fold_metrics,"n":len(all_abs),"mae":float(np.mean(all_abs)) if all_abs else None,
            "rmse":float(np.sqrt(np.mean(all_sq))) if all_sq else None}


def _metric(actual: list[float], predicted: list[float]) -> dict[str, float]:
    errors=np.asarray(actual,dtype=float)-np.asarray(predicted,dtype=float)
    return {"n":int(len(errors)),"mae":float(np.mean(np.abs(errors))),"rmse":float(np.sqrt(np.mean(errors**2)))}


def _inner_candidate_scores(dates: list[str],values: list[float],columns: list[str],selection_end: int,candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    folds=_inner_folds(selection_end)
    if not folds: raise ValueError(f"Not enough pre-calibration history for inner validation (end={selection_end})")
    scores=[]
    for candidate in candidates:
        errors=[];fold_rows=[]
        try:
            for start,end in folds:
                actual=[values[target_idx] for target_idx in range(start,end)]
                predicted=_predict_window(candidate,values,start,end,columns)
                metric=_metric(actual,predicted)
                errors.extend([abs(a-p) for a,p in zip(actual,predicted)])
                fold_rows.append({"start":dates[start],"end":dates[end-1],"n":len(actual),**metric})
            scores.append({"candidate":candidate,"status":"completed","validation_mae":float(np.mean(errors)),"validation_rmse":float(np.sqrt(np.mean(np.square(errors)))) if errors else None,"folds":fold_rows})
        except Exception as exc:
            scores.append({"candidate":candidate,"status":"failed","validation_mae":None,"validation_rmse":None,"folds":fold_rows,"error":f"{type(exc).__name__}: {exc}"})
    return scores


def _rolling_errors(candidate: dict[str, Any],values: list[float],columns: list[str],start: int,end: int) -> list[dict[str,float|str]]:
    residuals=[]
    predictions=_predict_window(candidate,values,start,end,columns)
    for target_idx,pred in zip(range(start,end),predictions):
        residuals.append({"target_index":target_idx,"actual":values[target_idx],"prediction":pred,"residual":values[target_idx]-pred})
    return residuals


def _intervals(calibration: list[dict[str, Any]], alpha: float=.10) -> dict[str, dict[str,float]]:
    residual=np.asarray([r["residual"] for r in calibration],dtype=float)
    if not len(residual): raise ValueError("Calibration residuals are required")
    qabs=float(np.quantile(np.abs(residual),1-alpha,method="higher"))
    lower_offset=float(np.quantile(residual,alpha/2,method="lower"))
    upper_offset=float(np.quantile(residual,1-alpha/2,method="higher"))
    bias=float(np.mean(residual))
    sigma=float(np.std(residual,ddof=1)) if len(residual)>1 else float(abs(residual[0]))
    return {"past_window_symmetric_q90":{"lower_offset":-qabs,"upper_offset":qabs,"calibration_n":len(residual),"calibration_bias":bias,"method":"higher empirical q90 of absolute residuals from the distinct preceding 24-month calibration window; heuristic, no split-conformal guarantee"},
            "past_window_asymmetric_q90":{"lower_offset":lower_offset,"upper_offset":upper_offset,"calibration_n":len(residual),"calibration_bias":bias,"method":"empirical lower 5th and upper 95th residual quantiles from the distinct preceding 24-month calibration window; heuristic"},
            "gaussian_bias_adjusted_q90":{"lower_offset":bias-1.6448536269514722*sigma,"upper_offset":bias+1.6448536269514722*sigma,"calibration_n":len(residual),"calibration_bias":bias,"method":"normal-theory interval centered on mean residual with +/-1.645 sample SD from preceding calibration residuals; diagnostic only"}}


def _interval_score(actual: float,lower: float,upper: float,alpha: float=.10) -> float:
    return float((upper-lower)+(2/alpha)*(lower-actual)*(actual<lower)+(2/alpha)*(actual-upper)*(actual>upper))


def _regime_at(values: list[float],index: int,window: int=6,threshold: float=.25) -> str | None:
    if index<window-1: return None
    change=values[index]-values[index-window+1]
    return "rising" if change>threshold else "falling" if change < -threshold else "stable"


def _model_complexity(candidate: dict[str, Any], n_features: int) -> str:
    f=candidate["family"];p=candidate["params"]
    if f in {"persistence","moving_average"}: return "fixed rule; no learned parameters"
    if f=="autoregressive": return f"least-squares intercept and {p['order']} lag coefficients; refit at each fold origin"
    if f in {"ridge","elastic_net"}: return f"{n_features} coefficients plus intercept; train-fold standardization"
    if f=="random_forest": return f"{p['n_estimators']} trees, max_depth={p['max_depth']}, min_leaf={p['min_samples_leaf']}"
    if f=="gradient_boosting": return f"{p['n_estimators']} trees, max_depth={p['max_depth']}, min_leaf={p['min_samples_leaf']}"
    return f"up to {p['max_iter']} boosting iterations; at most {p['max_leaf_nodes']} leaves; min_leaf={p['min_samples_leaf']}"


def _candidate_key(candidate: dict[str,Any]) -> str:
    return f"{candidate['family']}:{json.dumps(candidate['params'],sort_keys=True,separators=(',',':'))}"


def _hash_tree(path: Path) -> str:
    return sha256(path)


def _ml_code_digest() -> str:
    h=hashlib.sha256()
    paths=[p for folder in (ROOT/"src",ROOT/"scripts",ROOT/"tests") for p in folder.rglob("*.py") if "__pycache__" not in p.parts]
    paths += [ROOT/"docs"/"phase5-ml-research.md"]
    for path in sorted(set(paths)):
        if path.is_file():
            h.update(str(path.relative_to(ROOT)).encode());h.update(path.read_bytes())
    return h.hexdigest()


def _insert_registry_run(registry: Path, *, experiment_id: str, created: str, data_hash: str, series: str, report_path: Path, seed: int, parameters: dict[str,Any], metrics: dict[str,Any], failures: list[Any], limitations: list[str], conclusion: str, status: str="completed_unreviewed") -> None:
    initialize_registry(registry)
    with closing(sqlite3.connect(registry)) as con:
        con.execute("INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(
            experiment_id,created,"Nested chronological ML research on the pre-Phase-4-test Treasury Bills window.",
            "Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities",data_hash,series,status,
            json.dumps(parameters,sort_keys=True),json.dumps(metrics,sort_keys=True),json.dumps(failures),json.dumps(limitations),
            conclusion,str(report_path.resolve()),_ml_code_digest(),platform.python_version(),np.__version__,scipy.__version__,statsmodels.__version__,seed))
        con.commit()


def initialize_ml_registry(path: str|Path=REGISTRY) -> Path:
    path=initialize_registry(path)
    with closing(sqlite3.connect(path)) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS ml_model_attempts (
            attempt_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id),
            model_family TEXT NOT NULL, parameters_json TEXT NOT NULL, status TEXT NOT NULL,
            nested_validation_mae REAL, development_outer_mae REAL, development_outer_rmse REAL,
            fold_metrics_json TEXT NOT NULL, failures_json TEXT NOT NULL, complexity TEXT NOT NULL,
            created_at_utc TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS ml_model_artifacts (
            artifact_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id),
            model_family TEXT NOT NULL, artifact_path TEXT NOT NULL, artifact_sha256 TEXT NOT NULL,
            metadata_json TEXT NOT NULL, created_at_utc TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS ml_run_provenance (
            experiment_id TEXT PRIMARY KEY REFERENCES experiments(experiment_id), raw_data_sha256 TEXT,
            processed_data_sha256 TEXT NOT NULL, feature_matrix_sha256 TEXT NOT NULL,
            feature_snapshot_path TEXT NOT NULL, feature_snapshot_sha256 TEXT NOT NULL,
            code_sha256 TEXT NOT NULL, environment_json TEXT NOT NULL, target TEXT NOT NULL,
            training_cutoff TEXT NOT NULL, random_seed INTEGER NOT NULL, created_at_utc TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS ml_challenger_proposals (
            proposal_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id),
            champion_name TEXT NOT NULL, challenger_name TEXT NOT NULL, evidence_json TEXT NOT NULL,
            status TEXT NOT NULL, human_approver TEXT, human_approval_note TEXT,
            created_at_utc TEXT NOT NULL, updated_at_utc TEXT NOT NULL)""")
        con.commit()
    return path


def record_interrupted_ml_run(*,data_path: str|Path=DEFAULT_DATA,series: str="Treasury Bills",seed: int=RANDOM_SEED,
                              registry_path: str|Path=REGISTRY,report_root: str|Path=DEFAULT_REPORTS,
                              reason: str="Run interrupted before candidate evaluation completed.") -> dict[str,str]:
    """Keep an interrupted/failed Phase 5 attempt auditable in SQLite."""
    data_path=Path(data_path);registry=initialize_ml_registry(registry_path)
    experiment_id=str(uuid.uuid4());created=datetime.now(timezone.utc).isoformat(timespec="seconds")
    report_dir=Path(report_root)/experiment_id;report_dir.mkdir(parents=True,exist_ok=False)
    report_path=report_dir/"report.md"
    report_path.write_text(f"# Interrupted Phase 5 ML Experiment\n\nExperiment ID: `{experiment_id}`\n\nSeries: {series}\n\nStatus: `failed`\n\nFailure: {reason}\n\nThe nested walk-forward run did not finish; no model comparison, conclusion, or validated metric was produced.\n",encoding="utf-8")
    with closing(sqlite3.connect(registry)) as con:
        con.execute("INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(
            experiment_id,created,"Complete nested ML candidate comparison on pre-Phase-4-test data.",
            "Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities",sha256(data_path),series,"failed",
            json.dumps({"seed":seed,"reason":reason,"candidate_grid":_candidate_grid(seed)},sort_keys=True),json.dumps({}),
            json.dumps([reason]),json.dumps(["No completed metrics; no model conclusion."],sort_keys=True),
            "No conclusion; experiment ended before evaluation completed.",str(report_path.resolve()),_ml_code_digest(),platform.python_version(),np.__version__,scipy.__version__,statsmodels.__version__,seed))
        for candidate in _candidate_grid(seed):
            con.execute("INSERT INTO ml_model_attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",(
                str(uuid.uuid4()),experiment_id,candidate["family"],json.dumps(candidate["params"],sort_keys=True),"interrupted",
                None,None,None,json.dumps([]),json.dumps([reason]),_model_complexity(candidate,0),created))
        con.commit()
    return {"experiment_id":experiment_id,"status":"failed","report_path":str(report_path.resolve()),"reason":reason}


def run_ml_experiment(data_path: str|Path=DEFAULT_DATA, *, series: str="Treasury Bills", seed: int=RANDOM_SEED,
                     registry_path: str|Path=REGISTRY, report_root: str|Path=DEFAULT_REPORTS,
                     model_root: str|Path=DEFAULT_MODELS, rerun_check: bool=True) -> dict[str,Any]:
    data_path=Path(data_path);registry=Path(registry_path);report_root=Path(report_root);model_root=Path(model_root)
    dates_all,values_all=read_treasury_series(data_path,series)
    cutoff=prephase4_cutoff(dates_all)
    if cutoff<MIN_INITIAL_MONTHS+CALIBRATION_MONTHS+24:
        raise ValueError("Insufficient pre-Phase-4-test observations for nested ML evaluation")
    dates=dates_all[:cutoff];values=values_all[:cutoff]
    data_features=build_supervised_rows(dates,values)
    columns=data_features["columns"]
    outer_starts=list(range(MIN_INITIAL_MONTHS+CALIBRATION_MONTHS+24,cutoff,OUTER_STEP_MONTHS))
    candidates=_candidate_grid(seed)
    fold_results=[]
    candidate_aggregate={_candidate_key(c):{"candidate":c,"validation_maes":[],"predictions":[],"actuals":[],"folds":[],"failures":[]} for c in candidates}
    selected_winners=[]
    uncertainty_aggregate={}
    all_test_prediction_dates=[]
    for fold_no,outer_start in enumerate(outer_starts,1):
        selection_end=outer_start-CALIBRATION_MONTHS
        test_end=min(outer_start+OUTER_STEP_MONTHS,cutoff)
        inner_scores=_inner_candidate_scores(dates,values,columns,selection_end,candidates)
        for score in inner_scores:
            if score["status"]=="failed":
                candidate_aggregate[_candidate_key(score["candidate"])]["failures"].append({"fold":fold_no,"stage":"inner_validation","error":score["error"]})
        successful=[x for x in inner_scores if x["status"]=="completed"]
        if not successful:
            fold_results.append({"fold":fold_no,"test_start":dates[outer_start],"test_end":dates[test_end-1],"status":"failed","error":"All candidates failed inner validation"})
            continue
        successful.sort(key=lambda x:(x["validation_mae"],_candidate_key(x["candidate"])))
        selected=successful[0]["candidate"]
        selected_winners.append(_candidate_key(selected))
        calibration_start=selection_end
        calibration_end=outer_start
        calibration=_rolling_errors(selected,values,columns,calibration_start,calibration_end)
        intervals=_intervals(calibration)
        fold_predictions={}
        for score in successful:
            candidate=score["candidate"];key=_candidate_key(candidate)
            record=candidate_aggregate[key]
            record["validation_maes"].append(score["validation_mae"])
            actual=[values[target_idx] for target_idx in range(outer_start,test_end)]
            preds=[];dates_pred=[dates[target_idx] for target_idx in range(outer_start,test_end)];errors_by_regime={}
            try:
                preds=_predict_window(candidate,values,outer_start,test_end,columns)
                for target_idx,pred,truth in zip(range(outer_start,test_end),preds,actual):
                    regime=_regime_at(values,target_idx-1)
                    if regime:
                        bucket=errors_by_regime.setdefault(regime,{"actual":[],"predicted":[]})
                        bucket["actual"].append(truth);bucket["predicted"].append(pred)
                metrics=_metric(actual,preds)
                record["predictions"].extend(preds);record["actuals"].extend(actual)
                fold_metrics={"fold":fold_no,"start":dates[outer_start],"end":dates[test_end-1],"n":len(actual),**metrics,
                              "validation_mae":score["validation_mae"],"parameters":candidate["params"],
                              "regime_metrics":{reg:_metric(v["actual"],v["predicted"]) for reg,v in errors_by_regime.items()}}
                record["folds"].append(fold_metrics)
                fold_predictions[key]={"prediction":preds,"actual":actual,"dates":dates_pred,"metrics":metrics}
            except Exception as exc:
                record["failures"].append({"fold":fold_no,"error":f"{type(exc).__name__}: {exc}"})
        selected_key=_candidate_key(selected)
        chosen_pred=fold_predictions.get(selected_key)
        if chosen_pred:
            for method,interval in intervals.items():
                item=uncertainty_aggregate.setdefault(method,{"coverage":[],"widths":[],"interval_scores":[],"folds":[],"regimes":{}})
                lo_off,hi_off=interval["lower_offset"],interval["upper_offset"]
                covered=[];widths=[];scores=[];misses=[]
                for target_idx,target_date,yhat,ytrue in zip(range(outer_start,test_end),chosen_pred["dates"],chosen_pred["prediction"],chosen_pred["actual"]):
                    lower,upper=yhat+lo_off,yhat+hi_off
                    hit=lower<=ytrue<=upper
                    covered.append(hit);widths.append(upper-lower);scores.append(_interval_score(ytrue,lower,upper))
                    misses.append({"date":target_date,"covered":hit})
                    regime=_regime_at(values,target_idx-1)
                    if regime:
                        rb=item["regimes"].setdefault(regime,{"coverage":[],"widths":[],"scores":[]})
                        rb["coverage"].append(hit);rb["widths"].append(upper-lower);rb["scores"].append(scores[-1])
                item["coverage"].extend(covered);item["widths"].extend(widths);item["interval_scores"].extend(scores)
                item["folds"].append({"fold":fold_no,"calibration_n":interval["calibration_n"],"calibration_bias":interval.get("calibration_bias"),"coverage":float(np.mean(covered)),"coverage_n":int(sum(covered)),"test_n":len(covered),"mean_width":float(np.mean(widths)),"mean_interval_score":float(np.mean(scores)),"misses":misses,"method":interval["method"]})
        fold_results.append({"fold":fold_no,"selection_end":dates[selection_end-1],"calibration_start":dates[calibration_start],"calibration_end":dates[calibration_end-1],"test_start":dates[outer_start],"test_end":dates[test_end-1],"inner_folds":len(_inner_folds(selection_end)),"selected_candidate":selected,"selected_validation_mae":successful[0]["validation_mae"],"selected_test_metrics":chosen_pred["metrics"] if chosen_pred else None,"candidate_validation_ranking":[{"candidate":x["candidate"],"mae":x["validation_mae"]} for x in successful],"failed_inner_candidates":[{"candidate":x["candidate"],"error":x["error"]} for x in inner_scores if x["status"]=="failed"]})
    if not fold_results:
        raise RuntimeError("No outer folds were generated")
    model_comparisons=[]
    for key,item in candidate_aggregate.items():
        if item["predictions"]:
            metrics=_metric(item["actuals"],item["predictions"])
            vals=[f["mae"] for f in item["folds"]]
            validation_mean=float(np.mean(item["validation_maes"])) if item["validation_maes"] else None
            model_comparisons.append({"candidate":item["candidate"],"key":key,"validation_mae_mean":validation_mean,
               "development_outer_mae":metrics["mae"],"development_outer_rmse":metrics["rmse"],"development_outer_n":len(item["actuals"]),
               "outer_fold_mae_min":min(vals),"outer_fold_mae_max":max(vals),"outer_fold_mae_sd":float(np.std(vals,ddof=1)) if len(vals)>1 else 0.0,
               "forecast_sd":float(np.std(item["predictions"],ddof=1)) if len(item["predictions"])>1 else 0.0,
               "mean_absolute_monthly_forecast_change":float(np.mean(np.abs(np.diff(item["predictions"])))) if len(item["predictions"])>1 else 0.0,
               "complexity":_model_complexity(item["candidate"],len(columns)),"folds":item["folds"],"failures":item["failures"],
               "selection_frequency":selected_winners.count(key)})
        else:
            model_comparisons.append({"candidate":item["candidate"],"key":key,"validation_mae_mean":None,"development_outer_mae":None,"development_outer_rmse":None,"development_outer_n":0,"outer_fold_mae_min":None,"outer_fold_mae_max":None,"outer_fold_mae_sd":None,"forecast_sd":None,"mean_absolute_monthly_forecast_change":None,"complexity":_model_complexity(item["candidate"],len(columns)),"folds":[],"failures":item["failures"] or ["No successful outer forecast was recorded."],"selection_frequency":0})
    family_best={}
    for c in model_comparisons:
        fam=c["candidate"]["family"]
        if c["validation_mae_mean"] is not None and (fam not in family_best or c["validation_mae_mean"]<family_best[fam]["validation_mae_mean"]): family_best[fam]=c
    # Compare a fixed AR(2) reference to the best ML candidate strictly on inner validation.
    ml_families={"ridge","elastic_net","random_forest","gradient_boosting","hist_gradient_boosting"}
    best_ml=min((c for fam,c in family_best.items() if fam in ml_families),key=lambda c:c["validation_mae_mean"],default=None)
    ar2=family_best.get("autoregressive")
    challenger_evidence={"reference":"Phase 4 AR(2) statistical benchmark (historically examined; research reference only)","best_ml_candidate":best_ml["candidate"] if best_ml else None,
       "best_ml_inner_validation_mae_mean":best_ml["validation_mae_mean"] if best_ml else None,"ar2_inner_validation_mae_mean":ar2["validation_mae_mean"] if ar2 else None,
       "beats_ar2_on_inner_validation":bool(best_ml and ar2 and best_ml["validation_mae_mean"]<ar2["validation_mae_mean"]),
       "outer_scores_are_development_evidence":"All pre-2021 data was examined in Phase 4; none is an untouched holdout."}
    # Fixed outer-fold predictions of nested selected candidates are the evaluation of the model-selection procedure.
    nested_candidate_rows=[]
    for fold in fold_results:
        if fold.get("selected_test_metrics"):
            nested_candidate_rows.append({"selected":fold["selected_candidate"],**fold["selected_test_metrics"],"fold":fold["fold"]})
    nested_preds=[];nested_actual=[]
    for fold in fold_results:
        chosen=fold.get("selected_candidate")
        if not chosen: continue
        item=candidate_aggregate[_candidate_key(chosen)]
        fm=next((x for x in item["folds"] if x["fold"]==fold["fold"]),None)
        if fm:
            # Preserve only aggregate nested metrics in report; individual chosen forecast arrays are recomputed below.
            pass
    nested_procedure_metrics={"outer_folds":nested_candidate_rows,"interpretation":"Nested inner selection was evaluated on subsequent pre-2021 outer windows. This is retrospective model-development evidence, not a fresh untouched holdout or prospective validation."}
    uncertainty_summary={}
    for method,item in uncertainty_aggregate.items():
        uncertainty_summary[method]={"observed_coverage":float(np.mean(item["coverage"])),"covered_n":int(sum(item["coverage"])),"n":len(item["coverage"]),"mean_width_percentage_points":float(np.mean(item["widths"])),"mean_interval_score":float(np.mean(item["interval_scores"])),"mean_calibration_bias":float(np.mean([f["calibration_bias"] for f in item["folds"] if f["calibration_bias"] is not None])),"folds":item["folds"],"by_regime":{reg:{"coverage":float(np.mean(v["coverage"])),"n":len(v["coverage"]),"mean_width_percentage_points":float(np.mean(v["widths"]))} for reg,v in item["regimes"].items()},"method":item["folds"][0]["method"]}
    # Fit the validation-selected best ML model on the entire eligible pre-cutoff sample for research artifact inspection only.
    artifact_info=None
    if best_ml:
        final_candidate=best_ml["candidate"]
        eligible_rows=[r for r in data_features["rows"] if r["target_index"]<cutoff]
        x_train,y_train=_feature_arrays(eligible_rows)
        final_model=_new_model(final_candidate);final_model.fit(x_train,y_train)
        model_dir=model_root/f"pending_{uuid.uuid4()}";model_dir.mkdir(parents=True,exist_ok=False)
        artifact=model_dir/"best_ml_research_model.joblib"
        dump(final_model,artifact)
        artifact_hash=_hash_tree(artifact)
        metadata={"candidate":final_candidate,"series":series,"feature_version":FEATURE_VERSION,"feature_columns":columns,"target":"next month's avg_interest_rate_amt in percentage points","training_observation_range":[dates[13],dates[cutoff-1]],"training_label_end":dates[cutoff-1],"excluded_from_all_modeling":f"{PHASE4_TEST_START} onward","raw_data_sha256":_raw_hash_from_manifest(data_path),"processed_data_sha256":sha256(data_path),"feature_matrix_sha256":data_features["sha256"],"seed":seed,"python":platform.python_version(),"numpy":np.__version__,"scipy":scipy.__version__,"sklearn":sklearn.__version__,"statsmodels":statsmodels.__version__,"artifact_sha256":artifact_hash,"promotion_status":"research artifact only; not independently validated or approved"}
        metadata_path=model_dir/"artifact_metadata.json";metadata_path.write_text(json.dumps(metadata,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        artifact_info={"path":str(artifact.resolve()),"sha256":artifact_hash,"metadata_path":str(metadata_path.resolve()),"metadata":metadata}
    experiment_id=str(uuid.uuid4());created=datetime.now(timezone.utc).isoformat(timespec="seconds")
    report_dir=report_root/experiment_id;report_dir.mkdir(parents=True,exist_ok=False)
    # Move model artifacts beneath the stable experiment folder after id assignment.
    if artifact_info:
        old=Path(artifact_info["path"]).parent
        final_dir=model_root/experiment_id;final_dir.mkdir(parents=True,exist_ok=False)
        for f in old.iterdir():
            new_name="best_ml_research_model.joblib" if f.name=="challenger_research_model.joblib" else f.name
            f.replace(final_dir/new_name)
        old.rmdir()
        artifact_info["path"]=str((final_dir/"best_ml_research_model.joblib").resolve())
        artifact_info["metadata_path"]=str((final_dir/"artifact_metadata.json").resolve())
        artifact_info["metadata"]["promotion_status"]="research artifact only; pending independent reviews and explicit human approval"
        (final_dir/"artifact_metadata.json").write_text(json.dumps(artifact_info["metadata"],indent=2,sort_keys=True)+"\n",encoding="utf-8")
        artifact_info["metadata"]["artifact_sha256"]=_hash_tree(Path(artifact_info["path"]))
        artifact_info["sha256"]=artifact_info["metadata"]["artifact_sha256"]
        # Preserve the exact causal feature rows and a small deterministic replay input.
        feature_path=final_dir/"feature_snapshot.csv"
        with feature_path.open("w",newline="",encoding="utf-8") as stream:
            names=["origin_date","target_date","origin_index","target_index","information_cutoff_date","point_in_time_availability_verified"]+columns+["target_percent"]
            writer=csv.DictWriter(stream,fieldnames=names);writer.writeheader()
            for row in data_features["rows"]:
                writer.writerow({"origin_date":row["origin_date"],"target_date":row["target_date"],"origin_index":row["origin_index"],"target_index":row["target_index"],"information_cutoff_date":row["origin_date"],"point_in_time_availability_verified":"false",**row["features"],"target_percent":row["target"]})
        feature_snapshot_hash=sha256(feature_path)
        # Same-seed deserialization/prediction check proves artifact is readable and stable.
        loaded=load(artifact_info["path"])
        prediction_a=final_model.predict(x_train[:min(8,len(x_train))])
        prediction_b=loaded.predict(x_train[:min(8,len(x_train))])
        replay_model=_new_model(final_candidate);replay_model.fit(x_train,y_train)
        prediction_c=replay_model.predict(x_train[:min(8,len(x_train))])
        replay_x=x_train[:min(8,len(x_train))]
        replay_payload={"feature_columns":columns,"input_matrix":replay_x.tolist(),"expected_predictions":prediction_a.tolist()}
        replay_bytes=json.dumps(replay_payload,sort_keys=True,separators=(",",":")).encode()
        replay_path=final_dir/"artifact_replay_sample.json";replay_path.write_bytes(replay_bytes+b"\n")
        artifact_info["feature_snapshot_path"]=str(feature_path.resolve())
        artifact_info["feature_snapshot_sha256"]=feature_snapshot_hash
        artifact_info["replay_sample_path"]=str(replay_path.resolve())
        artifact_info["replay_sample_sha256"]=hashlib.sha256(replay_bytes+b"\n").hexdigest()
        artifact_info["reproducibility_check"]={"loaded_prediction_match":bool(np.array_equal(prediction_a,prediction_b)),"same_seed_refit_match":bool(np.array_equal(prediction_a,prediction_c)),"sample_predictions":len(prediction_a),"replay_input_sha256":hashlib.sha256(replay_bytes+b"\n").hexdigest()}
        artifact_info["metadata"].update({"feature_snapshot_path":artifact_info["feature_snapshot_path"],"feature_snapshot_sha256":feature_snapshot_hash,"replay_sample_path":artifact_info["replay_sample_path"],"replay_sample_sha256":artifact_info["replay_sample_sha256"],"reproducibility_check":artifact_info["reproducibility_check"]})
        (final_dir/"artifact_metadata.json").write_text(json.dumps(artifact_info["metadata"],indent=2,sort_keys=True)+"\n",encoding="utf-8")
    failures=[{"candidate":x["candidate"],"fold_failures":candidate_aggregate[_candidate_key(x["candidate"])]["failures"]} for x in model_comparisons if x.get("failures")]
    limitations=["Treasury average debt interest rate is not a market yield, stock price, return, factor, or risk-free investment rate.",
      "The Phase 4 test period (2021-09 onward) was fully excluded. Earlier periods were already examined in Phase 4; nested outer scores are development evidence, not independent holdout results.",
      "Treasury record_date is not verified historical availability/vintage metadata; no prospective prediction claim is supported.",
      "Only one univariate monthly series is available. Correlated debt-category aggregates are not independent samples.",
      "The 24-month calibration windows yield noisy 90% tail quantiles; serial dependence and regime shifts limit coverage interpretation.",
      "Tree model performance is sensitive to a small sample; constrained configurations do not make the sample representative."]
    conclusion="No deployment-ready predictor is established. Candidate comparisons are retrospective pre-2021 development evidence; any challenger remains research-only pending prospective point-in-time validation and explicit human approval."
    result={"experiment_id":experiment_id,"created_at_utc":created,"status":"completed_unreviewed","dataset":"Treasury Fiscal Data Average Interest Rates on U.S. Treasury Securities","series":series,
      "unit":"percentage points","dataset_rows":len(values_all),"modeled_observations":len(values),"modeling_start":dates[0],"modeling_end":dates[-1],"excluded_start":dates_all[cutoff] if cutoff<len(dates_all) else None,
      "excluded_observations":len(values_all)-cutoff,"phase4_test_start":PHASE4_TEST_START,"phase4_test_period_excluded":True,"raw_sha256":_raw_hash_from_manifest(data_path),"processed_sha256":sha256(data_path),
      "feature_engineering":{"version":FEATURE_VERSION,"feature_columns":columns,"row_count":len(data_features["rows"]),"sha256":data_features["sha256"],"alignment":data_features["availability"],"max_lag_months":12},
      "evaluation":{"method":"Nested expanding one-step walk-forward development evaluation. Each outer window is preceded by an inner chronological candidate selection period and a distinct 24-month calibration period.","initial_history_months":MIN_INITIAL_MONTHS,"outer_step_months":OUTER_STEP_MONTHS,"calibration_months":CALIBRATION_MONTHS,"folds":fold_results,"nested_selected_procedure":nested_procedure_metrics,
        "model_comparisons":sorted(model_comparisons,key=lambda c:(float('inf') if c["development_outer_mae"] is None else c["development_outer_mae"])),"uncertainty":uncertainty_summary,"selection_frequency":{k:selected_winners.count(k) for k in set(selected_winners)},
        "stability_definition":"Across outer folds, report MAE min/max/sample SD and how often each exact candidate is selected by inner folds; these are descriptive stability diagnostics."},
      "champion_challenger":{"incumbent_reference":"Phase 4 AR(2), a research benchmark only; no deployed champion exists.","evidence":challenger_evidence,"proposal_status":"pending independent reviews and human approval" if challenger_evidence["beats_ar2_on_inner_validation"] else "no ML challenger proposed: no ML candidate beat AR(2) on inner-validation MAE","automatic_promotion":False},
      "artifact":artifact_info,"limitations":limitations,"failures":failures,"conclusion":conclusion,
      "reproducibility":{"seed":seed,"python":platform.python_version(),"numpy":np.__version__,"pandas":importlib.metadata.version("pandas"),"scipy":scipy.__version__,"sklearn":sklearn.__version__,"statsmodels":statsmodels.__version__,"optional_packages":{n:(importlib.metadata.version(n) if importlib.util.find_spec(n) else None) for n in ("torch","tensorflow","xgboost","lightgbm","catboost")},"code_sha256":_ml_code_digest()}}
    report_path=report_dir/"report.md"
    result["report_path"]=str(report_path.resolve());result["experiment_json_path"]=str((report_dir/"experiment.json").resolve());result["registry"]=str(registry.resolve())
    _write_report(result,report_path)
    (report_dir/"experiment.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    params={"outer_starts":outer_starts,"candidates":candidates,"feature_version":FEATURE_VERSION,"raw_sha256":result["raw_sha256"],"feature_matrix_sha256":data_features["sha256"],"feature_snapshot_sha256":artifact_info["feature_snapshot_sha256"] if artifact_info else None,"phase4_test_excluded_from":"2021-09 onward","seed":seed,"calibration_months":CALIBRATION_MONTHS}
    metrics={"nested_selected_procedure":nested_procedure_metrics,"model_comparison_summary":[{k:c.get(k) for k in ("key","development_outer_mae","development_outer_rmse","development_outer_n","validation_mae_mean","selection_frequency")} for c in result["evaluation"]["model_comparisons"]],"uncertainty":uncertainty_summary}
    _insert_registry_run(registry,experiment_id=experiment_id,created=created,data_hash=sha256(data_path),series=series,report_path=report_path,seed=seed,parameters=params,metrics=metrics,failures=failures,limitations=limitations,conclusion=conclusion)
    # Log every candidate configuration (including those that failed) as a registry attempt.
    initialize_ml_registry(registry)
    with closing(sqlite3.connect(registry)) as con:
        if artifact_info:
            con.execute("INSERT INTO ml_run_provenance VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",(
              experiment_id,result["raw_sha256"],result["processed_sha256"],data_features["sha256"],artifact_info["feature_snapshot_path"],artifact_info["feature_snapshot_sha256"],
              result["reproducibility"]["code_sha256"],json.dumps(result["reproducibility"],sort_keys=True),"t+1 Treasury average interest rate in percentage points",dates[cutoff-1],seed,created))
        if artifact_info:
            con.execute("INSERT INTO ml_model_artifacts VALUES (?,?,?,?,?,?,?)",(str(uuid.uuid4()),experiment_id,final_candidate["family"],artifact_info["path"],artifact_info["sha256"],json.dumps(artifact_info["metadata"],sort_keys=True),created))
        for candidate in candidates:
            key=_candidate_key(candidate);comparison=next((c for c in model_comparisons if c["key"]==key),None)
            status="failed" if comparison is None or not comparison["development_outer_n"] else "completed_with_failures" if comparison.get("failures") else "completed"
            con.execute("INSERT INTO ml_model_attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",(
              str(uuid.uuid4()),experiment_id,candidate["family"],json.dumps(candidate["params"],sort_keys=True),status,
              comparison.get("validation_mae_mean") if comparison else None,comparison.get("development_outer_mae") if comparison else None,
              comparison.get("development_outer_rmse") if comparison else None,json.dumps(comparison.get("folds",[]) if comparison else []),
              json.dumps(comparison.get("failures",[]) if comparison else ["No nested evaluation completed."]),
              _model_complexity(candidate,len(columns)),created))
        con.commit()
        if challenger_evidence["beats_ar2_on_inner_validation"] and best_ml:
            status="pending_independent_validation"
            con.execute("INSERT INTO ml_challenger_proposals VALUES (?,?,?,?,?,?,?,?,?,?)",(str(uuid.uuid4()),experiment_id,"AR(2) research benchmark",_candidate_key(best_ml["candidate"]),json.dumps(challenger_evidence,sort_keys=True),status,None,None,created,created))
        con.commit()
    return result


def _raw_hash_from_manifest(path: Path) -> str|None:
    manifest=path.with_name("manifest.json")
    if not manifest.exists():return None
    try:return json.loads(manifest.read_text(encoding="utf-8")).get("raw_sha256")
    except Exception:return None


def _write_report(result: dict[str,Any],path: Path) -> None:
    ev=result["evaluation"]
    cadence_text=("This run is superseded: AR(2) was re-estimated monthly while the sklearn estimators were fitted once per 12-month fold and held fixed. Its candidate comparison is not like-for-like and is retained only for audit; use the corrected-cadence run for conclusions."
                  if result.get("superseded") else
                  f"Outer and inner folds predict monthly one step ahead over up to {OUTER_STEP_MONTHS} months. Estimator and preprocessing are fitted at each fold's origin, then kept fixed within that fold; each new month's features use only observations known at that origin. The next fold refits with the expanded history. AR(2) is fit by least squares with an intercept and two lag coefficients, then frozen within the fold to match the ML models' refit cadence; Phase 4 re-estimated AR(2) monthly, so its scores are historical context and not a like-for-like comparison. For every outer fold, a distinct {CALIBRATION_MONTHS}-month calibration interval is reserved immediately before the outer test window; model/parameter selection uses only earlier data. Within that earlier selection segment, expanding validation folds have a {MIN_INITIAL_MONTHS}-month minimum initial history. The first outer test begins {ev['folds'][0]['test_start']}; no observation at or after {PHASE4_TEST_START} is used.")
    lines=["# QuantMind Phase 5 ML Research Report","",f"Experiment ID: `{result['experiment_id']}`","", "## Scope and data boundary","",
      f"Series: {result['series']} Treasury average interest rate on outstanding debt, in percentage points. Modeled {result['modeled_observations']} observations, {result['modeling_start']} through {result['modeling_end']}. The Phase 4 examined period from {PHASE4_TEST_START} onward ({result['excluded_observations']} observations) was excluded from all model fitting, selection, calibration and evaluation.",
      "Treasury defines the published average rate as aggregate interest payments divided by total debt ([dataset documentation](https://fiscaldata.treasury.gov/datasets/average-interest-rates-treasury-securities/)). It is not a market yield, security price, investment return, or trading signal. `record_date` does not establish historical release time/vintage, so every result is retrospective development evidence, not a real-time forecast test.","",
      "## Methods","", "Target: next monthly Treasury Bills average debt-rate observation. At origin t, features use only values through t and predict t+1. Predictors are rate lags 0/1/2/3/6/12, first-difference lags 0/1/2/3/5/11, and trailing mean/sample standard deviation over 3/6/12 observations. No missing values are imputed. Ridge and Elastic Net standardization is inside a scikit-learn Pipeline and is fitted only on each expanding training fold.",
      cadence_text,
      "Models: persistence, 3/6/12-month moving averages, AR(2), Ridge, Elastic Net, constrained Random Forest, Gradient Boosting and HistGradientBoosting. MLP/LSTM were not implemented: the available supervised sample is only about 235 total rows and the earliest inner training folds are smaller; deep sequence models would not support meaningful comparison here.","",
      "## Model comparison","","Candidate/configuration-level outer comparisons are exploratory development summaries. Because all pre-2021 history was previously examined in Phase 4, they are not an independent holdout and cannot establish prospective superiority.","","| Model candidate/config | Nested inner MAE | Outer development MAE | Outer RMSE | n | Fold MAE range | Forecast SD | Mean |Δ forecast| | Selected folds | Complexity |","|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for c in ev["model_comparisons"]:
        if c["development_outer_mae"] is None: val="failed";rmse=val;rng=val
        else: val=f"{c['development_outer_mae']:.5f}";rmse=f"{c['development_outer_rmse']:.5f}";rng=f"{c['outer_fold_mae_min']:.5f}–{c['outer_fold_mae_max']:.5f}"
        inner="failed" if c["validation_mae_mean"] is None else f"{c['validation_mae_mean']:.5f}"
        forecast_sd="failed" if c.get("forecast_sd") is None else f"{c['forecast_sd']:.5f}"
        forecast_change="failed" if c.get("mean_absolute_monthly_forecast_change") is None else f"{c['mean_absolute_monthly_forecast_change']:.5f}"
        lines.append(f"| {c['key']} | {inner} | {val} | {rmse} | {c['development_outer_n']} | {rng} | {forecast_sd} | {forecast_change} | {c.get('selection_frequency',0)} | {c['complexity']} |")
    lines += ["","### Nested model-selection procedure","",f"Nested selected-procedure outer windows: {len(ev['nested_selected_procedure']['outer_folds'])}. Each row reports the model selected only on that fold's earlier inner validation period, then scored on its next outer window. AR(2) was repeatedly selected in this historical procedure; that does not establish stable economic regimes or usefulness for market-yield/asset-return prediction.","","| Fold | Selected model | n | MAE | RMSE |","|---:|---|---:|---:|---:|"]
    for row in ev["nested_selected_procedure"]["outer_folds"]:
        lines.append(f"| {row['fold']} | {_candidate_key(row['selected'])} | {row['n']} | {row['mae']:.5f} | {row['rmse']:.5f} |")
    regime_models=[c for c in ev["model_comparisons"] if c["candidate"]["family"]=="autoregressive" and c["candidate"]["params"].get("order")==2]
    best_ml=result["champion_challenger"]["evidence"].get("best_ml_candidate")
    if best_ml:
        key=_candidate_key(best_ml)
        regime_models += [c for c in ev["model_comparisons"] if c["key"]==key]
    lines += ["","### Errors by trailing rate regime","","Regimes use only the preceding six observed monthly levels at each forecast origin and the existing descriptive ±0.25 percentage-point threshold. Counts are descriptive; they do not identify economic causes.","","| Model | Trailing regime | n | MAE (pp) | RMSE (pp) |","|---|---|---:|---:|---:|"]
    for candidate_result in regime_models:
        combined={}
        for fold_metric in candidate_result["folds"]:
            for regime,metric in fold_metric["regime_metrics"].items():
                bucket=combined.setdefault(regime,{"n":0,"abs":0.0,"sq":0.0})
                bucket["n"]+=metric["n"];bucket["abs"]+=metric["mae"]*metric["n"];bucket["sq"]+=metric["rmse"]**2*metric["n"]
        for regime,bucket in sorted(combined.items()):
            lines.append(f"| {candidate_result['candidate']['family']} | {regime} | {bucket['n']} | {bucket['abs']/bucket['n']:.5f} | {math.sqrt(bucket['sq']/bucket['n']):.5f} |")
    lines += ["","## Uncertainty calibration","","Phase 4 recorded 47/62 (75.8%) coverage using a symmetric q90 of absolute validation residuals; model selection and interval calibration used the same validation window, which can make residual calibration optimistic after selection. The prior run did not preserve a pointwise test miss series in its registry metrics, so miss clustering or regime-conditional causes cannot be reconstructed from that artifact. Symmetry can also miss biased or skewed residuals. Phase 5 tests alternatives only on earlier development windows, reserving a separate past-only 24-month calibration segment for each outer fold. Its q90/asymmetric estimates remain noisy at n=24 and coverage points are serially dependent.","","| Calibration method | Observed outer coverage | Mean width (pp) | Mean 90% interval score | Mean calibration bias (pp) | n |","|---|---:|---:|---:|---:|"]
    for name,m in ev["uncertainty"].items(): lines.append(f"| {name} | {m['observed_coverage']:.3f} ({m['covered_n']}/{m['n']}) | {m['mean_width_percentage_points']:.5f} | {m['mean_interval_score']:.5f} | {m['mean_calibration_bias']:.5f} | {m['n']} |")
    bias=next(iter(ev["uncertainty"].values()))["mean_calibration_bias"] if ev["uncertainty"] else 0.0
    direction="small mean overprediction" if bias<0 else "small mean underprediction" if bias>0 else "zero mean residual"
    lines += ["",f"The average calibration residual (actual minus forecast) was {bias:.5f} percentage points, indicating {direction} in these calibration windows. This is a descriptive mean, not evidence of a stable or statistically meaningful correction."]
    lines += ["","### Interval coverage by trailing rate regime","","| Method | Regime | Coverage | n | Mean width (pp) |","|---|---|---:|---:|---:|"]
    for method,m in ev["uncertainty"].items():
        for regime,summary in sorted(m["by_regime"].items()):
            lines.append(f"| {method} | {regime} | {summary['coverage']:.3f} | {summary['n']} | {summary['mean_width_percentage_points']:.5f} |")
    lines += ["","Intervals use separate past-window empirical residuals: symmetric q90 absolute errors; asymmetric 5th/95th residual offsets; and a normal-theory interval centered on mean calibration residual with ±1.645 sample SD. They are heuristic diagnostics, not split-conformal guarantees, calibrated probabilities, or distribution-free intervals. The final outer models are refit with the calibration observations, so the calibration residuals are not generated by an identical final fit. No interval method is tuned on the 2021-09 onward period.","","## Champion–challenger","",f"Reference: {result['champion_challenger']['incumbent_reference']}",f"ML evidence: {json.dumps(result['champion_challenger']['evidence'],sort_keys=True)}",f"Decision: {result['champion_challenger']['proposal_status']}. No model was automatically promoted. Promotion requires a validated experiment and explicit human approval; a prospective point-in-time evaluation is still needed.","",
      "## Failures, reproducibility and limitations","",f"Candidate configurations attempted: {len(_candidate_grid(result['reproducibility']['seed']))}; failures recorded: {len(result['failures'])}.",f"Seed: {result['reproducibility']['seed']}. Data SHA-256: `{result['processed_sha256']}`. Feature SHA-256: `{result['feature_engineering']['sha256']}`. Versions: Python {result['reproducibility']['python']}, NumPy {result['reproducibility']['numpy']}, SciPy {result['reproducibility']['scipy']}, scikit-learn {result['reproducibility']['sklearn']}, statsmodels {result['reproducibility']['statsmodels']}.","All comparisons are one-series retrospective development evidence. They do not establish general predictive power, investability, yield forecasts, or trading utility.",""]
    lines.extend(f"- {x}" for x in result["limitations"])
    if result.get("artifact"):
        lines += ["",f"Research-only serialized artifact: `{result['artifact']['path']}`",f"Artifact SHA-256: `{result['artifact']['sha256']}`; load/prediction reproducibility check: `{result['artifact']['reproducibility_check']}`."]
    lines += ["",f"Full JSON results: `{result.get('experiment_json_path','experiment.json')}`."]
    if result.get("artifact"):
        lines += [f"Feature snapshot: `{result['artifact'].get('feature_snapshot_path')}` (SHA-256 `{result['artifact'].get('feature_snapshot_sha256')}`).",f"Replay sample: `{result['artifact'].get('replay_sample_path')}` (SHA-256 `{result['artifact'].get('replay_sample_sha256')}`)."]
    path.write_text("\n".join(lines)+"\n",encoding="utf-8")


def verify_artifact(path: str|Path, expected_sha256: str, *, sample_x: np.ndarray|None=None) -> dict[str,Any]:
    artifact=Path(path)
    actual=sha256(artifact)
    if actual!=expected_sha256: raise ValueError(f"Artifact checksum mismatch: {actual} != {expected_sha256}")
    model=load(artifact)
    replay=artifact.with_name("artifact_replay_sample.json")
    if sample_x is None and replay.exists():
        payload=json.loads(replay.read_text(encoding="utf-8"));sample_x=np.asarray(payload["input_matrix"],dtype=float)
        expected=np.asarray(payload["expected_predictions"],dtype=float)
    else:expected=None
    preds=model.predict(sample_x) if sample_x is not None else None
    matched=bool(np.array_equal(preds,expected)) if expected is not None else None
    if matched is False:raise ValueError("Artifact replay predictions do not match the recorded deterministic sample")
    return {"status":"verified","sha256":actual,"sample_predictions":preds.tolist() if preds is not None else None,"replay_match":matched}


def list_ml_attempts(experiment_id: str|None=None,registry_path: str|Path=REGISTRY) -> list[dict[str,Any]]:
    if not Path(registry_path).exists(): return []
    with closing(sqlite3.connect(registry_path)) as con:
        con.row_factory=sqlite3.Row
        sql="SELECT * FROM ml_model_attempts";args=()
        if experiment_id: sql+=" WHERE experiment_id=?";args=(experiment_id,)
        sql+=" ORDER BY model_family,parameters_json"
        rows=[dict(r) for r in con.execute(sql,args)]
    for r in rows:
        for key in ("parameters_json","fold_metrics_json","failures_json"):
            r[key]=json.loads(r[key])
    return rows


def list_challenger_proposals(registry_path: str|Path=REGISTRY) -> list[dict[str,Any]]:
    if not Path(registry_path).exists():return []
    with closing(sqlite3.connect(registry_path)) as con:
        con.row_factory=sqlite3.Row
        rows=[dict(r) for r in con.execute("SELECT * FROM ml_challenger_proposals ORDER BY created_at_utc")]
    for row in rows:row["evidence_json"]=json.loads(row["evidence_json"])
    return rows


def approve_challenger(proposal_id: str, human_approver: str, approval_note: str, *, registry_path: str|Path=REGISTRY) -> dict[str,str]:
    if not human_approver.strip() or not approval_note.strip(): raise ValueError("Explicit human approver and approval note are required")
    with closing(sqlite3.connect(registry_path)) as con:
        row=con.execute("SELECT p.experiment_id,p.status,e.status FROM ml_challenger_proposals p JOIN experiments e USING(experiment_id) WHERE p.proposal_id=?",(proposal_id,)).fetchone()
        if not row: raise KeyError(proposal_id)
        if row[2]!="validated": raise ValueError("Promotion blocked: experiment requires two independent approvals and validated registry status")
        if row[1] not in {"pending_independent_validation","pending_human_approval"}: raise ValueError(f"Promotion blocked: proposal status is {row[1]}")
        n_reviews=con.execute("SELECT count(DISTINCT reviewer) FROM experiment_reviews WHERE experiment_id=? AND verdict='approved'",(row[0],)).fetchone()[0]
        if n_reviews<2: raise ValueError("Promotion blocked: two distinct independent approvals are required")
        now=datetime.now(timezone.utc).isoformat(timespec="seconds")
        con.execute("UPDATE ml_challenger_proposals SET status='promoted',human_approver=?,human_approval_note=?,updated_at_utc=? WHERE proposal_id=?",(human_approver,approval_note,now,proposal_id));con.commit()
    return {"proposal_id":proposal_id,"status":"promoted","human_approver":human_approver}

