"""
scraper.py — Dual-mode parallel scraping:
  1. REFERRAL  — 31 target companies × 8 keywords
  2. GENERAL   — 15 keywords × 9 locations
  + US internship keywords for global remote roles

Ghost-job scoring, junk filtering, deduplication all included.
"""

import hashlib
import re
import logging
import time
import uuid
import random
import threading
from datetime import datetime
from typing import Optional
import concurrent.futures

import pandas as pd
from jobspy import scrape_jobs

from database import upsert_job, upsert_jobs_batch, save_scrape_log, update_referral_company_stats

logger = logging.getLogger(__name__)

scrape_progress = {
    "status": "idle",
    "total_combos": 0,
    "completed_combos": 0,
    "current_task": ""
}

# ── Company list ───────────────────────────────────────────────────────────────

REFERRAL_COMPANIES = [
    # Tier S
    "OpenAI", "Anthropic", "Google", "Microsoft", "Amazon", "Adobe", "NVIDIA", "Meta",
    "Apple", "Databricks", "Snowflake", "Scale AI", "Perplexity", "Cursor", "Cognition",
    "Replit", "Cloudflare", "Palantir", "Tesla", "DeepMind",
    # Tier A
    "Accenture", "Deloitte", "PwC", "EY", "KPMG", "JPMorgan", "PhonePe", "PayPal",
    "Qualcomm", "Confluent", "Atlassian", "Salesforce", "Oracle", "ServiceNow",
    # FMCG/Banks
    "HUL", "P&G", "Nestle", "ITC", "Mondelez", "PepsiCo", "Coca-Cola", "Marico",
    "Godrej", "Dabur", "ICICI Bank", "Axis Bank", "Yes Bank", "TCS", "Infosys", "Cognizant", "Capgemini"
]

REFERRAL_KEYWORDS_TPL = [
    "{company} AI intern",
    "{company} junior AI engineer",
    "{company} entry level data scientist",
    "{company} associate data analyst",
    "{company} fresher AI",
    "{company} graduate program AI",
]

# ── Startup keywords ─────────────────────────────────────────────────────────────
STARTUP_KEYWORDS = [
    "AI startup junior engineer",
    "YC company software engineer entry",
    "Series A machine learning engineer",
    "Seed startup generative AI",
    "fast growing SaaS fresher"
]
STARTUP_LOCATIONS = ["India", "Remote"]

# ── General keywords + locations ───────────────────────────────────────────────
# EXTREME SIMPLIFICATION: Only ultra-high signal fresher/entry/intern keywords.
GENERAL_KEYWORDS = [
    "entry level AI engineer",
    "junior AI engineer",
    "generative AI intern",
    "data science intern",
    "fresher hiring data science",
    "AI graduate program 2026",
]

# Fewer, higher-yield locations
GENERAL_LOCATIONS = [
    "India", "Bangalore", "Remote"
]

SITES = ["linkedin", "google"]  # Removed indeed (high senior noise)

RESULTS_PER_COMBO = 5    # Reduced for speed
MAX_WORKERS       = 2    # Reduced to prevent rate-limiting
DELAY_BETWEEN     = 1.0  # Slightly faster delay

_scrape_lock = threading.Lock()

# ── Junk / quality filtering ───────────────────────────────────────────────────

# A job title MUST contain at least one of these to be saved (case-insensitive)
REQUIRED_AI_TERMS = [
    "ai", "ml", "machine learning", "llm", "generative", "genai",
    "nlp", "data science", "data scientist", "automation", "agentic",
    "langchain", "deep learning", "computer vision", "mlops", "prompt",
    "rag", "analytics", "artificial intelligence", "data analyst",
    "power bi", "n8n", "zapier", "make.com", "workflow", "graduate",
    "associate", "fresher"
]

# Titles containing these are always skipped
JUNK_TITLE_TERMS = [
    "recording engineer", "mixing engineer", "audio engineer",
    "graphic designer", "flutter developer", "creative designer",
    "sap ", "abap", "middleware", "mq engineer",
    "customer contact", "voice process",
    "tax consultant", "legal counsel", "chartered accountant",
    "hr ", "human resources", "recruiter", "talent acquisition",
    "sales", "business development", "account executive",
    "finance ", "accounting", "financial analyst",
    "hardware engineer", "embedded", "firmware",
    "mechanical engineer", "civil engineer", "electrical engineer",
    "content writer", "seo specialist", "social media",
    "rpa developer",  # filtered unless contains ai/genai (handled below)
    "devops engineer",  # filtered unless contains ai/ml
    "frontend developer", "backend developer",  # filtered unless contains ai
]

