"""
scorer.py — AI scoring via NVIDIA NIM (meta/llama-3.1-70b-instruct).
Scores each job 0-100 against Aryan's fresher AI/ML profile.
Referral company jobs get +15 bonus points.
"""

import json
import logging
import os
import re
import time
import threading
from typing import Optional

import urllib.request
import urllib.error

from database import get_unscored_jobs, update_job_score, get_score_progress

logger = logging.getLogger(__name__)

NIM_URL   = "https://integrate.api.nvidia.com/v1/chat/completions"
NIM_MODEL = "meta/llama-3.1-70b-instruct"
TIMEOUT   = 30    # seconds per request
MAX_RETRY = 3
BATCH_SIZE = 5
BATCH_DELAY = 2.0  # seconds between batches

# Thread-safe progress tracking
_progress_lock = threading.Lock()
_current_job_name = "Idle"

# Deterministic pre-filter — catches experience mismatches before wasting API calls
_EXP_REJECT_RE = re.compile(
    r"("
    r"\b1\+\s*years?\b"                  # 1+ year / 1+ years
    r"|\b1\+\s*yrs?\b"
    r"|\b[2-9]\d*\+\s*years?\b"
    r"|\b[2-9]\d*\+\s*yrs?\b"
    r"|\b1[0-9]\+\s*years?\b"
    r"|\b[2-9]-\d+\s*years?\b"
    r"|\b[2-9]-\d+\s*yrs?\b"
    r"|\b1\d-\d+\s*years?\b"
    r"|\b[2-9]\s+to\s+\d+\s*years?\b"
    r"|minimum\s+[1-9]\s*years?"
    r"|minimum\s+1[0-9]\s*years?"
    r"|at\s+least\s+[1-9]\s*years?"
    r"|minimum\s+[1-9]\s*yrs?"
    r"|at\s+least\s+[1-9]\s*yrs?"
    r"|prior\s+industry\s+experience\s+required"
    r"|experienced\s+candidates?\s+only"
    r"|required\s+industry\s+experience\s+[1-9]"
    r")",
    re.IGNORECASE
)

