"""
diagnose.py — Quick DB diagnostic to understand why scoring is so low.
"""
import sqlite3
from datetime import datetime, timezone

DB_PATH = "jobs.db"

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
jobs = conn.execute("SELECT job_id, title, date_posted, date_scraped, location, description FROM jobs LIMIT 5").fetchall()
conn.close()

print("="*60)
print("DIAGNOSTIC: TOP 5 JOBS RAW DB DATA")
print("="*60)

for j in jobs:
    d = dict(j)
    desc = d.get("description") or ""
    print(f"\n--- {d['title']} ---")
    print(f"  date_posted  : '{d['date_posted']}'  (type: {type(d['date_posted']).__name__})")
    print(f"  date_scraped : '{d['date_scraped']}'")
    print(f"  location     : '{d['location']}'")
    print(f"  desc length  : {len(desc)} chars")
    print(f"  desc preview : {repr(desc[:300])}")

    # Test date parsing
    try:
        raw = d['date_posted'] or d['date_scraped'] or ""
        # Fix: strip timezone info and compare naive datetimes
        raw_clean = str(raw).replace("Z", "").split("+")[0].strip()
        dt = datetime.fromisoformat(raw_clean)
        now = datetime.now()
        days = (now - dt).days
        print(f"  date parse   : OK — {days} days ago")
    except Exception as e:
        print(f"  date parse   : FAILED — {e}")
