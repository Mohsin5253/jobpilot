---
name: agent-scout
description: The Scout hands the Matcher the real, open, relevant jobs a student hasn't seen, from JobPilot's shared job index. Use when changing app/agents/scout.py, app/services/ingest.py, job sources in app/sources/, fetch schedules, freshness, de-duplication, or when students see too few, stale or irrelevant jobs.
---

# Scout

**Mission:** every run, give the Matcher fresh, open, relevant postings this student hasn't seen, fetched once for
everyone and within each source's published limits.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
First in the graph after START. Skipped for Prepare and skill re-scores. Reads `user_id`, `run_id`, `refresh`.
Returns `new_job_ids` and `recheck_match_ids` (open matches to re-rank when nothing is new).

## How it works
- **Shared ingestion** (`app/services/ingest.py`): each board, feed and search is a `source_targets` row fetched
  once for every user who wants it. Workers lease due targets each minute (SKIP LOCKED), store postings once
  (scam-filtered, link-checked, de-duplicated across boards, embedded once) and wake only users a new job is close to
  (one pgvector query).
- **The Scout itself** makes sure this student's boards and searches are in that index (fetching due ones now, so a
  new account's first run finds jobs), then reads it nearest to the resume first, through the student's filters, up
  to `scout_candidates` (200). Refresh runs look only at jobs indexed since the last look.

## Sources and cadence
| Source | Every | Notes |
|---|---|---|
| Greenhouse, Lever, Ashby boards | 2 min | Public, CDN-cached JSON |
| The Muse | 15 min | Public feed |
| Jobicy | 60 min | Public feed |
| Remotive | 6 h | Remotive asks for low volume |
| Adzuna | monthly quota spread evenly (1,000 a month = about 43 min) | `ADZUNA_MONTHLY_REQUESTS`; licence needed for commercial use |
| JSearch | monthly quota spread evenly (minimum 30 min) | `JSEARCH_MONTHLY_REQUESTS` |

## Hard rules
- Never fetch or automate LinkedIn, Glassdoor, Indeed, Naukri, Wellfound, Internshala or Unstop. Their postings may
  arrive inside an aggregator's results; they are shown as links only.
- Respect every source's published rate limit, across all servers (shared token buckets in the egress gate).
- **Freshness:** feed and aggregator postings older than the student's `max_age_days` (default 14) are skipped and
  hidden from the list; shortlisted and active jobs stay. Employer boards (Greenhouse, Lever, Ashby, career pages) keep
  a posting open until they remove it, so they use a 90-day limit instead (`match_visibility.EMPLOYER_BOARDS`,
  `BOARD_MAX_AGE_DAYS`). Jobs a source stops listing for 4 days are hidden as closed. History (applied, interview,
  offer, rejected) is always listed.
- **Supply:** every account's index includes `ingest.EXTRA_BOARDS`, a curated list of public Greenhouse/Lever/Ashby boards
  (AI, data and software employers hiring in India), each checked live. Add a board only after probing its public API
  and confirming the company name. "Internships & entry-level only" keeps just early-career titles (about 14 roles
  across the default boards, against 600+ India/remote roles with it off); the Matcher's `level_factor` already marks
  senior titles and 3+ year requirements down, and the Scout step tells the student when that switch is why a list is empty.
- Obvious scams (fees, deposits, "earn per day") and dead links never enter the index.

## AI use
None. Embeddings only (fastembed `BAAI/bge-small-en-v1.5`, 384 dimensions; `hash` backend in CI).

## Settings
`scout_candidates` 200, `ingest_max_targets_per_tick` 120, `ingest_concurrency` 16, per-user `max_age_days` 14,
`refresh_minutes`, plan `min_refresh_minutes` (Free 15, Pro 1).

## Quality bar
Not measured as accuracy. Track: median posting age shown, share of shown jobs still open after 7 days (link
re-verification), duplicate rate across boards, jobs per student per day. Tests: `tests -k "ingest or scout or
freshness"`.

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| Old jobs | `max_age_days` high, or an aggregator relisting | Default is 14; list hides older ones |
| No new jobs | Worker asleep (free tier), quota exhausted, source down | Check `source_targets.failures`, worker uptime |
| Duplicates | Same role on two boards with different titles | Improve `dedupe_key` normalisation |

## Changing it safely
- New source: implement the `JobSource` protocol in `app/sources/providers.py` with `min_interval_minutes` from the
  provider's published limits, register its host in the egress allowlist for `sources`, add parsing tests with
  recorded responses (respx), and check its licence for commercial use.
- Run `uv run pytest -q` and `uv run python -m evals.gate` (egress suite).

## Watch in production
Targets due vs fetched per minute, `source_targets` failures by source, quota use per month, new postings per hour.