# Seniority title keywords — hard reject on title match (using word boundaries to catch start-of-string and hyphens)
_SENIOR_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|manager|director|vp|vice president|head of|architect|distinguished)\b",
    re.IGNORECASE
)

# Seniority/experience in description — hard reject
SENIOR_TERMS = [
    "adobe experience manager", "aem specialist", "sap consultant",
    "senior leadership", "managerial experience", "extensive enterprise experience",
    "required industry experience 7", "required industry experience 8",
    "required industry experience 9", "required industry experience 10",
]

# Regex patterns for experience requirements — compiled once at import time
_EXP_REJECT_RE = re.compile(
    r"("
    r"\b1\+\s*years?\b"                  # 1+ year / 1+ years  ← NEW
    r"|\b1\+\s*yrs?\b"                    # 1+ yrs               ← NEW
    r"|\b[2-9]\d*\+\s*years?\b"          # 2+ years … 99+ years
    r"|\b[2-9]\d*\+\s*yrs?\b"
    r"|\b1[0-9]\+\s*years?\b"            # 10+ … 19+ years
    r"|\b1[0-9]\+\s*yrs?\b"
    r"|\b[2-9]-\d+\s*years?\b"           # 2-4 years, 3-5 years
    r"|\b[2-9]-\d+\s*yrs?\b"
    r"|\b1\d-\d+\s*years?\b"             # 10-15 years
    r"|\b[2-9]\s+to\s+\d+\s*years?\b"   # 2 to 4 years
    r"|minimum\s+[1-9]\s*years?"
    r"|minimum\s+1[0-9]\s*years?"
    r"|at\s+least\s+[1-9]\s*years?"
    r"|at\s+least\s+1[0-9]\s*years?"
    r"|minimum\s+[1-9]\s*yrs?"
    r"|at\s+least\s+[1-9]\s*yrs?"
    r"|prior\s+industry\s+experience\s+required"
    r"|experienced\s+candidates?\s+only"
    r"|required\s+industry\s+experience\s+[1-9]"
    r")",
    re.IGNORECASE
)

# Regex patterns for education exclusions — compiled once at import time
_EDU_REJECT_RE = re.compile(
    r"("
    r"b\.?tech\s*(or|/)\s*b\.?e\.?\s+only"
    r"|b\.?e\.?\s*(or|/)\s*b\.?tech\s+only"
    r"|m\.?tech\s+(required|only)"
    r"|master[''s]*\s+degree\s+(is\s+)?required"
    r"|master[''s]*\s+(degree\s+)?only"
    r"|phd\s+(required|only)"
    r"|doctorate\s+required"
    r"|b\.sc\.?\s+not\s+(eligible|accepted)"
    r"|only\s+b\.?tech"
    r"|only\s+engineering\s+graduates"
    r")",
    re.IGNORECASE
)

AI_TERMS = [
    "python", "api", "sql", "cloud", "aws", "gcp", "azure",
    "langchain", "llm", "ml", "ai", "machine learning", "nlp",
    "data science", "deep learning", "automation",
]


def is_junk(title: str, description: str, location: str, keyword: str,
            is_referral: bool = False) -> tuple[bool, str]:
    t    = (title or "").lower()
    desc = (description or "").lower()

    # 1. Title MUST contain at least one AI-related term
    if not any(term in t for term in REQUIRED_AI_TERMS):
        return True, "Role: No AI term in title"

    # 2. Hard blacklist junk titles
    for term in JUNK_TITLE_TERMS:
        if term in t:
            # Exceptions: rpa/devops/frontend/backend with AI override
            if term in ["rpa developer", "devops engineer", "frontend developer", "backend developer"]:
                if any(x in t for x in ["ai", "genai", "ml", "machine learning"]):
                    pass  # keep it
                else:
                    return True, f"Role: Junk title '{term}'"
            else:
                return True, f"Role: Junk title '{term}'"

    # 3. Seniority keyword filter — title and description
    senior_match = _SENIOR_TITLE_RE.search(title) # Use raw title for accurate word boundaries
    if senior_match:
        return True, f"Title: Senior term '{senior_match.group()}'"
        
    for term in SENIOR_TERMS:
        if term in desc:
            return True, f"Experience: Senior desc term '{term}'"

    # 4. Regex experience filter — deterministic, no LLM involved
    # Check BOTH description AND title (e.g. "Data Scientist - 2+ years")
    exp_match = _EXP_REJECT_RE.search(desc) or _EXP_REJECT_RE.search(title)
    if exp_match:
        return True, f"Experience: Pattern '{exp_match.group()}'"

    # 5. Education exclusion filter
    edu_match = _EDU_REJECT_RE.search(desc)
    if edu_match:
        return True, f"Education: Pattern '{edu_match.group()}'"

    # 5. Internship location check
    if ("intern" in t or "internship" in t):
        loc = (location or "").lower()
        if not ("india" in loc or "remote" in loc or "worldwide" in loc):
            return True, "Role: Non-India/Remote internship"

    return False, "ok"


