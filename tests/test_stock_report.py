from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from stock_report import report


class StockReportTests(unittest.TestCase):
    days = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]

    def compare(self, days):
        factors = {day: (0.01, 0) for day in self.days}
        rows = [{"t": day, "c": 100+i} for i, day in enumerate(days)]
        return report(rows, factors, self.days[0], self.days[-1])

    def test_market_excludes_starting_close(self):
        stock, market = self.compare(self.days)
        self.assertAlmostEqual(stock["total_return"], .03)
        self.assertAlmostEqual(market["total_return"], 1.01**3-1)

    def test_rejects_missing_boundary_and_interior(self):
        for i in range(4):
            with self.subTest(i=i), self.assertRaisesRegex(ValueError, "Calendar mismatch"):
                self.compare(self.days[:i]+self.days[i+1:])
