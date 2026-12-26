"""Trailing-only financial features with explicit price and risk-free assumptions."""

from __future__ import annotations

import math
from statistics import mean, stdev
from typing import Any


TRADING_DAYS_PER_YEAR = 252


def _price(row: dict[str, Any], price_field: str) -> float | None:
    value = row.get(price_field)
    if value is None:
        return None
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{price_field} must be a finite positive price")
    return value


def _returns(rows: list[dict[str, Any]], prices: list[float | None]) -> list[float | None]:
    output: list[float | None] = [None]
    for prior, current in zip(prices, prices[1:]):
        if prior is None or current is None:
            output.append(None)
        else:
            output.append(current / prior - 1.0)
    return output


def _rolling_mean(values: list[float | None], window: int) -> list[float | None]:
    output: list[float | None] = []
    for index in range(len(values)):
        slice_values = values[max(0,index-window+1):index+1]
        output.append(mean(slice_values) if len(slice_values) == window and all(v is not None for v in slice_values) else None)
    return output


def _rolling_std(values: list[float | None], window: int) -> list[float | None]:
    output: list[float | None] = []
    for index in range(len(values)):
        slice_values = values[max(0,index-window+1):index+1]
        if len(slice_values) == window and all(v is not None for v in slice_values):
            output.append(stdev(slice_values))  # sample standard deviation, ddof=1
        else:
            output.append(None)
    return output


def _expanding_mdd(simple_returns: list[float | None]) -> tuple[list[float | None], list[float | None]]:
    wealth = 1.0
    peak = 1.0
    running_min: float | None = None
    drawdowns: list[float | None] = []
    mdds: list[float | None] = []
    started = False
    for value in simple_returns:
        if value is None:
            drawdowns.append(None)
            mdds.append(running_min)
            continue
        wealth *= 1.0 + value
        peak = max(peak, wealth)
        drawdown = wealth / peak - 1.0
        running_min = drawdown if running_min is None else min(running_min, drawdown)
        started = True
        drawdowns.append(drawdown)
        mdds.append(running_min if started else None)
    return drawdowns, mdds