# ── Ghost score ────────────────────────────────────────────────────────────────

def calculate_ghost_score(job: dict, posted_days_ago: int) -> int:
    score = 0
    if posted_days_ago > 30:
        score += 40
    elif posted_days_ago > 14:
        score += 20

    has_salary = job.get("min_amount") or job.get("max_amount")
    if not has_salary:
        score += 20

    desc = (job.get("description") or "")
    if len(desc) < 200:
        score += 20

    desc_lower = desc.lower()
    if not any(t in desc_lower for t in AI_TERMS):
        score += 10

    title_words = (job.get("title") or "").lower().split()
    if len(title_words) <= 2:
        score += 10

    return min(score, 100)


def ghost_label(gs: int) -> str:
    if gs <= 20:  return "✅ Likely Real"
    if gs <= 40:  return "🔵 Probably Real"
    if gs <= 60:  return "⚠️ Caution"
    if gs <= 80:  return "🟠 Likely Ghost"
    return "👻 Ghost Job"


# ── Row conversion ─────────────────────────────────────────────────────────────

def _clean(val) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val).strip()


def _safe_float(val) -> Optional[float]:
    try:
        f = float(val)
        return None if pd.isna(f) else f
    except (TypeError, ValueError):
        return None


def _row_to_dict(row: pd.Series, keyword: str,
                 is_referral: bool = False, source_type: str = "general") -> dict:
    title   = _clean(row.get("title"))
    company = _clean(row.get("company"))
    url     = _clean(row.get("job_url"))
    job_id  = hashlib.sha256(f"{title}|{company}|{url}".lower().encode()).hexdigest()[:32]

    date_posted    = ""
    posted_days_ago = 999
    raw_date = row.get("date_posted")
    if raw_date is not None and not (isinstance(raw_date, float) and pd.isna(raw_date)):
        try:
            ts = pd.Timestamp(raw_date)
            date_posted = ts.isoformat()
            posted_days_ago = max(0, (datetime.utcnow() - ts.to_pydatetime().replace(tzinfo=None)).days)
        except Exception:
            date_posted = str(raw_date)

    ghost_score = calculate_ghost_score(
        {
            "min_amount":  _safe_float(row.get("min_amount")),
            "max_amount":  _safe_float(row.get("max_amount")),
            "description": _clean(row.get("description")),
            "title":       title,
        },
        posted_days_ago
    )

    return {
        "job_id":          job_id,
        "title":           title,
        "company":         company,
        "location":        _clean(row.get("location")),
        "description":     _clean(row.get("description")),
        "job_url":         url,
        "site":            _clean(row.get("site")),
        "date_posted":     date_posted,
        "date_scraped":    datetime.utcnow().isoformat(),
        "min_amount":      _safe_float(row.get("min_amount")),
        "max_amount":      _safe_float(row.get("max_amount")),
        "currency":        _clean(row.get("currency")),
        "job_type":        _clean(row.get("job_type")),
        "is_remote":       1 if str(row.get("is_remote", "")).lower() == "true" else 0,
        "search_keyword":  keyword,
        "is_referral":     1 if is_referral else 0,
        "ghost_score":     ghost_score,
        "source_type":     source_type,
        "posted_days_ago": posted_days_ago,
        "tab":             "referral" if is_referral else "general",
    }


# ── Core single scrape call ────────────────────────────────────────────────────

