# Project guide

This guide explains what QuantMind AI does, how it was built, what went wrong along the way, and how to answer the questions people usually ask.

- [The short version](#the-short-version)
- [How it works](#how-it-works)
- [How it was built](#how-it-was-built)
- [Problems and how they were solved](#problems-and-how-they-were-solved)
- [Questions and answers](#questions-and-answers)
- [Terms worth knowing](#terms-worth-knowing)

## The short version

**In one sentence:** QuantMind AI is a Python platform that tests trading and forecasting ideas and tries to prove them wrong before anyone believes them.

**In 30 seconds:** It is easy to write a trading strategy that looks great on past prices. Most of those results come from a mistake: the code saw the future, ignored fees, or was tuned until something fitted. QuantMind runs a strategy with realistic costs, then puts it through a set of checks for those mistakes. I tested four classic strategies on three stocks, and none passed every check. I also compared 17 machine-learning setups with a simple statistical model for forecasting interest rates, and the simple model won.

## How it works

```
price data ─► import and quality checks ─► backtest with costs ─► validation ─► verdict + dashboard
                                                                                     │
                                                         only if every check passes ─┴─► paper trading
```

### 1. Import

`pipeline.py` keeps an untouched copy of the source file, records its SHA-256 fingerprint and origin, and checks for problems such as duplicate dates, missing prices or a high below a low. Bad data is rejected. Gaps are reported and never filled in.

### 2. Backtest

`engine.py` steps through history one day at a time:

1. **At the open**, it fills the order decided the evening before. The fill price is made worse by the spread and slippage, and fees are charged.
2. **At the close**, it values the account, applies the risk rules, and decides tomorrow's order.

The one-day delay matters most. A signal can never trade at the price that created it.

### 3. Validation

`validation.py` runs seven checks:

- **Look-ahead.** Cut off the end of the history and run again. If any past decision changes, the strategy was using the future.
- **Realistic results.** Flag results that are too good, such as a Sharpe ratio above 3 or a win rate above 80%.
- **Double costs.** Run again with every cost doubled.
- **Walk-forward.** Choose settings on three years, trade the next unseen year, move forward and repeat.
- **Benchmark.** Compare those unseen years with buying and holding.
- **Multiple testing.** Use the deflated Sharpe ratio to allow for how many settings were tried.
- **Enough trades.** Warn below 30 trades.

A failed hard check gives `reject`, any warning gives `inconclusive`, and only a clean sheet gives `candidate_for_paper_trading`.

### 4. Paper trading

`paper.py` uses the same simulator with fake money. It only trades days after the account was created, so it can't benefit from hindsight. If a past price changes later, it stops and asks.

### 5. Forecasting research

`engine.py` and `ml_engine.py` in `quantmind_research` predict next month's average Treasury bill rate. Every run is saved in a database with its settings, data fingerprint, results and failures.

## How it was built

| Phase | What was added |
|---|---|
| 1 | Project rules: research only, free data, record failures |
| 2 | Knowledge database covering 13 finance topics, each note linked to a source |
| 3 | Data import, quality checks and indicators; first real dataset from the U.S. Treasury |
| 4 | Statistics and simple forecasting models |
| 5 | Machine-learning comparison |
| 6 | Comparison with the U.S. market and Treasury bills |
| 7 | Stock analysis (returns, volatility, RSI, momentum) |
| 8 | Backtester, validation, paper trading, dashboard, Egyptian Exchange support |

The order was deliberate: data quality first, simple models before complex ones, and checks before believing any result.

**Tools:** Python, with NumPy, SciPy, statsmodels and scikit-learn for the statistics and machine learning, and SQLite for the databases. The backtester uses only Python's standard library.

## Problems and how they were solved

### 1. Free price data often can't legally be used

**Problem:** Yahoo's terms prohibit automated collection without permission, FRED's API terms prohibit storing the data or using it for machine learning, and Stooq's terms could not be checked.

**Solution:** Use U.S. Treasury data, which allows free reuse, for the forecasting work. Build an importer that accepts any file but asks where it came from and what rights you have. Later, add Alpaca's official API for stock prices. Those prices are not in this repository.

[Source review](phase3-provider-review.md)

### 2. The first machine-learning run was too slow

**Problem:** It retrained the tree models for every single month and had to be stopped before it gave any results.

**Solution:** Retrain once per 12-month block while still updating the inputs every month. The full comparison now takes well under a minute on the development PC.

[Failed run record](../reports/ml_experiments/4eb0c9b0-91f6-4368-94b8-cccb3d69999c/report.md)

### 3. The first completed comparison was unfair

**Problem:** The simple AR(2) model was retrained every month, but the machine-learning models only once a year. AR(2) had fresher information, so the comparison meant nothing.

**Solution:** Mark the run as replaced, put every model on the same schedule, and run it again. AR(2) still won. The old run is kept so the mistake stays visible.

[Replaced run](../reports/ml_experiments/d2dc7e08-62dd-4b14-8f40-ace0ca834008/report.md) · [Corrected run](../reports/ml_experiments/14d16bec-cf3e-46d2-8f65-88b3c9379bab/report.md)

### 4. The forecasts were too confident

**Problem:** Ranges meant to contain the true value 90% of the time contained it only 76% of the time (47 of 62 months). They had been sized on the same data used to choose the model.

**Solution:** Set aside a separate 24-month period just for sizing the ranges, and compare three methods. The best reached 84% (108 of 128), measured on an earlier period. That is still short of 90%, so this problem is **reduced, not solved**.

### 5. A backtest can cheat without anyone noticing

**Problem:** One wrong index can let a strategy use tomorrow's price, and the result just looks like a great strategy.

**Solution:** Fill every order at the next day's open, and add the cut-off check described above. One test contains a strategy that cheats on purpose and confirms that it gets caught.

### 6. The benchmark was being graded as a strategy

**Problem:** Early reports warned that buy and hold failed to beat buy and hold. After that comparison was removed, buy and hold passed every remaining check on NVDA and TSLA and was labelled `candidate_for_paper_trading`. That was misleading, because it is only the yardstick.

**Solution:** Give it its own verdict, `benchmark`, and add a test that fails if it is ever graded again.

### 7. Stock and benchmark dates could disagree

**Problem:** If a stock file was missing a trading day, its return could be compared with the market over different days.

**Solution:** Require the dates to match exactly, stop with an error that names the missing days, and cover it with a test.

### 8. Egypt has a different trading week

**Problem:** The Egyptian Exchange trades Sunday to Thursday, so the importer flagged normal Sundays as mistakes. Trading there also costs far more.

**Solution:** Give each market its own weekend, currency, trading days per year and costs. The default round trip costs about 0.09% in the U.S. and 0.95% in Egypt.

### 9. The planned memory tool did not work

**Problem:** The project planned to store its notes in Ruflo, an AI agent tool, but its database would not start on Windows.

**Solution:** Use SQLite, which comes with Python and needs no setup.

### 10. Git could have broken the data fingerprints

**Problem:** Git on Windows can change line endings when files are downloaded. That changes a file's SHA-256 fingerprint, so the included data would no longer match its records.

**Solution:** A `.gitattributes` file tells Git to leave data, models and reports exactly as they are.

## Questions and answers

**Does it make money?**
There is no evidence that it does. All 12 strategy and stock combinations came back inconclusive, and nine did worse than buy and hold for the risk taken. Finding that out before risking money is the point.

**Then what is the achievement?**
The testing process. It catches cheating, charges realistic costs, tests on unseen years and keeps its failures. The strategies are only examples to run through it.

**Three combinations beat buy and hold. Why not trust them?**
They were the moving-average cross on NVDA (1.20 against 1.16) and TSLA (0.99 against 0.90), and Donchian on TSLA (0.91 against 0.90). The gaps are small, and they had 18, 19 and 26 trades. With 12 combinations tried, a few will win by luck.

**Why is it called AI if the simple model won?**
It uses machine learning and compares it fairly with simple methods. There were only about 235 usable monthly rows, and rates move slowly, so last month's rate and its recent change already say most of what can be known. Complex models had little left to learn.

**Why no neural networks?**
With about 235 rows, a neural network would mostly memorise noise. Leaving it out was a choice.

**How do you know it doesn't see the future?**
In three ways. Orders fill a day after the signal. The look-ahead check reruns the strategy on shortened history and compares every past decision. A test proves the check catches a strategy that cheats.

**What is walk-forward testing?**
Choose settings using only the past, trade the next period, then move forward and repeat. It copies real life, where you never get to tune on the future.

**What is overfitting, and how do you handle it?**
Overfitting is tuning until you match the noise in old data. The project uses few settings per strategy, judges on unseen years and applies the deflated Sharpe ratio. You can see the effect: on SPY, the moving-average cross averaged a Sharpe of 1.15 on the years used for tuning and 0.76 on unseen years.

**Can someone else reproduce the results?**
The forecasting results, yes. The data is included, and rerunning both experiments with the original library versions (NumPy 1.26.0, SciPy 1.13.1, scikit-learn 1.5.2, statsmodels 0.14.2) gave the same numbers. With newer versions, some machine-learning scores change slightly, but AR(2) scores the same and still wins every round. For the stock results you need to download the prices with your own Alpaca key, and small differences are possible if the provider revises its history.

**Did you use AI to build it?**
Yes. AI coding assistants helped build and review it. The experiment reviews in the reports were done by OpenAI Codex agents and are signed that way. They are automated reviews, not reviews by independent human experts.

**What are the biggest weaknesses?**
- NVDA and TSLA were picked knowing they had done well.
- It tests one stock at a time, so there is no diversification.
- Trading costs are assumptions, not real broker fees.
- The multiple-testing check counts settings within one strategy, not all strategies and stocks together, so it is too lenient.
- Forecasts use today's version of the Treasury data, not what was published at the time.

**What would you do next?**
Test portfolios of several stocks, feed machine-learning predictions into the same validation, add the Egyptian holiday calendar, and include delisted companies. See the [roadmap](roadmap.md).

## Terms worth knowing

| Term | Meaning |
|---|---|
| Backtest | Running a strategy on past prices to see what would have happened |
| Sharpe ratio | Average return divided by how much returns jump around. Higher is better |
| Drawdown | The fall from a peak to a later low |
| CAGR | Average growth per year, with compounding |
| Slippage | Getting a slightly worse price than expected |
| Spread | The gap between the buying and selling price |
| In-sample / out-of-sample | Data used for tuning / data the strategy has not seen |
| Look-ahead bias | Accidentally using information from the future |
| Survivorship bias | Testing only on companies that did well enough to still be around |
| Persistence | Forecasting that next month equals this month |
| AR(2) | A model that predicts the next value from the last two |
| MAE | Average size of the forecast error |
| Paper trading | Trading forward in time with fake money |
