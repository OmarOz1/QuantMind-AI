"""Checks that decide whether a backtest is believable.

1. Look-ahead (prefix invariance): targets and equity computed on truncated
   history must match the full-history run up to the cut. Any difference means
   the strategy or engine peeked at the future.
2. Too-good-to-be-true flags: very high win rates or Sharpe ratios, near-zero
   drawdowns, zero costs. In real markets these almost always mean a bug.
3. Cost stress: rerun at 0x, 1x, 2x, 3x costs. Edges that vanish at 2x are
   too thin to survive real execution.
4. Walk-forward: choose parameters on a training window only, then trade the
   next unseen window; stitch the unseen windows into one out-of-sample curve.
5. Multiple testing: the deflated Sharpe ratio (Bailey and Lopez de Prado, 2014)
   discounts the best Sharpe for how many parameter sets were tried.

A "candidate_for_paper_trading" verdict is the best possible outcome. It means
"worth forward-testing with fake money", never "profitable".
"""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

from .costs import CostModel
from .data import BarSeries
from .engine import Simulator, backtest, simulate
from .markets import get_market
from .metrics import daily_returns, moments, performance
from .risk import RiskConfig
from .strategies import Strategy, default_grid, make_strategy

_N = NormalDist()
EULER_GAMMA = 0.5772156649


