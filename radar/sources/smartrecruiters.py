from __future__ import annotations

from ..models import Posting, parse_dt
from .base import fetcher, probe

API = "https://api.smartrecruiters.com/v1/companies/{slug}/postings"


@fetcher("smartrecruiters")
async def fetch(client, entry: dict) -> list[Posting]:
    slug = entry["slug"]
    name = entry.get("name", slug)
    out, offset = [], 0
    while True:
        r = await client.get(API.format(slug=slug),
                             params={"limit": 100, "offset": offset})
        r.raise_for_status()
        payload = r.json()
        batch = payload.get("content", [])
        for j in batch:
            loc = j.get("location") or {}
            where = ", ".join(
                x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x
            )
            if loc.get("remote"):
                where = f"{where} (remote)" if where else "Remote"
            out.append(Posting(
                source="smartrecruiters",
                company=name,
                job_id=str(j.get("id")),
                title=j.get("name", ""),
                url=f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}",
                location=where,
                department=(j.get("department") or {}).get("label", ""),
                description=(j.get("jobAd") or {}).get("sections", {}).get(
                    "jobDescription", {}).get("text", "") or "",
                posted_at=parse_dt(j.get("releasedDate") or j.get("createdOn")),
            ))
        offset += len(batch)
        if len(batch) < 100 or offset >= payload.get("totalFound", 0):
            break
    return out


@probe("smartrecruiters")
async def probe_slug(client, slug: str) -> bool:
    """SmartRecruiters answers 200 {"totalFound": 0} for *any* slug, real or not.

    So HTTP status proves nothing here and we have to require an actual posting.
    Cost of this: a genuine SmartRecruiters customer with zero live reqs is not
    discovered. That is the right trade -- a board with no jobs is worth nothing
    today, and a false positive would silently shadow the company's real ATS.
    """
    r = await client.get(API.format(slug=slug), params={"limit": 1})
    if r.status_code != 200:
        return False
    body = r.json()
    return bool(body.get("totalFound", 0)) and bool(body.get("content"))
