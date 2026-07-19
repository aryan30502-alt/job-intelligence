import sqlite3
import database

def get_counts(db_path="jobs.db"):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    jobs_count = cur.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    actions_count = cur.execute("SELECT COUNT(*) FROM job_actions").fetchone()[0]
    recommendations_count = cur.execute("SELECT COUNT(*) FROM daily_recommendations").fetchone()[0]
    cached_scores = cur.execute("SELECT COUNT(*) FROM jobs WHERE is_scored = 1").fetchone()[0]
    
    conn.close()
    return jobs_count, actions_count, recommendations_count, cached_scores

print("==========================")
print("BEFORE RESET")
print("==========================")
try:
    j, a, r, s = get_counts()
    print(f"Jobs: {j}")
    print(f"Actions: {a}")
    print(f"Recommendations: {r}")
    print(f"Cached Scores: {s}")
except Exception as e:
    print(f"Error reading DB: {e}")

print("\n==========================")
print("EXECUTING reset_database()")
print("==========================")
database.reset_database()
print("Reset complete.")

print("\n==========================")
print("AFTER RESET")
print("==========================")
try:
    j, a, r, s = get_counts()
    print(f"Jobs: {j}")
    print(f"Actions: {a}")
    print(f"Recommendations: {r}")
    print(f"Cached Scores: {s}")
except Exception as e:
    print(f"Error reading DB: {e}")
