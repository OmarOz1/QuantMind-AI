"""Historical equity research on validated, explicitly authorized snapshots."""
import hashlib
import json
import math
import statistics as stats
from datetime import date
from pathlib import Path

from quantmind_data.pipeline import load_normalized_csv
from .market_benchmarks import metrics, load_daily_factors, compare_daily, SOURCE


def load_stock(path, start=None, end=None):
    path = Path(path)
    meta = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    rows = load_normalized_csv(path)
    if meta["rights_status"] not in {"documented_permitted", "user_authorized", "test_fixture"}:
        raise ValueError("Unauthorized data")
    if meta["adjustment_basis"] != "split_dividend_adjusted" or meta["currency"] not in {"USD", "EGP"}:
        raise ValueError("Research requires USD or EGP split-and-dividend-adjusted Adj Close data")
    if len(rows) != meta["row_count"] or any(
        r["symbol"] != meta["symbol"] or r["currency"] != meta["currency"]
        or r["adjustment_basis"] != meta["adjustment_basis"]
        or r["raw_sha256"] != meta["raw_sha256"] for r in rows
    ):
        raise ValueError("Row provenance differs from manifest")
    for bound in (start, end):
        if bound is not None and date.fromisoformat(bound).isoformat() != bound:
            raise ValueError("Use YYYY-MM-DD")
    rows.sort(key=lambda r: r["date"])
    if len({r["date"] for r in rows}) != len(rows):
        raise ValueError("Duplicate dates")
    rows = [r for r in rows if (start is None or r["date"] >= start)
            and (end is None or r["date"] <= end)]
    prices = [r["adjusted_close"] for r in rows]
    if len(prices) < 3 or any(p is None or not math.isfinite(p) or p <= 0 for p in prices):
        raise ValueError("Need at least three complete positive adjusted prices")
    return meta, [r["date"] for r in rows], prices, hashlib.sha256(path.read_bytes()).hexdigest()


def analyze(days, prices):
    returns = [b / a - 1 for a, b in zip(prices, prices[1:])]
    years = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days / 365.2425
    out = metrics(returns, elapsed_years=years)
    sigma = stats.stdev(returns)
    out.update(start=days[0], end=days[-1], price_observations=len(prices),
               total_return=out["growth_of_one"]-1,
               sharpe_zero_rf=stats.mean(returns)/sigma*math.sqrt(252) if sigma else None)
    out["latest_adjusted_close"] = prices[-1]
    for n in (20, 50, 200):
        out[f"sma_{n}"] = stats.mean(prices[-n:]) if len(prices) >= n else None
        out[f"momentum_{n}"] = prices[-1]/prices[-n-1]-1 if len(prices)>n else None
    # Wilder RSI: initial mean of 14 changes then recursive smoothing.
    out["rsi_14"] = None
    changes = [b-a for a,b in zip(prices,prices[1:])]
    if len(changes)>=14:
        gain = stats.mean(max(c,0) for c in changes[:14])
        loss = stats.mean(max(-c,0) for c in changes[:14])
        for c in changes[14:]:
            gain=(13*gain+max(c,0))/14
            loss=(13*loss+max(-c,0))/14
        out["rsi_14"] = 100-100/(1+gain/loss) if loss else (100 if gain else 50)
    return out


def research(paths, start=None, end=None, factors_zip=None):
    datasets = [load_stock(p,start,end) for p in paths]
    if not datasets:
        raise ValueError("Supply a normalized stock CSV")
    names=[d[0]["symbol"] for d in datasets]
    if len(set(names))!=len(names):
        raise ValueError("Supply one snapshot per symbol")
    fixture = [d[0]["rights_status"]=="test_fixture" for d in datasets]
    if any(fixture) and not all(fixture):
        raise ValueError("Do not mix synthetic and market observations")
    currencies = {d[0].get("currency", "USD") for d in datasets}
    if len(currencies) > 1:
        raise ValueError("Do not mix currencies (e.g. USD and EGP) in one comparison")
    if factors_zip is not None and currencies != {"USD"}:
        raise ValueError("US market factors only apply to USD stocks")
    if any(fixture) and factors_zip is not None:
        raise ValueError("Synthetic data cannot be compared to market benchmarks")
    first=max(d[1][0] for d in datasets); last=min(d[1][-1] for d in datasets)
    aligned=[]
    for meta,days,prices,digest in datasets:
        pairs=[(day,p) for day,p in zip(days,prices) if first<=day<=last]
        if len(pairs)<3:
            raise ValueError("Insufficient shared history")
        aligned.append((meta,[p[0] for p in pairs],[p[1] for p in pairs],digest))
    days=aligned[0][1]
    if any(d[1]!=days for d in aligned):
        raise ValueError("Stock calendars differ within common range; no silent dropping")
    result={"status":"synthetic_demo_only" if all(fixture) else "historical_research_only",
            "units":f"decimal returns; prices {next(iter(currencies))}; RSI 0–100",
            "limitations":["Adjusted data is not necessarily point-in-time; no trading signals.",
            "Observed sessions are not independently certified unless a matching factor calendar is supplied.",
            "No fees, taxes or slippage; zero risk-free assumption for stock Sharpe.",
            "Fixed symbols do not resolve survivorship bias."],
            "stocks":{},"correlations":{}}
    factors=None
    if factors_zip is not None:
        digest,factors=load_daily_factors(Path(factors_zip).read_bytes())
        # The first price anchors the first return, even though it has no return of its own.
        benchmark_days = sorted(day for day in factors if days[0] <= day <= days[-1])
        if days != benchmark_days:
            missing = sorted(set(benchmark_days) - set(days))
            extra = sorted(set(days) - set(benchmark_days))
            raise ValueError(f"Stock and benchmark calendars differ: missing={missing[:3]}, extra={extra[:3]}")
        result["benchmark_source"]={"url":SOURCE,"sha256":digest}
    vectors={}
    for meta,days,prices,digest in aligned:
        name=meta["symbol"]
        record=analyze(days,prices)
        record["provenance"]={k:meta[k] for k in ("provider","source_url","rights_status","raw_sha256","adjustment_basis")}
        record["processed_sha256"]=digest
        vec=[b/a-1 for a,b in zip(prices,prices[1:])]
        vectors[name]=vec
        if factors is not None:
            comparison=compare_daily(dict(zip(days[1:],vec)),factors)
            record["benchmark_comparison"]={"stock":comparison.pop("strategy"),**comparison}
        result["stocks"][name]=record
    for i,a in enumerate(names):
        for b in names[i+1:]:
            x,y=vectors[a],vectors[b]
            result["correlations"][f"{a}:{b}"]=stats.correlation(x,y) if stats.stdev(x) and stats.stdev(y) else None
    return result
