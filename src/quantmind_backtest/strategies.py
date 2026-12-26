"""Baseline long-only strategies.

Contract: ``targets(closes)`` returns one target weight per bar in [0, 1]
(0 = all cash, 1 = fully invested). The value at index t may use only
closes[0..t]. The engine executes it at the NEXT bar's open, so a signal
computed from today's close can never trade at today's close.

validation.lookahead_check() enforces the contract by recomputing targets on
truncated histories; any strategy whose past targets change when future data
is added fails.

These are textbook baselines for testing the platform, not recommendations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


def sma(values: list[float], window: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= window:
            total -= values[i - window]
        if i >= window - 1:
            out[i] = total / window
    return out


def rsi(values: list[float], period: int = 14) -> list[float | None]:
    """Wilder RSI, same definition as Phase 7 equity.py."""
    out: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return out
    changes = [b - a for a, b in zip(values, values[1:])]
    gain = sum(max(c, 0) for c in changes[:period]) / period
    loss = sum(max(-c, 0) for c in changes[:period]) / period

    def value(g: float, l: float) -> float:
        return 100 - 100 / (1 + g / l) if l else (100.0 if g else 50.0)

    out[period] = value(gain, loss)
    for i in range(period, len(changes)):
        c = changes[i]
        gain = (gain * (period - 1) + max(c, 0)) / period
        loss = (loss * (period - 1) + max(-c, 0)) / period
        out[i + 1] = value(gain, loss)
    return out


@dataclass
class Strategy:
    name: str
    params: dict[str, Any]
    description: str
    warmup: int
    _fn: Callable[[list[float], dict[str, Any]], list[float]] = field(repr=False)

    def targets(self, closes: list[float]) -> list[float]:
        out = self._fn(list(closes), self.params)
        if len(out) != len(closes):
            raise AssertionError(f"{self.name} returned {len(out)} targets for {len(closes)} bars")
        for t in out:
            if not (0.0 <= t <= 1.0):
                raise AssertionError(f"{self.name} produced target {t} outside [0, 1]")
        return out

    def label(self) -> str:
        if not self.params:
            return self.name
        return self.name + "(" + ", ".join(f"{k}={v}" for k, v in self.params.items()) + ")"

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "params": dict(self.params), "label": self.label(), "description": self.description}


def _buy_and_hold(closes, p):
    return [1.0] * len(closes)


def _sma_cross(closes, p):
    fast, slow = sma(closes, p["fast"]), sma(closes, p["slow"])
    return [1.0 if f is not None and s is not None and f > s else 0.0 for f, s in zip(fast, slow)]


def _rsi_reversion(closes, p):
    values = rsi(closes, p["period"])
    trend = sma(closes, p["trend"]) if p.get("trend") else [None] * len(closes)
    out, holding = [], False
    for i, r in enumerate(values):
        if r is None:
            out.append(0.0)
            continue
        if p.get("trend"):
            uptrend = trend[i] is not None and closes[i] > trend[i]
        else:
            uptrend = True
        if not holding and r < p["entry"] and uptrend:
            holding = True
        elif holding and r > p["exit"]:
            holding = False
        out.append(1.0 if holding else 0.0)
    return out


def _momentum(closes, p):
    n = p["lookback"]
    return [1.0 if i >= n and closes[i] / closes[i - n] - 1 > p.get("threshold", 0.0) else 0.0 for i in range(len(closes))]


def _donchian(closes, p):
    entry, exit_ = p["entry"], p["exit"]
    out, holding = [], False
    for i, c in enumerate(closes):
        if i >= entry and not holding and c > max(closes[i - entry:i]):
            holding = True
        elif i >= exit_ and holding and c < min(closes[i - exit_:i]):
            holding = False
        out.append(1.0 if holding else 0.0)
    return out


_REGISTRY: dict[str, tuple[Callable, dict[str, Any], str, Callable[[dict[str, Any]], int]]] = {
    "buy_and_hold": (_buy_and_hold, {}, "Always fully invested. The benchmark every strategy must beat.", lambda p: 0),
    "sma_cross": (_sma_cross, {"fast": 20, "slow": 100}, "Long when the fast moving average is above the slow one.", lambda p: p["slow"]),
    "rsi_reversion": (_rsi_reversion, {"period": 14, "entry": 30, "exit": 55, "trend": 200},
                      "Buy oversold dips (RSI below entry) only while price is above its long trend; sell when RSI recovers.",
                      lambda p: max(p["period"], p.get("trend") or 0)),
    "momentum": (_momentum, {"lookback": 126, "threshold": 0.0}, "Long when the trailing N-session return is positive (time-series momentum).",
                 lambda p: p["lookback"]),
    "donchian": (_donchian, {"entry": 55, "exit": 20}, "Breakout: buy a new N-session closing high, exit on an M-session closing low.",
                 lambda p: p["entry"]),
}

STRATEGIES = tuple(_REGISTRY)


def make_strategy(name: str, params: dict[str, Any] | None = None) -> Strategy:
    if name not in _REGISTRY:
        raise ValueError(f"Unknown strategy {name!r}; choose from {', '.join(STRATEGIES)}")
    fn, defaults, description, warmup = _REGISTRY[name]
    unknown = set(params or {}) - set(defaults)
    if unknown:
        raise ValueError(f"Unknown parameter(s) for {name}: {', '.join(sorted(unknown))}")
    merged = {**defaults, **(params or {})}
    if name == "sma_cross" and merged["fast"] >= merged["slow"]:
        raise ValueError("sma_cross needs fast < slow")
    if name == "rsi_reversion" and merged["entry"] >= merged["exit"]:
        raise ValueError("rsi_reversion needs entry < exit")
    return Strategy(name, merged, description, warmup(merged), fn)


def default_grid(name: str) -> list[dict[str, Any]]:
    """Small parameter grids for walk-forward selection. Kept small on purpose:
    every extra combination raises the multiple-testing penalty."""
    grids = {
        "buy_and_hold": [{}],
        "sma_cross": [{"fast": f, "slow": s} for f in (10, 20, 50) for s in (100, 150, 200) if f < s],
        "rsi_reversion": [{"period": 14, "entry": e, "exit": x, "trend": 200} for e in (25, 30, 35) for x in (50, 60)],
        "momentum": [{"lookback": n, "threshold": 0.0} for n in (63, 126, 189, 252)],
        "donchian": [{"entry": e, "exit": x} for e in (20, 55, 100) for x in (10, 20) if x < e],
    }
    return grids[name]
