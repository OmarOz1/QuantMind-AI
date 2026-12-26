"""Compare an Alpaca IEX equity with the Phase 6 market benchmark in memory."""
import argparse
from datetime import date
from getpass import getpass
import json
import math
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from quantmind_research.equity import analyze
from quantmind_research.market_benchmarks import SOURCE, load_daily_factors, metrics


def fetch_stock(symbol, start, end):
    headers = {"APCA-API-KEY-ID": getpass("API Key ID: ").strip(),
               "APCA-API-SECRET-KEY": getpass("Secret Key: ").strip()}
    params = dict(timeframe="1Day", start=start, end=end, feed="iex", adjustment="all", limit=10000)
    base = "https://data.alpaca.markets/v2/stocks/" + quote(symbol, safe="") + "/bars?"
    rows = []
    tokens = set()
    while True:
        with urlopen(Request(base + urlencode(params), headers=headers), timeout=30) as response:
            page = json.load(response)
        rows.extend(page.get("bars") or [])
        token = page.get("next_page_token")
        if not token:
            return rows
        if token in tokens:
            raise ValueError("Repeated pagination token")
        tokens.add(token)
        params["page_token"] = token


def report(rows, factors, start, end):
    if start < min(factors) or end > max(factors):
        raise ValueError(f"Choose dates inside benchmark coverage ({min(factors)} to {max(factors)})")
    expected = sorted(d for d in factors if start <= d <= end)
    prices = {}
    for bar in rows:
        day = bar["t"][:10]
        price = float(bar["c"])
        if day in prices or not math.isfinite(price) or price <= 0:
            raise ValueError(f"Duplicate session or invalid close on {day}")
        prices[day] = price
    if sorted(prices) != expected:
        missing = sorted(set(expected) - prices.keys())
        extra = sorted(prices.keys() - set(expected))
        raise ValueError(f"Calendar mismatch: missing {missing[:5]}, extra {extra[:5]}")
    if len(expected) < 3:
        raise ValueError("Choose at least three trading sessions")
    stock = analyze(expected, [prices[d] for d in expected])
    market = metrics([factors[d][0] for d in expected[1:]])
    return stock, dict(market, total_return=market["growth_of_one"] - 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker")
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat)
    args = parser.parse_args()
    if args.end <= args.start:
        parser.error("End must follow start")
    start, end = args.start.isoformat(), args.end.isoformat()
    symbol = args.ticker.upper()
    with urlopen(SOURCE, timeout=30) as response:
        digest, factors = load_daily_factors(response.read(8 * 1024 * 1024 + 1))
    stock, market = report(fetch_stock(symbol, start, end), factors, start, end)
    print(f"{symbol} (Alpaca IEX, adjusted) | {stock['start']} to {stock['end']} | {stock['price_observations']-1} daily returns")
    print(f"{'Metric':28} {symbol:>10} {'US market':>12}")
    for label, key in [('Total return','total_return'),('Annualized volatility','annualized_volatility'),('Maximum drawdown','max_drawdown')]:
        print(f"{label:28} {stock[key]:>10.2%} {market[key]:>12.2%}")
    print(f"Return difference: {100*(stock['total_return']-market['total_return']):+.2f} percentage points")
    print(f"Benchmark source SHA-256: {digest}")


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        sys.exit(f"Provider returned HTTP {exc.code}: {exc.reason}")
    except (ValueError, URLError, TimeoutError) as exc:
        sys.exit(str(exc))
