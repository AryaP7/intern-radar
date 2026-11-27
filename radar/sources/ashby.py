from __future__ import annotations

from ..models import Posting, parse_dt, strip_html
from .base import fetcher, probe

API = "https://api.ashbyhq.com/posting-api/job-board/{slug}"


@fetcher("ashby")
async def fetch(client, entry: dict) -> list[Posting]:
    slug = entry["slug"]
    name = entry.get("name", slug)
    r = await client.get(API.format(slug=slug), params={"includeCompensation": "true"})
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        secondary = ", ".join(
            s.get("location", "") for s in (j.get("secondaryLocations") or [])
        )
        loc = j.get("location") or ""
        if secondary:
            loc = f"{loc}; {secondary}" if loc else secondary
        out.append(Posting(
            source="ashby",
            company=name,
            job_id=str(j.get("id")),
            title=j.get("title", ""),
            url=j.get("jobUrl") or j.get("applyUrl", ""),
            location=loc,
            department=" / ".join(
                x for x in (j.get("department"), j.get("team")) if x
            ),
            description=strip_html(j.get("descriptionPlain") or j.get("descriptionHtml")),
            posted_at=parse_dt(j.get("publishedAt") or j.get("updatedAt")),
        ))
    return out


@probe("ashby")
async def probe_slug(client, slug: str) -> bool:
    r = await client.get(API.format(slug=slug))
    return r.status_code == 200 and isinstance(r.json().get("jobs"), list)
