"""Event-by-event daily simulator shared by backtests and paper trading.

Timeline for each bar t:
  open(t):  fill the order decided at close(t-1), paying spread, slippage, fees
  close(t): mark the account to market, apply risk rules, compute the next order
No order can ever fill at the price that produced its signal.

Long-only and unlevered: cash never goes negative and no shorting is modelled.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any

from .costs import CostModel
from .data import Bar, BarSeries
from .markets import Market, get_market
from .metrics import performance, trade_statistics
from .risk import RiskConfig, realized_vol
from .strategies import Strategy, make_strategy


@dataclass
class AccountState:
    cash: float
    shares: float = 0.0
    pending_target: float | None = None
    pending_reason: str = "signal"
    peak_equity: float = 0.0
    halted: bool = False
    stop_lock: bool = False
    stop_lock_sessions: int = 0
    position_peak_close: float = 0.0
    episode_cost: float = 0.0          # cash spent buying in the current round trip (incl. fees)
    episode_proceeds: float = 0.0      # cash received selling in the current round trip (net of fees)
    episode_shares_bought: float = 0.0
    episode_start: str | None = None
    episode_sessions: int = 0
    last_date: str | None = None
    fills: list[dict[str, Any]] = field(default_factory=list)
    trades: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AccountState":
        return cls(**data)


class Simulator:
    def __init__(self, market: Market, costs: CostModel, risk: RiskConfig, initial_capital: float,
                 *, fractional: bool | None = None, state: AccountState | None = None):
        if initial_capital <= 0:
            raise ValueError("initial_capital must be positive")
        self.market = market
        self.costs = costs
        self.risk = risk
        self.initial_capital = initial_capital
        self.fractional = market.fractional_shares if fractional is None else fractional
        self.state = state or AccountState(cash=initial_capital, peak_equity=initial_capital)

    # -- order execution at the open -------------------------------------------------
    def _round(self, qty: float) -> float:
        return qty if self.fractional else math.floor(qty + 1e-9)

    def _execute(self, bar: Bar, target: float, reason: str) -> None:
        s = self.state
        equity_open = s.cash + s.shares * bar.open
        current_value = s.shares * bar.open
        current_weight = current_value / equity_open if equity_open > 0 else 0.0
        going_flat = target == 0 and s.shares > 0
        opening = s.shares == 0 and target > 0
        if not (going_flat or opening) and abs(target - current_weight) < self.risk.rebalance_threshold:
            return
        desired_value = target * equity_open
        if desired_value > current_value:
            fill = self.costs.fill_price("buy", bar.open)
            qty = self._round((desired_value - current_value) / fill)
            # shrink until affordable including fees
            while qty > 0 and qty * fill + self.costs.fees("buy", qty * fill) > s.cash + 1e-9:
                qty = self._round(qty * 0.999) if self.fractional else qty - 1
            if qty <= 0:
                return
            notional = qty * fill
            fee = self.costs.fees("buy", notional)
            s.cash -= notional + fee
            if s.shares == 0:
                s.episode_start = bar.date
                s.episode_sessions = 0
                s.episode_cost = s.episode_proceeds = s.episode_shares_bought = 0.0
                s.position_peak_close = bar.open
            s.shares += qty
            s.episode_cost += notional + fee
            s.episode_shares_bought += qty
            side = "buy"
        else:
            fill = self.costs.fill_price("sell", bar.open)
            qty = s.shares if target == 0 else min(s.shares, self._round((current_value - desired_value) / bar.open))
            if qty <= 0:
                return
            notional = qty * fill
            fee = self.costs.fees("sell", notional)
            s.cash += notional - fee
            s.shares -= qty
            if abs(s.shares) < 1e-9:
                s.shares = 0.0
            s.episode_proceeds += notional - fee
            side = "sell"
        s.fills.append({
            "date": bar.date, "side": side, "quantity": qty, "reference_price": bar.open,
            "fill_price": fill, "notional": notional, "fees": fee,
            "slippage_and_spread_cost": abs(fill - bar.open) * qty, "reason": reason,
        })
        if side == "sell" and s.shares == 0:
            self._close_trade(bar.date)

    def _close_trade(self, exit_date: str, *, open_trade: bool = False, mark_value: float = 0.0) -> dict[str, Any]:
        s = self.state
        proceeds = s.episode_proceeds + mark_value
        pnl = proceeds - s.episode_cost
        trade = {
            "entry_date": s.episode_start, "exit_date": exit_date, "sessions_held": s.episode_sessions,
            "cost_basis": s.episode_cost, "proceeds": proceeds, "pnl": pnl,
            "return": pnl / s.episode_cost if s.episode_cost else 0.0, "open": open_trade,
        }
        if not open_trade:
            s.trades.append(trade)
            s.episode_cost = s.episode_proceeds = s.episode_shares_bought = 0.0
            s.episode_start = None
            s.episode_sessions = 0
        return trade

    # -- one bar ----------------------------------------------------------------------
    def process_bar(self, bar: Bar, raw_target: float, closes_so_far: list[float]) -> dict[str, Any]:
        s = self.state
        if s.last_date is not None and bar.date <= s.last_date:
            raise ValueError(f"Bar {bar.date} is not after the last processed bar {s.last_date}")
        if s.pending_target is not None:
            self._execute(bar, s.pending_target, s.pending_reason)
            s.pending_target = None
        if s.shares > 0:
            s.episode_sessions += 1
            s.position_peak_close = max(s.position_peak_close, bar.close)
        equity = s.cash + s.shares * bar.close
        s.peak_equity = max(s.peak_equity, equity)
        weight = s.shares * bar.close / equity if equity > 0 else 0.0

        target, reason, notes = self._decide(bar, raw_target, closes_so_far, equity)
        s.pending_target, s.pending_reason = target, reason
        s.last_date = bar.date
        record = {"date": bar.date, "close": bar.close, "equity": equity, "cash": s.cash, "shares": s.shares,
                  "weight": weight, "raw_target": raw_target, "next_target": target, "reason": reason, "notes": notes}
        s.history.append(record)
        return record

    def _decide(self, bar: Bar, raw_target: float, closes: list[float], equity: float) -> tuple[float, str, list[str]]:
        s, r = self.state, self.risk
        notes: list[str] = []
        if s.halted:
            return 0.0, "halted", ["drawdown halt active"]
        if r.max_drawdown_halt is not None and equity <= s.peak_equity * (1 - r.max_drawdown_halt):
            s.halted = True
            return 0.0, "halted", [f"account drawdown exceeded {r.max_drawdown_halt:.0%}; trading stopped"]
        if s.stop_lock:
            s.stop_lock_sessions += 1
            if raw_target == 0 or s.stop_lock_sessions > r.reentry_cooldown_sessions:
                s.stop_lock = False
        if s.shares > 0 and s.episode_shares_bought > 0:
            avg_entry = s.episode_cost / s.episode_shares_bought
            if r.stop_loss_pct is not None and bar.close <= avg_entry * (1 - r.stop_loss_pct):
                s.stop_lock, s.stop_lock_sessions = True, 0
                return 0.0, "stop_loss", [f"close {bar.close:.4f} below stop {avg_entry * (1 - r.stop_loss_pct):.4f}"]
            if r.trailing_stop_pct is not None and bar.close <= s.position_peak_close * (1 - r.trailing_stop_pct):
                s.stop_lock, s.stop_lock_sessions = True, 0
                return 0.0, "trailing_stop", [f"close fell {r.trailing_stop_pct:.0%} from {s.position_peak_close:.4f}"]
        if s.stop_lock:
            return 0.0, "stop_lock", ["waiting for strategy to reset after a stop"]
        target = raw_target
        if target > 0 and r.vol_target_annual is not None:
            vol = realized_vol(closes, r.vol_lookback, self.market.sessions_per_year)
            if vol and vol > r.vol_target_annual:
                target *= r.vol_target_annual / vol
                notes.append(f"vol scaled: realized {vol:.1%} vs target {r.vol_target_annual:.1%}")
        return min(target, r.max_position_weight), "signal", notes

    def open_trade_snapshot(self) -> dict[str, Any] | None:
        s = self.state
        if s.shares <= 0 or not s.history:
            return None
        last_close = s.history[-1]["close"]
        mark = s.shares * self.costs.fill_price("sell", last_close)
        mark -= self.costs.fees("sell", mark)
        return self._close_trade(s.history[-1]["date"], open_trade=True, mark_value=mark)


def simulate(series: BarSeries, strategy: Strategy, *, market: Market | None = None, costs: CostModel | None = None,
             risk: RiskConfig | None = None, initial_capital: float = 100_000.0,
             fractional: bool | None = None) -> dict[str, Any]:
    """Run one strategy over one symbol and return a JSON-serializable result."""
    market = market or get_market(series.market)
    costs = market.default_costs if costs is None else costs
    risk = risk or RiskConfig()
    closes = series.closes
    targets = strategy.targets(closes)
    sim = Simulator(market, costs, risk, initial_capital, fractional=fractional)
    for i, bar in enumerate(series.bars):
        sim.process_bar(bar, targets[i], closes[: i + 1])
    state = sim.state
    open_trade = sim.open_trade_snapshot()
    perf = performance(
        dates=[h["date"] for h in state.history],
        equity=[h["equity"] for h in state.history],
        weights=[h["weight"] for h in state.history],
        fills=state.fills,
        sessions_per_year=market.sessions_per_year,
        initial_capital=initial_capital,
    )
    return {
        "symbol": series.symbol,
        "market": market.code,
        "currency": market.currency,
        "synthetic_data": series.synthetic,
        "price_basis": series.price_basis,
        "source": series.source,
        "start": series.bars[0].date,
        "end": series.bars[-1].date,
        "sessions": len(series.bars),
        "strategy": strategy.to_dict(),
        "costs": costs.to_dict(),
        "risk": risk.to_dict(),
        "initial_capital": initial_capital,
        "fractional_shares": sim.fractional,
        "execution": "signal at close t, fill at open t+1 with half-spread + slippage + fees",
        "metrics": perf,
        "trade_stats": trade_statistics(state.trades),
        "open_trade": open_trade,
        "halted": state.halted,
        "fills": state.fills,
        "trades": state.trades,
        "curve": [{"date": h["date"], "equity": h["equity"], "weight": h["weight"]} for h in state.history],
    }


def backtest(series: BarSeries, strategy_name: str, params: dict[str, Any] | None = None, *,
             costs: CostModel | None = None, risk: RiskConfig | None = None,
             initial_capital: float = 100_000.0, fractional: bool | None = None,
             include_benchmark: bool = True) -> dict[str, Any]:
    """Strategy result plus a buy-and-hold benchmark on the same data and costs."""
    market = get_market(series.market)
    strategy = make_strategy(strategy_name, params)
    result = simulate(series, strategy, market=market, costs=costs, risk=risk,
                      initial_capital=initial_capital, fractional=fractional)
    if include_benchmark:
        bench = simulate(series, make_strategy("buy_and_hold"), market=market, costs=costs,
                         risk=RiskConfig(rebalance_threshold=1 - 1e-9), initial_capital=initial_capital,
                         fractional=fractional)
        result["benchmark"] = {
            "label": "Buy and hold " + series.symbol,
            "metrics": bench["metrics"],
            "curve": bench["curve"],
        }
        sm, bm = result["metrics"], bench["metrics"]
        result["vs_benchmark"] = {
            "excess_cagr": sm["cagr"] - bm["cagr"],
            "sharpe_difference": (sm["sharpe"] or 0) - (bm["sharpe"] or 0),
            "max_drawdown_improvement": sm["max_drawdown"] - bm["max_drawdown"],
            "beats_on_return": sm["cagr"] > bm["cagr"],
            "beats_on_risk_adjusted": (sm["sharpe"] or -9) > (bm["sharpe"] or -9),
        }
    return result
