import json
import logging
from ai_core import ai_manager
import database

logger = logging.getLogger(__name__)

def _get_job_data(job_id: str):
    with database.get_connection() as conn:
        return conn.execute("SELECT title, company, description, is_referral FROM jobs WHERE job_id = ?", (job_id,)).fetchone()

def process_eligibility(job_id: str) -> dict:
    job = _get_job_data(job_id)
    if not job:
        raise ValueError("Job not found")

    prefs = database.get_user_preferences()
    pref_str = "\n".join([f"- {k}: {v}" for k, v in prefs.items()])

    prompt = f"""You are an elite technical recruiter. Analyze this job against the user's profile and preferences.
User Preferences:
{pref_str}

Job: {job['title']} at {job['company']}
Description: {job['description'][:2000]}

Respond ONLY in valid JSON with this exact structure, no markdown formatting or backticks:
{{
  "match_score": 85,
  "missing_skills": ["List", "of", "skills"],
  "strengths": ["List", "of", "strengths"],
  "risks": ["Any red flags or risks"],
  "recommendation": "Short 1-sentence recommendation"
}}"""

    res = ai_manager.chat([{"role": "user", "content": prompt}])
    content = res['choices'][0]['message']['content'].strip()
    if content.startswith("```json"): content = content[7:]
    if content.endswith("```"): content = content[:-3]
    
    data = json.loads(content.strip())
    database.update_application_step(job_id, "eligibility", 2, data)
    return data

def process_resume(job_id: str) -> dict:
    job = _get_job_data(job_id)
    prompt = f"""You are an expert resume writer. Tailor the user's resume for this job.
Job: {job['title']} at {job['company']}
Description: {job['description'][:2000]}

Respond ONLY in valid JSON with this exact structure, no markdown formatting or backticks:
{{
  "ats_score": 90,
  "tailored_summary": "2-3 sentence tailored summary",
  "bullet_points": ["Highly optimized bullet point 1", "Highly optimized bullet point 2", "Highly optimized bullet point 3"],
  "keywords": ["key", "words"]
}}"""
    res = ai_manager.chat([{"role": "user", "content": prompt}])
    content = res['choices'][0]['message']['content'].strip()
    if content.startswith("```json"): content = content[7:]
    if content.endswith("```"): content = content[:-3]
    
    data = json.loads(content.strip())
    database.update_application_step(job_id, "resume", 2, data)
    return data

def process_referral(job_id: str) -> dict:
    job = _get_job_data(job_id)
    prompt = f"""You are an expert at professional networking. Write outreach messages for a referral.
Job: {job['title']} at {job['company']}

Respond ONLY in valid JSON with this exact structure, no markdown formatting or backticks:
{{
  "linkedin_msg": "Short, polite 3-sentence LinkedIn message asking for a chat/referral.",
  "email_msg": "Slightly longer formal email version.",
  "short_followup": "1-sentence follow-up if they don't reply in 3 days."
}}"""
    res = ai_manager.chat([{"role": "user", "content": prompt}])
    content = res['choices'][0]['message']['content'].strip()
    if content.startswith("```json"): content = content[7:]
    if content.endswith("```"): content = content[:-3]
    
    data = json.loads(content.strip())
    database.update_application_step(job_id, "referral", 2, data)
    return data

def process_cover_letter(job_id: str) -> dict:
    job = _get_job_data(job_id)
    prompt = f"""You are an expert copywriter. Write a concise, aggressive, high-ROI cover letter.
Job: {job['title']} at {job['company']}
Description: {job['description'][:2000]}

Respond ONLY in valid JSON with this exact structure, no markdown formatting or backticks:
{{
  "cover_letter": "The full text of the cover letter...",
  "company_opening": "A specific hook about the company to use in cold emails.",
  "role_motivation": "A specific 1-sentence motivation for this role."
}}"""
    res = ai_manager.chat([{"role": "user", "content": prompt}])
    content = res['choices'][0]['message']['content'].strip()
    if content.startswith("```json"): content = content[7:]
    if content.endswith("```"): content = content[:-3]
    
    data = json.loads(content.strip())
    database.update_application_step(job_id, "cover_letter", 2, data)
    return data

def process_followup(job_id: str) -> dict:
    job = _get_job_data(job_id)
    prompt = f"""Plan a follow-up sequence for this job application.
Job: {job['title']} at {job['company']}

Respond ONLY in valid JSON with this exact structure, no markdown formatting or backticks:
{{
  "day_3": "Polite ping checking in on the application.",
  "day_7": "Value-add follow up sharing a relevant project or thought.",
  "day_14": "Final polite check-in."
}}"""
    res = ai_manager.chat([{"role": "user", "content": prompt}])
    content = res['choices'][0]['message']['content'].strip()
    if content.startswith("```json"): content = content[7:]
    if content.endswith("```"): content = content[:-3]
    
    data = json.loads(content.strip())
    database.update_application_step(job_id, "followup", 2, data)
    return data
