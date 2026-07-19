"""
database.py — SQLite setup, safe migrations, and all CRUD operations.
Uses ALTER TABLE ADD COLUMN — never drops or recreates existing data.
"""

import sqlite3
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List
from contextlib import contextmanager

logger = logging.getLogger(__name__)

import os as _os
DB_PATH = "/data/jobs.db" if _os.environ.get("RENDER") else "jobs.db"

REFERRAL_COMPANIES = [
    "Accenture", "JPMorgan Chase", "Adobe", "Amazon", "Google",
    "PayPal", "Confluent", "Qualcomm", "Revolut", "PwC", "Deloitte",
    "EY", "KPMG", "PhonePe", "HUL", "P&G India", "Nestle India",
    "ITC", "Mondelez India", "PepsiCo India", "Coca-Cola India",
    "Marico", "Godrej Consumer Products", "Dabur", "ICICI Bank",
    "Axis Bank", "Yes Bank", "TCS", "Infosys", "Cognizant", "Capgemini"
]

@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _safe_add_column(conn, table: str, column: str, col_type: str, default=None):
    """Add column only if it doesn't already exist."""
    try:
        if default is not None:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type} DEFAULT {default}")
        else:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
    except sqlite3.OperationalError as e:
        if "duplicate column" in str(e).lower():
            pass  # already exists, safe to ignore
        else:
            raise


