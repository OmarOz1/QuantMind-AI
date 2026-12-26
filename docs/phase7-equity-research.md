# Phase 7 — historical equity research
Requires installed Phase 6. No new packages. No live data or trading.
Use only stock data you are authorized to retain and analyze.
The existing import-csv command accepts AAPL, NVDA, AMZN, MSFT, GOOGL, TSLA and earlier symbols.
For an authorized USD NASDAQ CSV with Date, Open, High, Low, Close, Adj Close, Volume and documented split/dividend adjusted Adj Close:
```cmd
python scripts\market_data.py import-csv AAPL.csv --symbol AAPL --provider my_provider --source-url "actual source description" --rights-status user_authorized --adjustment-basis split_dividend_adjusted --currency USD --exchange NASDAQ --volume-basis shares --start 2020-01-01
```
Replace the source, provider, start and other metadata with the actual facts. Copy the processed_file path from the JSON result.
```cmd
python scripts\equity_research.py "path-to-processed.csv" --output reports\aapl_research.json
python scripts\equity_research.py "first-processed.csv" "second-processed.csv" --start 2020-01-01 --end 2025-12-31
```
Optional --factors points to an authorized local Kenneth French daily factors ZIP from Phase 6. It requires exact return-date alignment; no discarded missing dates. Benchmark metrics use Phase 6 elapsed-year convention; standalone stock CAGR uses elapsed time between first and final price. Comparisons restrict stocks to a common date range with identical observed sessions. No exchange calendar certification without matching factors. Dates outside available data are not fabricated.
Returns are decimal, volatility annualized by sqrt(252), Sharpe assumes zero risk-free rate, and RSI uses Wilder smoothing. Moving averages and momentum are in observed sessions. Short histories produce null indicators. Adjusted-close data may be revised retrospectively; it is not a point-in-time trading feed. No fees, taxes, slippage, or real trade execution.
Demo data is entirely synthetic and cannot be compared to actual market benchmarks.
