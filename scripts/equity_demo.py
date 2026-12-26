"""Offline synthetic demonstration. Never trading or actual market prices."""
import csv
import json
import sys
import tempfile
from datetime import date,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from quantmind_data.pipeline import ingest_csv
from quantmind_research.equity import research

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        paths=[]
        for symbol,base in [("AAPL",100),("NVDA",80)]:
            file=root/f"{symbol}.csv"
            d=date(2024,1,2)
            with file.open("w",newline="") as f:
                w=csv.writer(f)
                w.writerow(["Date","Open","High","Low","Close","Adj Close","Volume"])
                n=0
                while n<250:
                    if d.weekday()<5:
                        p=round(base*(1+0.001*n+0.025*((n%9)-4)/4),4)
                        w.writerow([d.isoformat(),p,p,p,p,p,1000])
                        n+=1
                    d+=timedelta(days=1)
            r=ingest_csv(file,symbol=symbol,provider="synthetic_demo",source_url="synthetic generated fixture",
                rights_status="test_fixture",adjustment_basis="split_dividend_adjusted",
                requested_start="2024-01-02",requested_end=(d-timedelta(days=1)).isoformat(),
                raw_root=root/"raw",processed_root=root/"processed",quality_root=root/"quality")
            paths.append(r["processed_file"])
        print(json.dumps(research(paths),indent=2,allow_nan=False))
if __name__=="__main__":
    main()
