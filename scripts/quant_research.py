#!/usr/bin/env python3
"""Run Treasury-rate experiments and daily market benchmark comparisons."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

from quantmind_research.market_benchmarks import SOURCE, benchmark_report


def main() -> int:
    parser=argparse.ArgumentParser(description="QuantMind retrospective quantitative research engine")
    parser.add_argument("--registry",type=Path)
    parser.add_argument("--reports",type=Path)
    sub=parser.add_subparsers(dest="command",required=True)
    run=sub.add_parser("run",help="Run full descriptive and retrospective forecast experiment")
    run.add_argument("--data",type=Path)
    run.add_argument("--series",default="Treasury Bills")
    run.add_argument("--seed",type=int,default=20261203)
    listing=sub.add_parser("list",help="List persistent experiment records")
    review=sub.add_parser("review",help="Record one independent review; two approvals are required for validation")
    review.add_argument("experiment_id")
    review.add_argument("--reviewer",required=True)
    review.add_argument("--verdict",choices=["approved","rejected"],required=True)
    review.add_argument("--notes",required=True)
    feedback=sub.add_parser("feedback",help="Record a lesson after two independent approvals")
    feedback.add_argument("experiment_id")
    feedback.add_argument("--lesson",required=True)
    feedback.add_argument("--knowledge-db",type=Path,required=True)
    benchmark=sub.add_parser("benchmark",help="Compare daily historical returns with the U.S. market and T-bills")
    factors=benchmark.add_mutually_exclusive_group(required=True)
    factors.add_argument("--factors",type=Path,help="Local Kenneth French daily factors ZIP")
    factors.add_argument("--download",action="store_true",help="Fetch the public Dartmouth ZIP once")
    benchmark.add_argument("--start",help="First calendar date, YYYY-MM-DD, for a benchmark-only run")
    benchmark.add_argument("--end",help="Last calendar date, YYYY-MM-DD, for a benchmark-only run")
    benchmark.add_argument("--strategy-csv",type=Path,help="Backtest output with date and decimal return columns")
    args=parser.parse_args()
    try:
        if args.command=="benchmark":
            if args.download:
                with urlopen(SOURCE, timeout=30) as response:
                    raw_factors=response.read(8 * 1024 * 1024 + 1)
                if len(raw_factors) > 8 * 1024 * 1024:
                    raise ValueError("Factor archive is unexpectedly large")
            else:
                raw_factors=args.factors.read_bytes()
            strategy=args.strategy_csv.read_bytes() if args.strategy_csv else None
            result=benchmark_report(raw_factors,strategy_csv=strategy,start=args.start,end=args.end)
            print(json.dumps(result,indent=2,allow_nan=False))
            return 0
        from quantmind_research.engine import DEFAULT_DATA, REGISTRY, REPORTS, list_experiments, record_failed_experiment, record_independent_review, run_experiment
        from quantmind_research.feedback import record_validated_lesson
        args.registry = args.registry if args.registry is not None else REGISTRY
        args.reports = args.reports if args.reports is not None else REPORTS
        if args.command=="run":
            args.data = args.data if args.data is not None else DEFAULT_DATA
            try:
                result=run_experiment(args.data,series=args.series,seed=args.seed,registry_path=args.registry,report_root=args.reports)
            except Exception as exc:
                failure=record_failed_experiment(exc,data_path=args.data,series=args.series,seed=args.seed,registry_path=args.registry,report_root=args.reports)
                print(json.dumps(failure,indent=2))
                return 2
            output={"experiment_id":result["experiment_id"],"status":result["status"],"series":result["series"],"observation_count":result["observation_count"],"date_range":[result["date_start"],result["date_end"]],"selected_model":result["forecast_experiment"]["selected_by_validation"],"test_metrics":result["forecast_experiment"]["test_metrics"],"monte_carlo_quantiles":result["monte_carlo_scenarios"]["final_level_quantiles_percent"],"report_path":result["report_path"],"experiment_json_path":result["experiment_json_path"],"registry":result["registry"]}
            print(json.dumps(output,indent=2))
        elif args.command=="list":
            print(json.dumps(list_experiments(args.registry),indent=2))
        elif args.command=="review":
            print(json.dumps(record_independent_review(args.experiment_id,args.reviewer,args.verdict,args.notes,args.registry),indent=2))
        elif args.command=="feedback":
            print(json.dumps(record_validated_lesson(args.experiment_id,args.lesson,registry_path=args.registry,knowledge_path=args.knowledge_db),indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"error":f"{type(exc).__name__}: {exc}"},indent=2),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
