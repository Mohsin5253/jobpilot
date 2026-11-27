---
name: agent-pilot
description: The Pilot runs JobPilot's agent graph: the run queue, one run per user, checkpoints, retries, skips and the approval pause. Use when changing app/agents/graph.py, app/services/runs.py, app/worker.py, run triggers (Run agents, Prepare application, skill re-scores, scheduled and refresh runs), or debugging runs that are stuck, queued, failed or skipped.
---

# Pilot (run orchestration)

**Mission:** every run starts, finishes or fails with a reason the student can read, never twice at once for one
student, and never loses its place.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it lives
- `backend/app/agents/graph.py`: the LangGraph wiring, `PIPELINE` (who runs, and the skip reason when not), `AGENTS`.
- `backend/app/services/runs.py`: `enqueue_run`, `CLAIM_SQL`, `GIVE_UP_SQL`, `execute_run`, `request_resume`.
- `backend/app/worker.py`: the queue consumer and the scheduler (ingest every minute, scheduled and research runs,
  follow-ups, reverification, retention, campus jobs).

## How a run flows
1. **Enqueue.** `enqueue_run(s, user, trigger, params, wait=False)`. Triggers: `manual` (Run agents), `prepare`
   (one job, `direct=True`), skill-question re-scores (`rescore_match_ids`), `refresh` (the ingester woke this user
   for a new nearby job), scheduled and research runs. The age gate (18+) is checked here.
2. **One active run per user.** Normally an active run is returned instead of a new one. Prepare passes `wait=True`:
   it queues behind the active run instead of being refused, and the same job asked twice returns the same run.
3. **Claim.** `CLAIM_SQL` (FOR UPDATE SKIP LOCKED) picks only a user's next run in line: Prepare first, then oldest.
   It never starts a second run for a user who has one running.
4. **Execute.** `execute_run` reads the Postgres checkpoint: no checkpoint means start, an interrupt means resume
   after approval, otherwise continue mid-graph. The Researcher runs as a side lane beside the graph.
5. **Pause.** The approval gate interrupts the graph until every draft from the run is approved or rejected
   (`awaiting_approval`, possibly for days). Approving resumes it (`resume_queued`).
6. **Finish.** `completed`, or `failed` with `error` shown to the student under the button that started it.

## Hard rules
- One running run per user, enforced in SQL, not in Python.
- Every agent records either work done or a skip with its reason (`mark_skipped`, `mark_checked`): a run never ends
  silently.
- A run whose worker died is retried from its checkpoint; after `run_max_attempts` (3) it is failed with a reason
  instead of looping (`GIVE_UP_SQL`).
- A request that the agents won't act on (flagged posting, daily limit) is refused before enqueueing, with the
  reason, rather than producing an empty run.
- Run traces store no prompts or AI outputs.

## Settings
`run_lock_timeout_minutes` 30 (a running run with no heartbeat this long is reclaimable), `run_max_attempts` 3,
`worker_poll_seconds`, `embedded_worker` (true: the API process also runs the worker), per-plan
`manual_runs_per_day` (Free 3, Pro 20; Prepare and Run agents count) and `min_refresh_minutes` (Free 15, Pro 1).

## Quality bar
- `tests/test_pipeline.py`: Prepare queues behind a running search and goes first; never two runs of one user at
  once; a second Prepare click returns the same run; a crashing run is given up after 3 attempts; flagged postings
  are refused with a reason.
- No accuracy metric applies; reliability is measured in production (below).

## Failure modes and what the student sees
| Symptom | Cause | Fix |
|---|---|---|
| "Queued…" for minutes | Worker busy with this user's other run, or the API asleep (free tier) | Wait; check the worker is up; paid instance for launch |
| "The last attempt failed: …" | An agent raised | Read the error and `run.failed` log; the run can be started again |
| Stopped after 3 attempts | Worker died during the run each time (memory, deploy loop) | Check worker logs around the run id |
| Spinner then nothing | An agent skipped (see the run's steps) | The skip reason says why |

## Changing it safely
- Touching `CLAIM_SQL`: keep one-running-per-user and head-of-line ordering; run `tests/test_pipeline.py`.
- Adding an agent: add it to `PIPELINE` with a skip reason and to `AGENTS`, write its skill, and add it to
  `tests/test_skills.py`.
- Never let a graph step block on something slow without a timeout: LangGraph advances in steps, so one slow lane
  holds back the others (that is why the Researcher is a side lane).

## Watch in production
`agent_runs` by status per hour; runs `queued` older than 10 minutes; `failed` rate and top errors; average
`stats.active_ms`; `attempts > 1`.
