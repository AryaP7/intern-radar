from __future__ import annotations

from ..models import Posting, parse_dt, strip_html
from .base import fetcher, probe

API = "https://{slug}.recruitee.com/api/offers/"


@fetcher("recruitee")
async def fetch(client, entry: dict) -> list[Posting]:
    slug = entry["slug"]
    name = entry.get("name", slug)
    r = await client.get(API.format(slug=slug))
    r.raise_for_status()
    out = []
    for j in r.json().get("offers", []):
        out.append(Posting(
            source="recruitee",
            company=name,
            job_id=str(j.get("id")),
            title=j.get("title", ""),
            url=j.get("careers_url") or j.get("careers_apply_url", ""),
            location=j.get("location") or j.get("city") or "",
            department=j.get("department") or "",
            description=strip_html(j.get("description")),
            posted_at=parse_dt(j.get("published_at") or j.get("created_at")),
        ))
    return out


@probe("recruitee")
async def probe_slug(client, slug: str) -> bool:
    r = await client.get(API.format(slug=slug))
    return r.status_code == 200 and isinstance(r.json().get("offers"), list)
