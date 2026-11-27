"""Hacker News 'Ask HN: Who is hiring?' - the genuinely un-syndicated channel.

These roles are posted by engineers and founders in a monthly thread and mostly
never reach LinkedIn at all. Small teams, low applicant counts, direct email in
the post. This is the closest real thing to the 'hidden job market'.
"""
from __future__ import annotations

from ..models import Posting, parse_dt, strip_html
from .base import fetcher

SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
ITEM = "https://hn.algolia.com/api/v1/items/{id}"


@fetcher("hn")
async def fetch(client, entry: dict) -> list[Posting]:
    months = int(entry.get("months", 2))
    r = await client.get(SEARCH, params={"tags": "story,author_whoishiring",
                                         "query": "who is hiring",
                                         "hitsPerPage": 12})
    r.raise_for_status()
    threads = [h for h in r.json().get("hits", [])
               if "who is hiring" in (h.get("title") or "").lower()][:months]

    out = []
    for th in threads:
        tr = await client.get(ITEM.format(id=th["objectID"]))
        if tr.status_code != 200:
            continue
        for c in (tr.json().get("children") or []):
            body = strip_html(c.get("text"))
            if not body:
                continue
            # First line of a whoishiring post is conventionally the company header.
            header = body.split("|")[0][:90].strip()
            out.append(Posting(
                source="hn",
                company=header or "HN",
                job_id=str(c.get("id")),
                title=" | ".join(body.split("|")[:3])[:160],
                url=f"https://news.ycombinator.com/item?id={c.get('id')}",
                location=" ".join(body.split("|")[1:3])[:120],
                description=body,
                posted_at=parse_dt(c.get("created_at")),
            ))
    return out
