# Research Platform Architecture

> This is the original Phase 1 design, kept as a record. For how the finished project works, see the [project guide](project-guide.md).

## Phase 1 design

QuantMind is organized as a controlled research loop:

1. **Acquire** papers, public economic releases, and historical market data with source and license metadata.
2. **Form a hypothesis** with an economic rationale, explicit equations, assumptions, and a falsifiable prediction.
3. **Prepare data** with point-in-time timestamps, adjustment policy, missing-data handling, and provenance.
4. **Run an experiment** using frozen code and configuration, chronological splits, realistic costs, and a stated benchmark.
5. **Review risk and validity** independently, checking leakage, overfitting, survivorship, implementation, and uncertainty.
6. **Record the outcome** including failures and limitations; only verified lessons may influence future methods.

## Components

- `src/`: future Python modules for ingestion, features, models, evaluation, and reporting.
- `data/`: local caches only; raw inputs remain immutable and derived data can be regenerated.
- `knowledge/`: human-readable, version-controlled research notes and experiment records.
- `.ruflo/`: planned project-local Ruflo database. The dedicated namespace is `quantmind-ai-financial-research`; the Phase 1 memory write failed because Ruflo's database was not initialized.
- `.claude-flow/`: Ruflo-generated swarm and agent registration state for this project; excluded from Git.
- Ruflo: one hierarchical swarm with seven registered specialist roles. Agent registration does not mean the roles are running; model-backed execution is deferred until explicitly planned.

## Persistence and separation

Durable research knowledge has two layers:

1. **Canonical records** in Markdown/YAML under `knowledge/`, versioned with the project and reviewable in diffs.
2. **Ruflo searchable memory** in `.ruflo/memory.db` under the dedicated namespace. Store concise decisions, verified lessons, and links to canonical records, not raw datasets, secrets, or unsupported model outputs.

The project database path and namespace are QuantMind-specific. Do not point this project at another project's memory. If Ruflo memory is unavailable, use the Markdown knowledge files as canonical storage; do not fall back to a global database. The Ruflo server did not initialize its memory DB during Phase 1, so no Ruflo memory item has been persisted yet.

## Evidence and experiment record

Every experiment should capture:

- Unique ID, author/agent, date, code revision, configuration, and data snapshot IDs.
- Hypothesis, universe, frequency, signal definition, execution timing, and benchmark.
- Train/validation/test intervals and any walk-forward schedule.
- Fees, spread, slippage, financing, and other execution assumptions.
- Results only when actually computed, including uncertainty and risk metrics.
- Validation checklist, reviewer, failure modes, and decision (reject, revise, or continue).

## Safety boundaries

Initial operation is research-only. No live orders, brokerage connectivity, credential handling, paid data, or paid model/API calls. External data use must be limited to free resources until separately reviewed. Any future package installation requires approval.
