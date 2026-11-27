---
name: agent-matcher
description: The Matcher scores each job against the student's resume (0-100) with quoted evidence, strengths and gaps, and picks the shortlist within the plan's caps. Use when changing app/agents/matcher.py, app/skills.py (the shared skill lexicon), scoring weights, the AI fit review, shortlisting, or when scores look wrong.
---

# Matcher

**Mission:** rank jobs the way a fair recruiter would for this student, explain every score with evidence from the
resume, and shortlist only jobs worth applying to.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
After the Verifier (only cleared jobs). Also for re-scores after skill answers (`rescore_match_ids`) and re-checks of
open matches (`recheck_match_ids`). Skipped for Prepare. Returns `match_ids` and `shortlist_ids`.

## How the score is built
```
with AI review:   0.25 × semantic + 0.25 × skills + 0.50 × review     (× level factor)
without AI:       0.55 × semantic + 0.45 × skills                     (× level factor)
```
- **semantic:** pgvector cosine between resume and posting embeddings, mapped to 0-100.
- **skills:** share of the posting's skills (shared lexicon, `app/skills.py`, tech plus about 90 non-tech field
  skills) the resume covers; a close substitute in the same skill family earns 60%.
- **review (top `llm_score_top_k` = 25 by similarity):** the AI only extracts requirements (must / nice) and judges
  each one with a quote from the resume. The score is then computed in code (`audit_review`): a "met" without a real
  quote is downgraded, the lexicon upgrades requirements the resume provably covers, coverage is weighted
  (must 3, nice 1; met 1, partial 0.5), each missing must-have costs 10%, and the score is capped at 55 when most
  must-haves are missing.
- **level factor:** senior titles × 0.5, multi-year requirements × 0.7 (students and freshers).

## Shortlist
Jobs at or above the student's `min_score`, top `tailor_top_n` (5), within today's draft limit and the weekly
application cap (default 10), never high ghost-risk jobs. Everything that fits is still shown and alerted.

## Hard rules
- The model never sets the score; code does, from evidence.
- Every strength cites the resume; every gap names the requirement.
- Same resume + same posting + same prompt and model gives the same score (AI review is cached).
- Never score a job the Verifier marked suspicious.

## AI use
`REVIEW_SYSTEM`, fast tier, cached. If the AI is unavailable or over budget, the offline blend ranks and explains.

## Quality bar
| Metric | Now | How |
|---|---|---|
| Spearman vs labels (with review / offline) | 0.902 / 0.890 | 20 hand-labelled jobs, `evals.run_evals --llm` / without |
| Top-5 precision | 0.80 | same |
| Right band (≥60 strong, 40-59 possible, <40 poor) | 0.90 / 0.90 | same |
| 16 non-tech fields: fit ranked first | 16/16 | `evals.gate` (synthetic) |
| Deterministic over 5 runs | yes | `evals.gate` |

The 10% must-have factor was chosen on the same 20 labels; the next step is a held-out set of 50+ labelled postings
across fields, scored once, never tuned on.

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| Non-tech job scores flat | Field skills missing from the lexicon | Add specific phrases to `FIELD_SKILLS` (never bare words) |
| Poor fit scores 50+ | Generic must-haves carry it | Check `audit_review` verdicts for that job |
| Score changed between runs | Resume changed, or prompt/model changed | Expected; cache key includes both |

## Changing it safely
- Weights, factors or lexicon: run `uv run python -m evals.run_evals` (offline) and `--llm`, and `evals.gate`;
  compare against the table above and update it.
- Lexicon additions also change the guard (it uses the same lexicon): run the tailor traps in `evals.gate`.
- Prompt edits: `uv run python -m evals.prompts --update`.

## Watch in production
Score distribution per day, share of shortlisted jobs students reject, interview rate by score band
(`/insights`), AI review failure rate.
