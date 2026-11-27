from __future__ import annotations

import html
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.table import Table

console = Console()

DISCORD_MAX_EMBEDS = 10      # hard API limit per message
DISCORD_MAX_MESSAGES = 3     # cap the burst; a 40-embed spam is worse than a summary


def print_table(rows, title="new postings") -> None:
    if not rows:
        console.print(f"[dim]no {title}[/dim]")
        return
    t = Table(title=title, header_style="bold", show_lines=False)
    t.add_column("score", justify="right", width=5)
    t.add_column("age", justify="right", width=6)
    t.add_column("company", max_width=22, overflow="ellipsis")
    t.add_column("title", max_width=46, overflow="ellipsis")
    t.add_column("location", max_width=22, overflow="ellipsis")
    t.add_column("src", width=6)
    t.add_column("id", width=8)
    for r in rows:
        t.add_row(f"{r['score']:.0f}", _age(r["posted_at"]), r["company"], r["title"],
                  r["location"] or "-", r["source"], r["key"][:8])
    console.print(t)


def _age(posted_at: str | None) -> str:
    from .models import parse_dt
    dt = parse_dt(posted_at)
    if not dt:
        return "?"
    h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
    if h < 1:
        return f"{int(h * 60)}m"
    if h < 48:
        return f"{int(h)}h"
    return f"{int(h // 24)}d"


def toast(title: str, message: str) -> None:
    """Windows balloon notification with no third-party dependency.

    A no-op off Windows -- in a Linux container there is no desktop to notify and
    no powershell to call, and Discord is the delivery channel there anyway.
    """
    if not sys.platform.startswith("win"):
        return
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$n = New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon = [System.Drawing.SystemIcons]::Information;"
        "$n.Visible = $true;"
        f"$n.ShowBalloonTip(10000, '{_ps(title)}', '{_ps(message)}', 'Info');"
        "Start-Sleep -Seconds 6; $n.Dispose()"
    )
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden",
                          "-Command", ps],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def _ps(s: str) -> str:
    return s.replace("'", "''").replace("\n", " ")[:220]


# --- Discord / Slack ---------------------------------------------------------

def _color(score: float) -> int:
    if score >= 75:
        return 0x2ECC71      # green  - drop what you are doing
    if score >= 60:
        return 0x3498DB      # blue   - worth a look today
    return 0x95A5A6          # grey   - logged, not urgent


def _embed(r) -> dict:
    bits = [b for b in (r["company"], r["location"] or None) if b]
    return {
        "title": (r["title"] or "untitled")[:250],
        "url": r["url"] or None,
        "color": _color(r["score"]),
        "description": " - ".join(bits)[:400],
        "fields": [
            {"name": "score", "value": f"{r['score']:.0f}", "inline": True},
            {"name": "posted", "value": f"{_age(r['posted_at'])} ago", "inline": True},
            {"name": "via", "value": r["source"], "inline": True},
        ],
        "footer": {"text": f"radar brief {r['key'][:8]}"},
    }


def _post(url: str, payload: dict) -> bool:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "intern-radar/0.1"})
    for attempt in range(3):
        try:
            urllib.request.urlopen(req, timeout=20).read()
            return True
        except urllib.error.HTTPError as e:
            if e.code == 429:
                # Discord tells us exactly how long to wait; obey it rather than guess.
                try:
                    wait = float(json.loads(e.read()).get("retry_after", 2))
                except Exception:
                    wait = 2.0
                time.sleep(min(wait, 10) + 0.25)
                continue
            console.print(f"[yellow]webhook HTTP {e.code}: "
                          f"{e.read()[:200].decode(errors='replace')}[/yellow]")
            return False
        except Exception as e:
            console.print(f"[yellow]webhook failed: {type(e).__name__}: {e}[/yellow]")
            return False
    return False


