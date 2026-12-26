"""SQLite schema and persistence operations for QuantMind financial knowledge."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "knowledge" / "quantmind_knowledge.sqlite3"

TOPICS = [
    ("markets_instruments", "Financial markets and instruments"),
    ("probability_statistics", "Probability and statistics"),
    ("microeconomics", "Microeconomics"),
    ("macroeconomics", "Macroeconomics"),
    ("corporate_finance_valuation", "Corporate finance and valuation"),
    ("portfolio_theory", "Portfolio theory"),
    ("quantitative_finance", "Quantitative finance"),
    ("time_series", "Time-series analysis"),
    ("machine_learning_finance", "Machine learning for finance"),
    ("algorithmic_trading", "Algorithmic trading"),
    ("risk_management", "Risk management"),
    ("market_microstructure", "Market microstructure"),
    ("options_derivatives", "Options and derivatives"),
]

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS topics (
    topic_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    publisher TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL,
    license_note TEXT NOT NULL,
    accessed_at TEXT NOT NULL,
    content_sha256 TEXT,
    acquired_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS concepts (
    concept_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    title TEXT NOT NULL,
    statement TEXT NOT NULL,
    validation_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (validation_status IN ('pending', 'source_checked', 'verified', 'rejected')),
    confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS concept_sources (
    concept_id TEXT NOT NULL REFERENCES concepts(concept_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    locator TEXT NOT NULL,
    supports_claim TEXT NOT NULL,
    PRIMARY KEY (concept_id, source_id)
);
CREATE TABLE IF NOT EXISTS validation_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    concept_id TEXT NOT NULL REFERENCES concepts(concept_id) ON DELETE CASCADE,
    reviewer TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('supported', 'unclear', 'contradicted')),
    notes TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learning_progress (
    topic_id TEXT PRIMARY KEY REFERENCES topics(topic_id),
    status TEXT NOT NULL DEFAULT 'not_started'
        CHECK (status IN ('not_started', 'introduced', 'reviewed')),
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS journal (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('acquisition', 'validation', 'research', 'system')),
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS concept_candidates (
    candidate_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    candidate_text TEXT NOT NULL,
    topic_ids_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_concepts_topic_status ON concepts(topic_id, validation_status);
CREATE INDEX IF NOT EXISTS idx_journal_created ON journal(created_at);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> Path:
    path = Path(db_path)
    connection = connect(path)
    try:
        connection.executescript(SCHEMA)
        timestamp = now_utc()
        connection.executemany(
            "INSERT OR IGNORE INTO topics(topic_id, name) VALUES (?, ?)", TOPICS
        )
        connection.executemany(
            "INSERT OR IGNORE INTO learning_progress(topic_id, status, updated_at) VALUES (?, 'not_started', ?)",
            [(topic_id, timestamp) for topic_id, _ in TOPICS],
        )
        connection.commit()
    finally:
        connection.close()
    return path


def add_source(connection: sqlite3.Connection, source: dict[str, Any]) -> None:
    parsed = urlparse(source["url"])
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Source URLs must use HTTPS and include a host")
    connection.execute(
        """INSERT INTO sources(source_id,title,publisher,url,source_type,license_note,accessed_at,content_sha256,acquired_at)
           VALUES (:source_id,:title,:publisher,:url,:source_type,:license_note,:accessed_at,:content_sha256,:acquired_at)
           ON CONFLICT(source_id) DO UPDATE SET title=excluded.title,publisher=excluded.publisher,url=excluded.url,
             source_type=excluded.source_type,license_note=excluded.license_note,accessed_at=excluded.accessed_at,
             content_sha256=excluded.content_sha256,acquired_at=excluded.acquired_at""",
        source,
    )


def add_concept(
    connection: sqlite3.Connection,
    *,
    concept_id: str,
    topic_id: str,
    title: str,
    statement: str,
    source_id: str,
    locator: str,
    supports_claim: str,
) -> None:
    timestamp = now_utc()
    connection.execute(
        """INSERT INTO concepts(concept_id,topic_id,title,statement,created_at,updated_at)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(concept_id) DO UPDATE SET topic_id=excluded.topic_id,title=excluded.title,
             statement=excluded.statement,
             validation_status=CASE WHEN concepts.topic_id!=excluded.topic_id OR concepts.title!=excluded.title OR concepts.statement!=excluded.statement THEN 'pending' ELSE concepts.validation_status END,
             confidence=CASE WHEN concepts.topic_id!=excluded.topic_id OR concepts.title!=excluded.title OR concepts.statement!=excluded.statement THEN NULL ELSE concepts.confidence END,
             updated_at=excluded.updated_at""",
        (concept_id, topic_id, title, statement, timestamp, timestamp),
    )
    connection.execute(
        """INSERT INTO concept_sources(concept_id,source_id,locator,supports_claim) VALUES (?,?,?,?)
           ON CONFLICT(concept_id,source_id) DO UPDATE SET locator=excluded.locator,supports_claim=excluded.supports_claim""",
        (concept_id, source_id, locator, supports_claim),
    )


def promote_candidate(
    connection: sqlite3.Connection,
    *,
    candidate_id: int,
    concept_id: str,
    topic_id: str,
    title: str,
    statement: str,
    locator: str,
    supports_claim: str,
    reviewer: str,
    verdict: str,
    notes: str,
) -> dict[str, Any]:
    candidate = connection.execute("SELECT * FROM concept_candidates WHERE candidate_id=?", (candidate_id,)).fetchone()
    if candidate is None:
        raise KeyError(f"Unknown candidate: {candidate_id}")
    if candidate["status"] != "pending":
        raise ValueError(f"Candidate {candidate_id} is already {candidate['status']}")
    if topic_id not in json.loads(candidate["topic_ids_json"]):
        raise ValueError("Selected topic was not among the extractor's topic matches")
    add_concept(
        connection,
        concept_id=concept_id,
        topic_id=topic_id,
        title=title,
        statement=statement,
        source_id=candidate["source_id"],
        locator=locator,
        supports_claim=supports_claim,
    )
    check = validate_concept(connection, concept_id)
    if not check["passed"]:
        raise ValueError(f"Citation checks failed: {check['checks']}")
    record_review(connection, concept_id=concept_id, reviewer=reviewer, verdict=verdict, notes=notes)
    new_status = "accepted" if verdict == "supported" else "rejected" if verdict == "contradicted" else "pending"
    connection.execute("UPDATE concept_candidates SET status=? WHERE candidate_id=?", (new_status, candidate_id))
    return {"candidate_id": candidate_id, "concept_id": concept_id, "validation_status": new_status if new_status != "accepted" else "verified", "citation_checks": check["checks"]}


def validate_concept(connection: sqlite3.Connection, concept_id: str) -> dict[str, Any]:
    concept = connection.execute("SELECT * FROM concepts WHERE concept_id=?", (concept_id,)).fetchone()
    if concept is None:
        raise KeyError(f"Unknown concept: {concept_id}")
    evidence = connection.execute(
        """SELECT s.url,s.title,s.publisher,cs.locator,cs.supports_claim
           FROM concept_sources cs JOIN sources s USING(source_id) WHERE cs.concept_id=?""",
        (concept_id,),
    ).fetchall()
    checks = {
        "statement_present": bool(concept["statement"].strip()),
        "topic_known": connection.execute("SELECT 1 FROM topics WHERE topic_id=?", (concept["topic_id"],)).fetchone() is not None,
        "cited_source_present": bool(evidence),
        "https_source": all(urlparse(item["url"]).scheme == "https" for item in evidence),
        "locator_present": all(item["locator"].strip() for item in evidence),
        "claim_link_present": all(item["supports_claim"].strip() for item in evidence),
    }
    passed = all(checks.values())
    current = concept["validation_status"]
    if passed and current == "pending":
        connection.execute(
            "UPDATE concepts SET validation_status='source_checked',updated_at=? WHERE concept_id=?",
            (now_utc(), concept_id),
        )
    return {"concept_id": concept_id, "checks": checks, "passed": passed}


def record_review(
    connection: sqlite3.Connection,
    *,
    concept_id: str,
    reviewer: str,
    verdict: str,
    notes: str,
    confidence: float | None = None,
) -> None:
    if verdict not in {"supported", "unclear", "contradicted"}:
        raise ValueError("verdict must be supported, unclear, or contradicted")
    if not reviewer.strip() or not notes.strip():
        raise ValueError("A reviewer and review notes are required")
    if confidence is not None and not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1")
    result = validate_concept(connection, concept_id)
    if not result["passed"]:
        raise ValueError("Cannot review as supported until all citation checks pass")
    timestamp = now_utc()
    connection.execute(
        "INSERT INTO validation_events(concept_id,reviewer,verdict,notes,created_at) VALUES (?,?,?,?,?)",
        (concept_id, reviewer, verdict, notes, timestamp),
    )
    status = {"supported": "verified", "unclear": "source_checked", "contradicted": "rejected"}[verdict]
    connection.execute(
        "UPDATE concepts SET validation_status=?,confidence=?,updated_at=? WHERE concept_id=?",
        (status, confidence if verdict == "supported" else None, timestamp, concept_id),
    )
    if verdict != "supported":
        connection.execute("UPDATE learning_progress SET status='introduced',updated_at=? WHERE topic_id=(SELECT topic_id FROM concepts WHERE concept_id=?)", (timestamp, concept_id))


def retrieve(connection: sqlite3.Connection, query: str, topic_id: str | None = None, include_unverified: bool = False) -> list[dict[str, Any]]:
    terms = [term for term in query.casefold().split() if term]
    clauses: list[str] = []
    params: list[Any] = []
    for term in terms:
        pattern = f"%{term}%"
        clauses.append("(lower(c.title) LIKE ? OR lower(c.statement) LIKE ? OR lower(cs.supports_claim) LIKE ?)")
        params.extend([pattern, pattern, pattern])
    where = " AND ".join(clauses) if clauses else "1=1"
    if not include_unverified:
        where += " AND c.validation_status='verified'"
    if topic_id:
        where += " AND c.topic_id=?"
        params.append(topic_id)
    rows = connection.execute(
        f"""SELECT DISTINCT c.concept_id,c.topic_id,t.name AS topic,c.title,c.statement,c.validation_status,c.confidence,
             s.title AS source_title,s.publisher,s.url,cs.locator,cs.supports_claim
             FROM concepts c JOIN topics t USING(topic_id)
             JOIN concept_sources cs USING(concept_id) JOIN sources s USING(source_id)
             WHERE {where} ORDER BY c.topic_id,c.concept_id""",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def get_progress(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """SELECT t.topic_id,t.name,p.status,p.notes,p.updated_at,
             count(c.concept_id) AS concept_count,
             sum(CASE WHEN c.validation_status='verified' THEN 1 ELSE 0 END) AS verified_count
             FROM topics t JOIN learning_progress p USING(topic_id)
             LEFT JOIN concepts c USING(topic_id) GROUP BY t.topic_id ORDER BY t.rowid"""
    ).fetchall()
    return [dict(row) for row in rows]


def set_progress(connection: sqlite3.Connection, topic_id: str, status: str, notes: str = "") -> None:
    if status not in {"not_started", "introduced", "reviewed"}:
        raise ValueError("status must be not_started, introduced, or reviewed")
    if status != "not_started":
        verified = connection.execute("SELECT count(*) FROM concepts WHERE topic_id=? AND validation_status='verified'", (topic_id,)).fetchone()[0]
        if verified == 0:
            raise ValueError("A topic needs at least one verified concept before progress can advance")
    connection.execute(
        "UPDATE learning_progress SET status=?,notes=?,updated_at=? WHERE topic_id=?",
        (status, notes, now_utc(), topic_id),
    )


def add_journal_entry(connection: sqlite3.Connection, entry_type: str, title: str, body: str) -> None:
    connection.execute(
        "INSERT INTO journal(entry_type,title,body,created_at) VALUES (?,?,?,?)",
        (entry_type, title, body, now_utc()),
    )


def json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