_EDU_REJECT_RE = re.compile(
    r"("
    r"m\.?tech\s+(required|only)"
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

SCORE_PROMPT = """You are an AI Opportunity Scorer. Your job is to calculate the "Opportunity Score" (0-100), which represents the realistic chance of this candidate securing an interview and an offer. Optimize for INTERVIEW PROBABILITY, not prestige. Return ONLY valid JSON, nothing else.

CANDIDATE PROFILE (Aryan Sharma):
- Education: B.Sc. Data Science & AI, 2026 Graduate
- Experience: FRESHER. 0-1 year of experience via personal AI projects and consulting.
- Core Skills: LangChain, LangGraph, CrewAI, AutoGen, RAG, FAISS, Pinecone, Claude API, OpenAI API, n8n, Python, SQL, FastAPI, Power BI, Docker, Supabase.
- Location: India or Remote-first.
- Target: Fresher / Entry-Level / Intern / Junior / Associate / Graduate roles ONLY.

=== COMPANY TIERING & PRESTIGE PENALTY ===
We penalize highly competitive prestige companies unless they are explicitly entry-level.
- Tier S (Highest Interview Chance): AI startups (10–500 employees), Seed to Series C, YC startups, Remote-first AI companies. (Boost score)
- Tier A: Fast-growing SaaS, AI automation firms, Developer tools, Product companies. (Neutral/Slight boost)
- Tier B: Mid-sized technology companies. (Neutral)
- Tier C (Lowest Interview Chance): Large enterprises (TCS, Infosys, Accenture, FAANG, Microsoft, Google, etc.). Rank these LOWER unless they are explicitly graduate/fresher programs, because competition is too high for a normal application.

=== OPPORTUNITY SCORE ADJUSTMENTS ===
INCREASE score for:
- Posted within 3 days.
- 0–1 year experience requirement.
- Graduate/Associate/Junior roles.
- Multiple openings.
- Direct Apply.
- Remote or India-friendly.
- Strong match with AI/LLM/RAG/Automation stack.

DECREASE score for:
- 2+ years required.
- Master's/PhD required.
- Senior roles (lead, principal, manager, etc.).
- Highly competitive enterprise hiring (FAANG/Tier C) without a specific fresher program.
- Poor skill overlap.

=== HARD DISQUALIFIERS — SCORE MUST BE 0 IF ANY ARE TRUE ===
Disqualify IMMEDIATELY (score=0, label="Weak Match") if:
1. The job requires 2+ years of experience.
2. The job title or description contains: "senior", "lead", "principal", "manager", "director", "architect".
3. The job requires Master's/PhD, or excludes B.Sc.
4. The job is completely unrelated to AI/Data/Tech.

JOB TITLE: {title}
COMPANY: {company}
DESCRIPTION: {description}
LOCATION: {location}
POSTED DAYS AGO: {posted_days_ago}

Return this EXACT JSON format (no other text):
{{
  "score": <0-100 (This is the Opportunity Score)>,
  "label": "<Tier S Startup|Tier A SaaS|Tier B Mid-size|Tier C Enterprise|Unrelated>",
  "experience_required": "<extract the exact experience requirement from the JD>",
  "strengths": ["<why the interview chance is high>"],
  "concerns": ["<why the interview chance is low>"],
  "recommendation": "<Apply / Skip / Strong Skip>"
}}"""


def _get_api_key() -> Optional[str]:
    key = os.environ.get("NVIDIA_NIM_API_KEY", "").strip()
    if not key:
        logger.warning("NVIDIA_NIM_API_KEY not set — scoring will be skipped.")
        return None
    return key


def _call_nim(prompt: str, api_key: str) -> Optional[str]:
    """Raw HTTP call to NIM with retry logic. Returns raw text response."""
    payload = json.dumps({
        "model": NIM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 300,
    }).encode("utf-8")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    for attempt in range(1, MAX_RETRY + 1):
        try:
            req = urllib.request.Request(NIM_URL, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                return body["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                logger.warning("NIM rate limit — waiting 5s (attempt %d/%d)", attempt, MAX_RETRY)
                time.sleep(5)
            else:
                logger.error("NIM HTTP error %s (attempt %d/%d)", e.code, attempt, MAX_RETRY)
                time.sleep(2)
        except Exception as exc:
            logger.error("NIM call failed: %s (attempt %d/%d)", exc, attempt, MAX_RETRY)
            time.sleep(2)

    return None


def _parse_response(raw: str) -> Optional[dict]:
    """Safely parse JSON from NIM response, stripping markdown fences."""
    if not raw:
        return None
    try:
        # Strip markdown code fences if present
        text = raw
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        text = text.strip()
        return json.loads(text)
    except (json.JSONDecodeError, IndexError):
        # Try to find JSON object in the string
        try:
            start = raw.index("{")
            end   = raw.rindex("}") + 1
            return json.loads(raw[start:end])
        except Exception:
            return None


def score_single_job(job: dict, api_key: str) -> Optional[dict]:
    """Score one job. Returns parsed result dict or None."""
    global _current_job_name
    label = f"{job.get('title','?')} at {job.get('company','?')}"

    with _progress_lock:
        _current_job_name = label

    description = (job.get("description") or "")[:3000]

    # ── Deterministic pre-filter (no API call needed) ──────────────────────────
    title_lower = (job.get("title") or "").lower()
    senior_title_terms = [
        " senior ", "sr.", "sr ", "lead ", "principal", "staff ",
        "manager", "director", " vp ", "head of", "architect", "distinguished",
    ]
    if any(t in title_lower for t in senior_title_terms):
        logger.info("Pre-filter: SENIOR TITLE — scoring 0 for: %s", label)
        return {"score": 0, "label": "Weak Match",
                "experience_required": "Senior (Title)",
                "strengths": [], "concerns": ["Senior/lead title — not suitable for fresher"],
                "recommendation": "Strong Skip — role requires senior experience"}

    if _EXP_REJECT_RE.search(description):
        match = _EXP_REJECT_RE.search(description).group()
        logger.info("Pre-filter: EXP MISMATCH '%s' — scoring 0 for: %s", match, label)
        return {"score": 0, "label": "Weak Match",
                "experience_required": match,
                "strengths": [], "concerns": [f"Requires {match} — not suitable for fresher"],
                "recommendation": "Strong Skip — experience requirement too high"}

    if _EDU_REJECT_RE.search(description):
        edu_match = _EDU_REJECT_RE.search(description).group()
        logger.info("Pre-filter: EDU EXCLUSION '%s' — scoring 0 for: %s", edu_match, label)
        return {"score": 0, "label": "Weak Match",
                "experience_required": "N/A",
                "strengths": [], "concerns": [f"Requires {edu_match} — B.Sc. not eligible"],
                "recommendation": "Strong Skip — education requirement excludes B.Sc."}
    # ───────────────────────────────────────────────────────────────────────────

    prompt = SCORE_PROMPT.format(
        title=job.get("title", "N/A"),
        company=job.get("company", "N/A"),
        description=description or "No description provided.",
        location=job.get("location", "N/A"),
        posted_days_ago=job.get("posted_days_ago", "N/A"),
    )

    raw = _call_nim(prompt, api_key)
    result = _parse_response(raw)

    if result is None:
        logger.warning("Failed to parse score for: %s", label)
        return None

    # Referral bonus
    base_score = int(result.get("score", 0))
    if job.get("is_referral"):
        base_score = min(100, base_score + 15)
        result["score"] = base_score

    return result


def score_pending_jobs(batch_size: int = 50) -> dict:
    """Fetch unscored jobs and score them in batches."""
    global _current_job_name

    api_key = _get_api_key()
    if not api_key:
        return {"scored": 0, "failed": 0, "error": "API key missing"}

    jobs = get_unscored_jobs(limit=batch_size)
    if not jobs:
        logger.info("No unscored jobs found.")
        _current_job_name = "Idle"
        return {"scored": 0, "failed": 0}

    scored = 0
    failed = 0
    logger.info("Starting scoring of %d jobs (referral first)…", len(jobs))

    for i, job in enumerate(jobs):
        result = score_single_job(job, api_key)
        if result:
            try:
                update_job_score(
                    job_id=job["job_id"],
                    score=float(result.get("score", 0)),
                    breakdown={
                        "strengths": result.get("strengths", []),
                        "concerns":  result.get("concerns", []),
                    },
                    reason=result.get("recommendation", ""),
                    label=result.get("label", ""),
                )
                scored += 1
                logger.info("✅ Scored [%d/%d] %s → %s/100 (%s)",
                            i + 1, len(jobs),
                            job.get("title"), result.get("score"),
                            result.get("label"))
            except Exception as exc:
                logger.error("DB save failed: %s", exc)
                failed += 1
        else:
            # Mark as scored with 0 so we don't retry forever
            try:
                update_job_score(
                    job_id=job["job_id"],
                    score=0,
                    breakdown={},
                    reason="Scoring failed",
                    label="Unscored",
                )
            except Exception:
                pass
            failed += 1

        # Batch delay
        if (i + 1) % BATCH_SIZE == 0:
            time.sleep(BATCH_DELAY)

    _current_job_name = "Idle"
    logger.info("Scoring complete — %d scored, %d failed.", scored, failed)
    return {"scored": scored, "failed": failed}


def get_current_scoring_job() -> str:
    with _progress_lock:
        return _current_job_name
