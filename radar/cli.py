from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from . import filters, notify, poller, referral
from .config import (DEFAULT_BOARDS, digest_path, load_boards, load_config,
                     save_boards)
from .store import Store

console = Console()


def _run_poll(cfg, boards, quiet=False, explain=False) -> list:
    store = Store(Path(cfg["db"]))
    backfill = store.is_first_poll()
    t0 = time.time()
    hits, errors, raw, reasons = asyncio.run(poller.poll(boards, cfg))

    fresh, below = [], 0
    for p, tier in hits:
        s = filters.score(p, cfg, tier)
        is_new = store.upsert(p, s, backfill=backfill)
        if s < cfg.get("min_score", 0):
            below += 1
            # Kept and searchable via `radar list`, just not worth waking you up for.
            store.mark_notified([p.key])
        elif is_new:
            fresh.append(p)
    store.log_poll(len(boards), raw, len(fresh), errors)

    if not quiet:
        console.print(
            f"[dim]{len(boards)} boards | {raw} postings scanned | {len(hits)} intern-matched"
            f" | {below} below min_score | [bold]{len(fresh)} new[/bold]"
            f" | {time.time() - t0:.1f}s | {len(errors)} board error(s)[/dim]")
        if explain:
            console.print("[dim]dropped: " + ", ".join(
                f"{k}={v}" for k, v in reasons.most_common()) + "[/dim]")
        if errors and cfg.get("verbose_errors"):
            for e in errors[:15]:
                console.print(f"  [yellow]{e}[/yellow]")

    pending = store.unnotified()
    if pending:
        notify.print_table(pending, "new since last alert")
        if backfill:
            # First run against an empty database -- every posting on earth looks
            # "new". That is a baseline, not news, so it is recorded silently.
            # Without this a fresh deploy opens with a 365-posting alert storm.
            console.print(f"[dim]first run: {len(pending)} postings recorded as "
                          f"baseline, no alert sent. Real alerts start next poll."
                          f"[/dim]")
        else:
            notify.webhook(cfg, pending)
            if cfg.get("desktop_toast", True):
                top = pending[0]
                notify.toast(f"{len(pending)} new intern role(s)",
                             f"{top['company']}: {top['title']}")
        notify.write_digest(store.recent(hours=cfg.get("digest_hours", 72)),
                            digest_path(cfg))
        store.mark_notified([r["key"] for r in pending])
    return pending


def cmd_poll(args, cfg):
    boards = load_boards(args.boards)
    if not boards:
        console.print("[red]no boards configured - run `radar discover` first[/red]")
        return 1
    _run_poll(cfg, boards, explain=args.explain)
    return 0


def cmd_watch(args, cfg):
    boards = load_boards(args.boards)
    interval = args.interval or cfg.get("interval_seconds", 600)
    console.print(f"[green]watching {len(boards)} boards every {interval}s "
                  f"- ctrl-c to stop[/green]")
    while True:
        try:
            _run_poll(cfg, boards)
        except KeyboardInterrupt:
            return 0
        except Exception as e:
            console.print(f"[red]poll failed: {type(e).__name__}: {e}[/red]")
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            return 0


