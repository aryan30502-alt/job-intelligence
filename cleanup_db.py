"""
cleanup_db.py — FULL RESET: Archive current DB, then purge all ineligible jobs.

Run once before a fresh scrape:
    python cleanup_db.py

Step 1: Copies jobs.db → jobs_archive_YYYYMMDD_HHMMSS.db
Step 2: Deletes all jobs failing HARD eligibility rules
Step 3: Resets scores so remaining jobs re-score with new prompt
Step 4: Reports breakdown by rejection reason
"""

import re
import shutil
import sqlite3
import sys
from datetime import datetime

DB_PATH      = "jobs.db"
ARCHIVE_STEM = "jobs_archive"


# ── Hard eligibility rules (identical to scraper.py) ─────────────────────────

_EXP_RE = re.compile(
    r"(\b1\+\s*years?\b|\b1\+\s*yrs?\b"
    r"|\b[2-9]\d*\+\s*years?\b|\b[2-9]\d*\+\s*yrs?\b"
    r"|\b1[0-9]\+\s*years?\b|\b[2-9]-\d+\s*years?\b"
    r"|\b[2-9]-\d+\s*yrs?\b|\b1\d-\d+\s*years?\b"
    r"|\b[2-9]\s+to\s+\d+\s*years?\b"
    r"|minimum\s+[1-9]\s*years?|minimum\s+1[0-9]\s*years?"
    r"|at\s+least\s+[1-9]\s*years?|at\s+least\s+1[0-9]\s*years?"
    r"|prior\s+industry\s+experience\s+required"
    r"|experienced\s+candidates?\s+only"
    r"|required\s+industry\s+experience\s+[1-9])",
    re.IGNORECASE
)

_EDU_RE = re.compile(
    r"(m\.?tech\s+(required|only)"
    r"|master[''s]*\s+degree\s+(is\s+)?required"
    r"|master[''s]*\s+(degree\s+)?only"
    r"|phd\s+(required|only)|doctorate\s+required"
    r"|b\.sc\.?\s+not\s+(eligible|accepted)"
    r"|only\s+b\.?tech|only\s+engineering\s+graduates)",
    re.IGNORECASE
)

SENIOR_TITLE_KW = [
    " senior ", "senior ", "sr.", " sr ",
    " lead ", "lead ", "principal", "staff engineer",
    "distinguished", " manager", "director",
    " vp ", "vice president", "head of", "architect",
    "engineering manager", "tech lead", "team lead",
    "devops lead", "sre lead",
]

SENIOR_DESC_KW = [
    "adobe experience manager", "aem specialist",
    "sap consultant", "senior leadership",
    "managerial experience", "extensive enterprise experience",
]


def classify(title: str, description: str) -> tuple[bool, str, str]:
    """(should_delete, category, detail)"""
    t = (title or "").lower()
    d = (description or "").lower()

    for kw in SENIOR_TITLE_KW:
        if kw in t:
            return True, "senior_title", f"'{kw.strip()}' in title"

    for kw in SENIOR_DESC_KW:
        if kw in d:
            return True, "senior_desc", f"'{kw}' in description"

    m = _EXP_RE.search(d)
    if m:
        return True, "experience", f"Exp pattern: '{m.group()}'"

    e = _EDU_RE.search(d)
    if e:
        return True, "education", f"Edu exclusion: '{e.group()}'"

    return False, "", ""


def main():
    # ── Step 1: Archive ───────────────────────────────────────────────────────
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_path = f"{ARCHIVE_STEM}_{ts}.db"

    try:
        shutil.copy2(DB_PATH, archive_path)
        print(f"\n✅ Archived: {DB_PATH} → {archive_path}")
    except FileNotFoundError:
        print(f"\n⚠️  No existing {DB_PATH} found — starting fresh.")
        archive_path = None

    # ── Step 2: Classify + delete ─────────────────────────────────────────────
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur  = conn.cursor()

    total_before = cur.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    print(f"\n{'='*65}")
    print(f"  Career OS — FULL RESET + FRESHER CLEANUP")
    print(f"{'='*65}")
    print(f"  Jobs before  : {total_before}")

    rows = cur.execute(
        "SELECT job_id, title, description FROM jobs"
    ).fetchall()

    to_delete = []
    counts    = {"senior_title": 0, "senior_desc": 0, "experience": 0, "education": 0}
    samples   = {"senior_title": [], "experience": [], "education": []}

    for row in rows:
        should_del, cat, detail = classify(row["title"], row["description"])
        if should_del:
            to_delete.append(row["job_id"])
            counts[cat] += 1
            if cat in samples and len(samples[cat]) < 8:
                samples[cat].append(f"[{(row['title'] or '')[:48]}] → {detail}")

    print(f"  To delete    : {len(to_delete)}")
    print(f"  To keep      : {total_before - len(to_delete)}")
    print(f"\n  Breakdown:")
    print(f"    Senior title      : {counts['senior_title']}")
    print(f"    Senior desc/terms : {counts['senior_desc']}")
    print(f"    Experience >0 yr  : {counts['experience']}")
    print(f"    Education exclus. : {counts['education']}")

    for cat, label in [("senior_title","Senior Titles"),("experience","Exp Mismatch"),("education","Edu Exclusion")]:
        if samples.get(cat):
            print(f"\n  Sample {label}:")
            for s in samples[cat]:
                print(f"    ✗ {s}")

    if to_delete:
        ph = ",".join("?" * len(to_delete))
        cur.execute(f"DELETE FROM jobs WHERE job_id IN ({ph})", to_delete)

    # Reset ALL scores — contaminated by old lenient prompt
    cur.execute("UPDATE jobs SET is_scored=0, score=NULL, score_reason=NULL")
    reset = cur.rowcount

    conn.commit()
    total_after = cur.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    conn.close()

    print(f"\n{'='*65}")
    print(f"  ✅ RESET COMPLETE")
    print(f"{'='*65}")
    print(f"  Archive        : {archive_path or 'N/A'}")
    print(f"  Jobs before    : {total_before}")
    print(f"  Jobs deleted   : {len(to_delete)}")
    print(f"  Jobs remaining : {total_after}  (scores wiped, will re-score)")
    print(f"  Scores reset   : {reset}")
    print(f"\n  PIPELINE:")
    print(f"    1. python -m uvicorn main:app --reload")
    print(f"    2. Open http://127.0.0.1:8000 → click ⚡ Scrape")
    print(f"    3. Click 🤖 Score")
    print(f"    4. python validate.py   ← must reach 95% pass rate")
    print(f"{'='*65}\n")


if __name__ == "__main__":
    main()
