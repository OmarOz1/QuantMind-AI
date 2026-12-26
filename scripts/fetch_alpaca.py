"""Download daily US stock bars from Alpaca's Market Data API and import them.

One-time setup (Windows CMD). Create a key pair on the Alpaca dashboard
(API Keys, right sidebar; a paper-trading account's keys work), then:
  setx APCA_API_KEY_ID "your key id"
  setx APCA_API_SECRET_KEY "your secret"
Close and reopen CMD. If the variables are not set, the script asks for the
keys without showing them on screen. Keys are never written to any file,
log, manifest or report.

Usage:
  python scripts\\fetch_alpaca.py AAPL
  python scripts\\fetch_alpaca.py SPY --start 2016-01-01
  python scripts\\fetch_alpaca.py MSFT --feed iex          (if SIP is refused on your plan)
  python scripts\\fetch_alpaca.py NVDA --no-import          (only save the CSV)

Prices are requested with adjustment=all (splits and dividends), so Close and
Adj Close in the saved CSV are both the adjusted series. The file is then run
through the normal importer (validation, raw archive, provenance manifest).
Market data only: this script cannot place orders.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import getpass
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from quantmind_data.catalog import US_SYMBOLS  # noqa: E402
from quantmind_data.pipeline import DataQualityError, ingest_csv  # noqa: E402

BASE = "https://data.alpaca.markets/v2/stocks/bars"
DOWNLOAD_DIR = ROOT / "data" / "downloads" / "alpaca"


class FeedRefused(Exception):
    """The SIP feed was refused (HTTP 403); the caller may retry with IEX."""


def credentials() -> tuple[str, str]:
    key = os.environ.get("APCA_API_KEY_ID", "").strip()
    secret = os.environ.get("APCA_API_SECRET_KEY", "").strip()
    if not key:
        key = getpass.getpass("Alpaca API key ID (hidden): ").strip()
    if not secret:
        secret = getpass.getpass("Alpaca API secret key (hidden): ").strip()
    if not key or not secret:
        raise SystemExit("No Alpaca keys provided. See the setup notes at the top of this script.")
    return key, secret


def fetch_bars(symbol: str, start: str, end: str, feed: str, key: str, secret: str,
               opener=urlopen) -> list[dict]:
    """Return all daily bars, following pagination. `opener` is injectable for tests."""
    bars, token = [], None
    while True:
        params = {"symbols": symbol, "timeframe": "1Day", "start": start, "end": end, "adjustment": "all",
                  "feed": feed, "limit": 10000, "sort": "asc"}
        if token:
            params["page_token"] = token
        req = Request(BASE + "?" + urlencode(params),
                      headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret, "Accept": "application/json"})
        for attempt in range(4):
            try:
                with opener(req, timeout=30) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                break
            except HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")[:300]
                if exc.code == 429 and attempt < 3:
                    time.sleep(2 ** attempt * 2)
                    continue
                if exc.code == 403 and feed == "sip":
                    raise FeedRefused(body) from None
                if exc.code in (401, 403):
                    hint = (" Your plan may not allow the SIP feed for this range; try --feed iex."
                            if exc.code == 403 and feed == "sip" else " Check that your key ID and secret are correct and active.")
                    raise SystemExit(f"Alpaca refused the request (HTTP {exc.code}).{hint} Server said: {body}") from None
                if exc.code == 422:
                    raise SystemExit(f"Alpaca rejected the parameters (HTTP 422): {body}") from None
                raise SystemExit(f"Alpaca HTTP {exc.code}: {body}") from None
            except URLError as exc:
                if attempt < 3:
                    time.sleep(2)
                    continue
                raise SystemExit(f"Could not reach Alpaca: {exc.reason}") from None
        found = payload.get("bars") or {}
        bars.extend(found.get(symbol, []) if isinstance(found, dict) else found)
        token = payload.get("next_page_token")
        if not token:
            return bars


def write_csv(symbol: str, bars: list[dict], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    rows = 0
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume"])
        for b in bars:
            day = b["t"][:10]          # bars are stamped at US midnight, which is the same UTC date
            if day in seen:
                continue
            seen.add(day)
            w.writerow([day, b["o"], b["h"], b["l"], b["c"], b["c"], int(b["v"])])
            rows += 1
    return rows


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("symbol", help="US ticker, e.g. AAPL")
    p.add_argument("--start", default="2016-01-01", help="First date (Alpaca history starts in 2016)")
    p.add_argument("--end", help="Last date; default yesterday")
    p.add_argument("--feed", choices=["sip", "iex"], default="sip",
                   help="sip = all US exchanges (default); iex = IEX only, lower volume numbers")
    p.add_argument("--no-import", action="store_true", help="Save the CSV but do not run the importer")
    args = p.parse_args(argv)

    symbol = args.symbol.strip().upper()
    end = args.end or (date.today() - timedelta(days=1)).isoformat()
    if not args.no_import and symbol not in US_SYMBOLS:
        raise SystemExit(f"{symbol} is not in the research universe ({', '.join(US_SYMBOLS)}). "
                         "Add it to US_SYMBOLS in src/quantmind_data/catalog.py, or use --no-import.")
    key, secret = credentials()
    print(f"Downloading {symbol} daily bars {args.start} to {end} from Alpaca ({args.feed.upper()} feed, split+dividend adjusted)...")
    try:
        bars = fetch_bars(symbol, args.start, end, args.feed, key, secret)
    except FeedRefused:
        print("Your Alpaca plan refused the SIP feed; retrying with the free IEX feed (prices fine, volumes smaller).")
        args.feed = "iex"
        bars = fetch_bars(symbol, args.start, end, "iex", key, secret)
    if not bars:
        raise SystemExit("Alpaca returned no bars. Check the symbol and dates.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = DOWNLOAD_DIR / f"{symbol}_{stamp}.csv"
    n = write_csv(symbol, bars, out)
    print(f"Saved {n} bars ({bars[0]['t'][:10]} to {bars[-1]['t'][:10]}) to {out}")
    if args.no_import:
        return
    try:
        result = ingest_csv(out, symbol=symbol, provider="alpaca",
                            source_url=f"Alpaca Market Data API v2 /stocks/bars, feed={args.feed}, adjustment=all",
                            rights_status="user_authorized", adjustment_basis="split_dividend_adjusted",
                            requested_start=args.start, requested_end=end, currency="USD",
                            exchange=f"US consolidated ({args.feed.upper()} feed)",
                            volume_basis=f"shares, {args.feed.upper()} feed", market="US")
    except DataQualityError as exc:
        print(json.dumps(exc.report["errors"][:10], indent=2))
        raise SystemExit("Import failed data-quality checks; nothing was added. Details above.") from None
    warnings = [w["code"] for w in result["quality"]["warnings"]]
    print(f"Imported. Warnings: {', '.join(sorted(set(warnings))) or 'none'}")
    print(f"\nprocessed_file: {result['processed_file']}\n")
    print("Next:")
    print(f'  python scripts\\backtest.py validate --data "{result["processed_file"]}" --strategy all')


if __name__ == "__main__":
    main()
