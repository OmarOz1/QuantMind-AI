"""Provider due-diligence record; these profiles do not initiate network access."""

from __future__ import annotations

from typing import Any

from quantmind_knowledge.db import add_journal_entry, add_source, now_utc


US_SYMBOLS = ("SPY", "QQQ", "AAPL", "NVDA", "AMZN", "JPM", "GS", "GLD", "TLT", "MSFT", "GOOGL", "TSLA")
# Egyptian Exchange (EGX) tickers. EGX30 is the benchmark index; check each
# ticker against your data provider before importing.
EGX_SYMBOLS = ("EGX30", "COMI", "HRHO", "TMGH", "SWDY", "ETEL", "EAST", "ABUK", "FWRY", "EFIH", "ORAS", "JUFO")
SYMBOLS = US_SYMBOLS + EGX_SYMBOLS
MARKET_OF_SYMBOL = {**{s: "US" for s in US_SYMBOLS}, **{s: "EGX" for s in EGX_SYMBOLS}}
WEEKEND_DAYS = {"US": (5, 6), "EGX": (4, 5)}  # Python weekday numbers: Mon=0 ... Sun=6
TARGET_START = "2015-01-01"

PROVIDERS: list[dict[str, Any]] = [
    {
        "provider_id": "yahoo_finance",
        "access_status": "manual_view_accessible_download_paid_automation_restricted",
        "automated_ingestion_selected": False,
        "limitations": "Historical pages can be viewed. Yahoo Help says CSV download requires Finance Gold; Yahoo Terms prohibit automated data collection without express prior permission. The site distinguishes split-adjusted Close from dividend-and-split-adjusted Adj Close; prices and terms can change.",
        "sources": [
            {"source_id":"yahoo_download_help","title":"Download historical data in Yahoo Finance","publisher":"Yahoo Help","url":"https://help.yahoo.com/kb/SLN2311.html","source_type":"provider_access_documentation","license_note":"Help page states CSV download requires Yahoo Finance Gold; captured as provider due-diligence metadata only.","locator":"Historical data download requirements"},
            {"source_id":"yahoo_terms","title":"Yahoo Terms of Service","publisher":"Yahoo","url":"https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html","source_type":"provider_terms","license_note":"Terms prohibit automated data collection without express prior permission; provider not selected for automated ingestion.","locator":"Section 2(d), automated access and collection"},
            {"source_id":"yahoo_adjustment_help","title":"What is the adjusted close?","publisher":"Yahoo Help","url":"https://help.yahoo.com/kb/SLN28256.html","source_type":"provider_data_documentation","license_note":"Documents Yahoo's split and dividend adjustment explanation; not a general license to store or redistribute data.","locator":"Adjusted-close definition and multipliers"},
        ],
    },
    {
        "provider_id": "stooq",
        "access_status": "automated_access_unverified_terms_unverified",
        "automated_ingestion_selected": False,
        "limitations": "Stooq historical-data and terms pages returned a JavaScript browser-verification page during inspection. Current official terms and scripted access could not be verified. Third-party descriptions of personal-use limits or CAPTCHA/key access are not treated as confirmed permission.",
        "sources": [
            {"source_id":"stooq_history_page","title":"Stooq historical data page (access check)","publisher":"Stooq","url":"https://stooq.com/q/d/?s=spy.us","source_type":"provider_access_check","license_note":"Page presented JavaScript browser verification when inspected; terms and data access remain unresolved.","locator":"Access check performed 2026-12-03"},
            {"source_id":"stooq_terms_page","title":"Stooq terms page (access check)","publisher":"Stooq","url":"https://stooq.com/t/?i=11","source_type":"provider_terms_access_check","license_note":"Page presented JavaScript browser verification; no license conclusion is inferred.","locator":"Access check performed 2026-12-03"},
        ],
    },
    {
        "provider_id": "fred_api",
        "access_status": "documented_api_key_required_storage_and_ml_restricted",
        "automated_ingestion_selected": False,
        "limitations": "The API is documented and requires a registered key. FRED API Terms prohibit storing, caching, archiving, or incorporating FRED content into a database and prohibit API use for software or machine-learning development. This conflicts with QuantMind's persistent research pipeline.",
        "sources": [
            {"source_id":"fred_series_observations","title":"fred/series/observations API documentation","publisher":"Federal Reserve Bank of St. Louis","url":"https://fred.stlouisfed.org/docs/api/fred/series_observations.html","source_type":"provider_api_documentation","license_note":"Documents observation retrieval and registered API key requirement; API terms separately restrict storage and software/ML use.","locator":"Description, response formats, API key"},
            {"source_id":"fred_api_terms","title":"FRED API Terms of Use","publisher":"Federal Reserve Bank of St. Louis","url":"https://fred.stlouisfed.org/docs/api/terms_of_use.html","source_type":"provider_terms","license_note":"Terms prohibit caching/archiving/database incorporation and API use for software or machine-learning development; FRED is not selected for persistent ingestion.","locator":"API Key; Limitations; Prohibitions"},
        ],
    },
]


def register_provider_research(connection) -> dict[str, int]:
    """Add due-diligence citations to the existing Phase 2 knowledge database."""
    timestamp = now_utc()
    source_count = 0
    for provider in PROVIDERS:
        for source in provider["sources"]:
            add_source(connection, {
                **source,
                "accessed_at": "2026-12-03",
                "content_sha256": None,
                "acquired_at": timestamp,
            })
            source_count += 1
    if not connection.execute("SELECT 1 FROM journal WHERE title='Phase 3 provider due diligence'").fetchone():
        body = "\n".join(f"{p['provider_id']}: {p['access_status']}. {p['limitations']}" for p in PROVIDERS)
        add_journal_entry(connection, "acquisition", "Phase 3 provider due diligence", body)
    return {"providers_reviewed": len(PROVIDERS), "source_records": source_count}
