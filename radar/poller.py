from __future__ import annotations

import asyncio
import re
from collections import Counter

import httpx

from . import filters
from .models import Posting
from .sources import FETCHERS, PROBES

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) intern-radar/0.1 "
      "(personal job alerting; contact via config)")


def client(cfg: dict) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=cfg.get("timeout", 25),
        follow_redirects=True,
        headers={"User-Agent": UA, "Accept": "application/json"},
        limits=httpx.Limits(max_connections=cfg.get("concurrency", 12) * 2),
    )


async def _one(sem, cl, board, cfg):
    name = board.get("name") or board.get("slug") or board.get("tenant")
    fn = FETCHERS.get(board["source"])
    if not fn:
        return name, [], f"{name}: unknown source '{board['source']}'"
    async with sem:
        for attempt in range(2):
            try:
                return name, await fn(cl, board), None
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if attempt == 0:
                    await asyncio.sleep(1.5)
                    continue
                return name, [], f"{name}: {type(e).__name__}"
            except httpx.HTTPStatusError as e:
                return name, [], f"{name}: HTTP {e.response.status_code}"
            except Exception as e:
                return name, [], f"{name}: {type(e).__name__}: {e}"


async def poll(boards: list[dict], cfg: dict):
    """Fetch every board concurrently.

    Returns (hits, errors, raw_count, reasons) where hits is a list of
    (Posting, tier) and reasons counts why everything else was dropped -- that
    counter is the only way to tell an over-tight filter from a quiet day.
    """
    sem = asyncio.Semaphore(cfg.get("concurrency", 12))
    async with client(cfg) as cl:
        results = await asyncio.gather(*[_one(sem, cl, b, cfg) for b in boards])

    hits, errors, raw, reasons = [], [], 0, Counter()
    for _name, postings, err in results:
        if err:
            errors.append(err)
        raw += len(postings)
        for p in postings:
            keep, reason = filters.matches(p, cfg)
            if keep:
                hits.append((p, reason))
            else:
                reasons[reason] += 1
    return hits, errors, raw, reasons


# --- discovery ---------------------------------------------------------------

def slug_candidates(name: str) -> list[str]:
    base = name.strip().lower()
    compact = re.sub(r"[^a-z0-9]", "", base)
    hyphen = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    noinc = re.sub(r"\b(inc|llc|ltd|limited|technologies|technology|labs|corp|"
                   r"pvt|private|india|software|systems)\b", "", base).strip()
    out = [compact, hyphen, re.sub(r"[^a-z0-9]", "", noinc),
           re.sub(r"[^a-z0-9]+", "-", noinc).strip("-")]
    seen, uniq = set(), []
    for s in out:
        if s and s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


async def discover(names: list[str], cfg: dict) -> list[dict]:
    """Probe each ATS for each company. Returns board entries that actually resolve."""
    sem = asyncio.Semaphore(cfg.get("concurrency", 12))
    found: list[dict] = []

    async def check(cl, name):
        for slug in slug_candidates(name):
            for src, pr in PROBES.items():
                async with sem:
                    try:
                        ok = await pr(cl, slug)
                    except Exception:
                        ok = False
                if ok:
                    return {"source": src, "name": name, "slug": slug}
        return None

    async with client(cfg) as cl:
        for res in await asyncio.gather(*[check(cl, n) for n in names]):
            if res:
                found.append(res)
    return found