def _scrape_one(search_term: str, location: str = "India",
                is_referral: bool = False, source_type: str = "general",
                hours_old: int = 168) -> list:
    """One jobspy call. Returns list of cleaned job dicts."""
    with _scrape_lock:
        time.sleep(DELAY_BETWEEN + random.uniform(0.1, 0.9))

    logger.info("Scraping: '%s' @ %s", search_term, location)

    kwargs = {
        "site_name": SITES,
        "search_term": search_term,
        "location": location,
        "results_wanted": RESULTS_PER_COMBO,
        "hours_old": hours_old,
        "verbose": 0,
        "linkedin_fetch_description": True,  # CRITICAL: without this all descriptions are empty
    }

    try:
        df = scrape_jobs(**kwargs)
    except Exception as exc:
        logger.warning("Scrape failed '%s': %s", search_term, exc)
        return []

    if df is None or df.empty:
        return []

    valid = []
    rejected_reasons = []
    
    for _, row in df.iterrows():
        title    = _clean(row.get("title"))
        desc     = _clean(row.get("description"))
        location_val = _clean(row.get("location"))
        if title:
            is_j, reason = is_junk(title, desc, location_val, search_term, is_referral)
            if not is_j:
                valid.append(_row_to_dict(row, search_term, is_referral, source_type))
            else:
                rejected_reasons.append(reason)

    return valid, len(df), rejected_reasons


# ── Public scrape runners ──────────────────────────────────────────────────────

def run_referral_scrape(hours_old: int = 168) -> dict:
    """Scrape all 31 referral companies × 8 keywords in parallel."""
    combos = [
        (kw_tpl.format(company=c), c)
        for c in REFERRAL_COMPANIES
        for kw_tpl in REFERRAL_KEYWORDS_TPL
    ]

    all_jobs: dict = {}
    company_counts: dict = {c: 0 for c in REFERRAL_COMPANIES}
    errors = 0

    global scrape_progress
    scrape_progress["status"] = "running"
    scrape_progress["total_combos"] += len(combos)
    scrape_progress["current_task"] = "Scraping referral companies..."

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        future_map = {
            ex.submit(_scrape_one, term, "India", True, "referral", hours_old): (term, company)
            for term, company in combos
        }
        for future in concurrent.futures.as_completed(future_map):
            term, company = future_map[future]
            try:
                res = future.result()
                if not res: continue
                jobs, _, _ = res
                for j in jobs:
                    jid = j["job_id"]
                    if jid not in all_jobs:
                        all_jobs[jid] = j
                        company_counts[company] = company_counts.get(company, 0) + 1
            except Exception as exc:
                errors += 1
                logger.error("Referral scrape error [%s]: %s", term, exc)
            finally:
                scrape_progress["completed_combos"] += 1
                scrape_progress["current_task"] = f"Referral: {company}"

    new = upsert_jobs_batch(list(all_jobs.values()))

    for company, count in company_counts.items():
        if count:
            update_referral_company_stats(company, count)

    logger.info("Referral scrape: %d unique, %d new saved, %d errors", len(all_jobs), new, errors)
    return {"total": len(all_jobs), "new": new, "errors": errors}


def run_startup_scrape(hours_old: int = 168) -> dict:
    """Scrape startup AI roles."""
    combos = [(kw, loc) for kw in STARTUP_KEYWORDS for loc in STARTUP_LOCATIONS]
    
    all_jobs: dict = {}
    errors = 0
    total_scraped = 0

    global scrape_progress
    scrape_progress["status"] = "running"
    scrape_progress["total_combos"] += len(combos)
    scrape_progress["current_task"] = "Scraping startups..."

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        future_map = {
            ex.submit(_scrape_one, kw, loc, False, "startup", hours_old): (kw, loc)
            for kw, loc in combos
        }
        for future in concurrent.futures.as_completed(future_map):
            kw, loc = future_map[future]
            try:
                res = future.result()
                if not res: continue
                jobs, scraped_count, _ = res
                total_scraped += scraped_count
                for j in jobs:
                    jid = j["job_id"]
                    if jid not in all_jobs:
                        all_jobs[jid] = j
            except Exception as exc:
                errors += 1
                logger.error("Startup scrape error [%s @ %s]: %s", kw, loc, exc)
            finally:
                scrape_progress["completed_combos"] += 1
                scrape_progress["current_task"] = f"Startup: {kw} in {loc}"

    new = upsert_jobs_batch(list(all_jobs.values()))
    logger.info("Startup scrape: %d unique, %d new saved, %d errors", len(all_jobs), new, errors)
    return {"total": len(all_jobs), "new": new, "errors": errors}


