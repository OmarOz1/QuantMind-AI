"""Research benchmarks for daily USD backtests. No trading or model fitting."""
import csv
import hashlib
import io
import math
import statistics
import zipfile
from datetime import date, datetime

SOURCE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip"


def load_daily_factors(raw_zip):
    """Return the source SHA-256 and sorted {ISO date: (market, T-bill)}."""
    observations = {}
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
        candidates = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if len(candidates) != 1:
            raise ValueError("Expected one CSV inside the factor archive")
        if archive.getinfo(candidates[0]).file_size > 8 * 1024 * 1024:
            raise ValueError("Factor CSV is unexpectedly large")
        with archive.open(candidates[0]) as handle:
            rows = csv.reader(io.TextIOWrapper(handle, encoding="utf-8-sig"))
            header = next((tuple(f.strip() for f in row) for row in rows
                           if row and row[0].strip() == "" and "Mkt-RF" in row), None)
            if header != ("", "Mkt-RF", "SMB", "HML", "RF"):
                raise ValueError("Unexpected factor columns")
            for row in rows:
                if not row or not row[0].strip():
                    continue
                key = row[0].strip()
                if not (key.isascii() and key.isdigit() and len(key) == 8):
                    if key.lower().startswith("copyright"):
                        break
                    raise ValueError("Unexpected row in daily factor data")
                day = datetime.strptime(key, "%Y%m%d").date().isoformat()
                if observations and day <= next(reversed(observations)):
                    raise ValueError("Factor dates must be strictly increasing")
                mr, smb, hml, rf = map(float, row[1:])
                if any(not math.isfinite(v) or v in (-99.99, -999) for v in (mr, smb, hml, rf)):
                    raise ValueError("Missing factor data for " + day)
                observations[day] = ((mr + rf) / 100, rf / 100)
    if not observations:
        raise ValueError("Empty benchmark")
    return hashlib.sha256(raw_zip).hexdigest(), observations


def metrics(returns, *, elapsed_years=None):
    """Daily decimal returns; 252-session volatility; drawdown is nonpositive."""
    n = len(returns)
    if n < 2:
        raise ValueError("Need at least two trading sessions")
    years = n / 252 if elapsed_years is None else elapsed_years
    if not math.isfinite(years) or years <= 0:
        raise ValueError("Elapsed years must be finite and positive")
    peak = log_growth = 0.0
    max_drawdown = 0.0
    total_loss = False
    for r in returns:
        if not math.isfinite(r) or r < -1:
            raise ValueError("Daily returns must be finite and at least -100%")
        if r == -1:
            total_loss = True
            max_drawdown = -1.0
        elif not total_loss:
            log_growth += math.log1p(r)
            peak = max(peak, log_growth)
            max_drawdown = min(max_drawdown, math.expm1(log_growth - peak))
    return {
        "growth_of_one": 0.0 if total_loss else math.exp(log_growth),
        "annualized_return": -1.0 if total_loss else math.expm1(log_growth / years),
        "annualized_volatility": statistics.stdev(returns) * math.sqrt(252),
        "max_drawdown": max_drawdown,
    }


def compare_daily(strategy, factors):
    """Compare complete daily return series, including flat sessions. Keys: ISO dates."""
    days = sorted(strategy)
    if len(days) < 2:
        raise ValueError("Need at least two strategy return dates")
    benchmark_days = sorted(day for day in factors if days[0] <= day <= days[-1])
    if days != benchmark_days:
        extra = sorted(set(days) - set(benchmark_days))
        missing = sorted(set(benchmark_days) - set(days))
        raise ValueError(f"Calendars differ; no silent dropping. Missing: {missing[:3]}; extra: {extra[:3]}")
    comparison = _comparison(days, factors)
    comparison["strategy"] = metrics([strategy[d] for d in days],
                                     elapsed_years=_elapsed_years(days))
    return comparison


def _elapsed_years(days):
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
    return elapsed / 365.2425 + 1 / 252  # Include the first daily return.


def _comparison(days, factors):
    years = _elapsed_years(days)
    return {
        "start": days[0], "end": days[-1], "sessions": len(days),
        "us_market": metrics([factors[d][0] for d in days], elapsed_years=years),
        "treasury_bills": metrics([factors[d][1] for d in days], elapsed_years=years),
    }


def _iso_day(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected a YYYY-MM-DD date: " + value)
    return value


def baseline_daily(factors, start=None, end=None):
    """Summarize the two passive benchmarks on a requested date window."""
    start = _iso_day(start) if start is not None else min(factors)
    end = _iso_day(end) if end is not None else max(factors)
    if start < min(factors) or end > max(factors) or end < start:
        raise ValueError(f"Invalid date range or outside factor coverage: {min(factors)} to {max(factors)}")
    days = sorted(d for d in factors if start <= d <= end)
    if len(days) < 2:
        raise ValueError("Need at least two benchmark dates")
    return _comparison(days, factors)


def read_strategy_csv(raw):
    """Read daily external backtest returns as decimals, never forecast levels."""
    strategy = {}
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    if rows.fieldnames is None or not {"date", "return"}.issubset(rows.fieldnames):
        raise ValueError("Strategy CSV must have date and return columns")
    for row in rows:
        day = _iso_day((row["date"] or "").strip())
        if day in strategy:
            raise ValueError("Duplicate strategy date: " + day)
        strategy[day] = float(row["return"] or "")
    return strategy


def benchmark_report(raw_zip, *, strategy_csv=None, start=None, end=None):
    digest, factors = load_daily_factors(raw_zip)
    if strategy_csv is not None:
        if start is not None or end is not None:
            raise ValueError("Strategy CSV fixes the comparison window; omit --start and --end")
        result = compare_daily(read_strategy_csv(strategy_csv), factors)
        result["strategy_sha256"] = hashlib.sha256(strategy_csv).hexdigest()
    else:
        result = baseline_daily(factors, start, end)
    return {
        "status": "research_only",
        "source_url": SOURCE,
        "source_sha256": digest,
        "source_coverage": {"start": min(factors), "end": max(factors)},
        "return_unit": "decimal",
        "market_return_formula": "(Mkt-RF + RF) / 100",
        "treasury_bill_return_formula": "RF / 100",
        "annualized_volatility_sessions": 252,
        **result,
    }
