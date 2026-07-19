"""
audit.py — Validation Mode
Produces a full per-job audit report with extracted experience/education signals.
Run AFTER db_debug_and_reset.py + test_scrape.py + dump_jobs.py.
"""
import sqlite3
import re
import json
from collections import Counter

DB_PATH = "jobs.db"

_EXP_EXTRACT = re.compile(
    r"(\d[\+\-]?\s*(?:to\s*\d+)?\s*years?\s*(?:of\s*)?(?:experience|exp)?)",
    re.IGNORECASE,
)
_EDU_EXTRACT = re.compile(
    r"(b\.?sc|b\.?tech|b\.?e\.?|m\.?tech|master|mba|phd|bachelor|bsc|bca|mca|degree)",
    re.IGNORECASE,
)
_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|manager|director|vp|vice president|head of|architect|distinguished)\b",
    re.IGNORECASE,
)


def audit():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    jobs = conn.execute(
        "SELECT * FROM jobs ORDER BY date_scraped DESC"
    ).fetchall()
    conn.close()

    rows = [dict(j) for j in jobs]
    total = len(rows)

    issues = []
    eligible_count = 0
    rejection_reasons = Counter()

    report_lines = []
    report_lines.append("=" * 70)
    report_lines.append(f"CAREER OS — VALIDATION AUDIT REPORT")
    report_lines.append(f"Total jobs in DB: {total}")
    report_lines.append("=" * 70)

    for i, j in enumerate(rows, 1):
        title       = (j.get("title") or "").strip()
        company     = (j.get("company") or "").strip()
        site        = (j.get("site") or "").strip()
        date_posted = (j.get("date_posted") or "N/A")
        desc        = (j.get("description") or "")
        search_kw   = (j.get("search_keyword") or "")

        # --- Extract experience signals from description ---
        exp_matches = _EXP_EXTRACT.findall(desc[:2000])
        exp_str = "; ".join(dict.fromkeys(e.strip() for e in exp_matches[:5])) if exp_matches else "None found"

        # --- Extract education signals from description ---
        edu_matches = _EDU_EXTRACT.findall(desc[:2000])
        edu_str = "; ".join(dict.fromkeys(e.strip() for e in edu_matches[:5])) if edu_matches else "None found"

        # --- Manual eligibility check (mirrors is_junk logic) ---
        t = title.lower()
        d = desc.lower()

        verdict = "✅ ELIGIBLE"
        reason = "Passed all filters"
        is_issue = False

        # Check 1: Senior title
        sm = _SENIOR_RE.search(title)
        if sm:
            verdict = "🚨 FAIL — SENIOR TITLE"
            reason = f"Title contains '{sm.group()}'"
            is_issue = True
            rejection_reasons["Senior Title Slipped Through"] += 1

        # Check 2: Experience in title (e.g. "Data Scientist - 2+ years")
        if not is_issue:
            em = _EXP_EXTRACT.search(title)
            if em:
                verdict = "🚨 FAIL — EXP IN TITLE"
                reason = f"Title contains exp requirement: '{em.group()}'"
                is_issue = True
                rejection_reasons["Exp Req in Title"] += 1

        # Check 3: High experience req in description
        if not is_issue:
            for m in exp_matches:
                nums = re.findall(r"\d+", m)
                if nums and int(nums[0]) >= 2:
                    verdict = "⚠️  WARN — 2+ YRS in DESC"
                    reason = f"Description contains: '{m}'"
                    is_issue = True
                    rejection_reasons["2+ Yrs Req in Desc (missed)"] += 1
                    break

        # Check 4: Is this the right domain?
        if not is_issue:
            REQUIRED_TERMS = [
                "ai", "ml", "machine learning", "llm", "generative", "genai",
                "nlp", "data science", "data scientist", "automation", "agentic",
                "langchain", "deep learning", "computer vision", "prompt",
                "rag", "analytics", "artificial intelligence", "data analyst"
            ]
            if not any(term in t for term in REQUIRED_TERMS):
                verdict = "⚠️  WARN — WRONG DOMAIN"
                reason = f"Title '{title}' has no AI/DS terms"
                is_issue = True
                rejection_reasons["Wrong Domain (No AI terms)"] += 1

        if not is_issue:
            eligible_count += 1

        if is_issue:
            issues.append({"index": i, "title": title, "company": company, "verdict": verdict, "reason": reason})

        report_lines.append(f"\n{'─'*70}")
        report_lines.append(f"#{i:03d}  {title}")
        report_lines.append(f"      Company    : {company}")
        report_lines.append(f"      Source     : {site}  |  Posted: {date_posted}")
        report_lines.append(f"      Search KW  : {search_kw}")
        report_lines.append(f"      Exp found  : {exp_str}")
        report_lines.append(f"      Edu found  : {edu_str}")
        report_lines.append(f"      Verdict    : {verdict}")
        report_lines.append(f"      Reason     : {reason}")

    # --- METRICS ---
    pass_rate = (eligible_count / total * 100) if total > 0 else 0
    report_lines.append("\n" + "=" * 70)
    report_lines.append("METRICS SUMMARY")
    report_lines.append("=" * 70)
    report_lines.append(f"  Jobs in DB              : {total}")
    report_lines.append(f"  Eligible (fresher-safe) : {eligible_count}")
    report_lines.append(f"  Issues flagged          : {len(issues)}")
    report_lines.append(f"  Pass rate               : {pass_rate:.1f}%")
    report_lines.append(f"  95% Target achieved     : {'YES ✅' if pass_rate >= 95 else 'NO ❌'}")
    if rejection_reasons:
        report_lines.append(f"\n  Failure Breakdown:")
        for reason, count in rejection_reasons.most_common():
            report_lines.append(f"    {reason:<40}: {count}")

    # --- ISSUES SUMMARY (brutal honesty section) ---
    if issues:
        report_lines.append("\n" + "=" * 70)
        report_lines.append("🚨 FAILURES — JOBS THAT SHOULD HAVE BEEN REJECTED")
        report_lines.append("=" * 70)
        for iss in issues:
            report_lines.append(f"  #{iss['index']:03d} {iss['title']} @ {iss['company']}")
            report_lines.append(f"       → {iss['verdict']}: {iss['reason']}")
    else:
        report_lines.append("\n✅ ZERO FAILURES — All stored jobs passed the audit.")

    report_text = "\n".join(report_lines)

    with open("audit_report.txt", "w", encoding="utf-8") as f:
        f.write(report_text)

    # Print summary to console
    print(f"\n{'='*50}")
    print(f"AUDIT COMPLETE")
    print(f"  Jobs in DB   : {total}")
    print(f"  Eligible     : {eligible_count}")
    print(f"  Issues       : {len(issues)}")
    print(f"  Pass rate    : {pass_rate:.1f}%")
    print(f"  Target (95%) : {'PASS ✅' if pass_rate >= 95 else 'FAIL ❌'}")
    print(f"{'='*50}")
    print(f"\nFull report saved to: audit_report.txt\n")

if __name__ == "__main__":
    audit()
