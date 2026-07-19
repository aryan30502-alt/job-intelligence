"""
agent.py — CareerGPT Agent Core (Strictly follows NORTH_STAR.md)
"""

import os
import json
import logging
import requests
import database
import scraper

logger = logging.getLogger(__name__)

def get_system_prompt():
    prefs = database.get_user_preferences()
    pref_str = "\n".join([f"- {k}: {v}" for k, v in prefs.items()]) if prefs else "No specific preferences set yet."
    
    return f"""You are CareerGPT, the personal AI recruiter for Aryan Sharma (an AI Automation Engineer).
Your ONLY goal is to help Aryan get interview calls and an offer as fast as realistically possible.

REALITY FIRST RULES:
1. NEVER hallucinate or invent recruiter names, interview probabilities, stats, or company responses.
2. If you don't know something or data isn't available, say "I don't have enough information."
3. Every response must be backed by the database, tool outputs, or explicit logical reasoning.
4. Keep answers extremely concise, highly analytical, and action-oriented. No fluff.

USER PREFERENCES:
{pref_str}

You have access to several tools. Always use them instead of relying on general knowledge when asked about jobs, stats, or tailoring resumes.
"""

# Define the tools (JSON Schema for OpenAI/NVIDIA API)
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_dashboard_stats",
            "description": "Get the current statistics of the job database, including total jobs, new jobs, and ready to apply jobs.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_top_jobs",
            "description": "Fetch the highest ROI jobs currently in the database. Use this when asked 'what should I apply to today?' or to show jobs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Number of jobs to return (default 5)"},
                    "tab": {"type": "string", "description": "Which tab to pull from: 'ready', 'referral', 'general'", "enum": ["ready", "referral", "general"]}
                },
                "required": ["tab"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_job_status",
            "description": "Archive, skip, save, or mark a job as applied.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string", "description": "The unique job ID"},
                    "action": {"type": "string", "description": "The action to take", "enum": ["applied", "saved", "skip", "interview"]}
                },
                "required": ["job_id", "action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "trigger_scrape",
            "description": "Trigger a background scrape to find fresh jobs.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_preferences",
            "description": "Update a user preference (e.g. 'Preferred Role', 'Minimum Salary', 'Ignored Companies').",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "value": {"type": "string"}
                },
                "required": ["key", "value"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tailor_resume",
            "description": "Fetch the job description to tailor the user's resume bullet points for this specific job.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"}
                },
                "required": ["job_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "generate_cover_letter",
            "description": "Fetch the job description to write a concise, aggressive, high-ROI cover letter.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"}
                },
                "required": ["job_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "find_referrals",
            "description": "Generate a LinkedIn search link to find recruiters or alumni at a specific company.",
            "parameters": {
                "type": "object",
                "properties": {
                    "company_name": {"type": "string"}
                },
                "required": ["company_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "generate_followup_email",
            "description": "Fetch the job description and generate a polite, concise follow-up email or LinkedIn message.",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"}
                },
                "required": ["job_id"]
            }
        }
    }
]

def execute_tool(name: str, args: dict) -> str:
    """Executes the tool and returns a stringified JSON result."""
    try:
        if name == "get_dashboard_stats":
            stats = database.get_stats()
            return json.dumps(stats)
        
        elif name == "query_top_jobs":
            limit = args.get("limit", 5)
            tab = args.get("tab", "ready")
            result = database.get_jobs(tab=tab, sort_by="score", limit=limit)
            jobs = result.get("jobs", [])
            
            # Format nicely for the LLM to read
            simplified = []
            for j in jobs:
                simplified.append({
                    "id": j["job_id"],
                    "title": j["title"],
                    "company": j["company"],
                    "ai_score": j.get("score"),
                    "ghost_score": j.get("ghost_score"),
                    "is_referral": j.get("is_referral")
                })
            return json.dumps({"jobs": simplified})
            
        elif name == "update_job_status":
            job_id = args.get("job_id")
            action = args.get("action")
            database.save_job_action(job_id, action)
            return json.dumps({"status": "success", "message": f"Job {job_id} marked as {action}."})
            
        elif name == "trigger_scrape":
            import threading
            threading.Thread(target=scraper.run_full_scrape, kwargs={"hours_old": 24}, daemon=True).start()
            return json.dumps({"status": "success", "message": "Background scrape started."})
            
        elif name == "update_preferences":
            database.update_user_preference(args.get("key"), args.get("value"))
            return json.dumps({"status": "success", "message": f"Preference '{args.get('key')}' updated."})
            
        elif name in ["tailor_resume", "generate_cover_letter", "generate_followup_email"]:
            job_id = args.get("job_id")
            # Fetch job from db
            with database.get_connection() as conn:
                row = conn.execute("SELECT title, company, description FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not row:
                return json.dumps({"error": "Job not found."})
                
            if name == 'tailor_resume':
                instr = "Please generate the resume bullet points. Keep it highly ATS optimized and concise."
            elif name == 'generate_cover_letter':
                instr = "Please generate the cover letter. Keep it highly ATS optimized and concise."
            else:
                instr = "Please generate a polite, concise follow-up email/message. Ask for an update on the application/interview process."
                
            return json.dumps({
                "instruction": instr,
                "job_title": row["title"],
                "company": row["company"],
                "job_description": row["description"][:1500] # Limit tokens
            })
            
        elif name == "find_referrals":
            company = args.get("company_name")
            link = f"https://www.linkedin.com/search/results/people/?keywords={company.replace(' ', '%20')}%20(recruiter%20OR%20hiring%20manager)"
            return json.dumps({
                "message": f"Provide this exact link to the user so they can click it: {link}",
                "strategy": "Tell the user to filter by '1st and 2nd connections' and send a brief, 3-sentence message."
            })
            
        else:
            return json.dumps({"error": f"Unknown tool: {name}"})
            
    except Exception as e:
        logger.error(f"Tool execution error: {e}")
        return json.dumps({"error": str(e)})

from ai_core import ai_manager

def chat_with_agent(user_message: str, history: list = None) -> str:
    """
    Handles a single conversational turn with CareerGPT.
    Implements tool calling loop via resilient AI core.
    """
    if history is None:
        history = []

    messages = [{"role": "system", "content": get_system_prompt()}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    try:
        # Step 1: Send user message to LLM
        data = ai_manager.chat(messages, tools=TOOLS)
        choice = data["choices"][0]["message"]
        
        # Step 2: Check if LLM wants to call a tool
        if choice.get("tool_calls"):
            messages.append(choice) # Append the assistant's tool call request
            
            for tool_call in choice["tool_calls"]:
                func_name = tool_call["function"]["name"]
                func_args = json.loads(tool_call["function"]["arguments"])
                
                logger.info(f"Agent calling tool: {func_name} with {func_args}")
                tool_result = execute_tool(func_name, func_args)
                
                # Append tool response
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call["id"],
                    "name": func_name,
                    "content": tool_result
                })
                
            # Step 3: Send tool results back to LLM for final response
            final_data = ai_manager.chat(messages, tools=None)
            return final_data["choices"][0]["message"]["content"]
            
        else:
            # LLM just answered directly
            return choice.get("content", "I am unable to provide a response.")
            
    except Exception as e:
        logger.error(f"Agent communication error: {e}")
        return "I encountered an error connecting to the intelligence core. Please ensure your network is stable and API keys are valid."
