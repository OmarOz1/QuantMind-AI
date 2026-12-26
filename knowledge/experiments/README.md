# Experiments

Phase 4 stores quantitative experiments in `data/experiments/quantmind_experiments.sqlite3` and per-run artifacts under `reports/experiments/`. The initial Treasury Bills analysis is descriptive and retrospective; its unknown data vintage and release availability prohibit treating it as a real-time signal. See `docs/phase4-research-engine.md` for methodology and results.

For future experiments, record:

```text
ID / status / date / code revision
Hypothesis and economic rationale
Universe, data source, snapshot ID, and point-in-time policy
Signal, execution timing, benchmark, and portfolio construction
Train / validation / test periods and selection procedure
Costs, slippage, financing, and other assumptions
Metrics and uncertainty (only if actually computed)
Risk and independent validation review
Limitations, failures, conclusion, and next action
```

Keep inconclusive and rejected experiments. Never overwrite a result to hide a failed run.
