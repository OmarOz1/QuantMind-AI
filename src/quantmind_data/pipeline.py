"""Provider-neutral daily-bar CSV ingestion, immutable raw archive, and validation."""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
from typing import Any, Iterable
import uuid
from urllib.parse import parse_qsl, urlparse

from .catalog import MARKET_OF_SYMBOL, SYMBOLS, TARGET_START, WEEKEND_DAYS


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_ROOT = PROJECT_ROOT / "data" / "raw"
PROCESSED_ROOT = PROJECT_ROOT / "data" / "processed"
QUALITY_ROOT = PROJECT_ROOT / "reports" / "data_quality"

ADJUSTMENT_BASES = {"unadjusted", "split_adjusted", "split_dividend_adjusted", "provider_unspecified"}
RIGHTS_STATUSES = {"documented_permitted", "user_authorized", "test_fixture"}

ALIASES = {
    "date": {"date", "datetime", "timestamp"},
    "open": {"open", "1. open"},
    "high": {"high", "2. high"},
    "low": {"low", "3. low"},
    "close": {"close", "4. close"},
    "adjusted_close": {"adj close", "adjclose", "adjusted close", "adjusted_close", "5. adjusted close"},
    "volume": {"volume", "6. volume"},
    "dividend": {"dividends", "dividend", "7. dividend amount"},
    "stock_split": {"stock splits", "stock split", "splits", "8. split coefficient"},
}
REQUIRED_COLUMNS = ("date", "open", "high", "low", "close", "volume")


class DataQualityError(ValueError):
    def __init__(self, report: dict[str, Any]):
        self.report = report
        super().__init__(f"Data quality checks failed: {len(report['errors'])} error(s)")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _header_key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower().replace("_", " "))


