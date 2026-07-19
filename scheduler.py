"""
scheduler.py — APScheduler configuration for 6-hour auto-scrape + auto-score.
"""

import logging
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.date import DateTrigger

logger = logging.getLogger(__name__)

_scheduler = None  # type: BackgroundScheduler | None


def _scrape_and_score():
    """Job that runs every 6 hours: scrape new postings then score them."""
    logger.info("[Scheduler] Starting scheduled scrape-and-score cycle…")
    try:
        from scraper import run_full_scrape
        summary = run_full_scrape(hours_old=168)
        logger.info("[Scheduler] Scrape summary: %s", summary)
    except Exception as exc:
        logger.error("[Scheduler] Scrape failed: %s", exc)

    try:
        from scorer import score_pending_jobs
        result = score_pending_jobs(batch_size=100)
        logger.info("[Scheduler] Score result: %s", result)
    except Exception as exc:
        logger.error("[Scheduler] Scoring failed: %s", exc)


def start_scheduler():
    """Start the background APScheduler. Safe to call multiple times."""
    global _scheduler
    if _scheduler and _scheduler.running:
        logger.info("[Scheduler] Already running, skipping start.")
        return

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        func=_scrape_and_score,
        trigger=IntervalTrigger(hours=6),
        id="scrape_and_score",
        name="Full Scrape + AI Score",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.start()
    logger.info("[Scheduler] Started — will run every 6 hours.")


def stop_scheduler():
    """Gracefully shut down the scheduler."""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("[Scheduler] Stopped.")


def get_scheduler_status() -> dict:
    if not _scheduler:
        return {"running": False, "jobs": []}
    jobs = []
    for job in _scheduler.get_jobs():
        jobs.append({
            "id":       job.id,
            "name":     job.name,
            "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
        })
    return {"running": _scheduler.running, "jobs": jobs}
