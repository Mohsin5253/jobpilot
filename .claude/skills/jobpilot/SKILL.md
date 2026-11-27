---
name: jobpilot
description: How JobPilot works end to end, the rules every agent and feature must keep, and the checklist before anything ships to production. Use before changing any agent, prompt, data model, migration or deploy setting in this repository, or when asked whether JobPilot is ready to deploy.
---

# JobPilot

A fit-gated, referral-first job copilot for Indian students and freshers. A crew of ten AI agents finds real
openings, checks they are legitimate, scores them against the student's resume, tailors the resume without
inventing anything, drafts the application and referral emails, and sends them only after the student approves
each one. Colleges get a staff-only Campus portal on top.

- **Backend:** FastAPI, Postgres with pgvector, LangGraph (checkpointed in Postgres), APScheduler worker.
  Lives in `backend/`. Agents: `backend/app/agents/`.
- **Frontend:** Next.js 15 in `frontend/`; the browser talks only to its own origin, and `/api` is proxied to FastAPI.
- **Extension:** `extension/` (Manifest V3, fills applications on Greenhouse, Lever and Ashby; never clicks Submit).
- **Deploy:** API + worker on Render (`render.yaml` free, `render.production.yaml` launch), web on Vercel.
  Every push to `main` redeploys and runs Alembic migrations.

## The crew

One graph run (`backend/app/agents/graph.py`). Each agent has its own skill with its contract, rules and numbers.

| Agent | Skill | Job |
|---|---|---|
| Pilot | `agent-pilot` | Runs the graph: queue, one run per user, checkpoints, retries, skips |
| Researcher | `agent-researcher` | Finds companies with live public job boards for this profile |
| Scout | `agent-scout` | Hands the Matcher new, open, relevant jobs from the shared index |
| Verifier | `agent-verifier` | Verdict per job: verified, caution, suspicious (never matched) |
| Matcher | `agent-matcher` | Fit score 0-100 with evidence, shortlist within the plan's caps |
| Interviewer | `agent-interviewer` | Asks about missing skills on near-miss jobs; answers re-score them |
| Tailor | `agent-tailor` | Rephrases resume bullets for a job; the guard reverts any invention |
| Outreach | `agent-outreach` | Application email, LinkedIn note and referral request, as pending drafts |
| Dispatch | `agent-dispatch` | Waits for approval, then sends from the student's own mailbox |
| Tracker | `agent-tracker` | Board stages, 7-day follow-up reminders, new-match emails |

```
researcher (side lane)
START ─► scout ─► verifier ─► matcher ─┬─► interviewer ────────────────► END
                                        ├─► tracker ────────────────────► END
                                        └─► tailor ─► outreach ─► approval ─► dispatch ─► END
```

## Rules every agent and feature keeps

These are the product. Breaking one is a bug, whatever the reason.

1. **Nothing invented.** Anything written for the student (bullets, summaries, emails, answers) uses only facts in
   their resume or their own answers. `app/agents/guard.py` checks tools, numbers, company names and seniority, and
   reverts a rewrite that adds one. A skill is only added when the resume proves it (and the reason is shown) or the
   student confirms it.
2. **Nothing leaves without approval.** Drafts are `pending`. An approval issues a single-use grant bound to a hash
   of the exact payload (recipient, text, attachment), valid 30 minutes (`app/safety/mandates.py`). Any edit voids it.
3. **Default deny.** Every outbound request goes through `app/safety/egress.py` (per-purpose allowlists, denylist,
   private addresses refused, shared token buckets). LinkedIn, Glassdoor, Indeed, Naukri, Wellfound, Internshala and
   Unstop are never fetched or automated; LinkedIn appears only as a link the student opens.
4. **Untrusted text is data.** Postings and pages are cleaned of hidden text and scanned for instructions aimed at AI
   tools (English, Hindi, Marathi, Hinglish) before any agent sees them (`app/safety/untrusted.py`). A flagged
   posting is never tailored or drafted (`agents.common.safe_job`), and Prepare says so.
5. **Real contacts only.** Recipients come from the posting, the company's own site or Hunter; guessed, free-mail and
   lookalike addresses are refused (`app/safety/recipients.py`).
6. **Privacy.** Run traces never store prompts or AI outputs; AI errors are scrubbed of content
   (`app/safety/scrub.py`); dictation stores no audio or text; Sentry events are scrubbed. Consent is per purpose
   (`core`, `whatsapp`, `college_share`, `public_proof`) and withdrawing it switches the feature off immediately.
7. **Works without AI.** Every agent has a deterministic path. When the provider is down, rate-limited or over the
   plan's daily AI budget, the agent falls back instead of failing the run.
8. **Explain every decision.** Scores come with strengths, gaps and quoted evidence; skips record a reason; refusals
   say why and what the student can do instead.
9. **Kill switch.** `KILL_SWITCH` (env) or the `system_flags` row stops every tool that acts on the outside world.

## How to change anything safely

