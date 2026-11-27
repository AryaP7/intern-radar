"""Workday CXS boards.

Where most large-company intern requisitions actually live. Config entry needs
the tenant, the career-site name, and the wd shard, e.g.

    - source: workday
      name: NVIDIA
      tenant: nvidia
      site: NVIDIAExternalCareerSite
      wd: 5
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from ..models import Posting
from .base import fetcher, probe

API = "https://{tenant}.wd{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
VIEW = "https://{tenant}.wd{wd}.myworkdayjobs.com/en-US/{site}{path}"

_REL = re.compile(r"(\d+)\+?\s*(day|hour|month)", re.I)


def _posted_on(text: str | None) -> datetime | None:
    """Workday reports 'Posted 3 Days Ago', not a timestamp.

    We resolve to a coarse date. Anything at day-granularity is still enough to
    rank freshness; treat 'Posted 30+ Days Ago' as a floor, not a fact.
    """
    if not text:
        return None
    now = datetime.now(timezone.utc)
    low = text.lower()
    if "today" in low:
        # Midpoint of the day, not this instant. Claiming 0m-old for a
        # day-granularity source would out-rank sources that publish real
        # timestamps, which is exactly backwards.
        return now - timedelta(hours=12)
    if "yesterday" in low:
        return now - timedelta(days=1, hours=12)
    m = _REL.search(low)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    delta = {"hour": timedelta(hours=n), "day": timedelta(days=n),
             "month": timedelta(days=30 * n)}[unit]
    return now - delta


@fetcher("workday")
async def fetch(client, entry: dict) -> list[Posting]:
    tenant, site, wd = entry["tenant"], entry["site"], entry.get("wd", 5)
    name = entry.get("name", tenant)
    search = entry.get("search", "")
    url = API.format(tenant=tenant, site=site, wd=wd)
    out, offset = [], 0
    while offset < entry.get("max", 400):
        r = await client.post(url, json={"appliedFacets": {}, "limit": 20,
                                         "offset": offset, "searchText": search},
                              headers={"Accept": "application/json"})
        r.raise_for_status()
        payload = r.json()
        batch = payload.get("jobPostings", [])
        for j in batch:
            path = j.get("externalPath", "")
            out.append(Posting(
                source="workday",
                company=name,
                job_id=j.get("bulletFields", [path])[0] if j.get("bulletFields") else path,
                title=j.get("title", ""),
                url=VIEW.format(tenant=tenant, site=site, wd=wd, path=path),
                location=j.get("locationsText", ""),
                posted_at=_posted_on(j.get("postedOn")),
            ))
        offset += len(batch)
        if len(batch) < 20 or offset >= payload.get("total", 0):
            break
    return out


@probe("workday")
async def probe_slug(client, slug: str) -> bool:
    """Probing needs tenant+site, which we cannot guess. Discovery skips Workday."""
    return False
