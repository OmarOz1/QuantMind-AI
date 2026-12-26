# Phase 2 Knowledge Acquisition

## Local database

The runtime database is `data/knowledge/quantmind_knowledge.sqlite3`, created with Python's standard-library `sqlite3`. It is scoped to this repository and is independent of other projects. The Ruflo memory tools accept an explicit `dbPath`, but their supported initialization surface has no isolated path option; the Hive Mind SQLite option does not expose a database path either. The previous Ruflo write returned “Database not initialized.” Phase 2 therefore leaves Ruflo memory untouched and uses this project-local SQLite database.

## Coverage

The taxonomy has 13 topics: financial markets and instruments; probability and statistics; microeconomics; macroeconomics; corporate finance and valuation; portfolio theory; quantitative finance; time-series analysis; machine learning for finance; algorithmic trading; risk management; market microstructure; and options and derivatives.

The starter set has one paraphrased, source-linked concept per topic, supported by 12 educational, government, supervisory, or academic sources. These are introductory notes, not an exhaustive curriculum, investment recommendations, market observations, or strategy results. Source metadata and the topic-to-reference mapping are in [the seed bibliography](../knowledge/sources/phase2-seed-sources.md); seed content is also explicit in `src/quantmind_knowledge/seed.py`.

## Acquisition and review flow

1. `acquire-url` fetches one public HTTPS page with Python's standard library, caps the response at 2 MB, extracts the page title and text, and records a content hash and source metadata.
2. A lightweight sentence matcher emits topic-tagged candidates into `concept_candidates`. These remain pending; automated keyword matching is not financial fact checking.
3. A researcher selects a candidate, writes a concise paraphrase, adds a source locator, and submits it with `promote-candidate`.
4. `validate` checks that the topic, statement, HTTPS source, source locator, and claim-to-source link are present. This checks citation completeness, not truth.
5. A reviewer records `supported`, `unclear`, or `contradicted` with a name and notes. Only `supported` concepts with passing citation checks become `verified` and appear in default searches. Each review is retained in `validation_events`.

The optional fetcher makes network requests only when explicitly run. It stores a short candidate sentence for review, not a full source copy. Review source terms before reuse and retain only citations and paraphrases in approved research notes.

## Progress and journal

Progress is tracked by topic as `not_started`, `introduced`, or `reviewed`; verified concept counts are shown separately. The seed marks topics as introduced because a sourced note is available. This is topic coverage, not a claim that a researcher has mastered the subject. Journal entries record setup, acquisition, validation, and research events with UTC timestamps.

## Ruflo agents and cost boundary

The seven Ruflo specialist registrations remain available, but `agent_execute` calls the Anthropic Messages API and requires `ANTHROPIC_API_KEY`. Phase 2 did not execute agents because no paid API calls are authorized. No agent-generated research is represented in the seed set. A future no-cost execution route would need to be confirmed before assigning these roles to tasks.

## Checks performed

The standard-library unittest suite exercises seed storage and cited retrieval, missing-citation rejection, progress and journal records, and offline HTML-to-candidate extraction. The live project database was separately seeded and queried to verify persistence across CLI invocations.