def run_general_scrape(hours_old: int = 168) -> dict:
    """Scrape 15 general AI keywords × 9 locations in parallel."""
    combos = [(kw, loc) for kw in GENERAL_KEYWORDS for loc in GENERAL_LOCATIONS]
    
    all_jobs: dict = {}
    source_stats: dict  = {}
    keyword_stats: dict = {k: 0 for k in GENERAL_KEYWORDS}
    location_stats: dict = {l: 0 for l in GENERAL_LOCATIONS}
    
    total_scraped = 0
    rejected_reasons_tally = {}
    errors = 0

    global scrape_progress
    scrape_progress["status"] = "running"
    scrape_progress["total_combos"] += len(combos)
    scrape_progress["current_task"] = "Scraping general keywords..."

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        future_map = {
            ex.submit(_scrape_one, kw, loc, False, "general", hours_old): (kw, loc)
            for kw, loc in combos
        }
        for future in concurrent.futures.as_completed(future_map):
            if total_scraped >= 30:
                logger.info("Hard cap of 30 jobs reached. Stopping general scrape.")
                break
                
            kw, loc = future_map[future]
            try:
                res = future.result()
                if not res: continue
                jobs, scraped_count, rejections = res
                
                total_scraped += scraped_count
                for reason in rejections:
                    # Simplify reason category for tally
                    cat = reason.split(":")[0] if ":" in reason else "Other"
                    rejected_reasons_tally[cat] = rejected_reasons_tally.get(cat, 0) + 1
                    
                for j in jobs:
                    jid = j["job_id"]
                    if jid not in all_jobs:
                        all_jobs[jid] = j
                        site = (j.get("site") or "unknown").lower()
                        source_stats[site] = source_stats.get(site, 0) + 1
                        keyword_stats[kw]  = keyword_stats.get(kw, 0) + 1
                        location_stats[loc] = location_stats.get(loc, 0) + 1
            except Exception as exc:
                errors += 1
                logger.error("General scrape error [%s @ %s]: %s", kw, loc, exc)
            finally:
                scrape_progress["completed_combos"] += 1
                scrape_progress["current_task"] = f"General: {kw} in {loc}"

    new = upsert_jobs_batch(list(all_jobs.values()))
    save_scrape_log(len(all_jobs), source_stats, keyword_stats, location_stats, errors)

    print("\n" + "="*40)
    print("DEBUG SCRAPE REPORT")
    print("="*40)
    print(f"Scraped from source : {total_scraped}")
    print("Rejected by category:")
    for cat, count in sorted(rejected_reasons_tally.items(), key=lambda x: -x[1]):
        print(f"  {cat:15}: {count}")
    print(f"Stored in DB        : {new}")
    print("="*40 + "\n")

    logger.info("General scrape: %d unique, %d new saved, %d errors", len(all_jobs), new, errors)
    return {"total": len(all_jobs), "new": new, "errors": errors}


def run_full_scrape(hours_old: int = 168) -> dict:
    """Run referral -> startup -> general scrapes sequentially."""
    logger.info("=== Starting Full Sequential Scrape (hours_old=%d) ===", hours_old)

    results = {}
    
    # Reset progress counters
    global scrape_progress
    scrape_progress["status"] = "running"
    scrape_progress["total_combos"] = 0
    scrape_progress["completed_combos"] = 0
    
    # 1. Referrals First
    logger.info("--> Phase 1: Referrals")
    results["referral"] = run_referral_scrape(hours_old)
    
    # 2. Startups Second
    logger.info("--> Phase 2: Startups")
    results["startup"] = run_startup_scrape(hours_old)
    
    # 3. General Last
    logger.info("--> Phase 3: General")
    results["general"] = run_general_scrape(hours_old)

    total_new = results["referral"]["new"] + results["startup"]["new"] + results["general"]["new"]
    logger.info("=== Full scrape done — %d new jobs total ===", total_new)
    
    global scrape_progress
    scrape_progress["status"] = "idle"
    scrape_progress["total_combos"] = 0
    scrape_progress["completed_combos"] = 0
    scrape_progress["current_task"] = "Done"
    
    return results