def compute_features(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    price_field: str,
    price_basis: str,
    windows: tuple[int, ...] = (20, 50, 200),
    risk_free_annual: float = 0.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Compute trailing features; each row is available after that session close."""
    if not price_basis.strip():
        raise ValueError("price_basis is required; do not infer an adjustment convention")
    if not rows:
        raise ValueError("No rows provided")
    if any(window < 2 for window in windows):
        raise ValueError("Rolling windows must be at least 2 observations")
    if not math.isfinite(risk_free_annual) or risk_free_annual <= -1:
        raise ValueError("risk_free_annual must be finite and greater than -1")
    ordered = sorted(rows, key=lambda row:row["date"])
    if len({r["date"] for r in ordered}) != len(ordered):
        raise ValueError("Duplicate dates must be resolved at source; feature code will not deduplicate")
    recorded_bases = {r.get("adjustment_basis") for r in ordered if r.get("adjustment_basis")}
    if recorded_bases and recorded_bases != {price_basis}:
        raise ValueError(f"Requested price_basis {price_basis!r} does not match data manifest basis {sorted(recorded_bases)!r}")
    prices = [_price(row, price_field) for row in ordered]
    if not any(value is not None for value in prices):
        raise ValueError(f"No non-missing values in {price_field}")
    simple = _returns(ordered, prices)
    log_returns: list[float | None] = [None]
    for previous, current in zip(prices, prices[1:]):
        log_returns.append(math.log(current / previous) if previous is not None and current is not None else None)
    out = []
    for i, row in enumerate(ordered):
        result: dict[str, Any] = {
            "date":row["date"],
            "symbol":symbol,
            "price_field":price_field,
            "price_basis":price_basis,
            "information_cutoff":"after_session_close",
            "simple_return":simple[i],
            "log_return":log_returns[i],
        }
        out.append(result)
    for window in windows:
        averages = _rolling_mean(prices, window)
        volatility = _rolling_std(simple, window)
        for i, row in enumerate(out):
            row[f"sma_{window}"] = averages[i]
            row[f"volatility_{window}_daily_sample"] = volatility[i]
            row[f"volatility_{window}_annualized_252"] = volatility[i] * math.sqrt(TRADING_DAYS_PER_YEAR) if volatility[i] is not None else None

    drawdown, running_mdd = _expanding_mdd(simple)
    annual_rf_daily = (1.0 + risk_free_annual) ** (1.0 / TRADING_DAYS_PER_YEAR) - 1.0
    sharpe_values: list[float | None] = []
    excess: list[float | None] = []
    for value in simple:
        excess.append(value - annual_rf_daily if value is not None else None)
    for i in range(len(simple)):
        observed = [x for x in excess[:i+1] if x is not None]
        sharpe_values.append(mean(observed) / stdev(observed) * math.sqrt(TRADING_DAYS_PER_YEAR) if len(observed) >= 2 and stdev(observed) > 0 else None)
        out[i]["drawdown_from_start"] = drawdown[i]
        out[i]["max_drawdown_to_date"] = running_mdd[i]
        out[i]["sharpe_to_date"] = sharpe_values[i]
    metadata = {
        "symbol":symbol,
        "price_field":price_field,
        "price_basis":price_basis,
        "date_start":ordered[0]["date"],
        "date_end":ordered[-1]["date"],
        "observation_count":len(ordered),
        "returns":"close-to-close; simple=P_t/P_(t-1)-1; log=ln(P_t/P_(t-1))",
        "moving_average":"trailing observed sessions including date t; full window required; no fill",
        "volatility":"sample standard deviation (ddof=1) of trailing simple daily returns; full window required; annualized by sqrt(252)",
        "drawdown":"compounded wealth from 1.0; running peak; max_drawdown_to_date only uses returns observed through date t",
        "sharpe":"expanding mean daily excess return / sample stddev * sqrt(252); requires at least two observations; zero volatility is undefined",
        "risk_free_annual_assumption":risk_free_annual,
        "risk_free_daily_equivalent":annual_rf_daily,
        "trading_days_per_year":TRADING_DAYS_PER_YEAR,
        "availability":"features include session t close and are available only after that close; earliest valid action is next session",
        "missingness":"preserved as null; no imputation, forward-fill, or partial rolling windows",
    }
    return out, metadata


def compute_correlations(
    series_by_symbol: dict[str, list[dict[str, Any]]],
    *,
    price_field: str,
    price_basis: str,
    window: int | None = None,
) -> dict[str, Any]:
    """Pearson correlations on exact common close-to-close return dates; no fill."""
    if not price_basis.strip():
        raise ValueError("price_basis is required; do not infer an adjustment convention")
    returns: dict[str, dict[str, float]] = {}
    for symbol, rows in series_by_symbol.items():
        ordered = sorted(rows, key=lambda r:r["date"])
        if len({r["date"] for r in ordered}) != len(ordered):
            raise ValueError(f"{symbol}: duplicate dates must be resolved before correlation")
        recorded_bases = {r.get("adjustment_basis") for r in ordered if r.get("adjustment_basis")}
        if recorded_bases and recorded_bases != {price_basis}:
            raise ValueError(f"{symbol}: price basis does not match source data manifest")
        values = [_price(row, price_field) for row in ordered]
        per_date: dict[str, float] = {}
        for prior, current, previous, latest in zip(ordered, ordered[1:], values, values[1:]):
            if previous is not None and latest is not None:
                per_date[current["date"]] = latest / previous - 1.0
        returns[symbol] = per_date
    output: dict[str, Any] = {"price_field":price_field, "price_basis":price_basis, "window":window, "pairs":{}}
    symbols = sorted(returns)
    for i, left in enumerate(symbols):
        for right in symbols[i+1:]:
            dates = sorted(set(returns[left]) & set(returns[right]))
            if window is not None:
                dates = dates[-window:]
            x, y = [returns[left][d] for d in dates], [returns[right][d] for d in dates]
            if len(x) < 2 or stdev(x) == 0 or stdev(y) == 0:
                corr = None
            else:
                mx, my = mean(x), mean(y)
                corr = sum((a-mx)*(b-my) for a,b in zip(x,y)) / ((len(x)-1)*stdev(x)*stdev(y))
            output["pairs"][f"{left}:{right}"] = {"correlation":corr, "overlap_count":len(x), "start":dates[0] if dates else None, "end":dates[-1] if dates else None}
    output["date_policy"] = "exact common observed return dates only; no calendar filling or forward-fill"
    return output


def summarize_features(features: list[dict[str, Any]], metadata: dict[str, Any]) -> dict[str, Any]:
    """Produce descriptive full-window metrics; these are reports, not point-in-time features."""
    valid_returns = [r["simple_return"] for r in features if r.get("simple_return") is not None]
    mdds = [r["drawdown_from_start"] for r in features if r.get("drawdown_from_start") is not None]
    sharpes = [r["sharpe_to_date"] for r in features if r.get("sharpe_to_date") is not None]
    return {
        "symbol":metadata["symbol"],
        "price_field":metadata["price_field"],
        "price_basis":metadata["price_basis"],
        "start":metadata["date_start"],
        "end":metadata["date_end"],
        "return_observations":len(valid_returns),
        "max_drawdown_over_reported_period":min(mdds) if mdds else None,
        "sharpe_over_reported_period":sharpes[-1] if sharpes else None,
        "report_is_descriptive_not_predictive":True,
        "risk_free_annual_assumption":metadata["risk_free_annual_assumption"],
    }
