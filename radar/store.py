from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Posting, parse_dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    key         TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    company     TEXT NOT NULL,
    job_id      TEXT NOT NULL,
    title       TEXT NOT NULL,
    url         TEXT NOT NULL,
    location    TEXT,
    department  TEXT,
    description TEXT,
    posted_at   TEXT,
    first_seen  TEXT NOT NULL,
    score       REAL DEFAULT 0,
    notified    INTEGER DEFAULT 0,
    applied     INTEGER DEFAULT 0,
    backfill    INTEGER DEFAULT 0,
    referral    TEXT
);
CREATE INDEX IF NOT EXISTS idx_first_seen ON jobs(first_seen DESC);
CREATE INDEX IF NOT EXISTS idx_notified   ON jobs(notified);
CREATE TABLE IF NOT EXISTS polls (
    ts TEXT PRIMARY KEY, boards INTEGER, seen INTEGER, new INTEGER, errors TEXT
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def upsert(self, p: Posting, score: float, backfill: bool = False) -> bool:
        """Insert if unseen. Returns True when this is genuinely new.

        The dedupe key is (source, company, job_id) hashed - a company editing a
        posting title does not re-alert you, but a genuine repost does.
        """
        cur = self.db.execute("SELECT 1 FROM jobs WHERE key = ?", (p.key,))
        if cur.fetchone():
            return False
        self.db.execute(
            "INSERT INTO jobs (key, source, company, job_id, title, url, location,"
            " department, description, posted_at, first_seen, score, backfill)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.key, p.source, p.company, p.job_id, p.title, p.url, p.location,
             p.department, p.description[:20000],
             p.posted_at.isoformat() if p.posted_at else None,
             p.first_seen.isoformat(), score, int(backfill)),
        )
        self.db.commit()
        return True

    def unnotified(self) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM jobs WHERE notified = 0 ORDER BY score DESC, first_seen DESC"
        ).fetchall()

    def mark_notified(self, keys: list[str]) -> None:
        self.db.executemany("UPDATE jobs SET notified = 1 WHERE key = ?",
                            [(k,) for k in keys])
        self.db.commit()

    def recent(self, hours: float = 24, limit: int = 200) -> list[sqlite3.Row]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        return self.db.execute(
            "SELECT * FROM jobs WHERE first_seen >= ? ORDER BY score DESC, first_seen DESC"
            " LIMIT ?", (cutoff, limit)).fetchall()

    def get(self, key_prefix: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM jobs WHERE key LIKE ? LIMIT 1", (key_prefix + "%",)).fetchone()

    def set_referral(self, key: str, payload: dict) -> None:
        self.db.execute("UPDATE jobs SET referral = ? WHERE key = ?",
                        (json.dumps(payload), key))
        self.db.commit()

    def log_poll(self, boards: int, seen: int, new: int, errors: list[str]) -> None:
        self.db.execute("INSERT OR REPLACE INTO polls VALUES (?,?,?,?,?)",
                        (datetime.now(timezone.utc).isoformat(), boards, seen, new,
                         json.dumps(errors[:50])))
        self.db.commit()

    def stats(self) -> dict:
        row = self.db.execute(
            "SELECT COUNT(*) n, MIN(first_seen) since FROM jobs").fetchone()
        leads = [
            (parse_dt(r["first_seen"]) - parse_dt(r["posted_at"])).total_seconds() / 3600
            for r in self.db.execute(
                "SELECT first_seen, posted_at FROM jobs WHERE posted_at IS NOT NULL"
                " AND backfill = 0 ORDER BY first_seen DESC LIMIT 500").fetchall()
            if parse_dt(r["posted_at"])
        ]
        leads.sort()
        median = leads[len(leads) // 2] if leads else None
        n_live = self.db.execute(
            "SELECT COUNT(*) n FROM jobs WHERE backfill = 0").fetchone()["n"]
        return {"tracked": row["n"], "since": row["since"],
                "measured_live": n_live,
                "median_lead_hours": round(median, 1) if median is not None else None}

    def is_first_poll(self) -> bool:
        return self.db.execute("SELECT COUNT(*) n FROM polls").fetchone()["n"] == 0
