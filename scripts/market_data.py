#!/usr/bin/env python3
"""QuantMind provider-neutral market data utilities (stdlib only)."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_data.catalog import PROVIDERS, SYMBOLS, register_provider_research
from quantmind_data.features import compute_correlations, compute_features, summarize_features
from quantmind_data.indicators import download_treasury_rates, import_treasury_rates, TREASURY_PAGE
from quantmind_data.pipeline import DataQualityError, ingest_csv, load_normalized_csv
from quantmind_knowledge.db import DEFAULT_DB_PATH, connect, initialize_database


def _json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(description="Rights-aware QuantMind historical market-data pipeline")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Phase 2 project SQLite database")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("providers", help="Show documented provider review (no network access)")
    sub.add_parser("symbols", help="List the Phase 3 symbols and history target")
    sub.add_parser("register-providers", help="Record provider due diligence in the knowledge DB")
    treasury = sub.add_parser("import-treasury", help="Validate and normalize an already downloaded Treasury Fiscal Data CSV")
    treasury.add_argument("path", type=Path)
    sub.add_parser("acquire-treasury", help="Download the explicitly reusable Treasury CSV into a dated raw snapshot")
    imp = sub.add_parser("import-csv", help="Archive, validate and normalize one locally supplied CSV")
    imp.add_argument("path", type=Path)
    imp.add_argument("--symbol", required=True, choices=SYMBOLS)
    imp.add_argument("--provider", required=True)
    imp.add_argument("--source-url", required=True, help="Public source URL or local-source description; never include credentials")
    imp.add_argument("--rights-status", required=True, choices=["documented_permitted", "user_authorized", "test_fixture"])
    imp.add_argument("--adjustment-basis", required=True, choices=["unadjusted", "split_adjusted", "split_dividend_adjusted", "provider_unspecified"])
    imp.add_argument("--start", default="2015-01-01")
    imp.add_argument("--end")
    imp.add_argument("--currency", required=True)
    imp.add_argument("--exchange", required=True)
    imp.add_argument("--volume-basis", required=True)
    imp.add_argument("--market", choices=["US", "EGX"], help="Trading calendar for weekend checks; defaults from the symbol")
    feat = sub.add_parser("features", help="Compute trailing features from normalized CSV")
    feat.add_argument("path", type=Path)
    feat.add_argument("--price-field", required=True, choices=["close", "adjusted_close"])
    feat.add_argument("--price-basis", required=True)
    feat.add_argument("--windows", default="20,50,200")
    feat.add_argument("--risk-free-annual", type=float, default=0.0)
    feat.add_argument("--output", type=Path)
    corr = sub.add_parser("correlations", help="Exact-date return correlations from normalized CSVs")
    corr.add_argument("paths", nargs="+", type=Path)
    corr.add_argument("--price-field", required=True, choices=["close", "adjusted_close"])
    corr.add_argument("--price-basis", required=True)
    corr.add_argument("--window", type=int)
    args = parser.parse_args()
    try:
        if args.command == "providers":
            _json(PROVIDERS)
        elif args.command == "symbols":
            _json({"symbols": SYMBOLS, "target_start": "2015-01-01", "target_end": "latest locally available", "data_acquired": False})
        elif args.command == "register-providers":
            initialize_database(args.db)
            with connect(args.db) as connection:
                _json(register_provider_research(connection))
        elif args.command == "import-treasury":
            result = import_treasury_rates(args.path)
            initialize_database(args.db)
            from quantmind_knowledge.db import add_journal_entry, add_source, now_utc
            with connect(args.db) as connection:
                add_source(connection, {
                    "source_id":"treasury_average_interest_rates",
                    "title":"Average Interest Rates on U.S. Treasury Securities",
                    "publisher":"U.S. Department of the Treasury, Bureau of the Fiscal Service",
                    "url":TREASURY_PAGE,
                    "source_type":"licensed_government_financial_dataset",
                    "license_note":"Treasury Fiscal Data permits copying, adapting, redistributing, and other commercial/noncommercial use; source limitations are recorded in data manifests.",
                    "accessed_at":now_utc()[:10],
                    "content_sha256":result["manifest"]["raw_sha256"],
                    "acquired_at":result["manifest"]["acquired_at_utc"],
                })
                add_source(connection, {
                    "source_id":"treasury_fiscaldata_license",
                    "title":"Treasury Fiscal Data Licensing",
                    "publisher":"U.S. Department of the Treasury, Bureau of the Fiscal Service",
                    "url":"https://fiscaldata.treasury.gov/about-us/",
                    "source_type":"provider_license",
                    "license_note":"Treasury states that data on Fiscal Data may be copied, adapted, redistributed, or otherwise used for commercial and non-commercial purposes.",
                    "accessed_at":now_utc()[:10],
                    "content_sha256":None,
                    "acquired_at":result["manifest"]["acquired_at_utc"],
                })
                if not connection.execute("SELECT 1 FROM journal WHERE title='Phase 3.5 Treasury data acquisition'").fetchone():
                    add_journal_entry(connection, "acquisition", "Phase 3.5 Treasury data acquisition",
                        f"Imported {result['quality']['row_count']} monthly Treasury average-interest-rate observations ({result['quality']['date_start']} to {result['quality']['date_end']}) from {TREASURY_PAGE}. Source hash: {result['manifest']['raw_sha256']}. This is aggregate debt-rate data, not security price data.")
            _json(result)
        elif args.command == "acquire-treasury":
            from datetime import datetime, timezone
            run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            target = Path(__file__).resolve().parents[1] / "data" / "raw" / "treasury_fiscaldata" / "average_interest_rates" / run_id / "original.csv"
            downloaded = download_treasury_rates(target)
            result = import_treasury_rates(downloaded)
            _json(result)
        elif args.command == "import-csv":
            result = ingest_csv(args.path, symbol=args.symbol, provider=args.provider, source_url=args.source_url,
                rights_status=args.rights_status, adjustment_basis=args.adjustment_basis,
                requested_start=args.start, requested_end=args.end, currency=args.currency,
                exchange=args.exchange, volume_basis=args.volume_basis, market=args.market)
            _json(result)
        elif args.command == "features":
            windows = tuple(int(part) for part in args.windows.split(",") if part.strip())
            rows = load_normalized_csv(args.path)
            symbol = rows[0]["symbol"] if rows else "unknown"
            values, metadata = compute_features(rows, symbol=symbol, price_field=args.price_field,
                price_basis=args.price_basis, windows=windows, risk_free_annual=args.risk_free_annual)
            metadata["period_summary"] = summarize_features(values, metadata)
            output = args.output or args.path.with_name(args.path.stem + "_features.csv")
            output.parent.mkdir(parents=True, exist_ok=True)
            fields = list(dict.fromkeys(key for row in values for key in row))
            with output.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows(values)
            output.with_suffix(".manifest.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
            _json({"output": str(output), "manifest": str(output.with_suffix('.manifest.json')), "metadata": metadata})
        elif args.command == "correlations":
            series = {}
            for path in args.paths:
                rows = load_normalized_csv(path)
                if rows:
                    series[rows[0]["symbol"]] = rows
            _json(compute_correlations(series, price_field=args.price_field, price_basis=args.price_basis, window=args.window))
        return 0
    except DataQualityError as exc:
        _json(exc.report)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
