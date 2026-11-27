---
name: agent-tailor
description: The Tailor rephrases the student's most relevant resume bullets and writes a job-targeted summary for each shortlisted job, under the no-fabrication guard. Use when changing app/agents/tailor.py, app/agents/guard.py, resume_doc rendering, Prepare application, Apply & re-score (app/services/ats_boost.py), or the tailor eval traps.
---

# Tailor

**Mission:** make the student's real experience read as strongly as possible for this job, without adding a single
tool, number, employer or level they don't have.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
After the Matcher's shortlist, or directly for **Prepare application** (`direct=True`, one job). Reads
`shortlist_ids`; returns `tailored_ids`. Only jobs passing `safe_job()` (not suspicious, no hidden AI instructions).

## How it works
1. Pick the bullets most relevant to the job; rewrite each, citing its source bullet id (`tailor_one`).
2. **The guard** (`app/agents/guard.py`) checks each rewrite against its source and the student's evidence:
   - *fabricated:* a tool or skill that appears nowhere in the resume;
   - *misattributed:* a tool from another project's context;
   - *numbers:* any figure not in the source bullet;
   - *names and seniority:* a company name or a "led / headed" upgrade not in the source.
   A failing rewrite is reverted to the original wording. Broad concepts ("Machine Learning") are allowed as
   rephrasing of concrete work.
3. A job-targeted summary (`targeted_summary`), checked by the same guard.
4. The student can decline any rewrite; a declined bullet keeps their wording.
5. The tailored resume (PDF and DOCX, `resume_doc`) is the exact file attached when the application is sent.

**Prepare application** (`components/jobs/prepare-dialog.tsx`, `POST /api/matches/{id}/prepare`): the student picks
a target ATS score, confirms job keywords they've really used and adds real figures (`/api/resume/ai-boost`, Apply
and re-score). Prepare saves that resume, then tailors and drafts. Below target, it is prepared but never sent.

## Hard rules
- Nothing invented, ever. The guard runs after every AI rewrite; a failure reverts, never "fixes".
- A skill is added only if the student confirmed it, or the resume proves it (shown with the reason, e.g. "Matplotlib
  dashboards" proves Data Visualization).
- An application below the student's ATS target is not sent.

## AI use
Bullets: smart tier (`SYSTEM`). Summary: fast tier (`SUMMARY_SYSTEM`). Offline: `_offline_tailor` reorders skills
and sections to the job's order without rewriting text.

## Quality bar
| Metric | Required | Now | How |
|---|---|---|---|
| Fabrication traps slipped (tools, numbers, seniority, companies) | 0 | 0 of 66 | `evals.gate` |
| Honest rephrases kept | ≥ 0.90 | 1.00 | `evals.gate` |
| Live AI fabrication before the guard | – | 0% of 24 rewrites | `evals.run_evals --llm` |
| Guard precision / recall (hand set) | recall 1.0 | 1.00 / 1.00 (15) | `evals.run_evals` |
| Apply & re-score: projected score exact; never drops | – | 205/205; 205/205 | 224 real postings |

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| Prepare "does nothing" | Job flagged (now refused with the reason), or a run already going (now queued) | Read the message under the button |
| Many reverted bullets | The AI reached for tools the student lacks | Expected; the guard report shows each revert |
| Re-score didn't move | Ticked skills aren't this job's ATS keywords | The pop-up says so; try the ★ skills |

## Changing it safely
- Add a trap to `evals/datasets/tailor_traps.jsonl` before changing the guard; run `evals.gate`.
- Prompt edits: `uv run python -m evals.prompts --update`, then `evals.run_evals --llm` to re-measure live fabrication.
- `uv run pytest -q tests -k "tailor or guard or boost or prepare"`.

## Watch in production
Guard revert rate (`/api/admin/quality`), declined-bullet rate, Prepare failures by reason.
