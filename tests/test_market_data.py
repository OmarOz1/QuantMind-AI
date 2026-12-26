"""Synthetic fixtures exercise mechanics only; they are not market data."""
import csv
import json
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_data.catalog import register_provider_research
from quantmind_data.features import compute_correlations, compute_features
from quantmind_data.pipeline import DataQualityError, ingest_csv, load_normalized_csv
from quantmind_knowledge.db import connect, initialize_database


class MarketDataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def source(self, rows):
        path = self.root / "fixture.csv"
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume", "Dividends", "Stock Splits"])
            writer.writerows(rows)
        return path

    def ingest(self, path):
        return ingest_csv(path, symbol="SPY", provider="fixture", source_url="synthetic test fixture",
            rights_status="test_fixture", adjustment_basis="split_dividend_adjusted",
            requested_start="2020-01-01", requested_end="2020-01-06", currency="USD",
            exchange="synthetic fixture", volume_basis="fixture units", raw_root=self.root/"raw",
            processed_root=self.root/"processed", quality_root=self.root/"reports")

    def test_storage_retrieval_and_feature_assumptions(self):
        path = self.source([
            ["2020-01-02", 10, 11, 9, 10, 10, 100, 0, 0],
            ["2020-01-03", 11, 12, 10, 11, 11, 120, 0, 0],
            ["2020-01-06", 12, 13, 11, 12, 12, 130, 0, 0],
        ])
        result = self.ingest(path)
        self.assertTrue(Path(result["raw_file"]).is_file())
        self.assertTrue(Path(result["processed_file"]).is_file())
        manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["currency"], "USD")
        self.assertEqual(manifest["point_in_time_membership"], False)
        rows = load_normalized_csv(result["processed_file"])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[-1]["volume"], 130)
        features, metadata = compute_features(rows, symbol="SPY", price_field="adjusted_close",
            price_basis="split_dividend_adjusted", windows=(2,))
        self.assertAlmostEqual(features[1]["simple_return"], 0.1)
        self.assertIsNone(features[0]["sma_2"])
        self.assertEqual(metadata["trading_days_per_year"], 252)
        with self.assertRaisesRegex(ValueError, "does not match"):
            compute_features(rows, symbol="SPY", price_field="close", price_basis="unadjusted", windows=(2,))
        self.assertTrue(Path(result["raw_file"]).read_bytes())

    def test_missing_duplicate_and_invalid_rows_fail_without_processed_output(self):
        path = self.source([
            ["2020-01-02", 10, 11, 9, 10, 10, 100, 0, 0],
            ["2020-01-02", 10, 11, 9, 10, 10, "", 0, 0],
            ["2020-01-03", 10, 9, 11, 10, 10, 100, 0, 0],
        ])
        with self.assertRaises(DataQualityError) as caught:
            self.ingest(path)
        codes = {item["code"] for item in caught.exception.report["errors"]}
        self.assertIn("duplicate_date", codes)
        self.assertIn("missing_required_value", codes)
        self.assertIn("inconsistent_ohlc", codes)
        self.assertFalse((self.root/"processed").exists())

    def test_split_discontinuity_warns_without_repair(self):
        path = self.source([
            ["2020-01-02", 100, 101, 99, 100, 50, 100, 0, 0],
            ["2020-01-03", 50, 51, 49, 50, 50, 200, 0, 2],
        ])
        result = self.ingest(path)
        self.assertTrue(result["quality"]["passed"])
        self.assertFalse(any(w["code"] == "unexplained_price_discontinuity" for w in result["quality"]["warnings"]))
        rows = load_normalized_csv(result["processed_file"])
        self.assertEqual(rows[1]["stock_split"], 2)
        self.assertEqual(rows[1]["close"], 50)

    def test_alignment_correlation_uses_common_observed_return_dates(self):
        rows_a = [{"date":f"2020-01-0{i}", "close":float(i), "adjustment_basis":"unadjusted"} for i in (2,3,4)]
        rows_b = [{"date":f"2020-01-0{i}", "close":float(i*2), "adjustment_basis":"unadjusted"} for i in (2,3,4)]
        result = compute_correlations({"A":rows_a,"B":rows_b}, price_field="close", price_basis="unadjusted")
        pair = result["pairs"]["A:B"]
        self.assertEqual(pair["overlap_count"], 2)
        self.assertAlmostEqual(pair["correlation"], 1.0)

    def test_provider_records_connect_to_phase2_knowledge_db(self):
        db = self.root / "knowledge.sqlite3"
        initialize_database(db)
        connection = connect(db)
        try:
            counts = register_provider_research(connection)
            source_count = connection.execute("select count(*) from sources").fetchone()[0]
            journal_count = connection.execute("select count(*) from journal where title='Phase 3 provider due diligence'").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(counts["providers_reviewed"], 3)
        self.assertEqual(source_count, counts["source_records"])
        self.assertEqual(journal_count, 1)


if __name__ == "__main__":
    unittest.main()
