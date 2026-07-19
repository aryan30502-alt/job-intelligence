"""
hiring_engine.py — Deterministic Hiring Probability Engine.

RULES:
  - No LLM calls. No hallucinations.
  - Every signal is derived from real job data only.
  - Score 0–100. Each signal has a name and point value.
  - AI is ONLY for ranking, not eligibility (eligibility = scraper.is_junk).

PROFILE (Aryan Sharma — 2026 B.Sc. Data Science & AI Fresher):
  Skills: LangChain, LangGraph, CrewAI, AutoGen, RAG, FAISS, Pinecone,
          Claude API, OpenAI API, n8n, Python, SQL, FastAPI, Power BI,
          Docker, Supabase.
  Target: India or Remote.
"""

import re
from datetime import datetime, timezone
from typing import Optional


# ── Aryan's skill profile ──────────────────────────────────────────────────────

CORE_SKILLS = [
    "langchain", "langgraph", "crewai", "autogen", "rag",
    "faiss", "pinecone", "claude", "openai", "n8n",
    "python", "sql", "fastapi", "power bi", "docker",
    "supabase", "llm", "generative ai", "genai", "prompt",
    "vector", "embedding", "agentic", "autonomous agent",
    "langsmith", "hugging face", "huggingface", "transformers",
]

STRONG_MATCH_SKILLS = [
    "langchain", "langgraph", "crewai", "autogen", "rag",
    "faiss", "pinecone", "n8n", "agentic", "autonomous agent",
    "langsmith", "llm", "generative ai",
]

# ── Regex patterns ─────────────────────────────────────────────────────────────

_FRESHER_TITLE_RE = re.compile(
    r"\b(fresher|entry[\s\-]level|junior|jr\.?|associate|graduate|trainee|intern|"
    r"early[\s\-]career|new[\s\-]grad|campus|0-1\s*year|zero[\s\-]experience)\b",
    re.IGNORECASE,
)
_REMOTE_RE = re.compile(
    r"\b(remote|work[\s\-]from[\s\-]home|wfh|hybrid|distributed)\b", re.IGNORECASE
)
_DIRECT_APPLY_RE = re.compile(
    r"\b(apply\s+directly|direct\s+apply|easy\s+apply|apply\s+now|"
    r"no\s+agency|apply\s+via\s+email|send\s+your\s+resume)\b",
    re.IGNORECASE,
)
_STARTUP_RE = re.compile(
    r"\b(startup|early[\s\-]stage|seed|series\s+[ab]|"
    r"founding\s+team|founding\s+member|small\s+team|"
    r"fast[\s\-]paced|high[\s\-]growth|scale[\s\-]up)\b",
    re.IGNORECASE,
)
_GENAI_FOCUS_RE = re.compile(
    r"\b(generative\s*ai|gen[\s\-]?ai|llm|large\s+language\s+model|"
    r"gpt|gemini|claude|llama|mistral|rag|langchain|"
    r"agentic|autonomous\s+agent|prompt\s+engineer|langraph|langgraph)\b",
    re.IGNORECASE,
)
_INDIA_RE = re.compile(
    r"\b(india|bangalore|bengaluru|hyderabad|mumbai|delhi|pune|chennai|"
    r"remote|worldwide|global\s+remote)\b",
    re.IGNORECASE,
)
_GRAD_PROGRAM_RE = re.compile(
    r"\b(graduate\s+program|graduate\s+scheme|campus\s+hire|"
    r"fresher\s+hire|2026\s+batch|new\s+grad\s+program|"
    r"rotational\s+program|early\s+career\s+program)\b",
    re.IGNORECASE,
)
_LARGE_APPLICANT_RE = re.compile(
    r"\b(200\+|300\+|500\+|1000\+)\s*applicants?\b", re.IGNORECASE
)
_LONG_PROCESS_RE = re.compile(
    r"\b(multiple\s+rounds|5\+\s*rounds|6\+\s*rounds|"
    r"month[\s\-]long\s+process|extensive\s+interview|"
    r"assessment\s+centre|hire\s+rarely)\b",
    re.IGNORECASE,
)
_BSC_ACCEPT_RE = re.compile(
    r"\b(b\.?\s*sc|bachelor|bachelor[''']?s|any\s+degree|"
    r"equivalent\s+degree|data\s+science|statistics)\b",
    re.IGNORECASE,
)
_BTECH_ONLY_RE = re.compile(
    r"\b(b\.?tech\s+only|only\s+b\.?tech|engineering\s+degree\s+required|"
    r"b\.?e\.?/b\.?tech|b\.?e\.\s*or\s*b\.?tech)\b",
    re.IGNORECASE,
)
AI_STARTUP_SIGNALS = ["ai", "ml", "llm", "genai", "data", "analytics", "automation"]


