"""Forward-only paper trading with a fake account.

How it works:
- `init` records the last date in your data. The account only ever trades bars
  AFTER that date, so it is a true forward test: nothing it does can have been
  tuned on the data it trades.
- `step` loads your updated data file, processes every new bar with the same
  Simulator as the backtester (next-open fills, costs, risk rules), and saves
  the account. Run it once per trading day after you import the day's bar.
- If a bar the account already used changes (a data revision), `step` stops
  and asks you to confirm, because silently rewriting history is how forward
  tests turn into backtests.

No broker connection exists or is planned in this module. The "next order"
it prints is what the simulated account will do at the next open.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from .costs import CostModel
from .data import BarSeries
from .engine import AccountState, Simulator
from .markets import get_market
from .metrics import performance, trade_statistics
from .risk import RiskConfig
from .strategies import make_strategy

SCHEMA = "quantmind.paper_account.v1"


class DataRevisionError(RuntimeError):
    pass


def _history_hash(series: BarSeries, through: str) -> str:
    """Fingerprint every bar the account has already relied on (indicators look back far)."""
    h = hashlib.sha256()
    for b in series.bars:
        if b.date > through:
            break
        h.update(f"{b.date}|{b.open:.10g}|{b.close:.10g};".encode())
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _save(path: Path, account: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(account, handle, indent=2)
    os.replace(tmp, path)


def load_account(path: str | Path) -> dict[str, Any]:
    account = json.loads(Path(path).read_text(encoding="utf-8"))
    if account.get("schema") != SCHEMA:
        raise ValueError("Not a QuantMind paper account file")
    return account


def init_account(path: str | Path, series: BarSeries, strategy_name: str, params: dict[str, Any] | None = None, *,
                 costs: CostModel | None = None, risk: RiskConfig | None = None,
                 initial_capital: float = 100_000.0, fractional: bool | None = None,
                 overwrite: bool = False) -> dict[str, Any]:
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} exists; pass overwrite=True (--force) to replace it")
    market = get_market(series.market)
    strategy = make_strategy(strategy_name, params)
    costs = costs or market.default_costs
    risk = risk or RiskConfig()
    sim = Simulator(market, costs, risk, initial_capital, fractional=fractional)
    last = series.bars[-1]
    account = {
        "schema": SCHEMA,
        "created_utc": _now(),
        "symbol": series.symbol,
        "market": market.code,
        "currency": market.currency,
        "synthetic_data": series.synthetic,
        "strategy": strategy.to_dict(),
        "costs": costs.to_dict(),
        "risk": risk.to_dict(),
        "initial_capital": initial_capital,
        "fractional_shares": sim.fractional,
        "forward_start_after": last.date,
        "fingerprints": {last.date: last.close},
        "history_hash": _history_hash(series, last.date),
        "history_hash_through": last.date,
        "benchmark_start_close": None,
        "state": sim.state.to_dict(),
        "log": [{"utc": _now(), "event": "init", "detail": f"Forward test starts after {last.date}"}],
    }
    _save(path, account)
    return account


def _simulator(account: dict[str, Any]) -> Simulator:
    return Simulator(get_market(account["market"]), CostModel(**account["costs"]), RiskConfig.from_dict(account["risk"]),
                     account["initial_capital"], fractional=account["fractional_shares"],
                     state=AccountState.from_dict(account["state"]))


def step(path: str | Path, series: BarSeries, *, accept_revision: bool = False) -> dict[str, Any]:
    path = Path(path)
    account = load_account(path)
    if series.symbol != account["symbol"] or series.market != account["market"]:
        raise ValueError(f"Data is {series.symbol}/{series.market}; account trades {account['symbol']}/{account['market']}")
    by_date = {b.date: b for b in series.bars}
    for day, close in account["fingerprints"].items():
        bar = by_date.get(day)
        if bar is None or abs(bar.close - close) > 1e-9 * max(1.0, abs(close)):
            if not accept_revision:
                raise DataRevisionError(f"Bar {day} changed or disappeared (was {close}, now {bar.close if bar else 'missing'}). "
                                        "Re-run with --accept-revision only if the provider genuinely corrected it.")
            account["log"].append({"utc": _now(), "event": "revision_accepted", "detail": day})
    if _history_hash(series, account["history_hash_through"]) != account["history_hash"] and not accept_revision:
        raise DataRevisionError(f"Price history up to {account['history_hash_through']} differs from what the account "
                                "already used (a revised, added or removed older bar). Re-run with --accept-revision "
                                "only if the provider genuinely corrected it.")
    sim = _simulator(account)
    after = sim.state.last_date or account["forward_start_after"]
    strategy = make_strategy(account["strategy"]["name"], account["strategy"]["params"])
    closes = series.closes
    targets = strategy.targets(closes)
    fills_before = len(sim.state.fills)
    processed = []
    for i, bar in enumerate(series.bars):
        if bar.date <= after:
            continue
        if account["benchmark_start_close"] is None:
            account["benchmark_start_close"] = bar.open
        processed.append(sim.process_bar(bar, targets[i], closes[: i + 1]))
        account["fingerprints"][bar.date] = bar.close
    # keep only a rolling set of fingerprints to bound file size
    keep = sorted(account["fingerprints"])[-30:]
    account["fingerprints"] = {d: account["fingerprints"][d] for d in keep}
    if processed:
        account["history_hash_through"] = processed[-1]["date"]
    account["history_hash"] = _history_hash(series, account["history_hash_through"])
    account["state"] = sim.state.to_dict()
    new_fills = sim.state.fills[fills_before:]
    account["log"].append({"utc": _now(), "event": "step", "detail": f"{len(processed)} new bar(s), {len(new_fills)} fill(s)"})
    _save(path, account)
    return {"new_bars": len(processed), "new_fills": new_fills, "status": status(account)}


def status(account: dict[str, Any]) -> dict[str, Any]:
    sim = _simulator(account)
    s = sim.state
    out: dict[str, Any] = {
        "symbol": account["symbol"], "market": account["market"], "currency": account["currency"],
        "strategy": account["strategy"]["label"], "synthetic_data": account["synthetic_data"],
        "forward_start_after": account["forward_start_after"], "last_bar": s.last_date,
        "sessions_traded": len(s.history), "cash": s.cash, "shares": s.shares, "halted": s.halted,
        "fills": len(s.fills), "closed_trades": trade_statistics(s.trades),
    }
    if not s.history:
        out["message"] = "No new bars yet. Import tomorrow's bar, then run step."
        return out
    last = s.history[-1]
    out["equity"] = last["equity"]
    out["return_since_start"] = last["equity"] / account["initial_capital"] - 1
    if account.get("benchmark_start_close"):
        out["buy_and_hold_return_since_start"] = last["close"] / account["benchmark_start_close"] - 1
    nt = s.pending_target
    current_w = last["weight"]
    if nt is None or abs(nt - current_w) < sim.risk.rebalance_threshold and not (nt == 0 and s.shares > 0) and not (s.shares == 0 and nt > 0):
        out["next_open_order"] = "none (hold)"
    else:
        side = "BUY" if nt > current_w else "SELL"
        out["next_open_order"] = f"{side} to {nt:.0%} invested at next open ({s.pending_reason})"
    if len(s.history) >= 2:
        out["live_metrics"] = performance(dates=[h["date"] for h in s.history], equity=[h["equity"] for h in s.history],
                                          weights=[h["weight"] for h in s.history], fills=s.fills,
                                          sessions_per_year=sim.market.sessions_per_year,
                                          initial_capital=account["initial_capital"])
    out["open_trade"] = sim.open_trade_snapshot()
    out["recent_fills"] = s.fills[-5:]
    return out
