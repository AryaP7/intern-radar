"""Match + score.

Two-tier matching. The title is the trustworthy signal; a job description is not,
because almost every JD mentions "internship" somewhere (benefits blurbs, EEO
boilerplate, "we also run an internship program"). Matching on any description
mention floods you with senior roles, which defeats the whole point -- the tool
is only useful if you trust it enough to act on an alert within the hour.

So: a title match is accepted outright. A description-only match must clear a
much stronger bar -- language that can only appear when the requisition itself
is an internship or new-grad seat.

Scoring is about *competition*, not prestige. A posting is worth something to you
in proportion to how few other applicants have seen it yet.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .models import Posting

# Tier 1 -- title / department. Broad is fine here.
INTERN = re.compile(
    r"\b(intern|interns|internship|internships|co-?op|industrial trainee|"
    r"apprentice(ship)?|summer analyst|summer associate|new ?grad|"
    r"graduate (programme?|analyst|engineer|scheme|trainee)|campus hire|"
    r"university (grad|graduate|program)|entry[ -]level|early[ -]career|"
    r"trainee|fresher|student (developer|researcher|worker)|"
    r"research (intern|scholar)|working student|placement student)\b", re.I)

# Tier 2 -- description only. Language that only shows up when the req IS the role.
DESC_STRONG = re.compile(
    r"(\bthis internship\b|\bthe internship (will|is|runs|lasts)|"
    r"\binternship (program|programme|position|role|opportunity|duration|period|cohort)\b|"
    r"\bintern (position|role|programme|program|cohort)\b|"
    r"\bas an intern\b|\bsummer 20\d\d\b[^.]{0,40}\bintern|"
    r"\b20\d\d (summer |winter |spring )?intern(ship)?\b|"
    r"\bcurrently (enrolled|pursuing)\b|\bexpected graduation\b|"
    r"\bgraduating in (20\d\d|the)\b|\bpursuing (a |an )?(bachelor|master|b\.?tech|b\.?e\.?|degree)\b|"
    r"\bpenultimate year\b|\bfinal[- ]year student\b)", re.I)

# Titles that are plainly not for a student, even when the body says "intern".
SENIOR = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|manager|director|head of|vp|vice president|"
    r"architect|distinguished|fellow|expert|specialist ii|iii|iv)\b", re.I)

# "(3-5 Years)", "5+ years" in a title is decisive -- no internship advertises that.
YEARS_IN_TITLE = re.compile(r"\b\d+\s*\+?\s*(?:-|to|–)?\s*\d*\s*\+?\s*yrs?\b|"
                            r"\b\d+\s*\+?\s*(?:-|to|–)?\s*\d*\s*\+?\s*years?\b", re.I)

# Matches the intern regex but is not what you want.
NOISE = re.compile(r"\b(intern(al)? (audit|medicine|communications)|nursing|"
                   r"clinical rotation|teacher trainee|sales trainee|counsell?or|"
                   r"management trainee - (sales|retail)|prospect application)\b", re.I)


RUNS_PROGRAM = re.compile(r"(intern(ship)?|graduate)\s+(program|programme)", re.I)


# A req that names its cycle ("Summer 2027", "2027 Start") is live no matter how
# long ago it was first published -- big companies open the next cycle early and
# leave the posting up. Age must not be allowed to cull those.
CYCLE = re.compile(r"\b(?:summer|winter|spring|fall|autumn)\s+(20\d\d)\b|\b(20\d\d)\s+(?:start|intake|cohort|batch|grad)", re.I)
TITLE_YEAR = re.compile(r"\b(20\d\d)\b")


def names_live_cycle(p: Posting) -> bool:
    year = datetime.now(timezone.utc).year
    found = [y for m in CYCLE.findall(f"{p.title} {p.description[:3000]}")
             for y in m if y]
    found += TITLE_YEAR.findall(p.title)
    return any(int(y) >= year for y in found)


def location_hit(p: Posting, locs) -> bool:
    where = f"{p.location} {p.title}".lower()
    return any(l.lower() in where for l in locs)


def _hours_old(p: Posting) -> float:
    if not p.posted_at:
        # Unknown age must not out-rank a known-fresh post, and must not be
        # silently dropped by the staleness gate either.
        return 72.0
    return max(0.0, (datetime.now(timezone.utc) - p.posted_at).total_seconds() / 3600)


def matches(p: Posting, cfg: dict) -> tuple[bool, str]:
    """Returns (keep, reason). The reason string makes `--explain` possible."""
    title_dept = f"{p.title} {p.department}"

    if NOISE.search(title_dept):
        return False, "noise"
    if YEARS_IN_TITLE.search(p.title):
        return False, "experience in title"

    title_intern = bool(INTERN.search(title_dept))
    if SENIOR.search(p.title):
        # "Associate Product Manager, New Grad" is a new-grad seat that happens to
        # contain "Manager" -- the intern token wins. The exception is a title like
        # "Solution Architect Manager - Intern Program", where "intern" modifies a
        # programme the senior person would *run*, not the seat being offered.
        if not title_intern or RUNS_PROGRAM.search(p.title):
            return False, "senior title"

    # Age gates validity only for genuinely dead reqs. A "Summer 2027 Intern" posted
    # eight months out is wide open -- freshness belongs in the score, not the filter.
    max_age = cfg.get("max_age_days")
    if (max_age and p.posted_at and _hours_old(p) > max_age * 24
            and not names_live_cycle(p)):
        return False, f"older than {max_age}d"

    if title_intern:
        tier = "title"
    elif cfg.get("search_description", True) and DESC_STRONG.search(p.description[:6000]):
        tier = "description"
    else:
        return False, "no intern signal"

    hay = p.text_blob()
    excl = cfg.get("exclude_keywords") or []
    if excl and re.search("|".join(re.escape(k) for k in excl), hay, re.I):
        return False, "excluded keyword"

    req = cfg.get("require_keywords") or []
    if req and not re.search("|".join(re.escape(k) for k in req), hay, re.I):
        return False, "missing required keyword"

    # Location is a *preference* by default. Hard-filtering it threw away 158 of 251
    # real intern reqs in testing -- the wrong trade when a remote or relocating role
    # is still worth a look. Set `location_mode: filter` to make it a hard cut.
    if cfg.get("location_mode", "prefer") == "filter":
        locs = cfg.get("locations") or []
        if locs and p.location and not location_hit(p, locs):
            return False, "location"

    return True, tier


def score(p: Posting, cfg: dict, tier: str = "title") -> float:
    """0-100. Higher = act on it sooner."""
    s = 45.0

    age = _hours_old(p)
    if age <= 1:
        s += 32
    elif age <= 6:
        s += 26
    elif age <= 24:
        s += 18
    elif age <= 72:
        s += 10
    elif age > 24 * 21:
        s -= 12

    # A title match is a sure thing; a body-only match is a maybe. Say so.
    if tier == "description":
        s -= 10

    # Channels LinkedIn never mirrors, so the applicant pool is a fraction.
    s += {"hn": 12, "recruitee": 6, "ashby": 4, "lever": 2}.get(p.source, 0)

    locs = cfg.get("locations") or []
    if locs:
        if location_hit(p, locs):
            s += float(cfg.get("location_boost", 12))
        elif p.location:
            s -= float(cfg.get("location_penalty", 8))

    hay = p.text_blob()
    for kw, w in (cfg.get("boost_keywords") or {}).items():
        if re.search(re.escape(kw), hay, re.I):
            s += float(w)

    # A direct email in the post is a referral path you can walk today.
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", p.description):
        s += 8
    if re.search(r"\b(reach out to|email|contact) (me|us)\b", p.description, re.I):
        s += 4
    if re.search(r"\b(rolling|first[- ]come|applications? close|deadline)\b",
                 p.description, re.I):
        s += 5

    return round(max(0.0, min(100.0, s)), 1)