def _parse_number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    token = value.strip().replace(",", "")
    if token.casefold() in {"na", "n/a", "null", "nan", "none", "-"}:
        return None
    try:
        result = float(token)
    except ValueError as exc:
        raise ValueError(f"not numeric: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"not finite: {value!r}")
    return result


def _normalize_headers(fieldnames: list[str] | None) -> dict[str, str]:
    if not fieldnames:
        raise ValueError("CSV has no header row")
    output: dict[str, str] = {}
    for original in fieldnames:
        normalized = _header_key(original)
        for canonical, aliases in ALIASES.items():
            if normalized in {_header_key(a) for a in aliases}:
                if canonical in output:
                    raise ValueError(f"CSV has duplicate aliases for {canonical}")
                output[canonical] = original
    missing = [name for name in REQUIRED_COLUMNS if name not in output]
    if missing:
        raise ValueError(f"CSV is missing required columns: {', '.join(missing)}")
    return output


def _read_csv(path: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    rows: list[dict[str, Any]] = []
    null_counts: dict[str, int] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        mapping = _normalize_headers(reader.fieldnames)
        for line_number, item in enumerate(reader, start=2):
            row: dict[str, Any] = {"source_line": line_number}
            raw_date = (item.get(mapping["date"]) or "").strip()
            try:
                row["date"] = date.fromisoformat(raw_date[:10]).isoformat()
            except ValueError:
                row["date"] = None
                row["_date_error"] = f"line {line_number}: invalid ISO-compatible date {raw_date!r}"
            for field in ALIASES:
                if field == "date":
                    continue
                raw_value = item.get(mapping[field]) if field in mapping else None
                try:
                    row[field] = _parse_number(raw_value)
                except ValueError as exc:
                    row[field] = None
                    row[f"_{field}_error"] = f"line {line_number}: {exc}"
                if row[field] is None:
                    null_counts[field] = null_counts.get(field, 0) + 1
            rows.append(row)
    return rows, null_counts


def validate_bars(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    requested_start: str = TARGET_START,
    requested_end: str | None = None,
    adjustment_basis: str = "provider_unspecified",
    source_headers: Iterable[str] = (),
    expected_sessions: Iterable[str] | None = None,
    weekend_days: tuple[int, ...] = (5, 6),
) -> dict[str, Any]:
    """Validate daily bars; missing values are reported and never filled.

    weekend_days: (5, 6) for US Sat/Sun; (4, 5) for EGX Fri/Sat."""
    start = date.fromisoformat(requested_start)
    end = date.fromisoformat(requested_end) if requested_end else date.today()
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen: set[str] = set()
    out_of_range = 0
    missing_by_field: dict[str, int] = {}
    valid_dates: list[str] = []

    for row in rows:
        line = row.get("source_line")
        if row.get("_date_error"):
            errors.append({"code":"invalid_date", "detail":row["_date_error"]})
            continue
        day = date.fromisoformat(row["date"])
        if row["date"] in seen:
            errors.append({"code":"duplicate_date", "date":row["date"], "line":line})
        seen.add(row["date"])
        if day < start or day > end:
            out_of_range += 1
            errors.append({"code":"date_out_of_requested_range", "date":row["date"], "line":line})
        if day.weekday() in weekend_days:
            warnings.append({"code":"weekend_session", "date":row["date"], "line":line, "detail":"Review provider calendar; no row was removed."})
        valid_dates.append(row["date"])

        for field in REQUIRED_COLUMNS[1:]:
            if row.get(f"_{field}_error"):
                errors.append({"code":"invalid_numeric_value", "field":field, "detail":row[f"_{field}_error"]})
            value = row.get(field)
            if value is None:
                missing_by_field[field] = missing_by_field.get(field, 0) + 1
                errors.append({"code":"missing_required_value", "field":field, "date":row["date"], "line":line})
            elif field != "volume" and value <= 0:
                errors.append({"code":"nonpositive_price", "field":field, "value":value, "date":row["date"], "line":line})
            elif field == "volume" and value < 0:
                errors.append({"code":"negative_volume", "value":value, "date":row["date"], "line":line})

        if all(row.get(key) is not None for key in ("open", "high", "low", "close")):
            if row["high"] < max(row["open"], row["close"]) or row["low"] > min(row["open"], row["close"]) or row["high"] < row["low"]:
                errors.append({"code":"inconsistent_ohlc", "date":row["date"], "line":line})
        for action in ("adjusted_close", "dividend", "stock_split"):
            if row.get(f"_{action}_error"):
                errors.append({"code":"invalid_numeric_value", "field":action, "detail":row[f"_{action}_error"]})
        if row.get("adjusted_close") is not None and row["adjusted_close"] <= 0:
            errors.append({"code":"nonpositive_adjusted_close", "date":row["date"], "line":line})
        if row.get("stock_split") is not None and row["stock_split"] < 0:
            errors.append({"code":"invalid_split_ratio", "date":row["date"], "line":line})
        if row.get("dividend") is not None and row["dividend"] < 0:
            warnings.append({"code":"negative_distribution_value", "date":row["date"], "line":line, "detail":"Retained as reported; confirm provider convention."})

    ordered = sorted(valid_dates)
    if len(ordered) != len(set(ordered)):
        pass  # Duplicate dates are already reported and remain fatal.
    if ordered and adjustment_basis == "split_dividend_adjusted" and not any(r.get("adjusted_close") is not None for r in rows):
        errors.append({"code":"adjustment_basis_without_adjusted_values", "detail":"Split-and-dividend-adjusted basis was declared but no adjusted close values were present."})

    ordered_rows = sorted((r for r in rows if r.get("date")), key=lambda r:r["date"])
    action_dates = {r["date"] for r in ordered_rows if r.get("stock_split") not in (None, 0, 1)}
    for previous, current in zip(ordered_rows, ordered_rows[1:]):
        a, b = previous.get("close"), current.get("close")
        if a and b and max(a / b, b / a) >= 1.8 and current["date"] not in action_dates:
            warnings.append({"code":"unexplained_price_discontinuity", "date":current["date"], "prior_date":previous["date"], "detail":"Large close-price change; check splits, distributions, symbol changes, or source errors. No repair was applied."})

    headers = {_header_key(h) for h in source_headers}
    action_fields_present = any(_header_key(alias) in headers for alias in ALIASES["stock_split"] | ALIASES["dividend"])
    if not action_fields_present:
        warnings.append({"code":"corporate_actions_not_in_source", "detail":"Source CSV has no split or dividend event fields; discontinuity checks cannot verify all corporate actions."})
    if not rows:
        errors.append({"code":"empty_dataset", "detail":"No daily bars were parsed."})
    elif valid_dates:
        if min(valid_dates) > start.isoformat():
            warnings.append({"code":"history_starts_after_requested_start", "requested_start":start.isoformat(), "first_observation":min(valid_dates), "detail":"Confirm listing history and source coverage; no earlier rows were synthesized."})
        if requested_end and max(valid_dates) < end.isoformat():
            warnings.append({"code":"history_ends_before_requested_end", "requested_end":end.isoformat(), "last_observation":max(valid_dates), "detail":"Confirm source freshness and requested date range; no rows were added."})
    calendar_status = "not_performed_without_authoritative_exchange_calendar"
    if expected_sessions is not None:
        calendar = {date.fromisoformat(d).isoformat() for d in expected_sessions if start <= date.fromisoformat(d) <= end}
        observed = {d for d in valid_dates if start <= date.fromisoformat(d) <= end}
        absent = sorted(calendar - observed)
        extras = sorted(observed - calendar)
        if absent:
            errors.append({"code":"missing_expected_sessions", "dates":absent, "count":len(absent)})
        if extras:
            errors.append({"code":"dates_not_in_calendar", "dates":extras, "count":len(extras)})
        calendar_status = "checked_against_supplied_calendar"
    return {
        "symbol":symbol,
        "requested_start":start.isoformat(),
        "requested_end":end.isoformat(),
        "row_count":len(rows),
        "date_start":min(valid_dates) if valid_dates else None,
        "date_end":max(valid_dates) if valid_dates else None,
        "out_of_range_count":out_of_range,
        "missing_required_by_field":missing_by_field,
        "calendar_check":calendar_status,
        "action_fields_present":action_fields_present,
        "adjustment_basis":adjustment_basis,
        "errors":errors,
        "warnings":warnings,
        "passed":not errors,
    }


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_normalized_csv(path: Path, rows: list[dict[str, Any]], provenance: dict[str, Any]) -> None:
    fields = ["date", "symbol", "open", "high", "low", "close", "adjusted_close", "volume", "dividend", "stock_split", "provider", "exchange", "currency", "volume_basis", "acquired_at_utc", "raw_sha256", "adjustment_basis", "available_at"]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in sorted(rows, key=lambda r:r["date"]):
            writer.writerow({
                "date":row["date"],
                "symbol":provenance["symbol"],
                **{key:("" if row.get(key) is None else row.get(key)) for key in ("open","high","low","close","adjusted_close","volume","dividend","stock_split")},
                "provider":provenance["provider"],
                "exchange":provenance["exchange"],
                "currency":provenance["currency"],
                "volume_basis":provenance["volume_basis"],
                "acquired_at_utc":provenance["acquired_at_utc"],
                "raw_sha256":provenance["raw_sha256"],
                "adjustment_basis":provenance["adjustment_basis"],
                "available_at":"after_session_close",
            })


def ingest_csv(
    source_file: str | Path,
    *,
    symbol: str,
    provider: str,
    source_url: str,
    rights_status: str,
    adjustment_basis: str,
    requested_start: str = TARGET_START,
    requested_end: str | None = None,
    currency: str = "USD",
    exchange: str = "US-listed; venue not asserted",
    volume_basis: str = "provider-reported; no rescaling applied",
    market: str | None = None,
    raw_root: str | Path = RAW_ROOT,
    processed_root: str | Path = PROCESSED_ROOT,
    quality_root: str | Path = QUALITY_ROOT,
) -> dict[str, Any]:
    """Copy one authorized local CSV snapshot into raw, validate, then normalize it."""
    source = Path(source_file)
    if not source.is_file():
        raise FileNotFoundError(source)
    normalized_symbol = symbol.strip().upper()
    if normalized_symbol not in SYMBOLS:
        raise ValueError(f"Symbol must be in the research universe: {', '.join(SYMBOLS)}")
    market_code = (market or MARKET_OF_SYMBOL[normalized_symbol]).strip().upper()
    if market_code not in WEEKEND_DAYS:
        raise ValueError(f"market must be one of: {', '.join(WEEKEND_DAYS)}")
    if rights_status not in RIGHTS_STATUSES:
        raise ValueError(f"rights_status must be one of: {', '.join(sorted(RIGHTS_STATUSES))}")
    if adjustment_basis not in ADJUSTMENT_BASES:
        raise ValueError(f"adjustment_basis must be one of: {', '.join(sorted(ADJUSTMENT_BASES))}")
    if not source_url.strip():
        raise ValueError("A source URL or explicit local-source description is required")
    parsed_source = urlparse(source_url.strip())
    secret_names = {"apikey", "api_key", "key", "token", "access_token", "password", "secret"}
    if any(name.casefold() in secret_names for name, _ in parse_qsl(parsed_source.query, keep_blank_values=True)):
        raise ValueError("Source URL appears to contain a credential; omit credentials from provenance")
    if not currency.strip() or not exchange.strip() or not volume_basis.strip():
        raise ValueError("Currency, exchange description, and volume basis must be explicit")

    content = source.read_bytes()
    raw_sha = hashlib.sha256(content).hexdigest()
    acquired = _utc_now()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    provider_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", provider.strip()).strip("_").lower() or "user_supplied"
    raw_dir = Path(raw_root) / provider_slug / normalized_symbol / run_id
    raw_dir.mkdir(parents=True, exist_ok=False)
    raw_path = raw_dir / source.name
    shutil.copyfile(source, raw_path)
    rows, null_counts = _read_csv(raw_path)
    with raw_path.open("r", encoding="utf-8-sig", newline="") as stream:
        headers = next(csv.reader(stream), [])
    quality = validate_bars(rows, symbol=normalized_symbol, requested_start=requested_start, requested_end=requested_end, adjustment_basis=adjustment_basis, source_headers=headers, weekend_days=WEEKEND_DAYS[market_code])
    quality["null_counts_all_fields"] = null_counts
    quality["duplicate_dates"] = sum(1 for e in quality["errors"] if e["code"] == "duplicate_date")

    provenance = {
        "schema_version":"1.0",
        "pipeline":"QuantMind market data CSV importer",
        "symbol":normalized_symbol,
        "universe_scope":"fixed_current_requested_symbols",
        "point_in_time_membership":False,
        "provider":provider.strip(),
        "source_url":source_url.strip(),
        "market":market_code,
        "currency":currency.strip().upper(),
        "exchange":exchange.strip(),
        "rights_status":rights_status,
        "requested_start":requested_start,
        "requested_end":requested_end or date.today().isoformat(),
        "acquired_at_utc":acquired,
        "raw_file":str(raw_path.resolve()),
        "raw_sha256":raw_sha,
        "raw_byte_count":len(content),
        "row_count":len(rows),
        "adjustment_basis":adjustment_basis,
        "volume_basis":volume_basis.strip(),
        "corporate_actions":"events retained when present; not inferred or repaired",
        "quality_report":"quality.json",
        "data_policy":"No filling, interpolation, outlier correction, or corporate-action repair.",
    }
    _write_json(raw_dir / "manifest.json", provenance)
    _write_json(raw_dir / "quality.json", quality)
    quality_dir = Path(quality_root)
    quality_dir.mkdir(parents=True, exist_ok=True)
    _write_json(quality_dir / f"{normalized_symbol}_{run_id}.json", quality)

    result = {"run_id":run_id, "raw_file":str(raw_path), "manifest":str(raw_dir / "manifest.json"), "quality_report":str(raw_dir / "quality.json"), "processed_file":None, "quality":quality}
    if not quality["passed"]:
        raise DataQualityError(quality)

    processed_dir = Path(processed_root) / provider_slug / normalized_symbol
    processed_dir.mkdir(parents=True, exist_ok=True)
    processed_path = processed_dir / f"{run_id}.csv"
    _write_normalized_csv(processed_path, rows, provenance)
    _write_json(processed_path.with_suffix(".manifest.json"), provenance)
    result["processed_file"] = str(processed_path)
    return result


def load_normalized_csv(path: str | Path) -> list[dict[str, Any]]:
    """Load processed CSV without filling blanks; values stay None when absent."""
    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            parsed: dict[str, Any] = dict(row)
            for key in ("open","high","low","close","adjusted_close","volume","dividend","stock_split"):
                parsed[key] = _parse_number(row.get(key))
            parsed["date"] = date.fromisoformat(row["date"]).isoformat()
            rows.append(parsed)
    return rows


def align_symbol_dates(series_by_symbol: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Report observed-date overlap only; this does not assert a full market calendar."""
    dates = {symbol:{r["date"] for r in rows} for symbol, rows in series_by_symbol.items()}
    if not dates:
        return {"symbols":{}, "common_dates":[], "common_date_count":0, "calendar":"observed-date intersection only"}
    starts = {symbol:min(ds) for symbol, ds in dates.items() if ds}
    ends = {symbol:max(ds) for symbol, ds in dates.items() if ds}
    overlap_start = max(starts.values()) if starts else None
    overlap_end = min(ends.values()) if ends else None
    if not overlap_start or not overlap_end or overlap_start > overlap_end:
        return {"symbols":{s:{"observed":len(ds), "missing_from_union_in_common_range":None} for s, ds in dates.items()}, "common_dates":[], "common_date_count":0, "calendar":"no shared date range; no calendar-based missingness inferred"}
    reference = set().union(*(ds for ds in dates.values()))
    common_reference = {d for d in reference if overlap_start <= d <= overlap_end}
    per_symbol = {}
    for symbol, ds in dates.items():
        observed = {d for d in ds if overlap_start <= d <= overlap_end}
        per_symbol[symbol] = {"observed_in_common_range":len(observed), "absent_on_other_symbols_observed_dates":len(common_reference - observed)}
    return {
        "overlap_start":overlap_start,
        "overlap_end":overlap_end,
        "symbols":per_symbol,
        "common_dates":sorted(set.intersection(*(ds for ds in dates.values()))) if dates else [],
        "common_date_count":len(set.intersection(*(ds for ds in dates.values()))) if dates else 0,
        "union_dates_in_common_range":len(common_reference),
        "calendar":"observed-date comparison only; weekends/holidays are not marked missing without an authoritative calendar",
    }