# ── Individual signal scorers ──────────────────────────────────────────────────

def _freshness(date_posted, date_scraped):
    try:
        raw = date_posted or date_scraped or ""
        # Strip timezone info for naive comparison (SQLite stores naive datetimes)
        raw_clean = str(raw).replace("Z", "").split("+")[0].strip()
        dt  = datetime.fromisoformat(raw_clean)
        now = datetime.now()   # naive — matches SQLite storage format
        days = (now - dt).days
        if days <= 1:   return 15, "✓ Posted today or yesterday"
        elif days <= 3: return 12, f"✓ Posted {days} days ago"
        elif days <= 7: return 8,  f"✓ Posted {days} days ago"
        elif days <= 14: return 4, f"△ Posted {days} days ago"
        else:           return 0,  f"✗ Posted {days} days ago (stale)"
    except Exception:
        return 2, "△ Post date unknown"


def _skills(desc):
    d = desc.lower()
    matched = [s for s in CORE_SKILLS if s in d]
    strong  = [s for s in STRONG_MATCH_SKILLS if s in d]
    if   len(strong) >= 3: pts = 20
    elif len(strong) >= 2: pts = 16
    elif len(strong) >= 1: pts = 12
    elif len(matched) >= 4: pts = 10
    elif len(matched) >= 2: pts = 7
    elif len(matched) >= 1: pts = 4
    else:                   pts = 0
    return pts, matched[:6]


def _role_match(title):
    if _FRESHER_TITLE_RE.search(title):
        return 10, "✓ Fresher/junior/entry-level in title"
    return 0, ""


def _location(location, desc):
    text = f"{location} {desc[:500]}"
    if _INDIA_RE.search(text):
        if _REMOTE_RE.search(text):
            return 10, "✓ Remote / India-eligible"
        return 8, "✓ India location"
    return 0, "△ Location unclear — may not be India-eligible"


def _genai_focus(desc):
    hits = list(dict.fromkeys(m.strip() for m in _GENAI_FOCUS_RE.findall(desc[:3000])))[:4]
    if len(hits) >= 3: return 12, f"✓ Strong GenAI focus: {', '.join(hits)}"
    if len(hits) >= 1: return 6,  f"✓ GenAI mention: {', '.join(hits)}"
    return 0, ""


def _startup(company, desc):
    text = f"{company} {desc[:1000]}".lower()
    if _STARTUP_RE.search(text):
        return 8, "✓ Startup / early-stage (faster hiring)"
    co = company.lower()
    if any(w in co for w in AI_STARTUP_SIGNALS) and len(company) < 30:
        return 5, "✓ Likely AI-focused company"
    return 0, ""


def _remote(desc):
    if _REMOTE_RE.search(desc[:2000]):
        return 5, "✓ Remote / hybrid available"
    return 0, ""


def _direct_apply(desc):
    if _DIRECT_APPLY_RE.search(desc[:1000]):
        return 5, "✓ Direct apply available"
    return 0, ""


def _grad_program(title, desc):
    if _GRAD_PROGRAM_RE.search(f"{title} {desc[:1000]}"):
        return 8, "✓ Graduate / campus program"
    return 0, ""


def _bsc_eligibility(desc):
    d = desc[:3000]
    if _BTECH_ONLY_RE.search(d):
        return -10, "✗ B.Tech only — B.Sc. may be disadvantaged"
    if _BSC_ACCEPT_RE.search(d):
        return 5, "✓ B.Sc. / any bachelor's accepted"
    return 0, ""


