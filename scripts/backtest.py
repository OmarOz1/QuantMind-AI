"""Phase 8 backtesting CLI: run, validate and compare strategies. Research only.

Examples (Windows CMD, from D:\\QuantMind-AI):
  python scripts\\backtest.py strategies
  python scripts\\backtest.py demo
  python scripts\\backtest.py run --synthetic DEMO --strategy sma_cross
  python scripts\\backtest.py validate --data data\\processed\\my_provider\\AAPL\\<run>.csv --strategy all
  python scripts\\backtest.py validate --data data\\processed\\my_provider\\COMI\\<run>.csv --strategy momentum --commission-bps 25 --trailing-stop 0.15
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_backtest.cli import (REPORT_ROOT, add_cost_args, add_data_args, add_risk_args, add_strategy_args,  # noqa: E402
                                    costs_from, dump, load_series, parse_params, risk_from, run_dir)
from quantmind_backtest.dashboard import write_dashboard  # noqa: E402
from quantmind_backtest.data import synthetic_series  # noqa: E402
from quantmind_backtest.engine import backtest  # noqa: E402
from quantmind_backtest.markets import MARKETS, get_market  # noqa: E402
from quantmind_backtest.risk import RiskConfig  # noqa: E402
from quantmind_backtest.strategies import STRATEGIES, make_strategy  # noqa: E402
from quantmind_backtest.validation import validate_strategy  # noqa: E402


def _summary_line(label: str, report: dict) -> str:
    m = report["backtest"]["metrics"]
    wf = report["walk_forward"]
    oos = wf.get("oos_sharpe") if wf.get("available") else None
    return (f"  {label[:52]:<52} {report['verdict']:<28} CAGR {m['cagr']:>7.2%}  Sharpe {m['sharpe'] or 0:>5.2f}  "
            f"MaxDD {m['max_drawdown']:>7.2%}  OOS Sharpe {('%.2f' % oos) if oos is not None else '  n/a'}")


def cmd_strategies(_args) -> None:
    for name in STRATEGIES:
        s = make_strategy(name)
        print(f"{name:<15} {json.dumps(s.params):<52} {s.description}")
    print()
    for code, m in MARKETS.items():
        c = m.default_costs
        print(f"{code:<4} {m.name} ({m.currency}); default costs: commission {c.commission_bps} bp, spread {c.spread_bps} bp, "
              f"slippage {c.slippage_bps} bp, sell tax {c.sell_tax_bps} bp. {m.notes}")


def cmd_run(args) -> None:
    series = load_series(args)
    result = backtest(series, args.strategy, parse_params(args.params), costs=costs_from(args, series.market),
                      risk=risk_from(args), initial_capital=args.capital, fractional=args.fractional)
    m, b, t = result["metrics"], result["benchmark"]["metrics"], result["trade_stats"]
    print(f"{result['strategy']['label']} on {series.symbol} ({series.market}) {result['start']} to {result['end']}"
          + ("  [SYNTHETIC DATA]" if series.synthetic else ""))
    print(f"  CAGR {m['cagr']:.2%} (buy and hold {b['cagr']:.2%})   Sharpe {m['sharpe'] or 0:.2f} ({b['sharpe'] or 0:.2f})   "
          f"Max drawdown {m['max_drawdown']:.2%} ({b['max_drawdown']:.2%})")
    print(f"  {t['closed_trades']} closed trades, win rate {t['win_rate'] if t['win_rate'] is None else format(t['win_rate'], '.0%')}, "
          f"costs paid {m['total_costs']:,.0f} {series.currency}")
    print("  Run 'validate' before believing any of this.")
    if args.output:
        dump(args.output, result)
        print(f"Saved {args.output}")


def cmd_validate(args) -> None:
    series = load_series(args)
    names = list(STRATEGIES) if args.strategy == "all" else [args.strategy]
    params = parse_params(args.params) if args.strategy != "all" else None
    costs, risk = costs_from(args, series.market), risk_from(args)
    spy = get_market(series.market).sessions_per_year
    wf_kwargs = {"train_sessions": round(args.wf_train_years * spy), "test_sessions": round(args.wf_test_years * spy)}
    reports = []
    print(f"Validating on {series.symbol} ({series.market}) {series.bars[0].date} to {series.bars[-1].date}, "
          f"{len(series.bars)} sessions" + ("  [SYNTHETIC DATA]" if series.synthetic else ""))
    for name in names:
        rep = validate_strategy(series, name, params, costs=costs, risk=risk, initial_capital=args.capital, **wf_kwargs)
        reports.append(rep)
        print(_summary_line(rep["backtest"]["strategy"]["label"], rep))
        for c in rep["checks"]:
            if c["status"] != "pass":
                print(f"      {c['status'].upper():<5} {c['check']}: {c['detail']}")
    out = args.out_dir or run_dir(series.symbol, series.market, args.strategy)
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "validation.json", reports)
    html = write_dashboard(reports, out / "dashboard.html")
    print(f"\nSaved {out / 'validation.json'}\nDashboard: {html}")


def cmd_demo(args) -> None:
    """End-to-end check on synthetic US and EGX data. Proves the code runs; proves nothing about markets."""
    root = args.out_dir or (REPORT_ROOT / "demo")
    root.mkdir(parents=True, exist_ok=True)
    risk = RiskConfig(trailing_stop_pct=0.20, max_drawdown_halt=0.35)
    for market, symbol, seed in (("US", "DEMO-US", 11), ("EGX", "DEMO-EGX", 23)):
        series = synthetic_series(symbol, market, sessions=2200, seed=seed, start="2017-06-01",
                                  annual_vol=0.22 if market == "US" else 0.32)
        print(f"\n{market}: synthetic {symbol}, {series.bars[0].date} to {series.bars[-1].date}")
        reports = [validate_strategy(series, name, risk=risk) for name in STRATEGIES]
        for rep in reports:
            print(_summary_line(rep["backtest"]["strategy"]["label"], rep))
        dump(root / f"demo_{market}.json", reports)
        print(f"  Dashboard: {write_dashboard(reports, root / f'demo_{market}.html', title=f'QuantMind demo ({market}, synthetic)')}")
    print("\nAll numbers above come from generated prices. They test the software, not any strategy.")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("strategies", help="List strategies, defaults and market cost assumptions")
    run = sub.add_parser("run", help="Backtest one strategy and print a summary")
    add_data_args(run); add_strategy_args(run); add_cost_args(run); add_risk_args(run)
    run.add_argument("--output", type=Path, help="Save the full result as JSON")
    val = sub.add_parser("validate", help="Backtest + look-ahead, cost stress, walk-forward and multiple-testing checks + dashboard")
    add_data_args(val); add_strategy_args(val, allow_all=True); add_cost_args(val); add_risk_args(val)
    val.add_argument("--out-dir", type=Path, help="Where to save validation.json and dashboard.html")
    val.add_argument("--wf-train-years", type=float, default=3.0, help="Walk-forward training window (default 3). Use 2 with ~5 years of data")
    val.add_argument("--wf-test-years", type=float, default=1.0, help="Walk-forward test window (default 1). Use 0.5 with ~5 years of data")
    demo = sub.add_parser("demo", help="Run everything on synthetic US and EGX data")
    demo.add_argument("--out-dir", type=Path)
    args = parser.parse_args(argv)
    {"strategies": cmd_strategies, "run": cmd_run, "validate": cmd_validate, "demo": cmd_demo}[args.command](args)


if __name__ == "__main__":
    main()
