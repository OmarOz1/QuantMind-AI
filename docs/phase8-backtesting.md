# Phase 8 — Backtesting, validation, paper trading and dashboard

Phase 8 turns QuantMind from a research library into a platform that can test a
trading idea honestly, from start to finish:

```
import data ─► backtest (with costs + risk rules) ─► validation checks ─► dashboard
                                                                 │
                                          verdict = candidate ───┴─► paper trade forward (fake money)
```

Still research-only: there is no broker connection and no real orders.

## Install and check

```cmd
cd /d D:\QuantMind-AI
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts\backtest.py demo
```

Expected: 57 tests pass. `demo` writes two dashboards to `reports\backtests\demo\`
(`demo_US.html` and `demo_EGX.html`). Open them in a browser. They use generated
prices, so they prove the software works and say nothing about real markets.

## 1. Get real data in

**US stocks, automatic (Alpaca, free):** create an API key on the Alpaca dashboard (paper account keys work), then once:
```cmd
setx APCA_API_KEY_ID "your key id"
setx APCA_API_SECRET_KEY "your secret"
```
Reopen CMD, then one command downloads (split+dividend adjusted, since 2016) and imports:
```cmd
python scripts\fetch_alpaca.py AAPL
```
It prints the `processed_file` path and the validate command. Never paste your keys into code, files or chat.

**Any market, manual CSV:**

Use any daily OHLCV CSV you are allowed to keep (Date, Open, High, Low, Close,
Adj Close, Volume). The importer validates it and records where it came from.

US stock:
```cmd
python scripts\market_data.py import-csv AAPL.csv --symbol AAPL --provider my_provider --source-url "where it came from" ^
  --rights-status user_authorized --adjustment-basis split_dividend_adjusted --currency USD --exchange NASDAQ ^
  --volume-basis shares --start 2015-01-01
```

EGX stock (Sunday–Thursday calendar is picked automatically from the symbol):
```cmd
python scripts\market_data.py import-csv COMI.csv --symbol COMI --provider my_provider --source-url "where it came from" ^
  --rights-status user_authorized --adjustment-basis split_dividend_adjusted --currency EGP --exchange EGX ^
  --volume-basis shares --start 2015-01-01
```

The JSON output includes `processed_file`: that path is what the backtester reads.

Supported EGX symbols: EGX30, COMI, HRHO, TMGH, SWDY, ETEL, EAST, ABUK, FWRY, EFIH,
ORAS, JUFO. Add more to `EGX_SYMBOLS` in `src/quantmind_data/catalog.py`.

If your file has no adjusted close, use `--adjustment-basis unadjusted`. The
backtester will still run but flags the result: stock splits look like crashes
and dividends are missing.

## 2. Backtest

```cmd
python scripts\backtest.py strategies
python scripts\backtest.py run --data <processed_file> --strategy sma_cross --params "{\"fast\": 20, \"slow\": 100}"
```

How a simulated day works:

1. **At the open** the order decided yesterday is filled at the open price,
   made worse by half the bid-ask spread and by slippage, and fees are charged.
2. **At the close** the account is valued, risk rules are checked, and the
   strategy decides tomorrow's position.

A signal can never trade at the price that created it. Long-only, no leverage,
whole shares by default (`--fractional` to change), cash never goes negative.

### Strategies (baselines, not recommendations)

| Name | Idea | Default |
|---|---|---|
| `buy_and_hold` | Always invested. The benchmark. | – |
| `sma_cross` | Long when the fast moving average is above the slow one | fast 20, slow 100 |
| `rsi_reversion` | Buy oversold dips while above the 200-day trend; sell on recovery | RSI 14, in < 30, out > 55 |
| `momentum` | Long when the last N sessions' return is positive | 126 sessions |
| `donchian` | Buy a new N-day closing high, sell on an M-day closing low | 55 / 20 |

To add your own (including an ML model's predictions), write a function
`fn(closes, params) -> list of target weights in [0, 1]` in
`src/quantmind_backtest/strategies.py` and register it in `_REGISTRY`. The
look-ahead test will tell you if it peeks at the future.

### Costs

Every fill pays: commission (bp of value, with an optional minimum), half the
bid-ask spread, slippage, and on sells, any transaction tax.

| | Commission | Spread | Slippage | Sell tax | Round trip |
|---|---|---|---|---|---|
| US default | 0.5 bp | 2 bp | 3 bp | 0 | ~9 bp |
| EGX default | 20 bp | 20 bp | 15 bp | 5 bp | ~95 bp |

**These defaults are placeholders.** Replace them with your broker's real fee
schedule: `--commission-bps 25 --min-commission 5 --spread-bps 30 --slippage-bps 20 --sell-tax-bps 5`.
EGX costs are far higher than US costs, which matters most for strategies that trade often.

### Risk controls

| Flag | What it does |
|---|---|
| `--max-weight 0.5` | Never put more than 50% of the account in the position |
| `--vol-target 0.20` | Scale down when recent volatility is above 20% a year |
| `--stop-loss 0.10` | Exit if price falls 10% below the average entry |
| `--trailing-stop 0.15` | Exit if price falls 15% from its peak since entry |
| `--reentry-cooldown 20` | After a stop, wait 20 sessions (or for the strategy to go flat) before re-entering |
| `--max-dd-halt 0.25` | Kill switch: if the account is 25% below its peak, go to cash and stop trading |
| `--rebalance-threshold 0.05` | Skip position changes smaller than 5% to save costs |

## 3. Validate (the important part)

```cmd
python scripts\backtest.py validate --data <processed_file> --strategy all
```

With only ~5 years of data (e.g. Investing.com's limit), shorten the walk-forward windows:
`--wf-train-years 2 --wf-test-years 0.5`. That gives about six unseen test windows instead of one.

Writes `validation.json` and `dashboard.html` under `reports\backtests\<time>_<market>_<symbol>_<strategy>\`.

| Check | Fails when |
|---|---|
| no lookahead | Re-running on shortened history changes past signals or equity, meaning something peeks at the future |
| realistic results | Win rate > 80% over 20+ trades, Sharpe > 3, CAGR > 100%, or a tiny drawdown over years. These almost always mean a bug |
| survives 2x costs | Sharpe is not positive when all costs are doubled |
| out of sample positive | Walk-forward: parameters picked on 3 years, traded on the next unseen year, repeated. The stitched unseen-data Sharpe is ≤ 0 |
| beats buy and hold OOS | (warning) Out-of-sample Sharpe below simply holding |
| multiple testing | (warning) Deflated Sharpe probability < 0.95: the best result may just be the luckiest of many tries |
| enough trades | (warning) Fewer than 30 closed trades |

Verdicts:

- `reject`: a hard check failed.
- `inconclusive`: nothing failed, but the evidence is weak.
- `candidate_for_paper_trading`: everything passed. This is the best possible
  outcome, and it means "worth testing forward with fake money", not "profitable".
- `demo_only`: synthetic data.
- `benchmark`: buy and hold. It is the yardstick, so it is measured but never graded.

Expect most simple strategies on most stocks to come back `reject` or
`inconclusive`. That's the system working, not failing.

## 4. Dashboard

Each validation writes `dashboard.html`: a single file with no internet needed.
It shows the verdict and every check, headline numbers against buy-and-hold,
account value and drawdown charts (hover for values), the walk-forward
out-of-sample curve with the parameters chosen in each window, cost stress, all
strategies side by side, recent trades, and every assumption used. Light and dark themes.

## 5. Paper trade

Only after a `candidate_for_paper_trading` verdict:

```cmd
python scripts\paper_trade.py init --account reports\paper\comi_momentum.json --data <processed_file> ^
  --strategy momentum --commission-bps 25 --trailing-stop 0.15
