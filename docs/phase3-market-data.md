# Phase 3 market data infrastructure

## Status and data policy

The pipeline is implemented, but it contains no acquired market observations. It starts with SPY, QQQ, AAPL, NVDA, AMZN, JPM, GS, GLD, and TLT and targets 2015-01-01 onward. Each instrument may have a shorter history. Use only a file whose storage and use rights are documented or explicitly authorized. Yahoo, Stooq, and FRED were not selected; see [provider review](phase3-provider-review.md).

`data/raw/<provider>/<symbol>/<run>/` is a source snapshot with SHA-256, acquisition timestamp, manifest and quality report. `data/processed/` contains normalized CSVs and manifests only after fatal validation errors are absent. Generated price data remains git-ignored. Synthetic test fixtures are never described as market data.

The importer accepts Date, Open, High, Low, Close, Volume and optional Adjusted Close, Dividends, and Stock Splits columns. OHLCV is required. Missing values are preserved and reported; required OHLCV gaps fail validation. Optional event/adjusted values remain blank where unavailable. It does not fill, interpolate, deduplicate, adjust, rescale volume, or repair outliers. It flags invalid dates, duplicate dates, out-of-range observations, impossible prices/OHLC, negative volume, missing requested history, and large unexplained price discontinuities. A supplied authoritative session calendar can be checked by the Python API; no exchange calendar is bundled, so weekends are flagged and holidays are not inferred. Corporate actions are retained when present, but not independently verified.

The fixed requested ticker list is not point-in-time index or security membership. It therefore does not solve survivorship or delisting bias. Data `available_at` is conservatively marked after the session close; features containing day *t* close must only inform decisions from the next session onward. Historical adjusted prices may contain retrospective corporate-action changes, so a current download is not necessarily point-in-time history.

## Features and assumptions

- Simple and log close-to-close returns use explicitly selected `close` or `adjusted_close`. The operator states price basis; feature code rejects a mismatch against the import manifest.
- Moving averages use the trailing full window of observed rows, including current close. Partial windows are null.
- Rolling volatility is sample standard deviation (`ddof=1`) of trailing simple daily returns, annualized by `sqrt(252)`.
- Drawdown compounds returns from initial wealth 1.0 and tracks the running high-water mark. Maximum drawdown to date uses returns through that date.
- Sharpe is expanding mean daily excess return divided by sample deviation, multiplied by `sqrt(252)`. Default annual risk-free rate is explicitly 0%; it is converted to a daily geometric equivalent. Fewer than two valid returns or zero deviation yields null.
- Correlations use Pearson correlation on exact common observed return dates; no calendar filling or forward fill. A rolling window selects the latest common observations.

These calculations are descriptive, not strategy performance. Full-period summaries in the feature manifest are retrospective and must not be used as a feature in historical prediction.

## CLI

All commands use Python's standard library; no dependency installation is required. Run from the repository root:

```powershell
python scripts/market_data.py providers
python scripts/market_data.py symbols
python scripts/market_data.py register-providers
python scripts/market_data.py import-csv .\authorized.csv --symbol SPY --provider example --source-url "https://example.org/data" --rights-status documented_permitted --adjustment-basis split_dividend_adjusted --currency USD --exchange "NYSE Arca" --volume-basis "shares"
python scripts/market_data.py features .\data\processed\example\SPY\RUN.csv --price-field adjusted_close --price-basis split_dividend_adjusted
python scripts/market_data.py correlations .\one.csv .\two.csv --price-field close --price-basis unadjusted
```

Use `--rights-status user_authorized` only where authorization exists. `test_fixture` is reserved for synthetic fixtures. Never put API keys or credential-bearing URLs in provenance. `--start` and `--end` define validation bounds. Features emit a CSV and JSON manifest. The Python interface also exposes observed-date alignment and optional expected-session validation.

Provider due diligence is registered as source-reference metadata and one journal entry in the existing Phase 2 SQLite database; it adds no market price observations or extracted financial claims.

## Phase 3.5: acquired licensed financial data

Phase 3.5 adds Treasury Fiscal Data's **Average Interest Rates on U.S. Treasury Securities** as a separate economic/financial observation type. Treasury Fiscal Data explicitly permits its site data to be copied, adapted, redistributed, and otherwise used for commercial and noncommercial purposes. This is a monthly average interest-rate/debt-cost dataset, not a Treasury yield curve, tradable yield, security price, return, or factor. Its rows must never be transformed into OHLC bars.

The downloaded original CSV is at `data/raw/treasury_fiscaldata/average_interest_rates/2026-12-03/original.csv`. It is preserved byte-for-byte. Its SHA-256, source/API URL, license reference, retrieval time, date span, frequency, units, and limitations are in the adjacent manifest. The processed version and reports are under `data/processed/treasury_fiscaldata/average_interest_rates/`.

Actual dataset validation found 5,041 observations on 310 distinct monthly dates, 2001-01-31 through 2026-10-31, with no invalid dates or duplicate composite keys and 28 null rate values (preserved). The API response was CSV, required no account or API key, and was obtained with a free GET. The source identifies `record_date` as a publication date; exact public-availability timestamp/vintage rules were not established, so the series is not point-in-time safe without further timing research.

Initial descriptive statistics are calculated by the original `security_desc` category, in percentage points, excluding null rates and with no rescaling. See `descriptive_statistics.json`; these historical summaries are descriptive only. Example: Treasury Bills have 310 non-null monthly records, mean 1.9222%, median 1.286%, sample standard deviation 1.8481 percentage points, range 0.045%–6.059%. Total Marketable has 308 non-null rows, mean 3.0199%, median 2.5075%. These values describe average cost of outstanding debt, not yields available on each observation date.

Known limitations from Treasury: average rates are based on aggregate interest payments divided by total unmatured interest-bearing debt; total marketable, nonmarketable, and interest-bearing debt rates exclude TIPS and FRNs. Because debt composition and legacy coupons change over time, the series may lag current market rates. It covers multiple security descriptions and reporting hierarchies; a row is not one instrument. No missing values were filled.

Run `python scripts/market_data.py acquire-treasury` to fetch a fresh source snapshot with Python's standard library and no API key, or `python scripts/market_data.py import-treasury <path>` to reprocess an existing original CSV deterministically. The acquisition command is explicit and makes a public GET only when invoked. Due diligence and the data acquisition record are connected to the Phase 2 SQLite knowledge database.

Other inspected sources were not acquired: French factors/portfolios are copyrighted and lack a located explicit reuse grant; Nasdaq WIKI access and current license are unclear and the historic dataset stopped updating; TU Berlin's CC0 equity dataset has incomplete original provenance/methodology; no Kaggle/UCI candidate was found with independently verified underlying rights. U.S. Treasury Fiscal Data was selected because its own licensing page expressly grants broad reuse. See [Phase 3.5 source review](phase3.5-source-review.md).

## Agent review

Seven Codex-native specialist agents executed read-only design reviews for financial research, quantitative research, data engineering, AI engineering, backtesting, risk management, and validation. Their reviews informed provenance, point-in-time, corporate-action, and leakage controls. They did not fetch provider data, execute strategies, produce financial results, or call an external model API. Ruflo registered roles are not treated as execution evidence.
