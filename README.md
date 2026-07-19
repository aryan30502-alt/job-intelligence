# Career OS

Career OS is a private, high-density recruiting operating system built to optimize the job search process by prioritizing interview probability over raw application volume. It transforms standard job discovery into a targeted, referral-first pipeline.

## 🌟 The "Interview-First" Philosophy
Standard job boards optimize for volume. Career OS is built around **maximizing interview conversions**. 
- **Referral Dominance**: The system forces opportunities from 33 top-tier referral companies to the top of the feed using an extreme Opportunity Score bonus.
- **Startup & AI Focus**: YC startups, AI agencies, and high-growth SaaS roles are prioritized above massive enterprise bloat.
- **Application Execution Engine**: A built-in resumable state machine replaces friction with a 1-click application workflow.

## ⚡ Features

### 1. Sequential Target Scraping
Unlike parallel scrapers that grab everything randomly, Career OS scrapes in precise priority phases:
1. **Referral Targets**: Hits all 33 priority companies first.
2. **Growth Startups**: Targets YC and AI-focused keywords.
3. **General Market**: Backfills with remaining opportunities.

### 2. The Application Workflow Engine
A 5-step isolated AI execution pipeline designed like GitHub Actions. It tracks the state of every referral application:
- **Eligibility Analysis**: Real-time match scoring and missing skill identification.
- **Resume Tailoring**: Dynamic ATS summaries and bullet points optimized for the exact job description.
- **Referral Packaging**: Auto-drafted LinkedIn messages and formal emails.
- **Cover Letter Generation**: Aggressive, high-ROI cover letters with company-specific hooks.
- **Follow-up Planner**: Scheduled 3, 7, and 14-day follow-up outreach templates.

### 3. Premium High-Density UI
The interface operates under a strict "Invisible UI" philosophy inspired by Linear and Vercel. 
- Minimal borders, dark-mode focused.
- **Today's Referral Targets** dashboard widget.
- Slide-over execution panels to prevent context switching.

## 🛠 Tech Stack
- **Backend**: Python, FastAPI
- **Database**: SQLite (WAL mode, persistent state tracking)
- **AI Intelligence**: NVIDIA NIM (Llama 3.1 70B), Resilient `ai_core`
- **Frontend**: Vanilla HTML, JavaScript, Tailwind CSS (via CDN)
- **Icons**: Lucide

## 🚀 Getting Started

1. **Environment Setup**
   Create a `.env` file in the root directory:
   ```env
   NVIDIA_NIM_API_KEY=your_api_key_here
   ```

2. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Run the OS**
   ```bash
   uvicorn main:app --reload
   ```
   Navigate to `http://localhost:8000`.

## 🛡 Architecture Principles
- **No LLM Pipelines**: Steps are isolated. If tailoring fails, eligibility is unaffected.
- **Graceful Degradation**: The core app functions entirely offline without AI if necessary.
- **Action over Analytics**: The dashboard highlights actions you must take today, not vanity metrics.

---
*Built for speed, reliability, and maximum interview probability.*
