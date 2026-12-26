# Development Roadmap

This roadmap is a plan, not a claim that the listed work has been completed. Progress only after a phase has documented acceptance evidence.

## Phase 1 — Foundation

- Verify Python, Git, and Ruflo capabilities.
- Register seven research roles in a project-specific Ruflo swarm.
- Define project layout, research controls, and persistent knowledge design.
- Inspect finance-specific Ruflo plugins without installing any.
- **Acceptance:** setup files exist; no market results or trading activity are claimed.

## Phase 2 — Data foundations

- Choose a small set of free historical datasets and public economic sources.
- Document source terms, retrieval method, timestamps, corporate actions, and known limitations.
- Build deterministic validation for schema, missingness, duplicates, timezone, and point-in-time ordering.
- **Acceptance:** a reproducible data snapshot can be reconstructed and audited; no credentials or paid services.

## Phase 3 — Research and experiment framework

- Create a standard hypothesis and experiment record format.
- Implement simple benchmark strategies and chronological train/validation/test boundaries.
- Add fees, slippage, turnover, and risk reporting before interpreting returns.
- **Acceptance:** a reviewer can reproduce each result from pinned data and configuration.

## Phase 4 — Validation and risk gates

- Add checks for look-ahead, survivorship, leakage, multiple testing, overfitting, and implementation errors.
- Add drawdown, volatility, tail, concentration, and exposure measures with stated assumptions.
- Require an independent Validation Agent review before any result is labeled credible.
- **Acceptance:** intentionally invalid examples are caught and reports disclose limitations.

## Phase 5 — Machine learning research

- Establish transparent non-ML baselines before selecting models.
- Add reproducible feature pipelines and nested/walk-forward evaluation only where justified.
- Record failed experiments and prevent test-set feedback from influencing model selection.
- **Acceptance:** ML adds evidence beyond baselines out of sample; no claim based on in-sample fit alone.

## Phase 6 — Learning loop and operations

- Promote only independently verified lessons into searchable Ruflo memory.
- Track experiment lineage, agent roles, reviews, and method changes.
- Add scheduled ingestion or automation only after data rights, failure handling, and resource costs are reviewed.
- Keep all execution research-only; trading requires a separate scope and authorization.
- **Acceptance:** new work can retrieve relevant prior lessons and audit how they changed a method.

## Status update (Phase 8)

Phases 1–7 were delivered as documented in `docs/`. Phase 8 delivered the
Phase 3/4 roadmap items for strategy research: a cost-aware backtester,
chronological walk-forward evaluation, look-ahead and overfitting checks,
risk reporting, forward paper trading and dashboards, for US and EGX markets.
See `docs/phase8-backtesting.md`.

## Next candidates

- Multi-asset portfolios (several symbols, rebalancing, correlation-aware sizing).
- ML strategy adapter: turn Phase 5-style model predictions into target weights, validated by the same suite.
- EGX holiday calendar and price-limit modelling.
- Point-in-time universe lists to reduce survivorship bias.
- Live trading stays out of scope until separately reviewed and authorized.
