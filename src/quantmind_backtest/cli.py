"""Shared command-line plumbing for scripts/backtest.py and scripts/paper_trade.py."""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from .costs import CostModel
from .data import BarSeries, load_processed, synthetic_series
from .markets import MARKETS, get_market
from .risk import RiskConfig
from .strategies import STRATEGIES

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORT_ROOT = PROJECT_ROOT / "reports" / "backtests"


def add_data_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("data")
    src = g.add_mutually_exclusive_group(required=True)
    src.add_argument("--data", type=Path, help="Processed CSV from market_data.py import-csv (needs its .manifest.json)")
    src.add_argument("--synthetic", metavar="SYMBOL", help="Generate labelled synthetic prices instead (testing only)")
    g.add_argument("--market", choices=sorted(MARKETS), help="US or EGX; defaults to the file's manifest, or US for --synthetic")
    g.add_argument("--start", help="First date to use, YYYY-MM-DD")
    g.add_argument("--end", help="Last date to use, YYYY-MM-DD")
    g.add_argument("--sessions", type=int, default=2000, help="Synthetic sessions to generate (default 2000)")
    g.add_argument("--seed", type=int, default=7, help="Synthetic generator seed")


def add_cost_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("costs (basis points; 1 bp = 0.01%%). Omitted values use the market defaults")
    g.add_argument("--commission-bps", type=float)
    g.add_argument("--min-commission", type=float, help="Minimum fee per order in account currency")
    g.add_argument("--spread-bps", type=float, help="Full bid-ask spread; half is paid on each fill")
    g.add_argument("--slippage-bps", type=float)
    g.add_argument("--sell-tax-bps", type=float, help="Stamp duty or transaction tax on sells")


def add_risk_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("risk controls (fractions, e.g. 0.1 = 10%%)")
    g.add_argument("--max-weight", type=float, default=1.0, help="Largest share of the account in the position")
    g.add_argument("--vol-target", type=float, help="Scale down exposure when realized volatility exceeds this, e.g. 0.20")
    g.add_argument("--vol-lookback", type=int, default=20)
    g.add_argument("--stop-loss", type=float, help="Exit if price falls this far below the average entry")
    g.add_argument("--trailing-stop", type=float, help="Exit if price falls this far below its peak since entry")
    g.add_argument("--max-dd-halt", type=float, help="Kill switch: go flat and stop if the account falls this far from its peak")
    g.add_argument("--rebalance-threshold", type=float, default=0.05, help="Ignore weight changes smaller than this")
    g.add_argument("--reentry-cooldown", type=int, default=20, help="Sessions to wait after a stop before re-entering (default 20)")
    g.add_argument("--capital", type=float, default=100_000.0, help="Starting capital in account currency")
    shares = g.add_mutually_exclusive_group()
    shares.add_argument("--fractional", dest="fractional", action="store_true", default=None, help="Allow fractional shares")
    shares.add_argument("--whole-shares", dest="fractional", action="store_false", help="Whole shares only (default)")


def add_strategy_args(p: argparse.ArgumentParser, allow_all: bool = False) -> None:
    choices = list(STRATEGIES) + (["all"] if allow_all else [])
    p.add_argument("--strategy", required=True, choices=choices)
    p.add_argument("--params", default="{}", help='JSON parameters, e.g. \'{"fast": 20, "slow": 100}\'')


def load_series(args: argparse.Namespace) -> BarSeries:
    if args.synthetic:
        market = args.market or "US"
        series = synthetic_series(args.synthetic.upper(), market, sessions=args.sessions, seed=args.seed)
    else:
        series = load_processed(args.data, args.market)
    if args.start or args.end:
        series = series.slice(args.start, args.end)
    return series


def costs_from(args: argparse.Namespace, market_code: str) -> CostModel:
    base = get_market(market_code).default_costs
    overrides = {k: getattr(args, a) for k, a in (("commission_bps", "commission_bps"), ("min_commission", "min_commission"),
                 ("spread_bps", "spread_bps"), ("slippage_bps", "slippage_bps"), ("sell_tax_bps", "sell_tax_bps"))
                 if getattr(args, a) is not None}
    return replace(base, **overrides)


def risk_from(args: argparse.Namespace) -> RiskConfig:
    return RiskConfig(max_position_weight=args.max_weight, vol_target_annual=args.vol_target, vol_lookback=args.vol_lookback,
                      stop_loss_pct=args.stop_loss, trailing_stop_pct=args.trailing_stop, max_drawdown_halt=args.max_dd_halt,
                      rebalance_threshold=args.rebalance_threshold, reentry_cooldown_sessions=args.reentry_cooldown)


def parse_params(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"--params must be JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise SystemExit("--params must be a JSON object")
    return value


def run_dir(symbol: str, market: str, label: str, root: Path = REPORT_ROOT) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = root / f"{stamp}_{market}_{symbol}_{label}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def dump(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False, default=str) + "\n", encoding="utf-8")
