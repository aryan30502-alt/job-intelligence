<div align="center">
  <h1>🎯 Career OS</h1>
  <p><strong>A High-Density, Interview-First Recruiting Operating System</strong></p>
  <p><i>Stop applying. Start executing.</i></p>
</div>

---

## 🚀 Overview

**Career OS** is a private, AI-powered recruitment engine built to maximize interview conversions. Standard job boards optimize for application volume and endless scrolling. Career OS flips this model entirely—it is designed to aggressively prioritize high-yield opportunities, specifically targeting **Referral Networks, YC Startups, and AI Companies**, and process those applications in under 10 minutes using a built-in resumable AI workflow.

This is not a job board. This is a personal recruitment execution layer.

---

## 🧠 The "Interview-First" Philosophy

Most job seekers waste time applying to enterprise bloat with <1% callback rates. Career OS mathematically prevents this:

1. **Referral Dominance (`+40 Score`)**: The Opportunity Score engine heavily weights roles at 33 targeted referral companies. A referral job will *always* outrank a standard application.
2. **Growth Targeting**: AI startups, Series A-C, and YC companies receive dynamic score boosts.
3. **Enterprise Penalty (`-25 Score`)**: Standard Fortune 500 roles are pushed to the bottom unless they are explicit fresher/graduate programs.
4. **Action-Driven Dashboard**: The UI hides vanity metrics and instead forces you to focus on your "Daily Brief"—exactly how many referral opportunities exist right now, and which ones need action.

---

## ✨ Core Features

### 1. Phase-Based Sequential Scraping
Unlike parallel scrapers that grab untargeted noise, `scraper.py` executes in strict phases:
- **Phase 1 (Referrals)**: Exhaustively checks the 33 priority referral companies.
- **Phase 2 (Startups)**: Hunts for high-growth YC and AI-focused keywords.
- **Phase 3 (General)**: Backfills with the remaining job market.

### 2. The Application Execution Engine
A built-in state machine (`applications` table) that transforms applying from a chore into a 1-click execution. Clicking **"⚡ Process Application"** opens a Linear-style panel with a 5-step isolated AI pipeline:
- 📊 **Eligibility**: Match scoring, missing skill identification, and risk analysis.
- 📝 **Resume Tailoring**: Dynamic ATS summaries and perfectly tailored bullet points.
- 🤝 **Referral Packaging**: Auto-drafts 3-sentence LinkedIn requests and formal email templates.
- ✉️ **Cover Letter**: Generates an aggressive, highly targeted cover letter.
- 📅 **Follow-up Planner**: Pre-schedules 3, 7, and 14-day check-in messages.

*All steps run independently. If one step fails, the others remain cached and completed.*

### 3. Invisible, Premium UI
Inspired by developer tools like Linear, Vercel, and Raycast.
- **High Information Density**: 8px grid system, minimal borders, intentional whitespace.
- **Dark Mode Native**: Tailwind CSS optimized for a premium `#080808` canvas.
- **Zero Context Switching**: Everything from scraping to resume tailoring happens in slide-over panels.

---

## 🛠 Technical Architecture

- **Backend**: Python 3.10+, FastAPI
- **Database**: SQLite3 with Write-Ahead Logging (WAL) for high concurrency.
- **AI Intelligence Layer**: NVIDIA NIM API (`Llama 3.1 70B`) with an exponential backoff/retry engine (`ai_core.py`).
- **Frontend**: Vanilla HTML5, JavaScript, Tailwind CSS (via CDN), Lucide Icons.

---

## ⚙️ Installation & Setup

### Prerequisites
- Python 3.10+
- [NVIDIA NIM API Key](https://build.nvidia.com/) (For Llama 3.1)

### 1. Clone the Repository
```bash
git clone https://github.com/aryan30502-alt/job-intelligence.git
cd job-intelligence
```

### 2. Create the Virtual Environment
```bash
python -m venv venv
# Windows
.\venv\Scripts\activate
# Mac/Linux
source venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Create a `.env` file in the root directory:
```env
NVIDIA_NIM_API_KEY=your_nvidia_api_key_here
```

### 5. Start the Engine
```bash
uvicorn main:app --reload
```
Navigate to `http://localhost:8000` to open Career OS.

---

## 🎛 Customizing Your OS

Career OS is deeply personalized. To calibrate it to your specific career goals:

1. **Update Referral Targets**: Open `database.py` and modify the `REFERRAL_COMPANIES` list to match your exact network.
2. **Update the Agent Prompt**: The AI relies heavily on `NORTH_STAR.md` and user preferences. You can update your background within the UI (Settings/Preferences) to permanently shape the resume and cover letter generation.
3. **Keyword Adjustments**: Modify `STARTUP_KEYWORDS` in `scraper.py` to target your niche (e.g., changing it from `AI` to `Web3` or `Fintech`).

---

## 🛡 Disclaimer
This software is intended as a personal productivity layer. Please ensure your automated scraping adheres to the terms of service of the respective job boards.
