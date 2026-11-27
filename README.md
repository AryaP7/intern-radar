# intern-radar

Polls the applicant-tracking systems that companies publish jobs *into*, and alerts
you on new intern / new-grad requisitions before they are syndicated anywhere else.

## Why not LinkedIn

LinkedIn is downstream. A req is created in Greenhouse / Lever / Ashby / Workday,
and *then* pushed to LinkedIn — hours to days later, and often never. Those systems
expose public, unauthenticated JSON endpoints. Reading them means:

- you see the posting at publish time, not at syndication time
- no login, no rate-limit games, no bot detection, no account at risk
- you see roles that never reach LinkedIn at all (the HN source especially)

Scraping LinkedIn would be more work to arrive later.

## What it does

```
71 boards | 12930 postings scanned | 365 intern-matched | 46 new | 16.6s
```

- **63 company boards** auto-discovered and verified across Greenhouse, Lever,
  Ashby, SmartRecruiters and Recruitee
- **7 Workday tenants** (NVIDIA, Salesforce, Adobe, PayPal, Micron, Mastercard,
  Autodesk) — where most large-company intern reqs actually live
- **HN "Who is hiring?"** — small teams, direct email in the post, no LinkedIn
  listing and a fraction of the applicants
- SQLite dedupe, so after the first run you are only ever told about genuinely
  new postings
- A **referral packet** per posting: who to contact, why them, and a draft message

## Setup

```bash
uv venv --python 3.12
uv pip install -e . --python .venv/Scripts/python.exe
```

Then fill in the `you:` block in `config.yaml`. The referral drafts read like spam
without it, and `radar brief` will warn you until you do.

## Use

```bash
# one pass
.venv/Scripts/python.exe -m radar.cli poll

# why was something filtered out?
.venv/Scripts/python.exe -m radar.cli poll --explain

# run forever in a terminal
.venv/Scripts/python.exe -m radar.cli watch --interval 600

# what has it seen
.venv/Scripts/python.exe -m radar.cli list --hours 48

# referral packet for a posting (id is the last column of `list`)
.venv/Scripts/python.exe -m radar.cli brief c03e7ed4

# add companies: put names in companies.txt, then
.venv/Scripts/python.exe -m radar.cli discover --from-file companies.txt
```

Background polling every 15 minutes:

```powershell
powershell -ExecutionPolicy Bypass -File .\schedule.ps1
```

## Alerts

- **Discord** — configured and live. Rich embeds, colour-coded by score (green
  ≥75, blue ≥60, grey below), each linking straight to the posting with the
  `radar brief` id in the footer.
- **Desktop toast** — on by default, no dependencies
- **digest.html** — rewritten each poll, ranked

```bash
.venv/Scripts/python.exe -m radar.cli test-alert
```

### How the ping works

Discord only sends a real notification for a **numeric user id** (`<@852…>`).
A plain `@_aryaa` in a webhook message renders as grey text and notifies nobody —
which is worse than no ping, because it looks like it worked. `discord_user_id`
in `config.yaml` is the field that matters; `discord_handle` is cosmetic.

`ping_min_score` (70) is separate from `min_score` (55) on purpose: everything
above 55 gets posted to the channel, but only genuinely hot postings @-ping you.
Ping everything and you will mute the channel within a week, at which point the
whole tool is decorative.

`allowed_mentions` is set explicitly to `{"parse": [], "users": [your id]}` so a
job description containing `@everyone` can never turn an alert into a mass ping.

The webhook token in `config.yaml` is a **live secret** — anyone holding it can
post to that channel. `.gitignore` covers the runtime files; if you ever put this
under version control, move the token to the `RADAR_WEBHOOK_URL` env var, which
overrides the config value.

## Tuning

`config.yaml`:

- `min_score` (55) — gates *alerts*, not storage. Everything matched stays in the
  database and shows up in `radar list`; this only decides what interrupts you.
- `locations` + `location_mode` — `prefer` (default) ranks your cities higher but
  still shows everything. `filter` hard-excludes; during testing that threw away
  158 of 251 real intern reqs, so think before switching.
- `boost_keywords` — the main lever. Tune to your actual profile.
- `max_age_days` — off by default. A posting naming a live cycle ("Summer 2027")
  is never age-culled regardless.

## Scoring

Scores rank by *how few other people have seen this yet*, not by prestige:

| signal | effect |
|---|---|
| posted < 1h ago | +32 |
| posted < 24h ago | +18 |
| HN / Recruitee / Ashby source | +12 / +6 / +4 |
| direct email in the post | +8 |
| matches your `boost_keywords` | configurable |
| body-only match (title does not say intern) | -10 |
| older than 3 weeks | -12 |

`radar stats` reports median lead time — how far behind the company's own publish
timestamp you were. First-run backfill is excluded, so the number is honest.

## Known limits

- **SmartRecruiters returns `200 {"totalFound": 0}` for any slug**, real or not.
  Discovery therefore requires at least one live posting, which means a real
  SmartRecruiters customer with no open roles is not discovered.
- **Workday cannot be auto-discovered.** The API needs a tenant *and* a career-site
  name, neither derivable from a company name. Add them by hand — find them in the
  careers URL: `https://TENANT.wdN.myworkdayjobs.com/en-US/SITE`.
- **Workday timestamps are day-granularity** ("Posted 3 Days Ago"). Treated as the
  day's midpoint so it cannot out-rank sources with real timestamps.
- 44 of 107 seeded companies have no public ATS board — they use custom career
  sites. They are listed in `companies.txt` but not in `boards.yaml`.

## On referrals

A referral gets your application read by a human instead of dying in a resume
screen. That is the highest-leverage step in the process, because screening is
where most candidates are cut.

It does not skip the interviews. Referred candidates sit the same online assessment
and the same technical loop, and a referrer who vouches for someone who then bombs
pays a real cost for it — which is why the ask in the drafted message is for a
conversation first and a referral second. That ordering is not politeness. It is
the thing that makes people say yes.

The tool builds LinkedIn *search links* you open yourself. It does not scrape
profiles or message anyone on your behalf.
