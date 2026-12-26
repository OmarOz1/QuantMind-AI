"""Synthetic series validate engine mechanics, not Treasury observations."""
import csv
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

from quantmind_research.engine import forecast_experiment, monte_carlo_scenarios, regime_analysis, run_experiment
from quantmind_research.feedback import record_validated_lesson
from quantmind_research.engine import record_independent_review
from quantmind_knowledge.db import connect, initialize_database


def month_string(index):
    year=2000+(index-1)//12
    month=(index-1)%12+1
    last_day=(date(year+(month==12),1 if month==12 else month+1,1)-date.resolution).day
    return f"{year:04d}-{month:02d}-{last_day:02d}"


class QuantResearchTests(unittest.TestCase):
    def test_walk_forward_selection_does_not_use_test_targets(self):
        values=[3.0+0.015*i+0.11*((i%4)-1.5) for i in range(100)]
        dates=[month_string(i+1) for i in range(len(values))]
        first=forecast_experiment(dates,values)
        changed=values[:80]+[v+100 for v in values[80:]]
        second=forecast_experiment(dates,changed)
        self.assertEqual(first["validation_ranked_models"],second["validation_ranked_models"])
        self.assertEqual(first["selected_by_validation"],second["selected_by_validation"])
        self.assertEqual(first["split"]["test"]["n"],20)
        self.assertEqual(first["test_metrics"]["persistence"]["n"],20)

    def test_monte_carlo_is_seed_reproducible_and_reports_assumptions(self):
        values=[2.0+0.05*i+0.1*((i%3)-1) for i in range(80)]
        a=monte_carlo_scenarios(values,seed=17,paths=200,horizon=12,block_length=3)
        b=monte_carlo_scenarios(values,seed=17,paths=200,horizon=12,block_length=3)
        self.assertEqual(a["final_level_quantiles_percent"],b["final_level_quantiles_percent"])
        self.assertEqual(a["seed"],17)
        self.assertIn("not a forecast",a["interpretation"])

    def test_regime_rule_is_trailing_and_labels_null_warmup(self):
        dates=[month_string(i+1) for i in range(12)]
        values=[1,1,1,1,1,1.4,1.8,2.2,2.6,3,3.4,3.8]
        result=regime_analysis(dates,values,window=6,threshold_pp=.25)
        self.assertEqual(result["classified_observations"],7)
        self.assertEqual(result["counts"]["rising"],7)
        self.assertEqual(result["segments"][0]["start"],dates[5])

    def test_full_run_registry_two_reviews_and_feedback_gate(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            root=Path(tmp)
            data=root/"observations.csv"
            categories=["Treasury Bills","Treasury Notes","Treasury Bonds","Total Marketable"]
            with data.open("w",newline="",encoding="utf-8") as stream:
                writer=csv.DictWriter(stream,fieldnames=["record_date","security_desc","avg_interest_rate_amt"])
                writer.writeheader()
                for idx in range(1,121):
                    for j,name in enumerate(categories):
                        value=2.0+j+0.008*idx+0.12*((idx%6)-2.5)
                        writer.writerow({"record_date":month_string(idx),"security_desc":name,"avg_interest_rate_amt":f"{value:.3f}"})
            registry=root/"experiments.sqlite3"
            report_root=root/"reports"
            run=run_experiment(data,registry_path=registry,report_root=report_root,seed=77)
            self.assertEqual(run["observation_count"],120)
            self.assertTrue(Path(run["report_path"]).is_file())
            self.assertTrue(Path(run["experiment_json_path"]).is_file())
            report=Path(run["report_path"]).read_text(encoding="utf-8")
            self.assertIn("Treasury Bills vs Treasury Notes",report)
            self.assertNotIn("Treasury Bills | Treasury Notes",report)
            self.assertEqual(run["status"],"completed_unreviewed")
            with self.assertRaises(ValueError):
                record_validated_lesson(run["experiment_id"],"Premature lesson",registry_path=registry,knowledge_path=root/"knowledge.db")
            record_independent_review(run["experiment_id"],"Codex Quant Review","approved","Math and causal splits inspected.",registry)
            validated=record_independent_review(run["experiment_id"],"Codex Validation Review","approved","Test holdout was excluded from selection.",registry)
            self.assertEqual(validated["status"],"validated")
            report_text=Path(run["report_path"]).read_text(encoding="utf-8")
            self.assertEqual(report_text.count("## Independent review"),1)
            import json
            stored=json.loads(Path(run["experiment_json_path"]).read_text(encoding="utf-8"))
            self.assertEqual(stored["status"],"validated")
            self.assertEqual(len(stored["independent_reviews"]),2)
            knowledge=root/"knowledge.db"
            initialize_database(knowledge)
            feedback=record_validated_lesson(run["experiment_id"],"Within this single snapshot, this result is limited to one Treasury Bills level series and one final holdout.",registry_path=registry,knowledge_path=knowledge)
            self.assertEqual(feedback["status"],"recorded_or_already_present")
            connection=connect(knowledge)
            try:
                n=connection.execute("select count(*) from journal where title like 'Validated quantitative research lesson %'").fetchone()[0]
            finally:
                connection.close()
            self.assertEqual(n,1)


if __name__=="__main__":
    unittest.main()
