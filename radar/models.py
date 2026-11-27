from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Posting:
    """One job posting, normalised across every ATS we read."""

    source: str          # greenhouse | lever | ashby | smartrecruiters | recruitee | workday | hn
    company: str         # display name
    job_id: str          # stable id from the source
    title: str
    url: str
    location: str = ""
    department: str = ""
    description: str = ""
    posted_at: datetime | None = None      # when the company published it
    first_seen: datetime = field(default_factory=_now)

    @property
    def key(self) -> str:
        raw = f"{self.source}|{self.company}|{self.job_id}".lower()
        return hashlib.sha1(raw.encode()).hexdigest()[:16]

    @property
    def lead_hours(self) -> float | None:
        """Hours between the company publishing and us seeing it.

        This is the number that proves the edge. Low = you are early.
        """
        if not self.posted_at:
            return None
        delta = self.first_seen - self.posted_at
        return round(delta.total_seconds() / 3600.0, 2)

    def text_blob(self) -> str:
        return " ".join([self.title, self.department, self.location, self.description[:4000]])


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#39;", "'")
    s = s.replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")
    return _WS.sub(" ", _TAG.sub(" ", s)).strip()


def parse_dt(value) -> datetime | None:
    """Best-effort timestamp parsing across the ATS zoo (ISO strings, epoch ms, epoch s)."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)):
        # Lever and Workday hand back epoch milliseconds.
        seconds = value / 1000.0 if value > 1e11 else float(value)
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str):
        raw = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    dt = datetime.strptime(raw, fmt)
                    break
                except ValueError:
                    continue
            else:
                return None
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None
