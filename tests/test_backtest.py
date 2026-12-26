"""Phase 8 tests: costs, execution timing, risk controls, validation, paper trading, dashboard."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_backtest.costs import CostModel
from quantmind_backtest.dashboard import render_dashboard
from quantmind_backtest.data import Bar, BarSeries, synthetic_series
from quantmind_backtest.engine import backtest, simulate
from quantmind_backtest.markets import get_market
from quantmind_backtest.paper import DataRevisionError, init_account, load_account, status, step
from quantmind_backtest.risk import RiskConfig
from quantmind_backtest.strategies import STRATEGIES, Strategy, make_strategy, rsi, sma
from quantmind_backtest.validation import (deflated_sharpe, lookahead_check, sanity_flags, validate_strategy,
                                           walk_forward)
from quantmind_data.pipeline import validate_bars


def flat_series(closes, opens=None, market="US"):
    """Hand-built bars on consecutive weekdays for exact arithmetic checks."""
    from datetime import date, timedelta
    m = get_market(market)
    d, bars = date(2024, 1, 1), []
    for i, c in enumerate(closes):
        while m.is_weekend(d.weekday()):
            d += timedelta(days=1)
        o = opens[i] if opens else c
        bars.append(Bar(d.isoformat(), o, max(o, c), min(o, c), c, 1000))
        d += timedelta(days=1)
    return BarSeries("TEST", market, m.currency, bars, "test", {}, synthetic=True)


def fixed_targets(values):
    return Strategy("fixed", {}, "test targets", 0, lambda closes, p: values[: len(closes)])


class CostTests(unittest.TestCase):
    def test_fill_prices_and_fees(self):
        c = CostModel(commission_bps=10, spread_bps=20, slippage_bps=5, sell_tax_bps=5, min_commission=2)
        self.assertAlmostEqual(c.fill_price("buy", 100), 100 * (1 + 15 / 10_000))
        self.assertAlmostEqual(c.fill_price("sell", 100), 100 * (1 - 15 / 10_000))
        self.assertAlmostEqual(c.fees("buy", 10_000), 10)
        self.assertAlmostEqual(c.fees("sell", 10_000), 15)
        self.assertAlmostEqual(c.fees("buy", 100), 2)          # minimum commission
        self.assertAlmostEqual(c.scaled(2).spread_bps, 40)
        with self.assertRaises(ValueError):
            CostModel(spread_bps=-1)


class EngineTests(unittest.TestCase):
    def test_signal_fills_at_next_open_not_same_close(self):
        closes = [10.0] * 35 + [20.0] * 5
        opens = [10.0] * 35 + [15.0] + [20.0] * 4
        series = flat_series(closes, opens)
        targets = [0.0] * 34 + [1.0] * 6          # decided at close of bar 34
        r = simulate(series, fixed_targets(targets), costs=CostModel(), initial_capital=1000)
        first = r["fills"][0]
        self.assertEqual(first["date"], series.bars[35].date)
        self.assertEqual(first["reference_price"], 15.0)   # next open, not the 10.0 close
        self.assertEqual(first["quantity"], 66)             # whole shares: floor(1000 / 15)

    def test_costs_reduce_equity_and_cash_never_negative(self):
        series = synthetic_series("SYN", "US", sessions=400, seed=1)
        free = backtest(series, "sma_cross", {"fast": 10, "slow": 50}, costs=CostModel())
        paid = backtest(series, "sma_cross", {"fast": 10, "slow": 50}, costs=CostModel(commission_bps=50, spread_bps=50, slippage_bps=50))
        self.assertLess(paid["metrics"]["final_equity"], free["metrics"]["final_equity"])
        self.assertGreater(paid["metrics"]["total_costs"], 0)
        sim = simulate(series, make_strategy("momentum", {"lookback": 20}), costs=CostModel(commission_bps=100))
        self.assertTrue(all(f["notional"] > 0 for f in sim["fills"]))

    def test_round_trip_trade_accounting(self):
        closes = [10.0] * 32 + [12.0] * 8
        targets = [0.0] * 30 + [1.0] * 5 + [0.0] * 5      # buy at open of bar 31 (10.0), sell later at 12.0
        r = simulate(flat_series(closes), fixed_targets(targets), costs=CostModel(), initial_capital=1000)
        self.assertEqual(len(r["trades"]), 1)
        t = r["trades"][0]
        self.assertAlmostEqual(t["pnl"], r["metrics"]["final_equity"] - 1000, places=6)
        self.assertGreater(t["pnl"], 0)

    def test_stop_loss_exits(self):
        closes = [100.0] * 31 + [100, 95, 85, 80, 80, 80, 80, 80, 80]
        targets = [1.0] * len(closes)
        r = simulate(flat_series(closes), fixed_targets(targets), costs=CostModel(),
                     risk=RiskConfig(stop_loss_pct=0.10, reentry_cooldown_sessions=100))
        reasons = [f["reason"] for f in r["fills"]]
        self.assertIn("stop_loss", reasons)
        self.assertEqual(r["curve"][-1]["weight"], 0.0)

    def test_drawdown_halt_is_permanent(self):
        closes = [100.0] * 31 + [70.0] * 5 + [200.0] * 5
        r = simulate(flat_series(closes), fixed_targets([1.0] * len(closes)), costs=CostModel(),
                     risk=RiskConfig(max_drawdown_halt=0.2))
        self.assertTrue(r["halted"])
        self.assertEqual(r["curve"][-1]["weight"], 0.0)

    def test_vol_target_reduces_exposure(self):
        series = synthetic_series("SYN", "US", sessions=300, seed=4, annual_vol=0.6)
        full = backtest(series, "buy_and_hold", costs=CostModel())
        capped = backtest(series, "buy_and_hold", costs=CostModel(), risk=RiskConfig(vol_target_annual=0.15))
        self.assertLess(capped["metrics"]["exposure_avg_weight"], full["metrics"]["exposure_avg_weight"])

    def test_egx_market_uses_sunday_to_thursday(self):
        series = synthetic_series("COMI", "EGX", sessions=100)
        from datetime import date
        self.assertTrue({date.fromisoformat(b.date).weekday() for b in series.bars} <= {6, 0, 1, 2, 3})
        self.assertEqual(backtest(series, "buy_and_hold")["currency"], "EGP")


class StrategyTests(unittest.TestCase):
    def test_indicators(self):
        self.assertEqual(sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        values = rsi([float(i) for i in range(30)], 14)
        self.assertEqual(values[14], 100.0)

    def test_parameter_validation(self):
        with self.assertRaises(ValueError):
            make_strategy("sma_cross", {"fast": 100, "slow": 50})
        with self.assertRaises(ValueError):
            make_strategy("momentum", {"bogus": 1})

    def test_builtin_strategies_have_no_lookahead(self):
        series = synthetic_series("SYN", "US", sessions=600, seed=9)
        for name in STRATEGIES:
            with self.subTest(name=name):
                self.assertTrue(lookahead_check(series, name, risk=RiskConfig(trailing_stop_pct=0.1))["passed"])

    def test_lookahead_check_catches_cheating(self):
        series = synthetic_series("SYN", "US", sessions=300, seed=2)

        def peek(closes, p):    # uses tomorrow's close: classic leakage
            return [1.0 if i + 1 < len(closes) and closes[i + 1] > closes[i] else 0.0 for i in range(len(closes))]

        cheat = Strategy("cheat", {}, "peeks", 0, peek)
        result = lookahead_check(series, cheat)
        self.assertFalse(result["passed"])
        report = simulate(series, cheat, costs=CostModel())
        self.assertTrue(any(f["level"] == "fail" for f in sanity_flags(report)))


class ValidationTests(unittest.TestCase):
    def test_deflated_sharpe_penalizes_more_trials(self):
        one = deflated_sharpe(0.05, 1000, 0, 3, 1, 0.0)["deflated_sharpe_probability"]
        many = deflated_sharpe(0.05, 1000, 0, 3, 100, 0.0004)["deflated_sharpe_probability"]
        self.assertGreater(one, many)

    def test_walk_forward_never_trains_on_test_window(self):
        series = synthetic_series("SYN", "US", sessions=1300, seed=3)
        wf = walk_forward(series, "momentum")
        self.assertTrue(wf["available"])
        for w in wf["windows"]:
            self.assertLess(w["train_end"], w["test_start"])

    def test_synthetic_verdict_is_demo_only(self):
        series = synthetic_series("SYN", "US", sessions=1100, seed=6)
        rep = validate_strategy(series, "sma_cross")
        self.assertEqual(rep["verdict"], "demo_only")
        self.assertIn("no_lookahead", [c["check"] for c in rep["checks"]])

    def test_buy_and_hold_is_the_benchmark_never_a_candidate(self):
        """A rising stock passes every check, but the yardstick must not be graded as a strategy."""
        series = synthetic_series("SYN", "US", sessions=1300, seed=3, annual_drift=0.35, annual_vol=0.20)
        series.synthetic = False          # take the real-data verdict path
        rep = validate_strategy(series, "buy_and_hold")
        self.assertNotIn("fail", {c["status"] for c in rep["checks"]})
        self.assertEqual(rep["verdict"], "benchmark")
        self.assertIn('benchmark:["', render_dashboard([rep]))


class PaperTests(unittest.TestCase):
    def test_forward_only_and_revision_guard(self):
        series = synthetic_series("SYN", "US", sessions=400, seed=8)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "acct.json"
            init_account(path, series.head(300), "momentum", {"lookback": 20}, costs=CostModel())
            with self.assertRaises(FileExistsError):
                init_account(path, series.head(300), "momentum")
            result = step(path, series)
            self.assertEqual(result["new_bars"], 100)
            acct = load_account(path)
            self.assertTrue(all(h["date"] > series.bars[299].date for h in acct["state"]["history"]))
            self.assertEqual(step(path, series)["new_bars"], 0)
            # a revised past bar must stop the account
            bars = list(series.bars)
            b = bars[350]
            bars[350] = Bar(b.date, b.open, b.high * 1.5, b.low, b.close * 1.4, b.volume)
            revised = BarSeries(series.symbol, series.market, series.currency, bars, series.price_basis, series.source, True)
            with self.assertRaises(DataRevisionError):
                step(path, revised)
            self.assertIn("equity", status(load_account(path)))

    def test_paper_matches_backtest_on_same_bars(self):
        series = synthetic_series("SYN", "US", sessions=300, seed=12)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "acct.json"
            init_account(path, series.head(150), "sma_cross", {"fast": 10, "slow": 50}, costs=CostModel(spread_bps=5))
            for n in range(151, 301, 37):          # several partial updates
                step(path, series.head(n))
            step(path, series)
            paper_equity = load_account(path)["state"]["history"][-1]["equity"]
        # backtest the same forward bars with targets computed on full history
        strat = make_strategy("sma_cross", {"fast": 10, "slow": 50})
        from quantmind_backtest.engine import Simulator
        sim = Simulator(get_market("US"), CostModel(spread_bps=5), RiskConfig(), 100_000)
        targets, closes = strat.targets(series.closes), series.closes
        for i in range(150, 300):
            sim.process_bar(series.bars[i], targets[i], closes[: i + 1])
        self.assertAlmostEqual(paper_equity, sim.state.history[-1]["equity"], places=6)


class DashboardTests(unittest.TestCase):
    def test_dashboard_is_self_contained(self):
        series = synthetic_series("SYN", "EGX", sessions=1100, seed=5)
        page = render_dashboard([validate_strategy(series, "donchian")])
        self.assertIn("<!DOCTYPE html>", page)
        self.assertIn("Synthetic data", page)
        self.assertNotIn("<script src", page)
        self.assertNotIn("https://", page.split("const DATA")[0])
        json.loads(page.split("const DATA = ")[1].split(";\nconst M")[0])


class ImporterCalendarTests(unittest.TestCase):
    def _row(self, day):
        return {"date": day, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0, "source_line": 1}

    def test_egx_sunday_is_a_session_and_friday_is_flagged(self):
        rows = [self._row("2025-01-05"), self._row("2025-01-10")]   # Sunday, Friday
        egx = validate_bars(rows, symbol="COMI", requested_start="2025-01-01", requested_end="2025-01-31", weekend_days=(4, 5))
        us = validate_bars(rows, symbol="SPY", requested_start="2025-01-01", requested_end="2025-01-31")
        self.assertEqual([w["date"] for w in egx["warnings"] if w["code"] == "weekend_session"], ["2025-01-10"])
        self.assertEqual([w["date"] for w in us["warnings"] if w["code"] == "weekend_session"], ["2025-01-05"])


if __name__ == "__main__":
    unittest.main()
