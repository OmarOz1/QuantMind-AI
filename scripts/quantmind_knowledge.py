#!/usr/bin/env python3
"""Command-line entry point for the QuantMind knowledge base."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_knowledge.acquisition import acquire_url, extract_candidates
from quantmind_knowledge.db import (
    DEFAULT_DB_PATH,
    TOPICS,
    add_journal_entry,
    add_source,
    connect,
    get_progress,
    initialize_database,
    now_utc,
    record_review,
    promote_candidate,
    retrieve,
    validate_concept,
)
from quantmind_knowledge.seed import seed_database


def main() -> int:
    parser = argparse.ArgumentParser(description="Acquire, validate, and retrieve QuantMind financial knowledge")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Project-local SQLite database path")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Create the SQLite schema")
    sub.add_parser("seed", help="Add the manually source-checked starter dataset")
    search = sub.add_parser("search", help="Retrieve verified concepts by keyword")
    search.add_argument("query")
    progress = sub.add_parser("progress", help="Show or update per-topic coverage progress")
    progress.add_argument("--topic")
    progress.add_argument("--status", choices=["not_started", "introduced", "reviewed"])
    progress.add_argument("--notes", default="")
    validate = sub.add_parser("validate", help="Check citations or record an independent concept review")
    validate.add_argument("concept_id")
    validate.add_argument("--reviewer")
    validate.add_argument("--verdict", choices=["supported", "unclear", "contradicted"])
    validate.add_argument("--notes", default="")
    promote = sub.add_parser("promote-candidate", help="Turn a pending text candidate into a reviewed concept")
    promote.add_argument("candidate_id", type=int)
    promote.add_argument("--concept-id", required=True)
    promote.add_argument("--topic", required=True, choices=[topic_id for topic_id, _ in TOPICS])
    promote.add_argument("--title", required=True)
    promote.add_argument("--statement", required=True)
    promote.add_argument("--locator", required=True)
    promote.add_argument("--supports-claim", required=True)
    promote.add_argument("--reviewer", required=True)
    promote.add_argument("--verdict", required=True, choices=["supported", "unclear", "contradicted"])
    promote.add_argument("--notes", required=True)
    journal = sub.add_parser("journal", help="List journal entries or add a new entry")
    journal.add_argument("--type", choices=["acquisition", "validation", "research", "system"], default="research")
    journal.add_argument("--title")
    journal.add_argument("--body")
    fetch = sub.add_parser("acquire-url", help="Fetch one free public HTTPS resource for candidate extraction")
    fetch.add_argument("url")
    fetch.add_argument("--source-id", required=True)
    fetch.add_argument("--license-note", default="Review source terms before reuse; only citation metadata and paraphrases should be retained.")
    args = parser.parse_args()

    if args.command == "init":
        print(f"Initialized {initialize_database(args.db)}")
        return 0
    initialize_database(args.db)
    with connect(args.db) as connection:
        if args.command == "seed":
            print(json.dumps(seed_database(connection), indent=2))
        elif args.command == "search":
            print(json.dumps(retrieve(connection, args.query), indent=2, ensure_ascii=False))
        elif args.command == "progress":
            if args.topic and args.status:
                from quantmind_knowledge.db import set_progress
                set_progress(connection, args.topic, args.status, args.notes)
            elif args.topic or args.status:
                parser.error("--topic and --status must be provided together")
            print(json.dumps(get_progress(connection), indent=2, ensure_ascii=False))
        elif args.command == "validate":
            check = validate_concept(connection, args.concept_id)
            if args.verdict:
                if not args.reviewer:
                    parser.error("--reviewer is required when --verdict is provided")
                record_review(connection, concept_id=args.concept_id, reviewer=args.reviewer, verdict=args.verdict, notes=args.notes)
                check["review_recorded"] = args.verdict
            elif args.reviewer or args.notes:
                parser.error("--reviewer and --notes require --verdict")
            print(json.dumps(check, indent=2))
        elif args.command == "promote-candidate":
            result = promote_candidate(
                connection,
                candidate_id=args.candidate_id,
                concept_id=args.concept_id,
                topic_id=args.topic,
                title=args.title,
                statement=args.statement,
                locator=args.locator,
                supports_claim=args.supports_claim,
                reviewer=args.reviewer,
                verdict=args.verdict,
                notes=args.notes,
            )
            print(json.dumps(result, indent=2))
        elif args.command == "journal":
            if args.title or args.body:
                if not args.title or not args.body:
                    parser.error("--title and --body must be provided together")
                add_journal_entry(connection, args.type, args.title, args.body)
            rows = connection.execute("SELECT entry_id,entry_type,title,body,created_at FROM journal ORDER BY entry_id").fetchall()
            print(json.dumps([dict(row) for row in rows], indent=2, ensure_ascii=False))
        elif args.command == "acquire-url":
            item = acquire_url(args.url)
            from urllib.parse import urlparse
            source = {
                "source_id": args.source_id,
                "title": item["title"] or args.url,
                "publisher": urlparse(item["url"]).hostname or "Unknown publisher",
                "url": item["url"],
                "source_type": "fetched_educational_page",
                "license_note": args.license_note,
                "accessed_at": now_utc()[:10],
                "content_sha256": item["content_sha256"],
                "acquired_at": now_utc(),
            }
            add_source(connection, source)
            candidates = extract_candidates(item["text"], TOPICS)
            for candidate in candidates:
                connection.execute(
                    "INSERT INTO concept_candidates(source_id,candidate_text,topic_ids_json,created_at) VALUES (?,?,?,?)",
                    (args.source_id, candidate["text"][:1000], json.dumps(candidate["topic_ids"]), now_utc()),
                )
            add_journal_entry(connection, "acquisition", f"Acquired {source['title']}", f"Stored page metadata and {len(candidates)} unverified concept candidates from {source['url']}; content SHA-256: {source['content_sha256']}.")
            print(json.dumps({"source_id": args.source_id, "title": source["title"], "candidate_count": len(candidates), "candidates_require_review": True}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
