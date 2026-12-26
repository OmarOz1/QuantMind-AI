"""Load validated daily bars for backtesting, plus a labelled synthetic generator.

Prices: when a split-and-dividend-adjusted close exists, open/high/low are
scaled by the same daily factor (adj_close / close) so signals and fills use
one consistent adjusted series. Without it, raw prices are used and the result
is flagged, because splits would then appear as fake crashes or jumps.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import random
from typing import Any

from quantmind_data.pipeline import load_normalized_csv


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class BarSeries:
    symbol: str
    market: str
    currency: str
    bars: list[Bar]
    price_basis: str
    source: dict[str, Any]
    synthetic: bool = False

    @property
    def dates(self) -> list[str]:
        return [b.date for b in self.bars]

    @property
    def closes(self) -> list[float]:
        return [b.close for b in self.bars]

    def slice(self, start: str | None = None, end: str | None = None) -> "BarSeries":
        kept = [b for b in self.bars if (start is None or b.date >= start) and (end is None or b.date <= end)]
        return BarSeries(self.symbol, self.market, self.currency, kept, self.price_basis, self.source, self.synthetic)

    def head(self, n: int) -> "BarSeries":
        return BarSeries(self.symbol, self.market, self.currency, self.bars[:n], self.price_basis, self.source, self.synthetic)


def _check_bars(bars: list[Bar]) -> None:
    if len(bars) < 30:
        raise ValueError("Need at least 30 daily bars to backtest")
    seen = set()
    previous = ""
    for b in bars:
        if b.date in seen:
            raise ValueError(f"Duplicate date {b.date}")
        if b.date <= previous:
            raise ValueError("Bars must be in strictly increasing date order")
        seen.add(b.date)
        previous = b.date
        for value in (b.open, b.high, b.low, b.close):
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"Non-positive or missing price on {b.date}")


def load_processed(path: str | Path, market: str | None = None) -> BarSeries:
    """Load a Phase 3 processed CSV; its sibling .manifest.json must exist.

    market defaults to the manifest's market (US for files imported before Phase 8)."""
    path = Path(path)
    manifest_path = path.with_suffix(".manifest.json")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing provenance manifest {manifest_path}; import data with market_data.py import-csv")
    meta = json.loads(manifest_path.read_text(encoding="utf-8"))
    if meta.get("rights_status") not in {"documented_permitted", "user_authorized", "test_fixture"}:
        raise ValueError("Data rights status does not permit research use")
    market = (market or meta.get("market") or "US").upper()
    if meta.get("market") and meta["market"] != market:
        raise ValueError(f"File was imported as market {meta['market']}, not {market}")
    rows = sorted(load_normalized_csv(path), key=lambda r: r["date"])
    adjusted = meta.get("adjustment_basis") == "split_dividend_adjusted" and all(r.get("adjusted_close") for r in rows)
    bars = []
    for r in rows:
        if any(r.get(k) is None for k in ("open", "high", "low", "close")):
            raise ValueError(f"Incomplete OHLC on {r['date']}; the backtester never fills gaps")
        factor = r["adjusted_close"] / r["close"] if adjusted else 1.0
        bars.append(Bar(r["date"], r["open"] * factor, r["high"] * factor, r["low"] * factor, r["close"] * factor, r.get("volume") or 0.0))
    _check_bars(bars)
    return BarSeries(
        symbol=meta["symbol"],
        market=market,
        currency=meta.get("currency", ""),
        bars=bars,
        price_basis="split_dividend_adjusted_ohlc" if adjusted else "raw_unadjusted_ohlc",
        source={
            "file": str(path),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "raw_sha256": meta.get("raw_sha256"),
            "provider": meta.get("provider"),
            "rights_status": meta.get("rights_status"),
            "adjustment_basis": meta.get("adjustment_basis"),
        },
        synthetic=meta.get("rights_status") == "test_fixture" or str(meta.get("provider", "")).startswith("synthetic"),
    )


def synthetic_series(symbol: str, market: str, *, sessions: int = 1500, seed: int = 7,
                     start: str = "2019-01-01", start_price: float = 100.0,
                     annual_drift: float = 0.07, annual_vol: float = 0.25) -> BarSeries:
    """Seeded random-walk prices with volatility clustering and trend regimes.

    Entirely made up. Useful for testing code paths, never for judging a strategy.
    """
    from .markets import get_market

    m = get_market(market)
    rng = random.Random(seed)
    n_per_year = m.sessions_per_year
    vol_daily = annual_vol / math.sqrt(n_per_year)
    day = date.fromisoformat(start)
    price = start_price
    variance = vol_daily ** 2
    regime_drift = annual_drift / n_per_year
    bars: list[Bar] = []
    while len(bars) < sessions:
        if m.is_weekend(day.weekday()):
            day += timedelta(days=1)
            continue
        if rng.random() < 1 / 120:      # occasional trend regime change
            regime_drift = rng.gauss(annual_drift, 0.25) / n_per_year
        shock = rng.gauss(0, 1)
        sigma = math.sqrt(variance)
        # GARCH(1,1)-style clustering with long-run variance vol_daily**2
        variance = 0.05 * vol_daily ** 2 + 0.85 * variance + 0.10 * (sigma * shock) ** 2
        gap = rng.gauss(0, sigma * 0.3)
        open_ = price * math.exp(gap)
        close = open_ * math.exp(regime_drift - 0.5 * sigma ** 2 + sigma * shock)
        wiggle = abs(rng.gauss(0, sigma * 0.5))
        high = max(open_, close) * math.exp(wiggle)
        low = min(open_, close) * math.exp(-abs(rng.gauss(0, sigma * 0.5)))
        bars.append(Bar(day.isoformat(), round(open_, 4), round(high, 4), round(low, 4), round(close, 4), float(rng.randint(50_000, 500_000))))
        price = close
        day += timedelta(days=1)
    return BarSeries(symbol, m.code, m.currency, bars, "synthetic", {"generator": "synthetic_series", "seed": seed}, synthetic=True)
