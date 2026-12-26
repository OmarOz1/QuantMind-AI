"""Risk overlay applied between a strategy's raw target and the order sent.

Order of application at each close:
1. Account drawdown halt: if equity falls max_drawdown_halt below its peak,
   go flat and stop trading for the rest of the run (a "kill switch").
2. Stop-loss / trailing stop on the open position. After a stop, re-entry is
   blocked until the strategy itself goes flat (target 0) at least once, or
   until reentry_cooldown_sessions have passed, so a stop is not immediately
   undone by the same signal but also cannot lock a strategy out forever.
3. Volatility targeting: scale exposure down when recent realized volatility
   exceeds vol_target_annual (never levers up above 1).
4. Cap at max_position_weight.
5. Rebalance threshold: skip small weight changes to save costs.

Everything is evaluated on the close and executed at the next open, like signals.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math


@dataclass(frozen=True)
class RiskConfig:
    max_position_weight: float = 1.0
    vol_target_annual: float | None = None
    vol_lookback: int = 20
    stop_loss_pct: float | None = None
    trailing_stop_pct: float | None = None
    max_drawdown_halt: float | None = None
    rebalance_threshold: float = 0.05
    reentry_cooldown_sessions: int = 20

    def __post_init__(self) -> None:
        if not 0 < self.max_position_weight <= 1:
            raise ValueError("max_position_weight must be in (0, 1]; leverage is out of scope")
        for name in ("stop_loss_pct", "trailing_stop_pct", "max_drawdown_halt"):
            value = getattr(self, name)
            if value is not None and not 0 < value < 1:
                raise ValueError(f"{name} must be a fraction between 0 and 1, e.g. 0.1 for 10%")
        if self.vol_target_annual is not None and self.vol_target_annual <= 0:
            raise ValueError("vol_target_annual must be positive")
        if self.vol_lookback < 2:
            raise ValueError("vol_lookback must be at least 2")
        if self.reentry_cooldown_sessions < 1:
            raise ValueError("reentry_cooldown_sessions must be at least 1")
        if not 0 <= self.rebalance_threshold < 1:
            raise ValueError("rebalance_threshold must be in [0, 1)")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "RiskConfig":
        return cls(**(data or {}))


def realized_vol(closes: list[float], lookback: int, sessions_per_year: int) -> float | None:
    """Annualized close-to-close volatility over the last `lookback` returns."""
    if len(closes) <= lookback:
        return None
    window = closes[-lookback - 1:]
    rets = [b / a - 1 for a, b in zip(window, window[1:])]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(sessions_per_year)
