#!/usr/bin/env python3
"""Inspect authorized historical stocks; no external calls."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from quantmind_research.equity import research

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths",nargs="+",type=Path,help="Normalized CSVs with adjacent provenance manifests")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--factors",type=Path,help="Optional authorized local Phase 6 daily factors ZIP")
    parser.add_argument("--output",type=Path,help="Save new JSON report; existing files are never overwritten")
    args=parser.parse_args()
    try:
        result=research(args.paths,args.start,args.end,args.factors)
        output=json.dumps(result,indent=2,allow_nan=False)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with args.output.open("x",encoding="utf-8") as f:
                f.write(output+"\n")
        print(output)
        return 0
    except (ValueError,OSError,KeyError) as e:
        print(f"Research failed: {e}",file=sys.stderr)
        return 2
if __name__=="__main__":
    raise SystemExit(main())
