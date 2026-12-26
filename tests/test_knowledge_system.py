from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_knowledge.acquisition import extract_candidates, parse_html
from quantmind_knowledge.db import (
    TOPICS,
    add_concept,
    add_journal_entry,
    add_source,
    connect,
    get_progress,
    initialize_database,
    promote_candidate,
    record_review,
    retrieve,
    set_progress,
    validate_concept,
)
from quantmind_knowledge.seed import CONCEPTS, SOURCES, seed_database


class KnowledgeSystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "test_knowledge.sqlite3"
        initialize_database(self.db_path)
        self.connection = connect(self.db_path)

    def tearDown(self):
        self.connection.close()
        self.temp.cleanup()

    def test_seed_storage_validation_and_retrieval(self):
        counts = seed_database(self.connection)
        self.assertEqual(counts, {"sources": len(SOURCES), "concepts": len(CONCEPTS)})
        self.assertEqual(self.connection.execute("SELECT count(*) FROM topics").fetchone()[0], 13)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM concepts WHERE validation_status='verified'").fetchone()[0], 13)
        results = retrieve(self.connection, "variance")
        self.assertGreaterEqual(len(results), 2)
        self.assertTrue(all(row["validation_status"] == "verified" and row["url"].startswith("https://") for row in results))
        self.assertEqual(self.connection.execute("SELECT count(*) FROM validation_events").fetchone()[0], 13)

    def test_missing_citation_does_not_pass_validation(self):
        self.connection.execute("INSERT INTO concepts(concept_id,topic_id,title,statement,created_at,updated_at) VALUES ('bad','probability_statistics','Uncited','A claim without evidence.',datetime('now'),datetime('now'))")
        result = validate_concept(self.connection, "bad")
        self.assertFalse(result["passed"])
        with self.assertRaises(ValueError):
            record_review(self.connection, concept_id="bad", reviewer="reviewer", verdict="supported", notes="cannot validate")

    def test_learning_tracker_and_journal(self):
        seed_database(self.connection)
        set_progress(self.connection, "probability_statistics", "reviewed", "Reviewed the cited NIST material.")
        add_journal_entry(self.connection, "research", "Review note", "The dataset contains introductory concepts only.")
        progress = {row["topic_id"]: row for row in get_progress(self.connection)}
        self.assertEqual(progress["probability_statistics"]["status"], "reviewed")
        self.assertEqual(progress["probability_statistics"]["verified_count"], 1)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM journal").fetchone()[0], 3)

    def test_html_candidate_extraction_is_pending_and_topic_tagged(self):
        title, text = parse_html("<html><title>Market notes</title><script>ignore</script><p>Demand and supply interact to determine equilibrium prices in a market.</p></html>")
        self.assertEqual(title, "Market notes")
        self.assertNotIn("ignore", text)
        candidates = extract_candidates(text, TOPICS)
        self.assertTrue(candidates)
        self.assertIn("microeconomics", candidates[0]["topic_ids"])
        self.assertEqual(candidates[0]["status"], "pending")

    def test_candidate_requires_review_before_verified_retrieval(self):
        source = {
            "source_id":"candidate-source", "title":"Microeconomics source", "publisher":"OpenStax",
            "url":"https://openstax.org/example", "source_type":"open_textbook", "license_note":"Review terms",
            "accessed_at":"2026-12-03", "content_sha256":None, "acquired_at":"2026-12-03T00:00:00+00:00",
        }
        add_source(self.connection, source)
        self.connection.execute(
            "INSERT INTO concept_candidates(source_id,candidate_text,topic_ids_json,created_at) VALUES (?,?,?,?)",
            ("candidate-source", "Demand and supply interact to form market equilibrium.", '["microeconomics"]', "2026-12-03T00:00:00+00:00"),
        )
        result = promote_candidate(
            self.connection, candidate_id=1, concept_id="candidate-equilibrium", topic_id="microeconomics",
            title="Market equilibrium", statement="Supply and demand interact to determine equilibrium.",
            locator="Market equilibrium section", supports_claim="The source defines equilibrium at equality of supplied and demanded quantity.",
            reviewer="Codex source inspection", verdict="supported", notes="Checked against the named section.",
        )
        self.assertEqual(result["validation_status"], "verified")
        self.assertEqual(len(retrieve(self.connection, "equilibrium")), 1)


if __name__ == "__main__":
    unittest.main()
