from __future__ import annotations

from ..models import Posting, parse_dt, strip_html
from .base import fetcher, probe

API = "https://api.lever.co/v0/postings/{slug}"


@fetcher("lever")
async def fetch(client, entry: dict) -> list[Posting]:
    slug = entry["slug"]
    name = entry.get("name", slug)
    r = await client.get(API.format(slug=slug), params={"mode": "json"})
    r.raise_for_status()
    out = []
    for j in r.json():
        cats = j.get("categories") or {}
        out.append(Posting(
            source="lever",
            company=name,
            job_id=str(j.get("id")),
            title=j.get("text", ""),
            url=j.get("hostedUrl") or j.get("applyUrl", ""),
            location=cats.get("location") or "",
            department=" / ".join(
                x for x in (cats.get("department"), cats.get("team")) if x
            ),
            description=strip_html(j.get("descriptionPlain") or j.get("description")),
            posted_at=parse_dt(j.get("createdAt")),
        ))
    return out


@probe("lever")
async def probe_slug(client, slug: str) -> bool:
    r = await client.get(API.format(slug=slug), params={"mode": "json"})
    return r.status_code == 200 and isinstance(r.json(), list)
