# QuantMind AI

QuantMind AI tests trading and forecasting ideas and tries hard to prove them wrong. It is a Python research platform that imports market data, runs cost-aware backtests, checks whether the results can be trusted, and lets a strategy trade forward with fake money.

It never says a strategy is profitable. The best verdict it can give is "worth testing with fake money", and in the tests below nothing earned even that.

![Validation dashboard on synthetic demo data](docs/images/dashboard-demo.png)

*Dashboard for the built-in demo. The prices are generated, so the numbers only show that the software works.*

## What I found

**Trading rules.** Four textbook strategies on SPY, NVDA and TSLA, daily prices from January 2016 to December 2026. The Sharpe ratios below (return per unit of risk, higher is better) come from walk-forward testing: settings are chosen on three past years, then traded on the next unseen year. The unseen period runs from January 2019 to December 2026.

| Strategy | SPY | NVDA | TSLA |
|---|---:|---:|---:|
| Buy and hold (benchmark) | 0.88 | 1.16 | 0.90 |
| Moving-average cross | 0.76 | 1.20 | 0.99 |
| RSI dip buying | 0.01 | 0.22 | 0.62 |
| Momentum | 0.76 | 1.12 | 0.76 |
| Donchian breakout | 0.69 | 0.70 | 0.91 |

- All 12 strategy and stock combinations came back `inconclusive`.
- Nine of the 12 had a lower Sharpe than buying and holding.
- The other three were only slightly ahead and had fewer than 30 trades each, which is too few to trust.

**Forecasting.** For the average interest rate on U.S. Treasury bills, one month ahead:

- A simple two-lag model, AR(2), cut the average error by 65% compared with assuming no change (0.042 against 0.121 percentage points, over 62 test months).
- I then tried 17 machine-learning setups: Ridge, Elastic Net, Random Forest and two kinds of gradient boosting. None beat AR(2) in model selection, which picked AR(2) in all 11 rounds.

These are historical simulations, not investment advice.

## Quick start

You need Python 3.12.

```
git clone https://github.com/OmarOz1/QuantMind-AI.git
cd QuantMind-AI
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python scripts/backtest.py demo
```

You should see 57 tests pass. The demo then writes `demo_US.html` and `demo_EGX.html` to `reports/backtests/demo/`. Open either one in a browser.

## Test a real stock

Price files are not included, because providers' terms don't generally allow passing them on. Get your own:

1. Create a free [Alpaca](https://alpaca.markets/) API key and set `APCA_API_KEY_ID` and `APCA_API_SECRET_KEY` as environment variables. Never put keys in a file.
2. Download and check the prices:
   ```
   python scripts/fetch_alpaca.py SPY
   ```
3. Run the validation command it prints:
   ```
   python scripts/backtest.py validate --data <processed_file> --strategy all
   ```

You can also import a CSV from any source you have the right to use, including Egyptian Exchange (EGX) stocks. The [backtesting guide](docs/phase8-backtesting.md) covers that, plus fees, risk controls and paper trading.

## Rerun the forecasting experiments

The Treasury data is public and included, so these work straight away:

```
python scripts/quant_research.py run
python scripts/quant_ml_research.py run
```

Each run is added to the experiment database and gets its own report folder.

## How a strategy is checked

| Check | Question it answers |
|---|---|
| Look-ahead | Does the strategy use information from the future? |
| Realistic results | Is it too good to be true, which usually means a bug? |
| Double costs | Does it survive if fees and slippage are twice as high? |
| Walk-forward | Does it work on years it was not tuned on? |
| Benchmark | Does it beat simply holding the stock? |
| Multiple testing | Could the best result just be the luckiest of many tries? |
| Enough trades | Are there at least 30 trades to judge? |

## Project layout

| Folder | Contents |
|---|---|
| `src/quantmind_backtest/` | Backtester, strategies, costs, risk rules, validation, paper trading, dashboard |
| `src/quantmind_research/` | Forecasting, machine-learning experiments, benchmarks |
| `src/quantmind_data/` | Data import, quality checks, indicators |
| `src/quantmind_knowledge/` | Database of sourced finance notes |
| `scripts/` | Commands you run |
| `tests/` | 57 automated tests |
| `reports/` | Saved experiments, including failed and replaced ones |
| `docs/` | Guides and a write-up of each phase |

## Learn more

- [Project guide](docs/project-guide.md): how it works, how it was built, what went wrong, and common questions
- [Backtesting guide](docs/phase8-backtesting.md): every command and option
- [Machine-learning methods](docs/phase5-ml-research.md)
- [Data source review](docs/phase3-provider-review.md)

## Limits

- One stock at a time, daily prices, buying only (no short selling or borrowing).
- SPY, NVDA and TSLA were chosen knowing how well they did, so their returns flatter every strategy that holds them.
- The default trading costs are assumptions. Replace them with your broker's fees.
- The multiple-testing check counts the settings tried within one strategy, not every strategy and stock tried.
- The Treasury series is the average rate the government pays on its debt, not a price you can trade.
- There is no broker connection and no real orders.

## License

[MIT](LICENSE) for the code. The included Treasury data comes from [U.S. Treasury Fiscal Data](https://fiscaldata.treasury.gov/about-us/), which allows free reuse.
