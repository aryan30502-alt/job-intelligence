"""
main.py — FastAPI application with all API endpoints v3.0
"""

import logging
import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv

load_dotenv()  # Loads .env file automatically — no need to set env vars manually
from typing import Optional, List

from fastapi import FastAPI, HTTPException, Query, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pathlib import Path

import database
import scheduler as sched
import hiring_engine as scorer_module
import agent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Job Intelligence System v3.0…")
    database.init_db()
    
    # ── AI Health Check ──
    try:
        from ai_core import ai_manager
        ai_manager.check_system_health()
    except Exception as e:
        logger.error(f"AI Health Check failed: {e}")
        
    sched.start_scheduler()
    yield
    sched.stop_scheduler()
    logger.info("Job Intelligence System shut down.")


app = FastAPI(
    title="Personal AI Job Intelligence System",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

TEMPLATES_DIR = Path(__file__).parent / "templates"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def dashboard():
    html_path = TEMPLATES_DIR / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=500, detail="Dashboard template not found.")
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


# ── Jobs ──────────────────────────────────────────────────────────────────────

@app.get("/api/jobs")
def api_get_jobs(
    tab: str = 'general',
    sort_by: str = 'latest',
    limit: int = 120,
    is_remote: bool = False,
    min_score: int = 0,
    date_from: str = None,
    max_ghost_score: int = None,
    exp_level: str = None,
    fresher_mode: bool = False,
    hide_no_desc: bool = False,
    lite: bool = False,
    interview_chance: bool = False
):
    jobs = database.get_jobs(
        tab=tab,
        sort_by=sort_by,
        limit=limit,
        is_remote=is_remote,
        min_score=min_score,
        date_from=date_from,
        max_ghost_score=max_ghost_score,
        exp_level=exp_level,
        fresher_mode=fresher_mode,
        hide_no_desc=hide_no_desc,
        lite=lite,
        interview_chance=interview_chance
    )
    return jobs


@app.get("/api/stats")
def api_stats():
    return database.get_stats()


@app.get("/api/scrape-stats")
async def api_scrape_stats():
    return database.get_scrape_stats()


@app.get("/api/scrape-progress")
async def api_scrape_progress():
    from scraper import scrape_progress
    return scrape_progress


@app.get("/api/referral-stats")
async def api_referral_stats():
    return {"companies": database.get_referral_stats()}


@app.get("/api/ghost-stats")
async def api_ghost_stats():
    return database.get_ghost_stats()


@app.get("/api/score-progress")
async def api_score_progress():
    progress = database.get_score_progress()
    progress["current_job"] = scorer_module.get_current_scoring_job()
    return progress


# ── Filters / Presets ─────────────────────────────────────────────────────────

@app.get("/api/filters")
async def api_get_filters():
    return {"presets": database.get_filter_presets()}


@app.post("/api/filters")
async def api_save_filter(request: Request):
    data = await request.json()
    database.save_filter_preset(data.get("name", "Unnamed"), data.get("filters", {}))
    return {"status": "success"}


# ── Job actions ───────────────────────────────────────────────────────────────

@app.post("/api/job-action")
async def api_job_action(request: Request):
    data = await request.json()
    job_id = data.get("job_id")
    action = data.get("action")
    valid_actions = ("applied", "saved", "skip", "oa", "interview", "hr_round", "final_round", "offer", "accepted", "rejected")
    if not job_id or action not in valid_actions:
        raise HTTPException(status_code=400, detail="job_id and valid action required.")
    database.save_job_action(job_id, action)
    return {"status": "ok", "job_id": job_id, "action": action}


@app.post("/api/job-feedback")
async def api_job_feedback(request: Request):
    data = await request.json()
    job_id = data.get("job_id")
    feedback = data.get("feedback")
    if not job_id or not feedback:
        raise HTTPException(status_code=400, detail="job_id and feedback required.")
    database.save_job_feedback(job_id, feedback)
    return {"status": "ok"}


@app.get("/api/morning-brief")
async def api_morning_brief():
    return database.get_morning_brief()


@app.get("/api/followups")
async def api_followups():
    jobs = database.get_needs_followup_jobs()
    return {"jobs": jobs, "total": len(jobs)}


# ── CareerGPT AI Chat ─────────────────────────────────────────────────────────

@app.post("/api/chat")
async def api_chat(request: Request):
    import asyncio
    data = await request.json()
    msg = data.get("message", "")
    history = data.get("history", [])
    
    # Run the blocking requests loop in a separate thread so it doesn't freeze FastAPI
    reply = await asyncio.to_thread(agent.chat_with_agent, msg, history)
    
    return {"reply": reply}


# ── Scrape triggers ───────────────────────────────────────────────────────────

def _background_scrape_and_score(hours_old: int):
    from scraper import run_full_scrape
    try:
        summary = run_full_scrape(hours_old=hours_old)
        logger.info("Scrape completed: %s", summary)
    except Exception as exc:
        logger.error("Scrape error: %s", exc)
    try:
        scorer_module.score_pending_jobs(batch_size=200)
    except Exception as exc:
        logger.error("Post-scrape scoring error: %s", exc)


@app.post("/api/scrape")
async def api_trigger_scrape(
    background_tasks: BackgroundTasks,
    hours_old: int = Query(168),
):
    background_tasks.add_task(_background_scrape_and_score, hours_old)
    return {"status": "started", "message": "Full dual scrape triggered in background."}


@app.post("/api/score")
async def api_trigger_score(
    background_tasks: BackgroundTasks,
    batch_size: int = Query(100, ge=1, le=500),
):
    def _score():
        try:
            scorer_module.score_pending_jobs(batch_size=batch_size)
        except Exception as exc:
            logger.error("Manual scoring error: %s", exc)

    background_tasks.add_task(_score)
    return {"status": "started", "message": f"Scoring up to {batch_size} jobs."}


@app.get("/api/scheduler")
async def api_scheduler_status():
    return sched.get_scheduler_status()

# ── Application Workflow Engine ───────────────────────────────────────────────

import app_workflow

@app.get("/api/applications/{job_id}")
async def get_application_state(job_id: str):
    return database.get_application(job_id)

@app.post("/api/applications/{job_id}/step/{step_name}")
async def run_application_step(job_id: str, step_name: str):
    import asyncio
    
    valid_steps = ["eligibility", "resume", "referral", "cover_letter", "followup"]
    if step_name not in valid_steps:
        raise HTTPException(status_code=400, detail="Invalid step.")
        
    # Mark in progress immediately
    database.update_application_step(job_id, step_name, 1)
    
    try:
        if step_name == "eligibility":
            result = await asyncio.to_thread(app_workflow.process_eligibility, job_id)
        elif step_name == "resume":
            result = await asyncio.to_thread(app_workflow.process_resume, job_id)
        elif step_name == "referral":
            result = await asyncio.to_thread(app_workflow.process_referral, job_id)
        elif step_name == "cover_letter":
            result = await asyncio.to_thread(app_workflow.process_cover_letter, job_id)
        elif step_name == "followup":
            result = await asyncio.to_thread(app_workflow.process_followup, job_id)
            
        return {"status": "success", "data": result}
    except Exception as e:
        # Revert status on failure
        database.update_application_step(job_id, step_name, 0)
        logger.error(f"Application step failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health():
    return {"status": "ok", "version": "3.0.0"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
