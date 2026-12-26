"""Transfer independently validated, narrowly scoped lessons into Phase 2 journal."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from quantmind_knowledge.db import DEFAULT_DB_PATH, add_journal_entry, connect
from .engine import REGISTRY


def record_validated_lesson(
    experiment_id: str,
    lesson: str,
    *,
    registry_path: str | Path = REGISTRY,
    knowledge_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, str]:
    if not lesson.strip():
        raise ValueError("A specific lesson is required")
    with closing(sqlite3.connect(registry_path)) as registry:
        exp=registry.execute("SELECT status,series_name,dataset_sha256 FROM experiments WHERE experiment_id=?",(experiment_id,)).fetchone()
        approvals=registry.execute("SELECT count(DISTINCT reviewer) FROM experiment_reviews WHERE experiment_id=? AND verdict='approved'",(experiment_id,)).fetchone()[0]
    if exp is None:
        raise KeyError(experiment_id)
    if exp[0] != "validated" or approvals < 2:
        raise ValueError("Feedback requires two distinct independent approvals and validated registry status")
    title=f"Validated quantitative research lesson {experiment_id}"
    body=(f"Experiment: {experiment_id}\nDataset SHA-256: {exp[2]}\nSeries: {exp[1]}\n"
          f"Lesson (scope-limited to this retrospective experiment): {lesson.strip()}\n"
          f"Validation evidence: experiment registry has {approvals} distinct independent approvals. "
          "This lesson does not establish a tradable signal or point-in-time data availability.")
    with closing(connect(knowledge_path)) as knowledge:
      with knowledge:
        if not knowledge.execute("SELECT 1 FROM journal WHERE title=?",(title,)).fetchone():
            add_journal_entry(knowledge,"validation",title,body)
    return {"experiment_id":experiment_id,"journal_title":title,"status":"recorded_or_already_present"}