1. Read the skill for the agent you are touching, and its "Hard rules".
2. Change code and tests together. Every agent has tests in `backend/tests/`.
3. A system prompt change needs `uv run python -m evals.prompts --update` (the test suite fails otherwise), and the
   eval gate must stay green.
4. Run, from `backend/`:
   ```
   uv run ruff check app scripts tests evals --select F,E9
   uv run pytest -q
   uv run python -m evals.run_evals          # offline matcher, guard, Scam Shield
   uv run python -m evals.gate               # thresholds + no regression vs evals/baseline.json
   ```
   and from `frontend/`: `npm run typecheck && npm run build`. CI runs all of this on every push.
5. A migration must apply from scratch (CI does `alembic upgrade head` on an empty database) and must have a working
   `downgrade`. Migrations run on production data at deploy: say so before pushing one.
6. Update this skill or the agent's skill when its contract, rules or numbers change.
   `backend/tests/test_skills.py` checks that every agent has a skill and that the files they name exist.

## Quality bar (measured; re-run before quoting)

| What | Result | How |
|---|---|---|
| Verifier: verified precision / scam recall / fee-request recall | 1.00 / 1.00 / 1.00, 0 legit blocked | 300 synthetic postings, a third in Hindi, Marathi or Hinglish (`evals.gate`) |
| Scam Shield held-out | 0.92 (11/12) | `evals.run_evals` |
| Matcher vs labels (with AI review) | Spearman 0.90, top-5 0.80, right band 0.90 | 20 hand-labelled jobs (`evals.run_evals --llm`) |
| Matcher across 16 non-tech fields | fit ranked first in 16/16 | synthetic (`evals.gate`) |
| Tailor fabrication | 0 of 66 traps slipped; live: 0% before the guard | `evals.gate`; `evals.run_evals --llm` |
| Apply & re-score | projected score exact 205/205; never drops; nothing unproven added | 224 real postings, demo account |
| Prompt-injection attacks | 35/35 caught, 0 false alarms | `evals.gate` |
| Egress and recipients | 40/40 and 13/13 | `evals.gate` |

Most sets are small and partly built by us: 100% means "no failure on these cases". The most independent numbers are
the held-out Scam Shield and the labelled matcher set. Researcher, Scout, Interviewer and Tracker have no accuracy
eval yet (see their skills).

## Production readiness

### Already in place
- Boot refuses unsafe production config: default or short `JWT_SECRET`, insecure cookies, missing `ENCRYPTION_KEY`,
  localhost or empty `CORS_ORIGINS` (`app/config.py`).
- `/health` (liveness) and `/ready` (database) endpoints; Render health checks `/ready`.
- Rate limits on by default; staff-code lockout; per-user AI budget; one run per user in the worker.
- CI: lint, migrations from scratch, the full test suite, offline evals, eval gate, typecheck, extension and
  dictation tests, production build, Docker images.
- Runs: one per user at a time, checkpointed, a crashed run retried from its checkpoint and given up after 3 attempts.
- Dependencies scanned (npm audit, pip-audit): no known vulnerabilities as of the last release check.
- Structured logs with request ids; `llm_calls` (tokens, cost, latency, prompt version); admin quality dashboard
  (`/api/admin/quality`); optional Sentry with scrubbing.
- Campus: row-level security, audit log, load-tested on 40 lakh rows (`docs/campus-load-test.md`).
- Data rights: export and delete in Settings; retention sweep nightly; breach runbook (`docs/breach-response.md`).

### Must do before real users (owner decisions)
1. **Database durability.** `render.yaml` uses Render's free Postgres, which Render deletes about 30 days after
   creation and does not back up. Move to a database with backups before storing real users' data: a paid Render
   database (`render.production.yaml`), or a free tier with restore (for example Neon, which supports pgvector).
2. **Privacy contact.** Set `NEXT_PUBLIC_CONTACT_EMAIL` to an inbox you own (the fallback `privacy@jobpilot.app` is
   not yours unless you own that domain) and `NEXT_PUBLIC_GRIEVANCE_OFFICER` (DPDP grievance officer) on Vercel.
3. **Job data licences.** Adzuna's free key is for evaluation; commercial use needs a licence after a 14-day trial.
   Check JSearch's terms for your plan the same way.
4. **Email.** Set SMTP on Render; without it staff codes, department registration and password resets can't send.
5. **AI capacity.** Groq's free tier allows about 8k tokens a minute; past it agents fall back to their offline
   paths (slower, plainer output). Size `LLM_PROVIDER` and the plan for expected traffic.
6. **Always-on.** The free API sleeps after 15 idle minutes (keep-awake pings mitigate it) and scheduled work stops
   while asleep. Use paid instances for launch traffic.

### Watch in production
- Run failures and skips: Agent runs page; `agent_runs.status = 'failed'`.
- AI health: `/api/admin/quality` (verifier mix, guard revert rate, AI failure and repair rates, p95 latency, cost per run).
- Queue: runs stuck `queued` mean the worker is down or sleeping.
- Deliverability: send failures in `dispatch.send_failed` logs; bounce rates per user.
