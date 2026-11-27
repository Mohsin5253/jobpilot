---
name: agent-researcher
description: The Researcher widens where JobPilot looks by finding companies with live public job boards (Greenhouse, Lever, Ashby) that hire for the student's profile. Use when changing app/agents/researcher.py, its company catalog or prompt, board probing, or when a student's search finds too few companies.
---

# Researcher

**Mission:** grow each student's list of real, live company job boards that post roles they could get, without
ever adding a board that is dead, irrelevant or off-limits.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
A side lane beside the graph on a fresh full run (`graph.run_side_lane`); nothing waits for it. Skipped for Prepare
and skill re-scores. Reads `user_id`, `run_id`, `force_research`. Adds boards to the student's preferences (shown in
Settings, removable); the shared ingester fetches new boards within minutes.

## How it works
1. **Candidates, three ways:** the AI suggests companies that hire this profile (tech and non-tech, India or
   remote); companies seen in postings from public feeds; a curated catalog of companies known to run public boards.
2. **Probe each one** against the public Greenhouse, Lever and Ashby board APIs (`probe`, `board_roles`), with slug
   variants of the company name.
3. **Keep a board only if** it is live and lists roles that pass the student's filters (early-career, role type,
   India or remote), or has several India/remote roles worth watching.

## Hard rules
- Only public job-board APIs, through the egress gate. Never LinkedIn or the other denied boards.
- An AI suggestion is a hint, never a result: nothing is added until its live board is probed and passes the filters.
- The student can see and remove everything the Researcher added.

## AI use
`SYSTEM` prompt, fast tier, at most once per `research_cooldown_hours` (20) per student. If the AI is unavailable,
the catalog and feed companies still run (no failure).

## Settings
`researcher_enabled` (master switch; off in tests because it calls live APIs), `research_cooldown_hours` 20,
`research_max_candidates` 40.

## Quality bar
Not measured yet. To claim industry grade, track per pass: candidates probed, boards live, boards added, and the
share of added boards whose roles the student later shortlists (precision of added boards). Target: under 10% of
added boards removed by students.

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| No new companies | Cooldown, or every candidate failed the filters | Expected; check the run step detail |
| Board added but empty later | Company paused hiring | The ingester stops finding roles; the board stays harmless |
| Slow research | Many probes | Bounded by `research_max_candidates`; runs outside the graph |

## Changing it safely
- Prompt edits: `uv run python -m evals.prompts --update`, then `uv run python -m evals.gate`.
- Keep probing behind the egress gate (`egress.client("sources")`).
- Run `uv run pytest -q tests -k research`.

## Watch in production
Boards added per pass, probe failure rate (by provider), share of boards later removed by students.
