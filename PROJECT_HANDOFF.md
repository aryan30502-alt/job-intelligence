# AI Job Intelligence System v3.0
**Project Handoff & Architecture Document**

This document outlines the exact current state of the AI Job Intelligence System. It contains everything built so far, the tech stack, the file structure, and the business logic applied to the scraping and scoring pipelines.

## 🎯 Project Overview
A personalized, intelligent job scraping and scoring pipeline designed specifically for an AI/ML Engineer (Fresher/Entry-Level). It automates the discovery of jobs, filters out irrelevant/senior roles, detects "ghost jobs", applies AI to score the resume match, and provides a polished dashboard to track applications.

## 🛠 Tech Stack
- **Backend**: FastAPI (Python)
- **Database**: SQLite3 (Local)
- **Frontend**: HTML5, Vanilla JS, TailwindCSS (CDN)
- **Scraping Engine**: `python-jobspy` (Indeed, LinkedIn, Google Jobs)
- **AI Integration**: NVIDIA NIM API (`meta/llama-3.1-70b-instruct`)
- **Concurrency**: `concurrent.futures.ThreadPoolExecutor` and `threading`

---

## 🏗 Core Architecture & Features

### 1. Dual-Mode Scraping Engine (`scraper.py`)
The scraper runs in two distinct modes simultaneously using thread pools to maximize throughput:
- **Referral Mode**: Scrapes 31 specific target companies (e.g., Google, Amazon, JPMorgan, TCS, Accenture) against 8 highly targeted keywords. These jobs are given priority and a +15 AI score bonus.
- **General Mode**: Scrapes 15 broad AI keywords (e.g., "AI Engineer", "LLM Engineer", "RAG") across 9 global locations (primarily India and Remote), plus specific US-based remote AI internships.

### 2. Aggressive Junk Filtering
Before a job is saved to the database, it must pass strict heuristics:
- **Whitelist**: The title *must* contain at least one core AI term (ai, ml, llm, genai, nlp, etc.).
- **Blacklist**: The title cannot contain unrelated terms (hr, sales, finance, hardware, civil). 
- **Seniority Filter**: Jobs requiring "10+ years" or containing "Senior", "Lead", "Director", "Manager" in the title or description are automatically dropped (unless it is a Referral company job, which bypasses the filter for manual review).

### 3. Ghost Job Detection
A custom heuristic assigns a `ghost_score` (0-100) to every job:
- **+40 points**: Posted > 30 days ago.
- **+20 points**: No salary disclosed.
- **+20 points**: Description length is suspiciously short (< 200 chars).
- **+10 points**: Vague title (≤ 2 words).
- **+10 points**: Missing specific AI technical keywords in the description.

### 4. AI Scoring Engine (`scorer.py`)
- Uses pure `urllib` to connect to NVIDIA NIM.
- Prompts the LLaMA 3.1 70B model to act as a hiring manager evaluating the job against a specific "Fresher AI/ML Engineer" profile (Python, LangChain, RAG, FastAPI).
- Outputs structured JSON containing: Score (0-100), Label, Strengths, Concerns, and a 1-line Recommendation.
- **Referral Bonus**: Automatically adds +15 points to the final AI score if the job is from one of the 31 target referral companies.
- **Auto-Scoring**: A background thread starts 5 seconds after server boot and automatically scores up to 500 pending jobs in batches of 5.

### 5. Advanced SQLite Database (`database.py`)
- Schema is designed for safe migrations using `ALTER TABLE ADD COLUMN` to prevent data loss.
- Stores Jobs, Job Actions (Applied/Saved/Skip), Scrape Logs, Referral Company stats, and Filter Presets.
- Dynamic SQL generation handles complex combinations of filters passed from the frontend.
- Contains a `backfill_referral_tags()` function that runs on startup to retroactively tag jobs from the 31 target companies as `is_referral=1`.

### 6. Interactive Dashboard (`templates/index.html`)
A single-page, glassmorphism-styled UI built with Tailwind:
- **Two Tabs**: "Referral Jobs" (🎯) and "All AI Jobs" (🌍).
- **Referral Bar**: Displays a sorted pill-list of top companies and how many jobs were found.
- **Advanced Filters**: 
  - **Fresher Mode**: Toggle to completely hide senior/manager roles from the UI.
  - **Hide Empty Desc**: Hides jobs that lack a description.
  - Max Ghost Score, Min AI Score, Date limits, and Remote-only toggles.
- **Action Buttons**: ✅ (Applied), 🔖 (Saved), ❌ (Skip - removes from UI instantly).
- **Live Progress**: Shows a real-time progress bar when the AI is batch-scoring jobs in the background.

---

## 📁 File Structure

1. **`main.py`**: The FastAPI application. Handles routing, background tasks, CORS, and server lifecycle events.
2. **`scraper.py`**: The scraping engine. Handles `python-jobspy` requests, threading, cleaning, junk filtering, and ghost scoring.
3. **`scorer.py`**: The AI engine. Manages HTTP requests to NVIDIA NIM, JSON parsing, batching, and rate-limit backoffs.
4. **`database.py`**: SQLite CRUD operations. Contains schema initialization, dynamic filtering queries, and stats generation.
5. **`scheduler.py`**: Sets up background interval triggers to routinely run the scraper.
6. **`debug_api.py`**: A standalone CLI script used to securely test if the NVIDIA NIM API key is valid and has credits.
7. **`templates/index.html`**: The entire frontend application.

## 🔐 Environment Setup
The system relies on a `.env` file containing:
`NVIDIA_NIM_API_KEY=your_api_key_here`
The backend uses `python-dotenv` to load this securely on startup.

## 🚀 How it Runs
1. **Start Server**: `uvicorn main:app --reload`
2. **On Boot**: Database initializes, referral tags are backfilled, and background AI scoring begins.
3. **Trigger Scrape**: User clicks "⚡ Scrape" -> Background thread scrapes ~200+ jobs -> AI immediately begins scoring them.
4. **Review**: User clicks "Apply" on high-scoring referral jobs.
