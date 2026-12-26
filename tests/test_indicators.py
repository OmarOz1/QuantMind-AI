"""Synthetic non-price fixtures test the Treasury series importer only."""
import csv
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quantmind_data.indicators import import_treasury_rates


class IndicatorImportTests(unittest.TestCase):
    def test_treasury_csv_preserved_and_separately_normalized(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            root = Path(tmp)
            source = root / "source.csv"
            fields = ["record_date", "security_type_desc", "security_desc", "avg_interest_rate_amt", "src_line_nbr"]
            with source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                writer.writerow(dict(record_date="2024-01-31", security_type_desc="Marketable", security_desc="Treasury Bills", avg_interest_rate_amt="5.1", src_line_nbr="2"))
                writer.writerow(dict(record_date="2024-02-29", security_type_desc="Marketable", security_desc="Treasury Bills", avg_interest_rate_amt="5.2", src_line_nbr="2"))
                writer.writerow(dict(record_date="2024-02-29", security_type_desc="Marketable", security_desc="Total Marketable", avg_interest_rate_amt="", src_line_nbr="8"))
            original_bytes = source.read_bytes()
            result = import_treasury_rates(source, raw_dir=root/"raw", processed_root=root/"processed")
            self.assertEqual((root/"raw"/"original.csv").read_bytes(), original_bytes)
            self.assertTrue(result["quality"]["passed"])
            self.assertEqual(result["quality"]["row_count"], 3)
            self.assertEqual(result["quality"]["missing_rate_count"], 1)
            self.assertEqual(result["quality"]["date_start"], "2024-01-31")
            self.assertEqual(result["descriptive_statistics"]["Treasury Bills"]["count"], 2)
            self.assertTrue(Path(result["processed_file"]).is_file())


if __name__ == "__main__":
    unittest.main()
