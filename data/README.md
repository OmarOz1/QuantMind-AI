# Data

- `raw/` and `processed/`: imported data. Only the U.S. Treasury dataset is shared, because its terms allow it. Stock prices stay on your computer.
- `experiments/`: SQLite database of every Phase 4 and 5 run
- `knowledge/`: SQLite database of sourced finance notes

Raw files are never edited. Each has a manifest with its source and SHA-256 fingerprint. See `../docs/phase3-market-data.md` for the import format and checks.
