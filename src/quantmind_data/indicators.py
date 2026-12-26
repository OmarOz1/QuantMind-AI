"""Import and summarize licensed non-price financial/economic observations."""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import hashlib
import json
from math import isfinite
from pathlib import Path
import shutil
from statistics import mean, median, stdev
from typing import Any
from urllib.request import Request, urlopen

from .pipeline import PROJECT_ROOT


TREASURY_DATASET = "Average Interest Rates on U.S. Treasury Securities"
TREASURY_ENDPOINT = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/avg_interest_rates"
TREASURY_DOWNLOAD_URL = TREASURY_ENDPOINT + "?format=csv&page%5Bsize%5D=10000&sort=record_date"
TREASURY_PAGE = "https://fiscaldata.treasury.gov/datasets/average-interest-rates-treasury-securities/"
TREASURY_LICENSE = "https://fiscaldata.treasury.gov/about-us/"
TREASURY_FIELDS = {"record_date", "security_type_desc", "security_desc", "avg_interest_rate_amt", "src_line_nbr"}


def download_treasury_rates(destination: str | Path) -> Path:
    """Download the public CSV endpoint with Python's standard library; no key is needed."""
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    request = Request(TREASURY_DOWNLOAD_URL, headers={"User-Agent":"QuantMind-AI/1.0 (local research data acquisition)"})
    with urlopen(request, timeout=45) as response:
        if response.status != 200:
            raise OSError(f"Treasury Fiscal Data returned HTTP {response.status}")
        content = response.read()
    first_line = content.splitlines()[0].decode("utf-8-sig") if content else ""
    if "record_date" not in first_line or "avg_interest_rate_amt" not in first_line:
        raise ValueError("Treasury response did not contain the expected CSV header; file not written")
    with target.open("xb") as stream:
        stream.write(content)
    return target


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def import_treasury_rates(
    source_file: str | Path,
    *,
    acquired_at_utc: str | None = None,
    raw_dir: str | Path | None = None,
    processed_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate a downloaded source CSV, retain it byte-for-byte, and normalize separately."""
    source = Path(source_file)
    if not source.is_file():
        raise FileNotFoundError(source)
    content = source.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    raw_directory = Path(raw_dir) if raw_dir else source.parent
    raw_directory.mkdir(parents=True, exist_ok=True)
    original = raw_directory / "original.csv"
    if source.resolve() != original.resolve():
        if original.exists() and hashlib.sha256(original.read_bytes()).hexdigest() != digest:
            raise FileExistsError(f"Refusing to replace a different raw source file: {original}")
        if not original.exists():
            shutil.copyfile(source, original)

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    null_rates = 0
    with original.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = set(reader.fieldnames or [])
        if not TREASURY_FIELDS.issubset(headers):
            raise ValueError(f"Unexpected Treasury CSV schema; missing {sorted(TREASURY_FIELDS - headers)}")
        for line_number, raw in enumerate(reader, start=2):
            raw_date = (raw.get("record_date") or "").strip()
            try:
                record_date = date.fromisoformat(raw_date[:10]).isoformat()
            except ValueError:
                errors.append({"code":"invalid_date", "line":line_number, "value":raw_date})
                continue
            amount_text = (raw.get("avg_interest_rate_amt") or "").strip()
            if amount_text == "" or amount_text.casefold() in {"null", "none", "na"}:
                amount = None
                null_rates += 1
            else:
                try:
                    amount = float(amount_text.rstrip("%"))
                except ValueError:
                    errors.append({"code":"invalid_rate", "line":line_number, "value":amount_text})
                    continue
                if not isfinite(amount):
                    errors.append({"code":"nonfinite_rate", "line":line_number, "value":amount_text})
                    continue
            try:
                source_line = int(raw["src_line_nbr"])
            except (ValueError, TypeError):
                errors.append({"code":"invalid_source_line", "line":line_number})
                continue
            rows.append({
                "record_date":record_date,
                "security_type_desc":raw["security_type_desc"],
                "security_desc":raw["security_desc"],
                "avg_interest_rate_amt":amount,
                "src_line_nbr":source_line,
                "record_fiscal_year":raw.get("record_fiscal_year", ""),
                "record_fiscal_quarter":raw.get("record_fiscal_quarter", ""),
                "record_calendar_year":raw.get("record_calendar_year", ""),
                "record_calendar_quarter":raw.get("record_calendar_quarter", ""),
                "record_calendar_month":raw.get("record_calendar_month", ""),
                "record_calendar_day":raw.get("record_calendar_day", ""),
            })

    keys = [(r["record_date"], r["security_type_desc"], r["security_desc"], r["src_line_nbr"]) for r in rows]
    if len(keys) != len(set(keys)):
        errors.append({"code":"duplicate_composite_key", "count":len(keys)-len(set(keys))})
    if not rows:
        errors.append({"code":"empty_dataset"})
    ordered_dates = sorted({r["record_date"] for r in rows})
    month_ordinals = sorted({date.fromisoformat(value).year * 12 + date.fromisoformat(value).month for value in ordered_dates})
    missing_month_ordinals = sorted(set(range(month_ordinals[0], month_ordinals[-1] + 1)) - set(month_ordinals)) if month_ordinals else []
    by_description: dict[str, list[float]] = {}
    for row in rows:
        if row["avg_interest_rate_amt"] is not None:
            by_description.setdefault(row["security_desc"], []).append(row["avg_interest_rate_amt"])
    stats = {}
    for description, values in sorted(by_description.items()):
        stats[description] = {
            "count":len(values), "mean_percent":mean(values), "median_percent":median(values),
            "sample_stddev_percent":stdev(values) if len(values) > 1 else None,
            "min_percent":min(values), "max_percent":max(values),
        }
    quality = {
        "dataset":TREASURY_DATASET,
        "row_count":len(rows), "distinct_record_dates":len(ordered_dates),
        "missing_month_count":len(missing_month_ordinals),
        "date_start":ordered_dates[0] if ordered_dates else None,
        "date_end":ordered_dates[-1] if ordered_dates else None,
        "missing_rate_count":null_rates,
        "security_descriptions":sorted({r["security_desc"] for r in rows}),
        "errors":errors, "passed":not errors,
        "date_policy":"record_date is Treasury's published record date; point-in-time availability timestamp not established",
        "limitations":[
            "Monthly average debt interest rates, not daily market yields, security prices, returns, or factor returns.",
            "Rates are calculated from aggregate interest payments divided by total unmatured interest-bearing debt.",
            "Total Marketable, Total Nonmarketable, and Total Interest-bearing Debt rates exclude TIPS and FRNs.",
            "Mix of debt types and legacy coupons can make these averages lag current market rates.",
            "Per-description record coverage is not assumed complete; missing values remain null.",
        ],
    }
    acquired = acquired_at_utc or _now_utc()
    manifest = {
        "dataset":TREASURY_DATASET,
        "publisher":"U.S. Department of the Treasury, Bureau of the Fiscal Service / Office of Accounting",
        "source_url":TREASURY_ENDPOINT,
        "download_url":TREASURY_DOWNLOAD_URL,
        "dataset_page":TREASURY_PAGE,
        "license":"Treasury Fiscal Data states that site data may be copied, adapted, redistributed, and otherwise used for non-commercial and commercial purposes.",
        "license_url":TREASURY_LICENSE,
        "rights_status":"documented_permitted",
        "original_format":"CSV preserved byte-for-byte as original.csv",
        "raw_file":str(original.resolve()), "raw_sha256":digest, "raw_byte_count":len(content),
        "acquired_at_utc":acquired, "row_count":len(rows),
        "date_start":quality["date_start"], "date_end":quality["date_end"],
        "frequency":"monthly", "units":"percentage points as reported; no conversion to decimal fraction",
        "api_key_required":False,
        "known_limitations":quality["limitations"],
    }
    raw_directory.joinpath("manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
    raw_directory.joinpath("quality.json").write_text(json.dumps(quality, indent=2)+"\n", encoding="utf-8")
    output_dir = Path(processed_root) if processed_root else PROJECT_ROOT / "data" / "processed" / "treasury_fiscaldata" / "average_interest_rates"
    output_dir.mkdir(parents=True, exist_ok=True)
    processed = output_dir / "observations.csv"
    if quality["passed"]:
        fields = list(rows[0])
        with processed.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for row in sorted(rows, key=lambda r:(r["record_date"], r["src_line_nbr"])):
                writer.writerow(row)
        (output_dir / "quality.json").write_text(json.dumps(quality, indent=2)+"\n", encoding="utf-8")
        (output_dir / "descriptive_statistics.json").write_text(json.dumps({"dataset":TREASURY_DATASET,"unit":"percentage points","per_security_description":stats,"descriptive_only":True}, indent=2)+"\n", encoding="utf-8")
        (output_dir / "manifest.json").write_text(json.dumps({**manifest,"processed_file":str(processed.resolve()),"processed_sha256":hashlib.sha256(processed.read_bytes()).hexdigest()}, indent=2)+"\n", encoding="utf-8")
    return {"manifest":manifest,"quality":quality,"descriptive_statistics":stats,"processed_file":str(processed) if quality["passed"] else None}
