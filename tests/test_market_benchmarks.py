import io
import json
import subprocess
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import zipfile
from quantmind_research.market_benchmarks import compare_daily, load_daily_factors, metrics


def fixture(first="1.00", second_date="20260105"):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as archive:
        archive.writestr("f.csv", "header\n,Mkt-RF,SMB,HML,RF\n"
                        f"20260102,{first},0,0,0.02\n"
                        f"{second_date},-2,0,0,0.01\n\nCopyright test\n")
    return raw.getvalue()


class Benchmarks(unittest.TestCase):
    def test_converts_excess_return_and_percent(self):
        digest, series = load_daily_factors(fixture())
        self.assertEqual(len(digest), 64)
        self.assertAlmostEqual(series["2026-01-02"][0], 0.0102)
        self.assertAlmostEqual(series["2026-01-02"][1], 0.0002)

    def test_rejects_missing_and_duplicate(self):
        for raw in (fixture("-99.99"), fixture(second_date="20260102")):
            with self.assertRaises(ValueError):
                load_daily_factors(raw)

    def test_calendar_mismatch(self):
        _, series = load_daily_factors(fixture())
        strategy = {"2026-01-02": 0, "2026-01-06": 0}
        with self.assertRaisesRegex(ValueError, "Calendars differ"):
            compare_daily(strategy, series)

    def test_flat_strategy_and_drawdown(self):
        _, series = load_daily_factors(fixture())
        compared = compare_daily(dict.fromkeys(series, 0.0), series)
        self.assertEqual(compared["sessions"], 2)
        self.assertEqual(compared["strategy"]["growth_of_one"], 1.0)
        self.assertAlmostEqual(compared["us_market"]["max_drawdown"], -0.0199)
        self.assertAlmostEqual(metrics([-0.2, 0.1])["max_drawdown"], -0.2)

    def test_cli_compares_strategy_and_can_run_without_one(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "quant_research.py"
        with tempfile.TemporaryDirectory() as work:
            archive, strategy = Path(work) / "f.zip", Path(work) / "strategy.csv"
            archive.write_bytes(fixture())
            strategy.write_text("date,return\n2026-01-02,0.005\n2026-01-05,0\n", encoding="utf-8")
            cmd = [sys.executable, str(cli), "benchmark", "--factors", str(archive)]
            baseline = json.loads(subprocess.check_output(cmd, text=True))
            self.assertNotIn("strategy", baseline)
            compared = json.loads(subprocess.check_output(cmd + ["--strategy-csv", str(strategy)], text=True))
            self.assertAlmostEqual(compared["strategy"]["growth_of_one"], 1.005)
            self.assertEqual(compared["us_market"], baseline["us_market"])

    def test_total_loss_and_invalid_returns(self):
        self.assertEqual(metrics([-1, 0.1])["max_drawdown"], -1)
        with self.assertRaises(ValueError):
            metrics([float("nan"), 0.1])