def cmd_discover(args, cfg):
    names = list(args.names)
    if args.from_file:
        names += [l.strip() for l in Path(args.from_file).read_text(
            encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    if not names:
        console.print("[red]give company names, or --from-file[/red]")
        return 1

    console.print(f"[dim]probing {len(names)} companies across "
                  f"{len(poller.PROBES)} ATS platforms...[/dim]")
    found = asyncio.run(poller.discover(names, cfg))

    existing = load_boards(args.boards)
    known = {(b.get("source"), b.get("slug")) for b in existing}
    added = [f for f in found if (f["source"], f["slug"]) not in known]

    for f in found:
        console.print(f"  [green]+[/green] {f['name']:<28} {f['source']}:{f['slug']}")
    missing = {n for n in names} - {f["name"] for f in found}
    for m in sorted(missing):
        console.print(f"  [dim]|[/dim] [dim]{m:<28} no public board found[/dim]")

    if added and not args.dry_run:
        save_boards(existing + added, args.boards)
        console.print(f"[green]added {len(added)} board(s) to "
                      f"{args.boards or DEFAULT_BOARDS}[/green]")
    return 0


def cmd_list(args, cfg):
    store = Store(Path(cfg["db"]))
    rows = store.recent(hours=args.hours, limit=args.limit)
    notify.print_table(rows, f"tracked in the last {args.hours}h")
    st = store.stats()
    lead = st["median_lead_hours"]
    console.print(
        f"[dim]{st['tracked']} tracked | {st['measured_live']} caught live "
        f"(the rest was first-run backfill)"
        + (f" | median lead: {lead}h behind the company's own publish time"
           if lead is not None else " | no lead-time samples yet") + "[/dim]")
    return 0


def cmd_brief(args, cfg):
    store = Store(Path(cfg["db"]))
    row = store.get(args.key)
    if not row:
        console.print(f"[red]no posting matching id '{args.key}'[/red]")
        return 1
    job = dict(row)
    packet = referral.build(job, cfg)
    store.set_referral(job["key"], packet)

    console.print(Panel(f"[bold]{packet['title']}[/bold]\n{packet['company']}"
                        f" | {job['location'] or 'n/a'}\n{packet['url']}",
                        title="posting", expand=False))
    console.print("\n[bold]who to contact[/bold]")
    for s in packet["searches"]:
        console.print(f"  [cyan]{s['who']}[/cyan]\n    {s['why']}\n    {s['url']}")
    console.print("\n[bold]connection note (<=200 chars)[/bold]")
    console.print(Panel(packet["connect_note"], expand=False))
    console.print("[bold]follow-up message[/bold]")
    console.print(Panel(packet["message"], expand=False))
    if packet["incomplete"]:
        console.print("\n[yellow]fill in you."
                      + ", you.".join(packet["incomplete"])
                      + " in config.yaml -- the draft above has placeholders"
                      + " in it[/yellow]")
    console.print("\n[bold]sequence[/bold]")
    for step in packet["sequence"]:
        console.print(f"  * {step}")
    if args.json:
        print(json.dumps(packet, indent=2))
    return 0


def cmd_stats(args, cfg):
    store = Store(Path(cfg["db"]))
    st = store.stats()
    console.print(json.dumps(st, indent=2))
    return 0


def cmd_test_alert(args, cfg):
    """Fire the real notification path against real rows, without touching state."""
    store = Store(Path(cfg["db"]))
    rows = store.recent(hours=24 * 365, limit=args.count)
    if not rows:
        console.print("[red]nothing in the database yet - run `radar poll` first[/red]")
        return 1

    uid = str(cfg.get("discord_user_id") or "").strip()
    ping_at = float(cfg.get("ping_min_score", 70))
    top = max(r["score"] for r in rows)
    console.print(f"[dim]sending {len(rows)} to the webhook | top score {top:.0f} "
                  f"| ping threshold {ping_at:.0f} "
                  f"| will @-ping: {bool(uid and top >= ping_at)}[/dim]")
    if not uid:
        console.print("[yellow]discord_user_id is unset - the message will arrive "
                      "but will not notify you[/yellow]")
    notify.webhook(cfg, rows)
    if cfg.get("desktop_toast", True):
        notify.toast("intern radar test", f"{rows[0]['company']}: {rows[0]['title']}")
    console.print("[green]sent - check Discord[/green]")
    return 0


def main(argv=None):
    # Windows consoles still default to cp1252; any non-ASCII in a company name
    # or a job title would otherwise crash the render mid-poll.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    ap = argparse.ArgumentParser(prog="radar", description=__doc__)
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--boards", type=Path, default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("poll", help="one pass over every board")
    p.add_argument("--explain", action="store_true",
                   help="show why postings were filtered out")
    p.set_defaults(fn=cmd_poll)

    p = sub.add_parser("watch", help="poll forever on an interval")
    p.add_argument("--interval", type=int, default=None)
    p.set_defaults(fn=cmd_watch)

    p = sub.add_parser("discover", help="find a company's public ATS board")
    p.add_argument("names", nargs="*")
    p.add_argument("--from-file", type=Path)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_discover)

    p = sub.add_parser("list", help="what the radar has tracked")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--limit", type=int, default=60)
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("brief", help="referral packet for one posting id")
    p.add_argument("key")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_brief)

    p = sub.add_parser("stats", help="lead-time and coverage numbers")
    p.set_defaults(fn=cmd_stats)

    p = sub.add_parser("test-alert", help="fire a real Discord alert to verify setup")
    p.add_argument("--count", type=int, default=3)
    p.set_defaults(fn=cmd_test_alert)

    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    return args.fn(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
