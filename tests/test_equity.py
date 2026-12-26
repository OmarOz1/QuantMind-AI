import sys
import unittest
import subprocess
import json
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from quantmind_research.equity import analyze,research

class EquityTests(unittest.TestCase):
    def test_metrics(self):
        r=analyze(["2020-01-02","2020-01-03","2020-01-06"],[100,120,90])
        self.assertAlmostEqual(r["total_return"],-.1)
        self.assertAlmostEqual(r["max_drawdown"],-.25)
        self.assertIsNone(r["rsi_14"])
    def test_rsi(self):
        days=[(date(2020,1,1)+timedelta(days=i)).isoformat() for i in range(25)]
        self.assertEqual(analyze(days,list(range(1,26)))["rsi_14"],100)
        self.assertEqual(analyze(days,[10]*25)["rsi_14"],50)
        self.assertEqual(analyze(days,list(range(25,0,-1)))["rsi_14"],0)
    def test_demo(self):
        root=Path(__file__).resolve().parents[1]
        output=subprocess.check_output([sys.executable,str(root/"scripts/equity_demo.py")],cwd=root)
        result=json.loads(output)
        self.assertEqual(result["status"],"synthetic_demo_only")
        self.assertEqual(set(result["stocks"]),{"AAPL","NVDA"})
        self.assertEqual(result["stocks"]["AAPL"]["price_observations"],250)
        self.assertAlmostEqual(result["correlations"]["AAPL:NVDA"],1,places=6)
    def test_calendar_mismatch(self):
        def dataset(name,days):
            return ({"symbol":name,"rights_status":"test_fixture"},days,[100]*len(days),"hash")
        a=dataset("A",["2020-01-01","2020-01-02","2020-01-03","2020-01-06"])
        b=dataset("B",["2020-01-01","2020-01-03","2020-01-06"])
        with patch("quantmind_research.equity.load_stock",side_effect=[a,b]):
            with self.assertRaisesRegex(ValueError,"calendars differ"):
                research(["a","b"])
    def test_fixture_benchmark_rejected(self):
        with patch("quantmind_research.equity.load_stock",return_value=({"symbol":"A","rights_status":"test_fixture"},[],[],"hash")):
            with self.assertRaisesRegex(ValueError,"Synthetic data"):
                research(["a"],factors_zip="unused")

    def test_missing_session_after_anchor(self):
        import tempfile
        import zipfile
        from pathlib import Path
        meta = dict(symbol="AAPL", rights_status="user_authorized", provider="unit-test",
                    source_url="test", raw_sha256="test", adjustment_basis="split_dividend_adjusted")
        dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "test.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("test.csv", ",Mkt-RF,SMB,HML,RF\n" + "".join(
                    day.replace("-", "") + ",1,0,0,0\n" for day in dates))
            missing = (meta, [dates[0], *dates[2:]], [100, 110, 111], "test")
            with patch("quantmind_research.equity.load_stock", return_value=missing):
                with self.assertRaisesRegex(ValueError, "missing=.*2024-01-03"):
                    research(["test"], factors_zip=archive)
            complete = (meta, dates, [100, 103, 110, 111], "test")
            with patch("quantmind_research.equity.load_stock", return_value=complete):
                comparison = research(["test"], factors_zip=archive)["stocks"]["AAPL"]["benchmark_comparison"]
            self.assertEqual(comparison["sessions"], 3)
            self.assertAlmostEqual(comparison["us_market"]["growth_of_one"], 1.01**3)