def init_db():
    with get_connection() as conn:
        # Core jobs table
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id          TEXT UNIQUE,
                title           TEXT NOT NULL,
                company         TEXT NOT NULL,
                location        TEXT,
                description     TEXT,
                job_url         TEXT,
                site            TEXT,
                date_posted     TEXT,
                date_scraped    TEXT NOT NULL,
                min_amount      REAL,
                max_amount      REAL,
                currency        TEXT,
                job_type        TEXT,
                is_remote       INTEGER DEFAULT 0,
                score           REAL DEFAULT NULL,
                score_breakdown TEXT DEFAULT NULL,
                score_reason    TEXT DEFAULT NULL,
                is_scored       INTEGER DEFAULT 0,
                search_keyword  TEXT DEFAULT NULL
            );

            CREATE TABLE IF NOT EXISTS scrape_logs (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at          TEXT NOT NULL,
                total_jobs      INTEGER DEFAULT 0,
                source_stats    TEXT NOT NULL DEFAULT '{}',
                keyword_stats   TEXT NOT NULL DEFAULT '{}',
                location_stats  TEXT NOT NULL DEFAULT '{}',
                errors          INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS filter_presets (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL,
                filters     TEXT NOT NULL,
                created_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS referral_companies (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT UNIQUE NOT NULL,
                jobs_found   INTEGER DEFAULT 0,
                last_scraped TEXT
            );

            CREATE TABLE IF NOT EXISTS job_actions (
                job_id    TEXT PRIMARY KEY,
                action    TEXT NOT NULL,
                acted_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS job_feedback (
                job_id    TEXT PRIMARY KEY,
                feedback  TEXT NOT NULL,
                given_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS daily_recommendations (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                date              TEXT NOT NULL,
                job_id            TEXT NOT NULL,
                rank              INTEGER NOT NULL,
                opportunity_score REAL NOT NULL,
                reason            TEXT,
                generated_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS applications (
                job_id                TEXT PRIMARY KEY,
                eligibility_status    INTEGER DEFAULT 0,
                eligibility_data      TEXT,
                resume_status         INTEGER DEFAULT 0,
                resume_data           TEXT,
                referral_status       INTEGER DEFAULT 0,
                referral_data         TEXT,
                cover_letter_status   INTEGER DEFAULT 0,
                cover_letter_data     TEXT,
                followup_status       INTEGER DEFAULT 0,
                followup_data         TEXT,
                created_at            TEXT NOT NULL,
                updated_at            TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_company   ON jobs(company);
            CREATE INDEX IF NOT EXISTS idx_jobs_score     ON jobs(score);
            CREATE INDEX IF NOT EXISTS idx_jobs_date      ON jobs(date_scraped);
            CREATE INDEX IF NOT EXISTS idx_jobs_is_scored ON jobs(is_scored);
            CREATE INDEX IF NOT EXISTS idx_jobs_site      ON jobs(site);
            CREATE INDEX IF NOT EXISTS idx_jobs_ghost     ON jobs(ghost_score);
            CREATE INDEX IF NOT EXISTS idx_jobs_is_ref    ON jobs(is_referral);
            CREATE INDEX IF NOT EXISTS idx_jobs_date_post ON jobs(date_posted);
            CREATE INDEX IF NOT EXISTS idx_job_actions_act ON job_actions(action);
            CREATE INDEX IF NOT EXISTS idx_job_actions_at  ON job_actions(acted_at);
        """)

        # Safe migrations — add new columns without touching existing data
        _safe_add_column(conn, "jobs", "is_referral",    "INTEGER", 0)
        _safe_add_column(conn, "jobs", "ghost_score",    "INTEGER", 0)
        _safe_add_column(conn, "jobs", "source_type",    "TEXT",    "'general'")
        _safe_add_column(conn, "jobs", "posted_days_ago","INTEGER", "NULL")
        _safe_add_column(conn, "jobs", "tab",            "TEXT",    "'general'")
        _safe_add_column(conn, "jobs", "score_label",    "TEXT",    "NULL")
        _safe_add_column(conn, "jobs", "search_keyword", "TEXT",    "NULL")

        # Safe migrations for scrape_logs
        _safe_add_column(conn, "scrape_logs", "total_jobs",     "INTEGER", "0")
        _safe_add_column(conn, "scrape_logs", "source_stats",   "TEXT",    "'{}'")
        _safe_add_column(conn, "scrape_logs", "keyword_stats",  "TEXT",    "'{}'")
        _safe_add_column(conn, "scrape_logs", "location_stats", "TEXT",    "'{}'")
        _safe_add_column(conn, "scrape_logs", "errors",         "INTEGER", "0")

        # Seed referral companies
        for company in REFERRAL_COMPANIES:
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO referral_companies (company_name) VALUES (?)",
                    (company,)
                )
            except Exception:
                pass

    logger.info("Database initialised at %s", DB_PATH)
    backfill_referral_tags()


def backfill_referral_tags():
    """Tag all existing jobs from referral companies with is_referral=1.
    Safe to run multiple times — only updates rows that need it."""
    sql = """
        UPDATE jobs SET is_referral = 1, tab = 'referral'
        WHERE is_referral = 0 AND (
            LOWER(company) LIKE '%accenture%'
            OR LOWER(company) LIKE '%jpmorgan%'
            OR LOWER(company) LIKE '%jp morgan%'
            OR LOWER(company) LIKE '%adobe%'
            OR LOWER(company) LIKE '%amazon%'
            OR LOWER(company) LIKE '%google%'
            OR LOWER(company) LIKE '%paypal%'
            OR LOWER(company) LIKE '%confluent%'
            OR LOWER(company) LIKE '%qualcomm%'
            OR LOWER(company) LIKE '%revolut%'
            OR LOWER(company) LIKE '%pwc%'
            OR LOWER(company) LIKE '%pricewaterhousecoopers%'
            OR LOWER(company) LIKE '%deloitte%'
            OR (LOWER(company) = 'ey' OR LOWER(company) LIKE '% ey %' OR LOWER(company) LIKE 'ey %' OR LOWER(company) LIKE '% ey')
            OR LOWER(company) LIKE '%kpmg%'
            OR LOWER(company) LIKE '%phonepe%'
            OR LOWER(company) LIKE '%hul%'
            OR LOWER(company) LIKE '%hindustan unilever%'
            OR LOWER(company) LIKE '%nestle%'
            OR LOWER(company) LIKE '%itc%'
            OR LOWER(company) LIKE '%mondelez%'
            OR LOWER(company) LIKE '%pepsico%'
            OR LOWER(company) LIKE '%pepsi%'
            OR LOWER(company) LIKE '%coca-cola%'
            OR LOWER(company) LIKE '%cocacola%'
            OR LOWER(company) LIKE '%marico%'
            OR LOWER(company) LIKE '%godrej%'
            OR LOWER(company) LIKE '%dabur%'
            OR LOWER(company) LIKE '%icici%'
            OR LOWER(company) LIKE '%axis bank%'
            OR LOWER(company) LIKE '%yes bank%'
            OR LOWER(company) LIKE '%tata consultancy%'
            OR (LOWER(company) = 'tcs' OR LOWER(company) LIKE 'tcs %' OR LOWER(company) LIKE '%(tcs)%')
            OR LOWER(company) LIKE '%infosys%'
            OR LOWER(company) LIKE '%cognizant%'
            OR LOWER(company) LIKE '%capgemini%'
        )
    """
    with get_connection() as conn:
        cur = conn.execute(sql)
        n = cur.rowcount
    if n > 0:
        logger.info("Backfilled %d existing jobs as referral", n)


# ── Write helpers ──────────────────────────────────────────────────────────────

def upsert_job(job: dict) -> bool:
    sql = """
        INSERT OR IGNORE INTO jobs (
            job_id, title, company, location, description,
            job_url, site, date_posted, date_scraped,
            min_amount, max_amount, currency, job_type,
            is_remote, search_keyword,
            is_referral, ghost_score, source_type, posted_days_ago, tab
        ) VALUES (
            :job_id, :title, :company, :location, :description,
            :job_url, :site, :date_posted, :date_scraped,
            :min_amount, :max_amount, :currency, :job_type,
            :is_remote, :search_keyword,
            :is_referral, :ghost_score, :source_type, :posted_days_ago, :tab
        )
    """
    with get_connection() as conn:
        cur = conn.execute(sql, job)
        return cur.rowcount > 0


def upsert_jobs_batch(jobs: list[dict]) -> int:
    if not jobs:
        return 0
    sql = """
        INSERT OR IGNORE INTO jobs (
            job_id, title, company, location, description,
            job_url, site, date_posted, date_scraped,
            min_amount, max_amount, currency, job_type,
            is_remote, search_keyword,
            is_referral, ghost_score, source_type, posted_days_ago, tab
        ) VALUES (
            :job_id, :title, :company, :location, :description,
            :job_url, :site, :date_posted, :date_scraped,
            :min_amount, :max_amount, :currency, :job_type,
            :is_remote, :search_keyword,
            :is_referral, :ghost_score, :source_type, :posted_days_ago, :tab
        )
    """
    with get_connection() as conn:
        cur = conn.executemany(sql, jobs)
        return cur.rowcount


def update_job_score(job_id: str, score: float, breakdown: dict, reason: str, label: str = ""):
    sql = """
        UPDATE jobs
        SET score = ?, score_breakdown = ?, score_reason = ?,
            score_label = ?, is_scored = 1
        WHERE job_id = ?
    """
    with get_connection() as conn:
        conn.execute(sql, (score, json.dumps(breakdown), reason, label, job_id))


def save_job_action(job_id: str, action: str):
    """action: 'applied' | 'saved' | 'skip' | 'oa' | 'interview' | 'offer' | 'rejected'"""
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO job_actions (job_id, action, acted_at) VALUES (?, ?, ?)",
            (job_id, action, datetime.utcnow().isoformat())
        )


def save_job_feedback(job_id: str, feedback: str):
    """feedback: 'excellent' | 'good' | 'poor' | 'never_show'"""
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO job_feedback (job_id, feedback, given_at) VALUES (?, ?, ?)",
            (job_id, feedback, datetime.utcnow().isoformat())
        )


def update_referral_company_stats(company_name: str, jobs_found: int):
    with get_connection() as conn:
        conn.execute(
            """UPDATE referral_companies
               SET jobs_found = jobs_found + ?, last_scraped = ?
               WHERE company_name = ?""",
            (jobs_found, datetime.utcnow().isoformat(), company_name)
        )


# ── Read helpers ───────────────────────────────────────────────────────────────

def get_unscored_jobs(limit: int = 50) -> list:
    """Returns referral jobs first, then general."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE is_scored = 0 ORDER BY is_referral DESC LIMIT ?",
            (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_score_progress() -> dict:
    with get_connection() as conn:
        total   = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        scored  = conn.execute("SELECT COUNT(*) FROM jobs WHERE is_scored=1").fetchone()[0]
        current = conn.execute(
            "SELECT title, company FROM jobs WHERE is_scored=0 ORDER BY is_referral DESC LIMIT 1"
        ).fetchone()
    remaining = total - scored
    pct = round((scored / total * 100) if total else 0, 1)
    return {
        "total": total,
        "scored": scored,
        "remaining": remaining,
        "percent": pct,
        "current_job": f"{current['title']} at {current['company']}" if current else "Done"
    }


def get_jobs(
    tab: str = "general",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    keywords: Optional[List[str]] = None,
    locations: Optional[List[str]] = None,
    sources: Optional[List[str]] = None,
    min_score: Optional[float] = None,
    experience: Optional[str] = None,
    salary_disclosed: bool = False,
    min_salary: Optional[float] = None,
    is_remote: Optional[bool] = None,
    sort_by: str = "latest",
    limit: int = 100,
    offset: int = 0,
    max_ghost_score: Optional[int] = None,
    hide_no_desc: bool = False,
    fresher_mode: bool = False,
    exp_level: Optional[str] = None,
    lite: bool = False,
    interview_chance: bool = False,
) -> dict:
    conditions = []
    params = []

    # Tab filter
    if tab == "applied":
        conditions.append("job_id IN (SELECT job_id FROM job_actions WHERE action != 'skip')")
    elif tab == "followups":
        conditions.append("""job_id IN (
            SELECT job_id FROM job_actions 
            WHERE 
              (action = 'applied' AND acted_at <= datetime('now', '-5 days')) OR 
              (action IN ('interview', 'hr_round', 'final_round') AND acted_at <= datetime('now', '-7 days')) OR 
              (action = 'oa' AND acted_at <= datetime('now', '-3 days'))
        )""")
    elif tab == "ready":
        conditions.append("job_id NOT IN (SELECT job_id FROM job_actions)")
        conditions.append("score >= 70")
    elif tab == "referral":
        conditions.append("is_referral = 1")
        conditions.append("job_id NOT IN (SELECT job_id FROM job_actions WHERE action='skip')")
    else:
        conditions.append("is_referral = 0")
        conditions.append("job_id NOT IN (SELECT job_id FROM job_actions WHERE action='skip')")

    if date_from:
        conditions.append("date_posted >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("date_posted <= ?")
        params.append(date_to)

    if keywords:
        kw_conds = []
        for kw in keywords:
            kw_conds.append("(LOWER(title) LIKE ? OR LOWER(search_keyword) = ?)")
            params.extend([f"%{kw.lower()}%", kw.lower()])
        conditions.append("(" + " OR ".join(kw_conds) + ")")

    if locations:
        loc_conds = ["LOWER(location) LIKE ?" for _ in locations]
        conditions.append("(" + " OR ".join(loc_conds) + ")")
        params.extend([f"%{l.lower()}%" for l in locations])

    if sources:
        placeholders = ",".join(["?"] * len(sources))
        conditions.append(f"LOWER(site) IN ({placeholders})")
        params.extend([s.lower() for s in sources])

    if min_score is not None and float(min_score) > 0:
        conditions.append("score >= ?")
        params.append(float(min_score))

    if salary_disclosed:
        conditions.append("(min_amount IS NOT NULL OR max_amount IS NOT NULL)")

    if min_salary is not None:
        conditions.append("(max_amount >= ? OR min_amount >= ?)")
        params.extend([min_salary, min_salary])

    if is_remote is not None:
        conditions.append("is_remote = ?")
        params.append(1 if is_remote else 0)

    if experience:
        exp_lower = experience.lower()
        if exp_lower == "fresher":
            conditions.append("(LOWER(title) LIKE '%fresher%' OR LOWER(description) LIKE '%entry level%' OR LOWER(description) LIKE '%0-1%')")
        elif exp_lower == "junior":
            conditions.append("LOWER(description) LIKE '%1-3%'")
        elif exp_lower == "mid":
            conditions.append("LOWER(description) LIKE '%3-5%'")
        elif exp_lower == "senior":
            conditions.append("LOWER(description) LIKE '%5+%'")

    if max_ghost_score is not None:
        conditions.append("ghost_score <= ?")
        params.append(max_ghost_score)

    if hide_no_desc:
        conditions.append("(description IS NOT NULL AND description != '' AND description != 'No description.')")

    # exp_level: 3-tier experience filter
    # Common senior title blocks apply to ALL levels
    _senior_titles = ["senior", "lead ", "principal", "staff ", "manager",
                      "director", "head of", " vp ", "vice president",
                      "architect", "lead engineer", "tech lead", "devops lead",
                      "solutions architect", "engineering manager", "team lead"]

    if exp_level == 'fresher':
        # 0 years — only pure fresher/graduate/intern roles
        for term in _senior_titles:
            conditions.append(f"LOWER(title) NOT LIKE '%{term}%'")
        # Block anything requiring even 1+ year
        for pat in [
            "1+ year", "1+ yr", "2+ years", "3+ years", "4+ years", "5+ years",
            "6+ years", "7+ years", "8+ years", "9+ years", "10+ years",
            "1+ yrs", "2+ yrs", "3+ yrs", "4+ yrs", "5+ yrs",
            "1-2 years", "2-4 years", "3-5 years", "4-6 years", "5-7 years",
            "1-2 yrs", "2-4 yrs", "3-5 yrs",
            "minimum 1", "minimum 2", "minimum 3", "minimum 5",
            "at least 1", "at least 2", "at least 3",
            "1 to 3 years", "2 to 4 years", "3 to 5 years",
            "senior leadership", "managerial experience",
        ]:
            conditions.append(f"LOWER(description) NOT LIKE '%{pat}%'")

    elif exp_level == 'entry':
        # 0–1 year — entry level, associate, graduate roles
        for term in _senior_titles:
            conditions.append(f"LOWER(title) NOT LIKE '%{term}%'")
        for pat in [
            "2+ years", "3+ years", "4+ years", "5+ years", "6+ years", "7+ years",
            "8+ years", "9+ years", "10+ years",
            "2+ yrs", "3+ yrs", "4+ yrs", "5+ yrs",
            "2-4 years", "3-5 years", "4-6 years", "5-7 years",
            "2-4 yrs", "3-5 yrs",
            "minimum 2", "minimum 3", "minimum 5",
            "at least 2", "at least 3", "at least 5",
            "2 to 4 years", "3 to 5 years",
            "senior leadership", "managerial experience",
        ]:
            conditions.append(f"LOWER(description) NOT LIKE '%{pat}%'")

    elif exp_level == 'junior':
        # 1–2 years — junior, associate, some mid-level entry
        for term in _senior_titles:
            conditions.append(f"LOWER(title) NOT LIKE '%{term}%'")
        for pat in [
            "3+ years", "4+ years", "5+ years", "6+ years", "7+ years",
            "8+ years", "9+ years", "10+ years",
            "3+ yrs", "4+ yrs", "5+ yrs",
            "3-5 years", "4-6 years", "5-7 years", "7-10 years",
            "3-5 yrs", "4-6 yrs",
            "minimum 3", "minimum 5",
            "at least 3", "at least 5",
            "3 to 5 years",
            "senior leadership", "managerial experience",
        ]:
            conditions.append(f"LOWER(description) NOT LIKE '%{pat}%'")

    elif fresher_mode:
        # Legacy fallback: same as 'entry'
        for term in _senior_titles:
            conditions.append(f"LOWER(title) NOT LIKE '%{term}%'")
        for pat in [
            "2+ years", "3+ years", "4+ years", "5+ years", "6+ years", "7+ years",
            "8+ years", "9+ years", "10+ years", "12+ years", "15+ years",
            "2+ yrs", "3+ yrs", "4+ yrs", "5+ yrs", "6+ yrs", "7+ yrs", "8+ yrs",
            "2-4 years", "3-5 years", "4-6 years", "5-7 years", "7-10 years",
            "minimum 2", "minimum 3", "minimum 5",
            "at least 2", "at least 3", "at least 5",
            "senior leadership", "managerial experience",
        ]:
            conditions.append(f"LOWER(description) NOT LIKE '%{pat}%'")


    where_clause = " AND ".join(conditions) if conditions else "1=1"

    # Sorting
    if sort_by == 'score':
        # Opportunity Score Formula
        order_sql = """
        ORDER BY (
            COALESCE(score, 0)
            + CASE WHEN COALESCE(posted_days_ago, 0) = 0 THEN 5 
                   WHEN COALESCE(posted_days_ago, 0) > 7 THEN - (COALESCE(posted_days_ago, 0) - 7)
                   ELSE 0 END
            + CASE WHEN is_referral = 1 THEN 40 ELSE 0 END
            - CASE WHEN COALESCE(ghost_score, 50) > 40 THEN (COALESCE(ghost_score, 50) - 40) * 0.5 ELSE 0 END
        """
        
        if interview_chance:
            # Penalize highly competitive / prestige companies (Tier C)
            order_sql += """
            - CASE WHEN LOWER(company) LIKE '%tcs%' OR LOWER(company) LIKE '%infosys%' OR LOWER(company) LIKE '%accenture%' 
                        OR LOWER(company) LIKE '%google%' OR LOWER(company) LIKE '%microsoft%' OR LOWER(company) LIKE '%amazon%' 
                        OR LOWER(company) LIKE '%meta%' OR LOWER(company) LIKE '%apple%' OR LOWER(company) LIKE '%netflix%'
                        OR LOWER(company) LIKE '%ibm%' OR LOWER(company) LIKE '%cognizant%' OR LOWER(company) LIKE '%wipro%'
                        OR LOWER(company) LIKE '%capgemini%' OR LOWER(company) LIKE '%deloitte%' OR LOWER(company) LIKE '%pwc%'
                        OR LOWER(company) LIKE '%kpmg%' OR LOWER(company) LIKE '%ey%'
                   THEN 25 ELSE 0 END
            """
            # Boost score if company is labeled by the AI as Tier S/A, or if it has keywords implying startup
            order_sql += """
            + CASE WHEN score_label LIKE '%Tier S%' THEN 15 
                   WHEN score_label LIKE '%Tier A%' THEN 5
                   WHEN LOWER(company) LIKE '%ai%' OR LOWER(company) LIKE '%labs%' OR LOWER(company) LIKE '%tech%' THEN 5
                   ELSE 0 END
            """
            
        order_clause = order_sql + ") DESC, date_scraped DESC"
    elif sort_by == 'ghost':
        order_clause = "ORDER BY ghost_score ASC, score DESC"
    elif sort_by == 'best_match':
        order_clause = "ORDER BY score DESC, ghost_score ASC"
    elif sort_by == 'company':
        order_clause = "ORDER BY company ASC"
    else:
        order_clause = "ORDER BY date_scraped DESC"

    count_sql = f"SELECT COUNT(*) FROM jobs WHERE {where_clause}"
    
    if lite:
        data_sql = f"SELECT job_id, title, company, location, site, date_posted, job_url, SUBSTR(description, 1, 250) AS description, date_scraped, min_amount, max_amount, currency, job_type, is_remote, score, score_reason, is_scored, is_referral, ghost_score, posted_days_ago FROM jobs WHERE {where_clause} {order_clause} LIMIT ? OFFSET ?"
    else:
        data_sql = f"SELECT * FROM jobs WHERE {where_clause} {order_clause} LIMIT ? OFFSET ?"

    with get_connection() as conn:
        total = conn.execute(count_sql, params).fetchone()[0]
        rows  = conn.execute(data_sql, params + [limit, offset]).fetchall()
        # Attach action status
        actions_map = {
            r["job_id"]: r["action"]
            for r in conn.execute("SELECT job_id, action FROM job_actions").fetchall()
        }

    jobs = []
    for r in rows:
        d = dict(r)
        d["user_action"] = actions_map.get(d["job_id"], None)
        
        # Calculate Python-side Opportunity Score for UI
        ai = d.get("score") or 0
        days = d.get("posted_days_ago") or 0
        is_ref = bool(d.get("is_referral"))
        ghost = d.get("ghost_score") or 50
        
        opp = ai
        if days == 0: opp += 5
        elif days > 7: opp -= (days - 7)
        if is_ref: opp += 40
        if ghost > 40: opp -= (ghost - 40) * 0.5
        
        if interview_chance:
            cmp_lower = (d.get("company") or "").lower()
            tier_c = ["tcs", "infosys", "accenture", "google", "microsoft", "amazon", "meta", "apple", "netflix", "ibm", "cognizant", "wipro", "capgemini", "deloitte", "pwc", "kpmg", "ey"]
            if any(t in cmp_lower for t in tier_c):
                opp -= 25
            else:
                lbl = d.get("score_label") or ""
                if "Tier S" in lbl: opp += 15
                elif "Tier A" in lbl: opp += 5
                elif any(t in cmp_lower for t in ["ai", "labs", "tech"]): opp += 5
        
        d["opportunity_score"] = max(0, min(100, opp))
        jobs.append(d)

    return {"jobs": jobs, "total": total}


def get_job_stats() -> dict:
    with get_connection() as conn:
        total    = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        referral = conn.execute("SELECT COUNT(*) FROM jobs WHERE is_referral=1").fetchone()[0]
        scored   = conn.execute("SELECT COUNT(*) FROM jobs WHERE is_scored=1").fetchone()[0]
        last_24h = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE date_scraped >= ?",
            ((datetime.utcnow() - timedelta(hours=24)).isoformat(),)
        ).fetchone()[0]
        applied  = conn.execute("SELECT COUNT(*) FROM job_actions WHERE action='applied'").fetchone()[0]
        last_log = conn.execute("SELECT * FROM scrape_logs ORDER BY id DESC LIMIT 1").fetchone()

    return {
        "total_jobs":   total,
        "referral_jobs": referral,
        "general_jobs": total - referral,
        "scored_jobs":  scored,
        "last_24h":     last_24h,
        "applied":      applied,
        "last_scrape":  last_log["run_at"] if last_log else None,
    }


def get_referral_stats() -> list:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM referral_companies ORDER BY jobs_found DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_ghost_stats() -> dict:
    with get_connection() as conn:
        real  = conn.execute("SELECT COUNT(*) FROM jobs WHERE ghost_score <= 20").fetchone()[0]
        prob  = conn.execute("SELECT COUNT(*) FROM jobs WHERE ghost_score BETWEEN 21 AND 40").fetchone()[0]
        caut  = conn.execute("SELECT COUNT(*) FROM jobs WHERE ghost_score BETWEEN 41 AND 60").fetchone()[0]
        lghost = conn.execute("SELECT COUNT(*) FROM jobs WHERE ghost_score BETWEEN 61 AND 80").fetchone()[0]
        ghost = conn.execute("SELECT COUNT(*) FROM jobs WHERE ghost_score > 80").fetchone()[0]
    return {
        "likely_real": real, "probably_real": prob,
        "caution": caut, "likely_ghost": lghost, "ghost": ghost
    }


def get_morning_brief() -> dict:
    """Aggregates all stats for the Priority 0.1 Morning Brief."""
    with get_connection() as conn:
        # Get new jobs today
        new_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE date_scraped >= ?", 
            ((datetime.utcnow() - timedelta(hours=24)).isoformat(),)
        ).fetchone()[0]
        
        # Scanned total
        total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        
        # Ready to apply & referrals
        ready_count = conn.execute("SELECT COUNT(*) FROM jobs WHERE score >= 80 AND job_id NOT IN (SELECT job_id FROM job_actions)").fetchone()[0]
        
        # Referral specific stats
        refs_available = conn.execute("SELECT COUNT(*) FROM jobs WHERE is_referral = 1 AND job_id NOT IN (SELECT job_id FROM job_actions)").fetchone()[0]
        refs_tailor = conn.execute("SELECT COUNT(*) FROM jobs WHERE is_referral = 1 AND score >= 75 AND job_id NOT IN (SELECT job_id FROM job_actions)").fetchone()[0]
        refs_requests = refs_tailor # Every highly matched job needs a referral request
        refs_applied = conn.execute("SELECT COUNT(*) FROM jobs WHERE is_referral = 1 AND job_id IN (SELECT job_id FROM job_actions WHERE action='applied')").fetchone()[0]
        
        # Expiring today (proxy: 28+ days old)
        expiring = conn.execute("SELECT COUNT(*) FROM jobs WHERE posted_days_ago >= 28 AND job_id NOT IN (SELECT job_id FROM job_actions)").fetchone()[0]
        
        # Highest Priority Job
        top_job = conn.execute("SELECT company, title FROM jobs WHERE job_id NOT IN (SELECT job_id FROM job_actions) ORDER BY score DESC LIMIT 1").fetchone()
        
        # Highest Salary
        high_salary = conn.execute("SELECT company, max_amount FROM jobs WHERE max_amount IS NOT NULL AND max_amount > 0 AND job_id NOT IN (SELECT job_id FROM job_actions) ORDER BY max_amount DESC LIMIT 1").fetchone()
        
        # Follow-ups needed
        followups = conn.execute("""
            SELECT COUNT(*) FROM job_actions 
            WHERE 
              (action = 'applied' AND acted_at <= datetime('now', '-5 days')) OR 
              (action IN ('interview', 'hr_round', 'final_round') AND acted_at <= datetime('now', '-7 days')) OR 
              (action = 'oa' AND acted_at <= datetime('now', '-3 days'))
        """).fetchone()[0]
        
    return {
        "new_jobs": new_jobs,
        "scanned": total,
        "ready": ready_count,
        "refs_available": refs_available,
        "refs_tailor": refs_tailor,
        "refs_requests": refs_requests,
        "refs_applied": refs_applied,
        "expiring": expiring,
        "followups": followups,
        "top_company": top_job["company"] if top_job else "None",
        "top_salary_company": high_salary["company"] if high_salary else "None",
        "top_salary": high_salary["max_amount"] if high_salary else 0,
        "estimated_time": "45 mins" if ready_count >= 15 else f"{ready_count * 3} mins"
    }


def get_needs_followup_jobs() -> list:
    """Returns jobs that require follow-up based on P0.5 rules."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT j.*, a.action as current_status, a.acted_at as status_date
            FROM jobs j
            JOIN job_actions a ON j.job_id = a.job_id
            WHERE 
              (a.action = 'applied' AND a.acted_at <= datetime('now', '-5 days')) OR 
              (a.action IN ('interview', 'hr_round', 'final_round') AND a.acted_at <= datetime('now', '-7 days')) OR 
              (a.action = 'oa' AND a.acted_at <= datetime('now', '-3 days'))
            ORDER BY a.acted_at ASC
        """).fetchall()
        
    res = []
    for r in rows:
        d = dict(r)
        d["user_action"] = r["current_status"]
        res.append(d)
    return res


def save_scrape_log(total_jobs: int, source_stats: dict, keyword_stats: dict, location_stats: dict, errors: int):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO scrape_logs (run_at, total_jobs, source_stats, keyword_stats, location_stats, errors) VALUES (?,?,?,?,?,?)",
            (datetime.utcnow().isoformat(), total_jobs,
             json.dumps(source_stats), json.dumps(keyword_stats),
             json.dumps(location_stats), errors)
        )


def get_scrape_stats() -> dict:
    with get_connection() as conn:
        log = conn.execute("SELECT * FROM scrape_logs ORDER BY id DESC LIMIT 1").fetchone()
        if not log:
            return {"source": {}, "keyword": {}, "location": {}, "total": 0}
    return {
        "source":   json.loads(log["source_stats"]),
        "keyword":  json.loads(log["keyword_stats"]),
        "location": json.loads(log["location_stats"]),
        "total":    log["total_jobs"],
        "run_at":   log["run_at"]
    }


def save_filter_preset(name: str, filters: dict):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO filter_presets (name, filters, created_at) VALUES (?,?,?)",
            (name, json.dumps(filters), datetime.utcnow().isoformat())
        )


def get_filter_presets() -> list:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM filter_presets ORDER BY name ASC").fetchall()
    return [{"id": r["id"], "name": r["name"], "filters": json.loads(r["filters"])} for r in rows]


def get_user_preferences() -> dict:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM user_preferences").fetchall()
    return {r["key"]: r["value"] for r in rows}


def update_user_preference(key: str, value: str):
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO user_preferences (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, datetime.utcnow().isoformat())
        )

def reset_database():
    """
    ONE-TIME maintenance function:
    - Archive jobs (moves them to a backup table) or deletes them
    - Deletes cached AI scores
    - Deletes recommendation cache (daily_recommendations)
    - Deletes Morning Brief cache
    - Deletes Top15 cache
    - Resets scoring progress (via jobs wipe)
    - Resets background queues (handled by clearing jobs)
    - Keeps user preferences
    - Keeps job actions (applied/saved history)
    """
    import shutil
    from datetime import datetime
    
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    with get_connection() as conn:
        # Create archive table
        conn.executescript(f"""
            CREATE TABLE IF NOT EXISTS jobs_archive_{ts} AS SELECT * FROM jobs;
            
            -- Delete all jobs
            DELETE FROM jobs;
            
            -- Delete daily recommendations (Top 15 / Morning Brief cache)
            DELETE FROM daily_recommendations;
            
            -- Clear scrape logs as they reflect old data
            DELETE FROM scrape_logs;
            
            -- We do NOT delete from user_preferences or job_actions
        """)
        logger.info("Database reset completed. All jobs and caches archived and wiped.")


def get_application(job_id: str) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM applications WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            # Initialize empty application state
            now = datetime.utcnow().isoformat()
            conn.execute(
                "INSERT INTO applications (job_id, created_at, updated_at) VALUES (?, ?, ?)",
                (job_id, now, now)
            )
            row = conn.execute("SELECT * FROM applications WHERE job_id = ?", (job_id,)).fetchone()
    return dict(row)


def update_application_step(job_id: str, step_col: str, status: int, data: dict = None):
    """
    step_col should be one of: 'eligibility', 'resume', 'referral', 'cover_letter', 'followup'
    status: 0 (Not Started), 1 (In Progress), 2 (Completed)
    data: Optional dict to save as JSON string
    """
    valid_cols = ["eligibility", "resume", "referral", "cover_letter", "followup"]
    if step_col not in valid_cols:
        raise ValueError(f"Invalid step_col: {step_col}")
        
    status_col = f"{step_col}_status"
    data_col = f"{step_col}_data"
    now = datetime.utcnow().isoformat()
    
    with get_connection() as conn:
        if data is not None:
            conn.execute(f"""
                UPDATE applications 
                SET {status_col} = ?, {data_col} = ?, updated_at = ?
                WHERE job_id = ?
            """, (status, json.dumps(data), now, job_id))
        else:
            conn.execute(f"""
                UPDATE applications 
                SET {status_col} = ?, updated_at = ?
                WHERE job_id = ?
            """, (status, now, job_id))
