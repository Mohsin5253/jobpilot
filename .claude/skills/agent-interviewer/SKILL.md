---
name: agent-interviewer
description: The crew's Interviewer turns near-miss jobs into short skill questions; a yes in the student's own words adds the skill and re-scores the jobs it unlocks. Use when changing app/agents/interviewer.py, skill questions, the Skills page, or the re-score flow. (The mock interview room is a separate feature in app/services/interview_*.py.)
---

# Interviewer (skill questions)

**Mission:** turn "your resume doesn't quite fit" into one honest question, so a skill the student really has but
didn't write down unlocks the jobs it should.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
After the Matcher, in parallel with the Tracker and the Tailor lane. Runs when the run produced `match_ids`;
skipped for Prepare and re-scores. Returns `question_ids`.

## How it works
1. Near-miss jobs: scored within `near_miss_band` (20) below the student's minimum.
2. Collect the concrete skills they're missing, rank them by how many jobs each would unlock.
3. Ask about each skill once (`max_questions_per_run` 5), naming example jobs.
4. A "yes" plus one sentence on how they used it adds the skill to the profile in their own words; the jobs it
   unlocks are re-scored and, if they now fit, tailored and drafted.

## Hard rules
- Asked once per skill; never nags.
- The added skill carries the student's own sentence; the Tailor may only use what they wrote.
- Asking never blocks the run.

## AI use
`SYSTEM` prompt, fast tier, to phrase questions. Offline: `template_question(skill, jobs)`.

## Settings
`near_miss_band` 20, `max_questions_per_run` 5.

## Quality bar
Not measured yet. Track: answer rate, share of "yes" answers, jobs moved above the minimum per answer, and the
interview rate of jobs unlocked this way vs other shortlisted jobs. Tests: `uv run pytest -q tests -k "question or
interviewer or rescore"`.

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| Same question twice | Skill canonicalisation mismatch | Check `canonicalize` in `app/skills.py` |
| Yes didn't unlock jobs | Other must-haves still missing | Expected; the job's gaps say which |

## Changing it safely
Prompt edits need `uv run python -m evals.prompts --update`; keep the template fallback in step with the prompt.

## Watch in production
Questions asked vs answered per week, jobs unlocked per yes.
