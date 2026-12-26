"""Unit tests for causal feature construction and Phase 5 controls."""
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

from quantmind_research.ml_engine import (CALIBRATION_MONTHS,FEATURE_VERSION,_candidate_grid,_feature_row,_fit_candidate,
    _inner_folds,_intervals,build_supervised_rows,initialize_ml_registry,prephase4_cutoff)


def months(n,start_year=2001):
    result=[]
    for i in range(n):
        year=start_year+i//12;month=i%12+1
        end=(date(year+(month==12),1 if month==12 else month+1,1)-date.resolution).day
        result.append(f"{year:04d}-{month:02d}-{end:02d}")
    return result


class MLResearchTests(unittest.TestCase):
    def test_features_are_causal_and_target_is_next_month(self):
        dates=months(50);values=[2+0.02*i+0.1*((i%5)-2) for i in range(50)]
        rows=build_supervised_rows(dates,values)
        self.assertEqual(rows["version"],FEATURE_VERSION)
        row=next(r for r in rows["rows"] if r["target_index"]==30)
        changed=values[:31]+[v+100 for v in values[31:]]
        self.assertEqual(row["features"],_feature_row(changed,29))
        self.assertEqual(row["origin_date"],dates[29])
        self.assertEqual(row["target_date"],dates[30])
        self.assertIn("change_lag_0",row["features"])
        self.assertIn("std_12",row["features"])

    def test_phase4_test_period_is_excluded_by_date(self):
        ds=months(310)
        cutoff=prephase4_cutoff(ds)
        self.assertEqual(ds[cutoff][:7],"2021-09")
        self.assertEqual(cutoff,248)
        self.assertEqual(len(ds)-cutoff,62)

    def test_nested_validation_stops_before_calibration_window(self):
        selection_end=96
        folds=_inner_folds(selection_end)
        self.assertGreaterEqual(len(folds),2)
        self.assertTrue(all(start<end<=selection_end for start,end in folds))
        self.assertEqual(CALIBRATION_MONTHS,24)

    def test_interval_methods_use_only_supplied_calibration_residuals(self):
        calibration=[{"residual":float(i-12)} for i in range(24)]
        out=_intervals(calibration)
        self.assertEqual(set(out),{"past_window_symmetric_q90","past_window_asymmetric_q90","gaussian_bias_adjusted_q90"})
        self.assertEqual(out["past_window_asymmetric_q90"]["calibration_n"],24)
        self.assertLessEqual(out["past_window_asymmetric_q90"]["lower_offset"],0)
        self.assertGreaterEqual(out["past_window_asymmetric_q90"]["upper_offset"],0)
        self.assertIn("calibration_bias",out["gaussian_bias_adjusted_q90"])

    def test_train_fit_does_not_change_when_future_values_change(self):
        values=[2.5+0.01*i+0.1*((i%4)-1.5) for i in range(110)]
        altered=values[:80]+[v+50 for v in values[80:]]
        candidate={"family":"ridge","params":{"alpha":1.0}}
        columns=list(_feature_row(values,20))
        first=_fit_candidate(candidate,values,80,columns)
        second=_fit_candidate(candidate,altered,80,columns)
        np.testing.assert_array_equal(first.named_steps["standardscaler"].mean_,second.named_steps["standardscaler"].mean_)
        np.testing.assert_array_equal(first.named_steps["ridge"].coef_,second.named_steps["ridge"].coef_)

    def test_ar2_is_fit_once_before_the_fold_and_has_three_parameters(self):
        values=[3+0.01*i+0.2*((i%6)-2.5) for i in range(100)]
        candidate={"family":"autoregressive","params":{"order":2}}
        coefs=_fit_candidate(candidate,values,80,[])
        changed=values[:80]+[v+99 for v in values[80:]]
        coefs_changed=_fit_candidate(candidate,changed,80,[])
        self.assertEqual(len(coefs),3)
        np.testing.assert_array_equal(coefs,coefs_changed)

    def test_requested_models_present_and_deep_models_omitted(self):
        families={c["family"] for c in _candidate_grid(7)}
        self.assertTrue({"ridge","elastic_net","random_forest","gradient_boosting","hist_gradient_boosting"}.issubset(families))
        self.assertFalse({"mlp","lstm","torch"}&families)

    def test_ml_tables_are_added_without_changing_phase4_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"registry.sqlite3"
            initialize_ml_registry(db)
            import sqlite3
            con=sqlite3.connect(db)
            try:
                tables={r[0] for r in con.execute("select name from sqlite_master where type='table'")}
            finally:con.close()
            self.assertTrue({"experiments","experiment_reviews","ml_model_attempts","ml_model_artifacts","ml_challenger_proposals"}.issubset(tables))


if __name__=="__main__":unittest.main()
