from __future__ import annotations

from ..models import Posting, parse_dt, strip_html
from .base import fetcher, probe

API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"


@fetcher("greenhouse")
async def fetch(client, entry: dict) -> list[Posting]:
    slug = entry["slug"]
    name = entry.get("name", slug)
    r = await client.get(API.format(slug=slug), params={"content": "true"})
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        offices = j.get("offices") or []
        loc = (j.get("location") or {}).get("name") or ", ".join(
            o.get("name", "") for o in offices
        )
        depts = j.get("departments") or []
        out.append(Posting(
            source="greenhouse",
            company=name,
            job_id=str(j.get("id")),
            title=j.get("title", ""),
            url=j.get("absolute_url", ""),
            location=loc,
            department=", ".join(d.get("name", "") for d in depts),
            description=strip_html(j.get("content")),
            posted_at=parse_dt(j.get("first_published") or j.get("updated_at")),
        ))
    return out


@probe("greenhouse")
async def probe_slug(client, slug: str) -> bool:
    r = await client.get(API.format(slug=slug))
    return r.status_code == 200 and isinstance(r.json().get("jobs"), list)
