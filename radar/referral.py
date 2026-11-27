"""Referral packet builder.

What a referral actually buys you: your application leaves the general pile and
lands in front of a human, usually with an internal note attached. At most firms
that is the single highest-leverage step, because resume screening is where the
overwhelming majority of candidates are cut. It does not remove the interviews -
referred candidates still sit the same OA and the same technical loop, and a
referrer who vouches for someone who then bombs pays a real reputational cost.
So: use this to get read, not to get waved through.

Nothing here scrapes anyone. It builds LinkedIn search deep-links that you open
and act on yourself, plus a first-draft message you should edit before sending.
"""
from __future__ import annotations

import re
from urllib.parse import quote_plus

PEOPLE = "https://www.linkedin.com/search/results/people/?keywords={q}"
SCHOOL = "https://www.linkedin.com/school/{slug}/people/?keywords={q}"
COMPANY = "https://www.linkedin.com/company/{slug}/people/?keywords={q}"


def _team_hint(title: str, department: str) -> str:
    dept = (department or "").split("/")[0].strip()
    if dept:
        return dept
    m = re.search(r"\b(software|data|machine learning|ml|quant|research|security|"
                  r"platform|infra|backend|frontend|product|design|analytics)\b",
                  title, re.I)
    return m.group(1) if m else "engineering"


def build(job: dict, cfg: dict) -> dict:
    company = job["company"]
    title = job["title"]
    team = _team_hint(title, job.get("department") or "")
    me = cfg.get("you") or {}
    school = me.get("school_linkedin_slug")
    # Unfilled fields become loud placeholders rather than silent gaps -- an
    # empty name renders "I'm , a student", which you would send once and regret.
    school_name = me.get("school") or "[YOUR SCHOOL]"
    you = me.get("name") or "[YOUR NAME]"
    pitch = me.get("one_line") or ""

    searches = [
        {"who": "University / campus recruiter",
         "why": "Owns the intern req end to end and can move your resume the same day.",
         "url": PEOPLE.format(q=quote_plus(f"{company} university recruiter intern"))},
        {"who": "Technical recruiter",
         "why": "Fallback when there is no dedicated campus function.",
         "url": PEOPLE.format(q=quote_plus(f"{company} technical recruiter"))},
        {"who": f"Engineers on the {team} team",
         "why": "Most companies pay a referral bonus, so a warm IC has an incentive to say yes.",
         "url": PEOPLE.format(q=quote_plus(f"{company} {team} engineer"))},
        {"who": "Last year's interns",
         "why": "Highest reply rate of anyone on this list - they were you 12 months ago.",
         "url": PEOPLE.format(q=quote_plus(f"{company} intern {team}"))},
    ]
    if school:
        searches.insert(0, {
            "who": f"{school_name} alumni at {company}",
            "why": "Shared-school cold outreach converts several times better than generic.",
            "url": SCHOOL.format(slug=school, q=quote_plus(company))})

    slug = re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")
    searches.append({
        "who": f"Anyone at {company} (company page)",
        "why": "Use if the keyword searches are too noisy.",
        "url": COMPANY.format(slug=slug, q=quote_plus("intern"))})

    connect_note = (
        f"Hi - {school_name} student, applying to the {title} role at {company}. "
        f"Would love 5 min on what the {team} team actually works on."
    )[:200]

    dm = f"""Hi {{name}},

I saw {company} just opened {title} ({job.get('location') or 'your team'}) - it went up {_freshness(job)}.
{pitch or f"I'm {you}, a student working on " + team + "."}

Two things I'd value more than a referral:
1. Is this req for your team, or a different group?
2. What separates the interns who convert to full-time from the ones who don't?

If after that you think I'm a fit, I'd be grateful for a referral - and if you don't, no hard feelings, the answers alone help.

Link to the posting: {job.get('url')}

Thanks,
{you}"""

    return {
        "incomplete": [k for k in ("name", "school", "one_line") if not me.get(k)],
        "company": company,
        "title": title,
        "url": job.get("url"),
        "searches": searches,
        "connect_note": connect_note,
        "message": dm,
        "sequence": [
            "Day 0  - apply through the official link first; a referral attached to a "
            "non-existent application does nothing.",
            "Day 0  - send 3-5 connection requests with the note above. Do not pitch yet.",
            "Day 1-2 - on accept, send the longer message. Ask the two questions, not for the job.",
            "Day 4  - one follow-up if silent. One. Then move on to the next company.",
        ],
    }


def _freshness(job: dict) -> str:
    from .models import parse_dt
    from datetime import datetime, timezone
    posted = parse_dt(job.get("posted_at"))
    if not posted:
        return "recently"
    hrs = (datetime.now(timezone.utc) - posted).total_seconds() / 3600
    if hrs < 24:
        return "today"
    if hrs < 48:
        return "yesterday"
    return f"{int(hrs // 24)} days ago"