def webhook(cfg: dict, rows) -> None:
    """Push new postings to Discord (rich embeds) or Slack (text)."""
    url = os.environ.get("RADAR_WEBHOOK_URL") or cfg.get("webhook_url") or ""
    if not url or not rows:
        return

    if "discord" not in url:
        lines = [f"*{r['score']:.0f}* {r['company']} - {r['title']}\n{r['url']}"
                 for r in rows[:10]]
        _post(url, {"text": f"*{len(rows)} new intern posting(s)*\n\n"
                            + "\n\n".join(lines)})
        return

    uid = str(cfg.get("discord_user_id") or "").strip()
    ping_at = float(cfg.get("ping_min_score", 70))
    worth_pinging = [r for r in rows if r["score"] >= ping_at]

    # Only a numeric id produces an actual notification. A bare "@handle" renders
    # as plain text, which looks like a ping and silently is not one -- so if the
    # id is missing we say so in the message rather than faking it.
    if not worth_pinging:
        who = ""
    elif uid:
        who = f"<@{uid}> "
    else:
        who = "(set discord_user_id to get pinged) "

    headline = (f"{who}**{len(rows)} new intern posting(s)**"
                + (f" - {len(worth_pinging)} above {ping_at:.0f}"
                   if worth_pinging else ""))

    batches = [rows[i:i + DISCORD_MAX_EMBEDS]
               for i in range(0, len(rows), DISCORD_MAX_EMBEDS)][:DISCORD_MAX_MESSAGES]
    shown = sum(len(b) for b in batches)

    for n, batch in enumerate(batches):
        content = headline if n == 0 else ""
        if n == len(batches) - 1 and shown < len(rows):
            content = (content + f"\n...and {len(rows) - shown} more - "
                                 f"`radar list` for the rest").strip()
        _post(url, {
            "content": content or None,
            "embeds": [_embed(r) for r in batch],
            # Explicit and restrictive: a job description containing "@everyone"
            # must never be able to turn this into a mass ping.
            "allowed_mentions": {"parse": [], "users": [uid] if uid else []},
        })
        time.sleep(0.4)


def write_digest(rows, path: Path) -> Path:
    cards = []
    for r in rows:
        cards.append(f"""
        <article>
          <div class="row"><span class="score">{r['score']:.0f}</span>
          <h2><a href="{html.escape(r['url'])}">{html.escape(r['title'])}</a></h2></div>
          <p class="meta">{html.escape(r['company'])} - {html.escape(r['location'] or 'n/a')}
             - {html.escape(r['source'])} - posted {_age(r['posted_at'])} ago</p>
          <p class="id">radar brief {r['key'][:8]}</p>
        </article>""")
    doc = f"""<!doctype html><meta charset="utf-8">
<title>intern radar - {datetime.now().strftime('%d %b %H:%M')}</title>
<style>
 :root {{ color-scheme: light dark; --bg:#fff; --fg:#111; --mut:#666; --line:#e5e5e5; --hi:#0a7; }}
 @media (prefers-color-scheme: dark) {{ :root {{ --bg:#111; --fg:#eee; --mut:#999; --line:#2a2a2a; }} }}
 body {{ background:var(--bg); color:var(--fg); font:15px/1.5 ui-sans-serif,system-ui,sans-serif;
        max-width:820px; margin:2rem auto; padding:0 1rem; }}
 article {{ border-bottom:1px solid var(--line); padding:.9rem 0; }}
 .row {{ display:flex; gap:.7rem; align-items:baseline; }}
 h2 {{ font-size:1rem; margin:0; font-weight:600; }}
 a {{ color:var(--fg); }} .score {{ color:var(--hi); font-weight:700; min-width:2ch; }}
 .meta {{ color:var(--mut); margin:.25rem 0 0; font-size:.85rem; }}
 .id {{ color:var(--mut); font-family:ui-monospace,monospace; font-size:.75rem; margin:.2rem 0 0; }}
</style>
<h1>intern radar</h1>
<p class="meta">{len(rows)} postings - generated {datetime.now().strftime('%d %b %Y %H:%M')}</p>
{''.join(cards)}"""
    path.write_text(doc, encoding="utf-8")
    return path