# -- 1. look-ahead -------------------------------------------------------------------
def lookahead_check(series: BarSeries, strategy_name: "str | Strategy", params: dict[str, Any] | None = None, *,
                    cutoffs: int = 8, risk: RiskConfig | None = None, costs: CostModel | None = None) -> dict[str, Any]:
    """Accepts a registered strategy name or any Strategy object (e.g. your own)."""
    strategy = strategy_name if isinstance(strategy_name, Strategy) else make_strategy(strategy_name, params)
    closes = series.closes
    n = len(closes)
    full_targets = strategy.targets(closes)
    full_run = simulate(series, strategy, costs=costs, risk=risk)
    full_equity = [p["equity"] for p in full_run["curve"]]
    start = min(n - 1, strategy.warmup + 5)
    points = sorted({start + (n - 1 - start) * k // max(cutoffs - 1, 1) for k in range(cutoffs)})
    problems = []
    for k in points:
        if k < 2:
            continue
        part = strategy.targets(closes[:k])
        bad = [i for i in range(k) if abs(part[i] - full_targets[i]) > 1e-12]
        if bad:
            problems.append({"cut": series.bars[k - 1].date, "type": "signal_changed_with_future_data",
                             "first_bad_date": series.bars[bad[0]].date, "count": len(bad)})
            continue
        part_run = simulate(series.head(k), strategy, costs=costs, risk=risk)
        part_equity = [p["equity"] for p in part_run["curve"]]
        bad_eq = [i for i in range(k) if abs(part_equity[i] - full_equity[i]) > 1e-6 * max(1.0, full_equity[i])]
        if bad_eq:
            problems.append({"cut": series.bars[k - 1].date, "type": "equity_changed_with_future_data",
                             "first_bad_date": series.bars[bad_eq[0]].date, "count": len(bad_eq)})
    return {"passed": not problems, "cutoffs_checked": len(points), "problems": problems,
            "method": "recompute targets and equity on truncated history; must equal the full run up to each cut"}


# -- 2. too good to be true ---------------------------------------------------------
def sanity_flags(result: dict[str, Any]) -> list[dict[str, str]]:
    m, t = result["metrics"], result["trade_stats"]
    flags: list[dict[str, str]] = []

    def add(level: str, code: str, detail: str) -> None:
        flags.append({"level": level, "code": code, "detail": detail})

    if result.get("synthetic_data"):
        add("info", "synthetic_data", "Prices are generated, not real. Results test the code only, never a strategy.")
    if result.get("price_basis") == "raw_unadjusted_ohlc":
        add("warn", "unadjusted_prices", "No split/dividend-adjusted close: splits look like crashes and dividends are ignored.")
    if (t.get("closed_trades") or 0) >= 20 and (t.get("win_rate") or 0) > 0.80:
        add("fail", "win_rate_too_high", f"Win rate {t['win_rate']:.0%} over {t['closed_trades']} trades. Above ~80% usually means look-ahead or hidden tail risk.")
    if m.get("sharpe") is not None and m["sharpe"] > 3:
        add("fail", "sharpe_too_high", f"Sharpe {m['sharpe']:.2f}. Daily strategies above ~3 after costs are almost always a bug or leakage.")
    if m["years"] >= 2 and m["max_drawdown"] > -0.02 and m["time_in_market"] > 0.2:
        add("fail", "drawdown_too_small", f"Max drawdown {m['max_drawdown']:.1%} over {m['years']:.1f} years while invested. Not realistic.")
    if m["cagr"] > 1.0:
        add("fail", "return_too_high", f"CAGR {m['cagr']:.0%}. Treat as an error until proven otherwise.")
    if result["costs"] and all(v == 0 for v in result["costs"].values()) and m["orders"] > 0:
        add("warn", "zero_costs", "No fees, spread or slippage were charged.")
    if (t.get("closed_trades") or 0) < 20 and result["strategy"]["name"] != "buy_and_hold":
        add("warn", "few_trades", f"Only {t.get('closed_trades') or 0} closed trades; statistics are not reliable.")
    if m["years"] < 3:
        add("warn", "short_history", f"Only {m['years']:.1f} years of data; one market regime can dominate.")
    if result.get("halted"):
        add("warn", "drawdown_halt_triggered", "The account drawdown kill switch fired during the test.")
    return flags


# -- 3. cost stress ----------------------------------------------------------------
def cost_stress(series: BarSeries, strategy_name: str, params: dict[str, Any] | None = None, *,
                costs: CostModel | None = None, risk: RiskConfig | None = None,
                multipliers: tuple[float, ...] = (0.0, 1.0, 2.0, 3.0)) -> list[dict[str, Any]]:
    base = costs or get_market(series.market).default_costs
    rows = []
    for mult in multipliers:
        r = backtest(series, strategy_name, params, costs=base.scaled(mult), risk=risk, include_benchmark=False)
        rows.append({"cost_multiplier": mult, "round_trip_bps": base.scaled(mult).round_trip_bps(),
                     "cagr": r["metrics"]["cagr"], "sharpe": r["metrics"]["sharpe"],
                     "max_drawdown": r["metrics"]["max_drawdown"], "total_costs": r["metrics"]["total_costs"]})
    return rows


# -- 4. walk-forward ---------------------------------------------------------------
def walk_forward(series: BarSeries, strategy_name: str, grid: list[dict[str, Any]] | None = None, *,
                 train_sessions: int | None = None, test_sessions: int | None = None,
                 costs: CostModel | None = None, risk: RiskConfig | None = None,
                 initial_capital: float = 100_000.0) -> dict[str, Any]:
    market = get_market(series.market)
    costs = costs or market.default_costs
    risk = risk or RiskConfig()
    grid = grid or default_grid(strategy_name)
    spy = market.sessions_per_year
    train_sessions = train_sessions or 3 * spy
    test_sessions = test_sessions or spy
    n = len(series.bars)
    if n < train_sessions + test_sessions:
        return {"available": False, "reason": f"Need at least {train_sessions + test_sessions} sessions; have {n}"}
    closes = series.closes
    windows = []
    sim = Simulator(market, costs, risk, initial_capital)
    bench = Simulator(market, costs, RiskConfig(rebalance_threshold=1 - 1e-9), initial_capital)
    test_start = train_sessions
    while test_start < n:
        test_end = min(test_start + test_sessions, n)
        train = series.head(test_start).slice(start=series.bars[test_start - train_sessions].date)
        scored = []
        for params in grid:
            r = backtest(train, strategy_name, params, costs=costs, risk=risk, include_benchmark=False)
            scored.append((r["metrics"]["sharpe"] if r["metrics"]["sharpe"] is not None else -99, params, r["metrics"]))
        best_sharpe, best_params, best_metrics = max(scored, key=lambda x: x[0])
        strategy = make_strategy(strategy_name, best_params)
        targets = strategy.targets(closes[:test_end])   # causal: verified by lookahead_check
        start_equity = sim.state.history[-1]["equity"] if sim.state.history else initial_capital
        for i in range(test_start, test_end):
            sim.process_bar(series.bars[i], targets[i], closes[: i + 1])
            bench.process_bar(series.bars[i], 1.0, closes[: i + 1])
        end_equity = sim.state.history[-1]["equity"]
        window_hist = sim.state.history[-(test_end - test_start):]
        wr = daily_returns([start_equity] + [h["equity"] for h in window_hist])
        sd = (sum((x - sum(wr) / len(wr)) ** 2 for x in wr) / (len(wr) - 1)) ** 0.5 if len(wr) > 1 else 0
        windows.append({
            "train_start": train.bars[0].date, "train_end": train.bars[-1].date,
            "test_start": series.bars[test_start].date, "test_end": series.bars[test_end - 1].date,
            "chosen_params": best_params, "train_sharpe": best_sharpe if best_sharpe > -99 else None,
            "train_cagr": best_metrics["cagr"],
            "test_return": end_equity / start_equity - 1,
            "test_sharpe": (sum(wr) / len(wr)) / sd * spy ** 0.5 if sd > 0 else None,
            "candidates_tried": len(grid),
        })
        test_start = test_end
    hist = sim.state.history
    oos = performance(dates=[h["date"] for h in hist], equity=[h["equity"] for h in hist],
                      weights=[h["weight"] for h in hist], fills=sim.state.fills, sessions_per_year=spy,
                      initial_capital=initial_capital)
    bhist = bench.state.history
    boos = performance(dates=[h["date"] for h in bhist], equity=[h["equity"] for h in bhist],
                       weights=[h["weight"] for h in bhist], fills=bench.state.fills, sessions_per_year=spy,
                       initial_capital=initial_capital)
    train_sharpes = [w["train_sharpe"] for w in windows if w["train_sharpe"] is not None]
    mean_is = sum(train_sharpes) / len(train_sharpes) if train_sharpes else None
    return {
        "available": True,
        "train_sessions": train_sessions, "test_sessions": test_sessions,
        "windows": windows,
        "oos_metrics": oos,
        "oos_benchmark_metrics": boos,
        "mean_in_sample_sharpe": mean_is,
        "oos_sharpe": oos["sharpe"],
        "sharpe_decay": (mean_is - (oos["sharpe"] or 0)) if mean_is is not None else None,
        "oos_curve": [{"date": h["date"], "equity": h["equity"]} for h in hist],
        "oos_benchmark_curve": [{"date": h["date"], "equity": h["equity"]} for h in bhist],
        "method": "Parameters chosen by best Sharpe on the training window only; traded on the next unseen window; one continuous account.",
    }


# -- 5. multiple testing -----------------------------------------------------------
def deflated_sharpe(sharpe_per_period: float, n_obs: int, skew: float, kurtosis: float,
                    n_trials: int, trial_sharpe_variance: float) -> dict[str, float]:
    """Probability that the true Sharpe is above what luck alone would give the
    best of `n_trials` tries. All Sharpe inputs are per period (daily), not annual."""
    if n_trials > 1 and trial_sharpe_variance > 0:
        sr0 = math.sqrt(trial_sharpe_variance) * ((1 - EULER_GAMMA) * _N.inv_cdf(1 - 1 / n_trials)
                                                  + EULER_GAMMA * _N.inv_cdf(1 - 1 / (n_trials * math.e)))
    else:
        sr0 = 0.0
    denom = 1 - skew * sharpe_per_period + (kurtosis - 1) / 4 * sharpe_per_period ** 2
    if denom <= 0 or n_obs < 3:
        return {"benchmark_sharpe_per_period": sr0, "deflated_sharpe_probability": 0.0}
    z = (sharpe_per_period - sr0) * math.sqrt(n_obs - 1) / math.sqrt(denom)
    return {"benchmark_sharpe_per_period": sr0, "deflated_sharpe_probability": _N.cdf(z)}


def parameter_sweep(series: BarSeries, strategy_name: str, grid: list[dict[str, Any]] | None = None, *,
                    costs: CostModel | None = None, risk: RiskConfig | None = None) -> dict[str, Any]:
    grid = grid or default_grid(strategy_name)
    spy = get_market(series.market).sessions_per_year
    rows = []
    for params in grid:
        r = backtest(series, strategy_name, params, costs=costs, risk=risk, include_benchmark=False)
        rows.append({"params": params, "sharpe": r["metrics"]["sharpe"], "cagr": r["metrics"]["cagr"],
                     "max_drawdown": r["metrics"]["max_drawdown"], "trades": r["trade_stats"]["closed_trades"],
                     "_returns": daily_returns([p["equity"] for p in r["curve"]])})
    valid = [r for r in rows if r["sharpe"] is not None]
    best = max(valid, key=lambda r: r["sharpe"]) if valid else None
    dsr = None
    if best:
        per_period = [r["sharpe"] / math.sqrt(spy) for r in valid]
        mean = sum(per_period) / len(per_period)
        var = sum((x - mean) ** 2 for x in per_period) / (len(per_period) - 1) if len(per_period) > 1 else 0.0
        mom = moments(best["_returns"])
        dsr = deflated_sharpe(best["sharpe"] / math.sqrt(spy), len(best["_returns"]), mom["skew"], mom["kurtosis"],
                              len(valid), var)
    for r in rows:
        r.pop("_returns")
    return {"trials": len(rows), "results": rows, "best": best and {k: v for k, v in best.items() if k != "_returns"},
            "deflated_sharpe": dsr}


# -- full report -------------------------------------------------------------------
def validate_strategy(series: BarSeries, strategy_name: str, params: dict[str, Any] | None = None, *,
                      costs: CostModel | None = None, risk: RiskConfig | None = None,
                      grid: list[dict[str, Any]] | None = None, initial_capital: float = 100_000.0,
                      train_sessions: int | None = None, test_sessions: int | None = None) -> dict[str, Any]:
    result = backtest(series, strategy_name, params, costs=costs, risk=risk, initial_capital=initial_capital)
    look = lookahead_check(series, strategy_name, params, costs=costs, risk=risk)
    flags = sanity_flags(result)
    stress = cost_stress(series, strategy_name, params, costs=costs, risk=risk)
    wf = walk_forward(series, strategy_name, grid, costs=costs, risk=risk, initial_capital=initial_capital,
                      train_sessions=train_sessions, test_sessions=test_sessions)
    sweep = parameter_sweep(series, strategy_name, grid, costs=costs, risk=risk)

    checks = []

    def check(code: str, status: str, detail: str) -> None:
        checks.append({"check": code, "status": status, "detail": detail})

    check("no_lookahead", "pass" if look["passed"] else "fail",
          "Signals and equity unchanged when future data is removed." if look["passed"]
          else f"{len(look['problems'])} cut(s) changed past results: the strategy or data peeks at the future.")
    hard = [f for f in flags if f["level"] == "fail"]
    check("realistic_results", "fail" if hard else "pass",
          "; ".join(f["detail"] for f in hard) if hard else "No too-good-to-be-true pattern detected.")
    two_x = next(r for r in stress if r["cost_multiplier"] == 2.0)
    check("survives_2x_costs", "pass" if (two_x["sharpe"] or 0) > 0 else "fail",
          f"Sharpe at double costs: {two_x['sharpe']:.2f}" if two_x["sharpe"] is not None else "No variance at double costs.")
    if wf.get("available"):
        oos_s, bench_s = wf["oos_sharpe"] or 0, wf["oos_benchmark_metrics"]["sharpe"] or 0
        check("out_of_sample_positive", "pass" if oos_s > 0 else "fail",
              f"Walk-forward out-of-sample Sharpe {oos_s:.2f} over {len(wf['windows'])} unseen windows.")
        if strategy_name != "buy_and_hold":
            check("beats_buy_and_hold_oos", "pass" if oos_s > bench_s else "warn",
                  f"Out-of-sample Sharpe {oos_s:.2f} vs buy-and-hold {bench_s:.2f} on the same dates.")
    else:
        check("out_of_sample_positive", "warn", wf.get("reason", "Walk-forward not available"))
    if sweep["deflated_sharpe"]:
        p = sweep["deflated_sharpe"]["deflated_sharpe_probability"]
        check("multiple_testing", "pass" if p >= 0.95 else "warn",
              f"Deflated Sharpe probability {p:.2f} after {sweep['trials']} parameter sets (want >= 0.95).")
    trades = result["trade_stats"]["closed_trades"]
    if strategy_name != "buy_and_hold":
        check("enough_trades", "pass" if trades >= 30 else "warn", f"{trades} closed trades (want >= 30).")

    statuses = {c["status"] for c in checks}
    if series.synthetic:
        verdict, why = "demo_only", "Synthetic data: the code ran correctly, but nothing here is evidence about real markets."
    elif strategy_name == "buy_and_hold":
        verdict, why = "benchmark", "The yardstick other strategies are compared with, not a strategy under test."
    elif "fail" in statuses:
        verdict, why = "reject", "At least one hard check failed."
    elif "warn" in statuses:
        verdict, why = "inconclusive", "No hard failure, but the evidence is not strong enough yet."
    else:
        verdict, why = "candidate_for_paper_trading", "Passed every check. Next step: paper trade for 3-6 months and compare to this backtest."
    return {
        "verdict": verdict, "verdict_reason": why, "checks": checks, "flags": flags,
        "backtest": result, "lookahead": look, "cost_stress": stress, "walk_forward": wf, "parameter_sweep": sweep,
        "disclaimer": "Historical simulation for research. Not investment advice. Past results do not predict future returns.",
    }