def _negatives(desc):
    d   = desc[:3000]
    pts = 0
    out = []
    if _LARGE_APPLICANT_RE.search(d):
        pts -= 8;  out.append("✗ Large applicant pool (200+)")
    if _LONG_PROCESS_RE.search(d):
        pts -= 5;  out.append("✗ Long / complex interview process")
    return pts, out


# ── Main function ──────────────────────────────────────────────────────────────

def compute_hiring_probability(job: dict) -> dict:
    """
    Deterministic Hiring Probability Score (0-100).
    Returns dict with: score, label, positives, negatives, reason, skills_matched.
    """
    title        = (job.get("title") or "").strip()
    company      = (job.get("company") or "").strip()
    desc         = (job.get("description") or "")
    location     = (job.get("location") or "")
    date_posted  = job.get("date_posted")
    date_scraped = job.get("date_scraped") or datetime.now(timezone.utc).isoformat()
    is_referral  = bool(job.get("is_referral"))

    positives = []
    negatives = []
    total     = 0

    def add(pts, reason, skills=None):
        nonlocal total
        total += pts
        if skills is not None:
            if skills:
                positives.append(f"✓ Skills match: {', '.join(skills)}")
            elif pts == 0:
                negatives.append("✗ No direct skill overlap found in JD")
        elif reason:
            (positives if pts >= 0 else negatives).append(reason)

    p, r       = _freshness(date_posted, date_scraped);  add(p, r)
    p, sk      = _skills(desc);                           add(p, None, sk)
    p, r       = _role_match(title);                      add(p, r)
    p, r       = _location(location, desc);               add(p, r)
    p, r       = _genai_focus(desc);                      add(p, r)
    p, r       = _startup(company, desc);                 add(p, r)
    p, r       = _remote(desc);                           add(p, r)
    p, r       = _direct_apply(desc);                     add(p, r)
    p, r       = _grad_program(title, desc);              add(p, r)
    p, r       = _bsc_eligibility(desc);                  add(p, r)
    p, reasons = _negatives(desc);
    total += p;  negatives.extend(reasons)

    if is_referral:
        total += 5;  positives.append("✓ Known company / referral track")

    score = max(0, min(100, total))

    if   score >= 80: label = "High Probability"
    elif score >= 60: label = "Good Match"
    elif score >= 40: label = "Possible"
    else:             label = "Low Probability"

    return {
        "score":          score,
        "label":          label,
        "positives":      positives,
        "negatives":      negatives,
        "reason":         "\n".join(positives + negatives),
        "skills_matched": sk,
    }


# ── Batch scoring API for main.py ──────────────────────────────────────────────

import logging
from database import get_unscored_jobs, update_job_score
import threading

logger = logging.getLogger(__name__)
_progress_lock = threading.Lock()
_current_job_name = "Idle"

def score_pending_jobs(batch_size: int = 200) -> dict:
    """Score all unscored eligible jobs using the deterministic engine."""
    global _current_job_name

    jobs = get_unscored_jobs(limit=batch_size)
    if not jobs:
        logger.info("No unscored jobs found.")
        with _progress_lock:
            _current_job_name = "Idle"
        return {"scored": 0, "failed": 0}

    scored  = 0
    failed  = 0
    logger.info(f"Scoring {len(jobs)} jobs with Hiring Probability Engine...")

    for job in jobs:
        label = f"{job.get('title','?')} @ {job.get('company','?')}"
        with _progress_lock:
            _current_job_name = label

        try:
            result = compute_hiring_probability(job)
            update_job_score(
                job_id    = job["job_id"],
                score     = float(result["score"]),
                breakdown = {
                    "positives": result["positives"],
                    "negatives": result["negatives"],
                    "skills_matched": result["skills_matched"],
                },
                reason = result["reason"],
                label  = result["label"],
            )
            scored += 1
            logger.info(f"✅ [{scored}] {label} → {result['score']}% ({result['label']})")
        except Exception as exc:
            logger.error(f"Scoring failed for {label}: {exc}")
            failed += 1

    with _progress_lock:
        _current_job_name = "Idle"
    logger.info(f"Scoring complete — {scored} scored, {failed} failed.")
    return {"scored": scored, "failed": failed}

def get_current_scoring_job() -> str:
    with _progress_lock:
        return _current_job_name
