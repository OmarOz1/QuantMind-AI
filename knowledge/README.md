# QuantMind Research Knowledge

This directory is the canonical, project-specific record of research knowledge. Keep it in version control so decisions can be reviewed, corrected, or reverted. Ruflo memory is a search aid, not the sole source of truth.

## Structure

- `sources/`: annotated bibliography and source metadata. Include a stable URL/identifier, publisher, date, access date, source type, and limitations.
- `decisions/`: dated design and methodology decisions, with rationale and consequences.
- `experiments/`: one record per experiment, including code/data/config identifiers, splits, assumptions, results if computed, review, and outcome.
- `lessons/`: verified reusable lessons linked to supporting experiment IDs. Keep failures and uncertainty.

## Memory rules

Use Ruflo namespace `quantmind-ai-financial-research` and the project-local `.ruflo/memory.db` only. Keys should be stable and descriptive. Include provenance and confidence in metadata, and link to a canonical file. Do not store credentials, personal data, raw market datasets, or unverified claims. A memory item becomes reusable guidance only after independent validation. Correct or supersede bad memories and retain the audit trail where supported.

## Templates

New records should copy the relevant template in this folder. Separate observations from interpretations. Never infer or fill in missing financial results.
