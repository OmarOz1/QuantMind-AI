#!/usr/bin/env python3
"""Run and audit QuantMind Phase 5 machine-learning research."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

from quantmind_research.engine import REGISTRY, record_independent_review
from quantmind_research.feedback import record_validated_lesson
from quantmind_research.ml_engine import (DEFAULT_MODELS,DEFAULT_REPORTS,approve_challenger,initialize_ml_registry,
    list_challenger_proposals,list_ml_attempts,record_interrupted_ml_run,run_ml_experiment,verify_artifact)


def main() -> int:
    p=argparse.ArgumentParser(description="Leakage-aware retrospective ML experiments on Treasury debt-rate levels")
    p.add_argument("--registry",type=Path,default=REGISTRY)
    p.add_argument("--reports",type=Path,default=DEFAULT_REPORTS)
    p.add_argument("--models",type=Path,default=DEFAULT_MODELS)
    sub=p.add_subparsers(dest="command",required=True)
    run=sub.add_parser("run",help="Run nested chronological ML model comparison")
    from quantmind_research.ml_engine import DEFAULT_DATA,RANDOM_SEED
    run.add_argument("--data",type=Path,default=DEFAULT_DATA)
    run.add_argument("--series",default="Treasury Bills")
    run.add_argument("--seed",type=int,default=RANDOM_SEED)
    listing=sub.add_parser("list",help="List parent ML experiments")
    attempts=sub.add_parser("attempts",help="List every registered candidate/config attempt")
    attempts.add_argument("experiment_id",nargs="?")
    review=sub.add_parser("review",help="Record independent review; two distinct approvals validate the run")
    review.add_argument("experiment_id");review.add_argument("--reviewer",required=True);review.add_argument("--verdict",choices=["approved","rejected"],required=True);review.add_argument("--notes",required=True)
    feedback=sub.add_parser("feedback",help="Record a scope-limited lesson after two independent approvals")
    feedback.add_argument("experiment_id");feedback.add_argument("--lesson",required=True);feedback.add_argument("--knowledge-db",type=Path,required=True)
    proposals=sub.add_parser("proposals",help="List champion-challenger proposals")
    approve=sub.add_parser("approve",help="Promote a challenger after independent validation and explicit human approval")
    approve.add_argument("proposal_id");approve.add_argument("--human-approver",required=True);approve.add_argument("--approval-note",required=True)
    verify=sub.add_parser("verify-artifact",help="Verify stored artifact SHA-256 and loadability")
    verify.add_argument("artifact_path",type=Path);verify.add_argument("--sha256",required=True)
    args=p.parse_args()
    try:
        initialize_ml_registry(args.registry)
        if args.command=="run":
            try:r=run_ml_experiment(args.data,series=args.series,seed=args.seed,registry_path=args.registry,report_root=args.reports,model_root=args.models)
            except Exception as exc:
                failure=record_interrupted_ml_run(data_path=args.data,series=args.series,seed=args.seed,registry_path=args.registry,report_root=args.reports,reason=f"{type(exc).__name__}: {exc}")
                print(json.dumps(failure,indent=2));return 2
            print(json.dumps({"experiment_id":r["experiment_id"],"status":r["status"],"modeled_observations":r["modeled_observations"],"modeling_range":[r["modeling_start"],r["modeling_end"]],"excluded_phase4_test_from":r["phase4_test_start"],"excluded_observations":r["excluded_observations"],"challenger":r["champion_challenger"],"artifact":r["artifact"],"failures":r["failures"],"report_path":r["report_path"]},indent=2))
        elif args.command=="list":
            from quantmind_research.engine import list_experiments
            print(json.dumps([x for x in list_experiments(args.registry) if "ml_experiments" in x["report_path"]],indent=2))
        elif args.command=="attempts":print(json.dumps(list_ml_attempts(args.experiment_id,args.registry),indent=2))
        elif args.command=="review":print(json.dumps(record_independent_review(args.experiment_id,args.reviewer,args.verdict,args.notes,args.registry),indent=2))
        elif args.command=="feedback":print(json.dumps(record_validated_lesson(args.experiment_id,args.lesson,registry_path=args.registry,knowledge_path=args.knowledge_db),indent=2))
        elif args.command=="proposals":print(json.dumps(list_challenger_proposals(args.registry),indent=2))
        elif args.command=="approve":print(json.dumps(approve_challenger(args.proposal_id,args.human_approver,args.approval_note,registry_path=args.registry),indent=2))
        elif args.command=="verify-artifact":print(json.dumps(verify_artifact(args.artifact_path,args.sha256),indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"error":f"{type(exc).__name__}: {exc}"},indent=2),file=sys.stderr);return 2


if __name__=="__main__":raise SystemExit(main())
