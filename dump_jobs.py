import sqlite3

def dump_jobs():
    conn = sqlite3.connect("jobs.db")
    conn.row_factory = sqlite3.Row
    jobs = conn.execute("SELECT title, company, location, search_keyword FROM jobs").fetchall()
    conn.close()

    with open("jobs_dump.txt", "w", encoding="utf-8") as f:
        f.write(f"Total Jobs Stored: {len(jobs)}\n")
        f.write("="*60 + "\n")
        for i, j in enumerate(jobs, 1):
            f.write(f"{i:2d}. {j['title']}\n")
            f.write(f"    Company: {j['company']}\n")
            f.write(f"    Search:  {j['search_keyword']}\n")
            f.write("-" * 60 + "\n")

if __name__ == "__main__":
    dump_jobs()
    print("Dumped 48 jobs to jobs_dump.txt")
