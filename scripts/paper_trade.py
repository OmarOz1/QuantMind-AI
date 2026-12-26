"""Phase 8 paper trading: a fake account that only trades bars newer than its start date.

Daily routine (Windows CMD, from D:\\QuantMind-AI):
  1. Import the updated price file with market_data.py import-csv (it creates a new processed CSV).
  2. python scripts\\paper_trade.py step --account reports\\paper\\comi_momentum.json --data <new processed csv>
  3. python scripts\\paper_trade.py status --account reports\\paper\\comi_momentum.json

Start an account:
  python scripts\\paper_trade.py init --account reports\\paper\\comi_momentum.json --data <processed csv> --strategy momentum

No broker connection. No real orders. Ever.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_backtest.cli import add_cost_args, add_data_args, add_risk_args, add_strategy_args, costs_from, load_series, parse_params, risk_from  # noqa: E402
from quantmind_backtest.paper import DataRevisionError, init_account, load_account, status, step  # noqa: E402


def _print_status(st: dict) -> None:
    print(f"{st['strategy']} on {st['symbol']} ({st['market']})" + ("  [SYNTHETIC DATA]" if st["synthetic_data"] else ""))
    print(f"  Forward test started after {st['forward_start_after']}; last bar {st['last_bar'] or 'none yet'}; "
          f"{st['sessions_traded']} session(s) traded")
    if "equity" not in st:
        print("  " + st["message"])
        return
    print(f"  Equity {st['equity']:,.2f} {st['currency']}  ({st['return_since_start']:+.2%} since start"
          + (f"; buy and hold {st['buy_and_hold_return_since_start']:+.2%}" if "buy_and_hold_return_since_start" in st else "") + ")")
    print(f"  Cash {st['cash']:,.2f}, shares {st['shares']:g}" + ("  HALTED by drawdown kill switch" if st["halted"] else ""))
    print(f"  Next open: {st['next_open_order']}")
    for f in st.get("recent_fills", [])[-3:]:
        print(f"    {f['date']} {f['side'].upper()} {f['quantity']:g} @ {f['fill_price']:.4f} (fees {f['fees']:.2f}, {f['reason']})")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Create a paper account that trades only bars after the data's last date")
    init.add_argument("--account", type=Path, required=True)
    init.add_argument("--force", action="store_true", help="Overwrite an existing account file")
    add_data_args(init); add_strategy_args(init); add_cost_args(init); add_risk_args(init)
    stp = sub.add_parser("step", help="Process new bars from an updated data file")
    stp.add_argument("--account", type=Path, required=True)
    stp.add_argument("--accept-revision", action="store_true", help="Continue even though an already-used bar changed")
    add_data_args(stp)
    stat = sub.add_parser("status", help="Show the account")
    stat.add_argument("--account", type=Path, required=True)
    stat.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "init":
        series = load_series(args)
        acct = init_account(args.account, series, args.strategy, parse_params(args.params),
                            costs=costs_from(args, series.market), risk=risk_from(args),
                            initial_capital=args.capital, fractional=args.fractional, overwrite=args.force)
        print(f"Created {args.account}: {acct['strategy']['label']} on {acct['symbol']} ({acct['market']}), "
              f"{acct['initial_capital']:,.0f} {acct['currency']}. Trades only bars after {acct['forward_start_after']}.")
    elif args.command == "step":
        try:
            result = step(args.account, load_series(args), accept_revision=args.accept_revision)
        except DataRevisionError as exc:
            raise SystemExit(f"Stopped: {exc}") from exc
        print(f"Processed {result['new_bars']} new bar(s), {len(result['new_fills'])} fill(s).")
        _print_status(result["status"])
    else:
        st = status(load_account(args.account))
        print(json.dumps(st, indent=2, default=str)) if args.json else _print_status(st)


if __name__ == "__main__":
    main()
