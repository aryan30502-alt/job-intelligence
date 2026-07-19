"""
rank.py — Phase 2 Validation.
Scores all eligible jobs with the Hiring Probability Engine,
then prints the Top 15 with full human-readable explanations.
"""
import sqlite3
from hiring_engine import compute_hiring_probability

DB_PATH = "jobs.db"

def run():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    jobs = conn.execute("SELECT * FROM jobs").fetchall()
    conn.close()

    rows = [dict(j) for j in jobs]
    print(f"\nScoring {len(rows)} eligible jobs...\n")

    scored = []
    for job in rows:
        result = compute_hiring_probability(job)
        scored.append({**job, **result})

    # Sort by score descending
    scored.sort(key=lambda x: x["score"], reverse=True)

    print("=" * 68)
    print(f"  TOP 15 — HIRING PROBABILITY RANKING")
    print(f"  (Out of {len(scored)} eligible jobs)")
    print("=" * 68)

    for i, job in enumerate(scored[:15], 1):
        title   = job.get("title", "?")
        company = job.get("company", "?")
        score   = job.get("score", 0)
        label   = job.get("label", "?")
        site    = job.get("site", "?")
        date    = (job.get("date_posted") or "N/A")[:10]
        url     = job.get("job_url") or "N/A"
        positives = job.get("positives", [])
        negatives = job.get("negatives", [])

        print(f"\n{'─'*68}")
        print(f"#{i:02d}  {title}")
        print(f"     Company  : {company}")
        print(f"     Source   : {site}  |  Posted: {date}")
        print(f"     Score    : {score}/100  [{label}]")
        print(f"     URL      : {url}")
        print(f"     Reasons:")
        for r in positives:
            print(f"       {r}")
        for r in negatives:
            print(f"       {r}")

    print(f"\n{'='*68}")
    print("DISTRIBUTION")
    print("=" * 68)
    bands = {"High Probability (80-100)": 0, "Good Match (60-79)": 0,
             "Possible (40-59)": 0, "Low Probability (<40)": 0}
    for j in scored:
        s = j["score"]
        if s >= 80:   bands["High Probability (80-100)"] += 1
        elif s >= 60: bands["Good Match (60-79)"] += 1
        elif s >= 40: bands["Possible (40-59)"] += 1
        else:         bands["Low Probability (<40)"] += 1
    for band, count in bands.items():
        print(f"  {band:<35}: {count}")

    print(f"\n  Median score : {sorted([j['score'] for j in scored])[len(scored)//2]}/100")
    print(f"  Top score    : {scored[0]['score']}/100")

if __name__ == "__main__":
    run()