```

The account will only ever trade bars **after** the last date in that file. Then, each trading day:

1. Import the updated CSV with `market_data.py import-csv` (new `processed_file`).
2. `python scripts\paper_trade.py step --account reports\paper\comi_momentum.json --data <new processed_file>`
3. `python scripts\paper_trade.py status --account reports\paper\comi_momentum.json`

`step` uses the exact same simulator as the backtester. It refuses to continue
if any bar it already used has changed (`--accept-revision` overrides this after
you've checked). After 3–6 months, compare the paper results to the backtest. A
large gap usually means the backtest was too optimistic.

## Known limits

- Daily bars only; no intraday data, order book or partial fills.
- One symbol per backtest; no portfolio of several stocks yet.
- Long-only; no short selling, margin or leverage.
- Public holidays are not modelled; only dates present in your data are traded.
- EGX price limits, trading suspensions and EGP/USD currency moves are not modelled.
- A fixed list of symbols means survivorship bias: stocks that were delisted are missing.
- Adjusted-close data can be revised later, so it is not a perfect point-in-time feed.

## Code map

| File | Role |
|---|---|
| `src/quantmind_backtest/markets.py` | US and EGX calendars, annualization, default costs |
| `src/quantmind_backtest/costs.py` | Fill prices, fees, cost scaling |
| `src/quantmind_backtest/data.py` | Load validated bars (adjusted OHLC), synthetic generator |
| `src/quantmind_backtest/strategies.py` | Indicators, five baseline strategies, parameter grids |
| `src/quantmind_backtest/risk.py` | Risk settings and realized volatility |
| `src/quantmind_backtest/engine.py` | Day-by-day simulator shared by backtests and paper trading |
| `src/quantmind_backtest/metrics.py` | Returns, Sharpe, Sortino, drawdown, turnover, costs, trade stats |
| `src/quantmind_backtest/validation.py` | Look-ahead, sanity flags, cost stress, walk-forward, deflated Sharpe, verdict |
| `src/quantmind_backtest/paper.py` | Forward-only paper account |
| `src/quantmind_backtest/dashboard.py` | Self-contained HTML report |
| `scripts/backtest.py`, `scripts/paper_trade.py` | Command-line tools |
| `tests/test_backtest.py` | 20 tests, including one proving a cheating strategy is caught |
