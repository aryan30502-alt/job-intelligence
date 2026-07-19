"""
validate.py — Post-scrape validation auditor.

Samples the first N jobs from the DB and classifies each as PASS or FAIL,
with exact failure reason. Target: 95/100 PASS rate before declaring success.

Usage:
    python validate.py           # checks first 100 jobs
    python validate.py --n 200  # checks first 200 jobs
"""

import re
import sqlite3
import sys
import argparse
from datetime import datetime

DB_PATH = "jobs.db"

# ── Disqualifiers (mirrors scraper.py exactly) ────────────────────────────────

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

_SENIOR_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|manager|director|vp|vice president|head of|architect|distinguished)\b",
    re.IGNORECASE
)

SENIOR_DESC_KW = [
    "adobe experience manager", "aem specialist", "sap consultant",
    "senior leadership", "managerial experience",
]

TARGET_ROLE_KW = [
    "ai engineer", "llm engineer", "ml engineer", "machine learning engineer",
    "data scientist", "data analyst", "analytics engineer", "business analyst",
    "product analyst", "ai automation", "agentic ai", "genai", "generative ai",
    "prompt engineer", "ai solutions", "ai integration", "ai operations",
    "ai associate", "ai intern", "ml intern", "data science intern",
    "ai consultant", "ai support", "ai startup", "graduate program",
    "campus hiring", "fresher", "trainee", "associate",
]


def audit_job(title: str, description: str, score) -> tuple[bool, str]:
    """Returns (PASS: bool, reason: str)"""
    t = (title or "").lower()
    d = (description or "").lower()

    # Fail: senior title
    senior_match = _SENIOR_TITLE_RE.search(title or "")
    if senior_match:
        return False, f"Senior title keyword: '{senior_match.group()}'"

    # Fail: senior desc
    for kw in SENIOR_DESC_KW:
        if kw in d:
            return False, f"Senior desc keyword: '{kw}'"

    # Fail: experience mismatch (check both title and description)
    m = _EXP_RE.search(d) or _EXP_RE.search(title or "")
    if m:
        return False, f"Experience mismatch: '{m.group()}'"

    # Fail: education exclusion
    e = _EDU_RE.search(d)
    if e:
        return False, f"Education exclusion: '{e.group()}'"

    # Fail: completely off-target role
    if not any(kw in t for kw in TARGET_ROLE_KW):
        return False, f"Off-target role: title='{title}'"

    # Warn: AI score of 0 given but passed filters (note, not a fail)
    return True, "PASS"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=100, help="Number of jobs to audit")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    total_db = cur.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    rows = cur.execute(
        "SELECT job_id, title, company, location, score, description "
        "FROM jobs ORDER BY date_scraped DESC LIMIT ?",
        (args.n,)
    ).fetchall()
    conn.close()

    n = len(rows)
    passed, failed = [], []
    fail_reasons = {}

    for row in rows:
        ok, reason = audit_job(row["title"], row["description"], row["score"])
        entry = {
            "title": row["title"],
            "company": row["company"],
            "score": row["score"],
            "reason": reason,
        }
        if ok:
            passed.append(entry)
        else:
            failed.append(entry)
            fail_reasons[reason] = fail_reasons.get(reason, 0) + 1

    pass_rate = len(passed) / n * 100 if n else 0
    verdict = "✅ SYSTEM PASS" if pass_rate >= 95 else "❌ SYSTEM FAIL — needs more tuning"

    print(f"\n{'='*65}")
    print(f"  Career OS — Post-Scrape Validation Report")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*65}")
    print(f"  Total jobs in DB    : {total_db}")
    print(f"  Jobs audited        : {n}")
    print(f"  PASS                : {len(passed)}  ({pass_rate:.1f}%)")
    print(f"  FAIL                : {len(failed)}")
    print(f"\n  Verdict: {verdict}")

    if fail_reasons:
        print(f"\n  Failure breakdown:")
        for reason, count in sorted(fail_reasons.items(), key=lambda x: -x[1]):
            print(f"    {count:3d}x  {reason}")

    if failed:
        print(f"\n  Failed jobs (first 20):")
        for j in failed[:20]:
            score_str = f"score={j['score']}" if j['score'] is not None else "unscored"
            print(f"    ✗ [{score_str}] {j['title'][:45]} @ {j['company']}")
            print(f"      Reason: {j['reason']}")

    print(f"\n  Target: 95% pass rate. Currently: {pass_rate:.1f}%")
    if pass_rate < 95:
        gap = 95 - pass_rate
        print(f"  Gap: {gap:.1f}% — fix top failure categories above.")
    print(f"{'='*65}\n")

    # Exit code: 0 = pass, 1 = fail (useful for CI)
    sys.exit(0 if pass_rate >= 95 else 1)


if __name__ == "__main__":
    main()
