"""Performance, risk, cost and trade statistics for a simulated equity curve.

Conventions: returns are decimals; volatility is annualized with the market's
sessions-per-year; CAGR uses elapsed calendar time; Sharpe and Sortino use a
zero risk-free rate unless one is supplied; max drawdown is non-positive.
"""

from __future__ import annotations

from datetime import date
import math
from typing import Any


def daily_returns(equity: list[float]) -> list[float]:
    return [b / a - 1 if a > 0 else 0.0 for a, b in zip(equity, equity[1:])]


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _stdev(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def moments(returns: list[float]) -> dict[str, float]:
    """Sample skewness and (non-excess) kurtosis, used by the deflated Sharpe test."""
    n = len(returns)
    if n < 4:
        return {"skew": 0.0, "kurtosis": 3.0}
    m = _mean(returns)
    sd = math.sqrt(sum((r - m) ** 2 for r in returns) / n)
    if sd == 0:
        return {"skew": 0.0, "kurtosis": 3.0}
    skew = sum((r - m) ** 3 for r in returns) / n / sd ** 3
    kurt = sum((r - m) ** 4 for r in returns) / n / sd ** 4
    return {"skew": skew, "kurtosis": kurt}


def drawdown_series(equity: list[float]) -> list[float]:
    peak, out = 0.0, []
    for e in equity:
        peak = max(peak, e)
        out.append(e / peak - 1 if peak > 0 else 0.0)
    return out


def performance(*, dates: list[str], equity: list[float], weights: list[float], fills: list[dict[str, Any]],
                sessions_per_year: int, initial_capital: float, risk_free_annual: float = 0.0) -> dict[str, Any]:
    if len(equity) < 2:
        raise ValueError("Need at least two sessions")
    rets = daily_returns(equity)
    years = max((date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days / 365.2425, 1 / 365.2425)
    total = equity[-1] / initial_capital - 1
    cagr = (equity[-1] / initial_capital) ** (1 / years) - 1 if equity[-1] > 0 else -1.0
    sd = _stdev(rets)
    rf_daily = (1 + risk_free_annual) ** (1 / sessions_per_year) - 1
    excess = [r - rf_daily for r in rets]
    sharpe = _mean(excess) / sd * math.sqrt(sessions_per_year) if sd > 0 else None
    downside = [min(r, 0.0) for r in excess]
    dd_dev = math.sqrt(sum(d * d for d in downside) / len(downside)) if downside else 0.0
    sortino = _mean(excess) / dd_dev * math.sqrt(sessions_per_year) if dd_dev > 0 else None
    dds = drawdown_series(equity)
    max_dd = min(dds)
    longest = current = 0
    for d in dds:
        current = current + 1 if d < 0 else 0
        longest = max(longest, current)
    traded = sum(f["notional"] for f in fills)
    avg_equity = _mean(equity)
    fees = sum(f["fees"] for f in fills)
    friction = sum(f["slippage_and_spread_cost"] for f in fills)
    m = moments(rets)
    return {
        "final_equity": equity[-1],
        "total_return": total,
        "cagr": cagr,
        "annual_volatility": sd * math.sqrt(sessions_per_year),
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": max_dd,
        "longest_drawdown_sessions": longest,
        "calmar": cagr / abs(max_dd) if max_dd < 0 else None,
        "exposure_avg_weight": _mean(weights),
        "time_in_market": sum(1 for w in weights if w > 0) / len(weights),
        "annual_turnover": traded / avg_equity / years if avg_equity > 0 else 0.0,
        "orders": len(fills),
        "total_fees": fees,
        "total_spread_slippage": friction,
        "total_costs": fees + friction,
        "costs_pct_of_initial_capital": (fees + friction) / initial_capital,
        "best_day": max(rets),
        "worst_day": min(rets),
        "positive_days": sum(1 for r in rets if r > 0) / len(rets),
        "daily_skew": m["skew"],
        "daily_kurtosis": m["kurtosis"],
        "sessions": len(equity),
        "years": years,
        "sessions_per_year": sessions_per_year,
        "risk_free_annual": risk_free_annual,
    }


def trade_statistics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [t for t in trades if not t.get("open")]
    if not closed:
        return {"closed_trades": 0, "win_rate": None, "avg_win": None, "avg_loss": None, "profit_factor": None,
                "expectancy": None, "avg_sessions_held": None, "largest_loss": None, "largest_win": None}
    wins = [t["pnl"] for t in closed if t["pnl"] > 0]
    losses = [t["pnl"] for t in closed if t["pnl"] <= 0]
    gross_loss = -sum(losses)
    return {
        "closed_trades": len(closed),
        "win_rate": len(wins) / len(closed),
        "avg_win": _mean(wins) if wins else None,
        "avg_loss": _mean(losses) if losses else None,
        "avg_win_return": _mean([t["return"] for t in closed if t["pnl"] > 0]) if wins else None,
        "avg_loss_return": _mean([t["return"] for t in closed if t["pnl"] <= 0]) if losses else None,
        "profit_factor": sum(wins) / gross_loss if gross_loss > 0 else None,
        "expectancy": _mean([t["pnl"] for t in closed]),
        "avg_sessions_held": _mean([t["sessions_held"] for t in closed]),
        "largest_win": max(wins) if wins else None,
        "largest_loss": min(losses) if losses else None,
    }
