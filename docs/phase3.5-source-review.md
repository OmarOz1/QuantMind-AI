# Phase 3.5 source review and acquisition record

Reviewed and acquired 2026-12-03. A free download was not treated as a license. We selected Treasury Fiscal Data because its official licensing page expressly permits copying, adapting, redistribution, and other commercial/noncommercial use.

## Acquired dataset

**Average Interest Rates on U.S. Treasury Securities** is published monthly by the U.S. Department of the Treasury's Bureau of the Fiscal Service / Office of Accounting. The dataset page showed coverage 2001-01-31 through 2026-10-31, monthly release, latest update 2026-11-05, and 5,041 table rows. Fields include record date, security type and description, average rate amount, source line number, and calendar/fiscal date fields. The average rate is calculated from aggregate interest payments divided by total unmatured interest-bearing debt. Treasury says that total marketable, nonmarketable, and total interest-bearing rates exclude TIPS and FRNs.

Acquired CSV: `data/raw/treasury_fiscaldata/average_interest_rates/2026-12-03/original.csv` (507,744 bytes; SHA-256 `03a71c3244e2de95adcee1350e170158fabe9f49275f6dcd25ca78f416cc6dc5`). The API was accessed with a GET and no key/account. No paid access was used. The original CSV remains unchanged; normalized observations, quality report, per-description descriptive statistics, and manifests are separate under `data/processed/treasury_fiscaldata/average_interest_rates/`.

Validation: 5,041 rows; 310 distinct monthly dates; 2001-01-31–2026-10-31; 28 missing rate values; no parse/date or duplicate-composite-key errors. Nulls remain null. Rates are kept in reported percentage points. Statistics use non-null observations and sample standard deviation (`ddof=1`); they are descriptive, not returns or forecasts.

### Initial summaries

| Original description | Non-null n | Mean % | Median % | Sample SD (percentage points) | Min % | Max % |
|---|---:|---:|---:|---:|---:|---:|
| Treasury Bills | 310 | 1.9222 | 1.2860 | 1.8481 | 0.045 | 6.059 |
| Treasury Notes | 310 | 2.8589 | 2.4265 | 1.1820 | 1.396 | 6.096 |
| Treasury Bonds | 310 | 5.4669 | 5.0685 | 1.8964 | 2.997 | 8.450 |
| Total Marketable | 308 | 3.0199 | 2.5075 | 1.1837 | 1.424 | 6.620 |

Rows from different security descriptions are not pooled because they have different meaning and may overlap in aggregation hierarchy. Rate levels are not investment returns.

## Alternatives reviewed

- **Kenneth French Data Library:** authoritative factor and portfolio-return data with daily FF3, daily momentum, daily portfolios and historical archives. But the library displays a copyright notice, and no official terms found in this review expressly grant persistent local storage or ML use. Not downloaded. Methodology/version details matter: CRSP FIZ history was discontinued after Dec 2024 and CIZ is used starting Jan 2025; monthly dividend-reinvestment conventions changed. Factors/portfolio returns are not OHLC.
- **Nasdaq Data Link WIKI/PRICES:** current access and WIKI-specific permission could not be verified. The current Nasdaq license is product/order-specific; WIKI was an old community-curated dataset that stopped updating in 2018 and had an official historical warning about reliability. No mirror was used.
- **Kaggle/UCI/academic mirrors:** no Kaggle or UCI stock-price dataset was found with both verifiable underlying provenance and explicit rights for local ML use. TU Berlin mldata `stockvalues` is tagged CC0 but its record has incomplete original source and measurement/action methodology; not selected for financial research despite the repository's CC0 declaration.
- **Government data:** Treasury Fiscal Data's licensing text expressly allows local reuse and ML research. This was the selected alternative. The separate Treasury.gov daily yield curve archive is useful but was not chosen for this acquisition because the clearer explicit broad reuse grant applies to the Fiscal Data site.

## Reproduction and source references

The one-time source URL used was `https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/avg_interest_rates?format=csv&page%5Bsize%5D=10000&sort=record_date`. No key or account is required by the observed endpoint. Run `python scripts/market_data.py acquire-treasury` to create a new dated raw snapshot and process it; run `python scripts/market_data.py import-treasury data/raw/treasury_fiscaldata/average_interest_rates/<run>/original.csv` to reprocess a stored snapshot.

- [Treasury Fiscal Data reuse terms](https://fiscaldata.treasury.gov/about-us/)
- [Treasury dataset metadata, schema, row count, and limitations](https://fiscaldata.treasury.gov/datasets/average-interest-rates-treasury-securities/)
- [Treasury API documentation](https://fiscaldata.treasury.gov/api-documentation/)
- [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/Ken.French/data_library.html)
- [Nasdaq Data Link API overview](https://www.nasdaq.com/products/data/data-link/api)
- [Nasdaq Data Link license terms](https://assets.ctfassets.net/mx0rke14e5yt/1d9opC78Sc76FsxoFedmF9/003ce415c4b85f12b4e43dcc0e506043/Data_Link_Terms_and_Conditions_-_effective_11.1.26.pdf)
- [TU Berlin CC0 dataset record](https://mldata-static.ml.tu-berlin.de/repository/data/viewslug/stockvalues/1.html)
