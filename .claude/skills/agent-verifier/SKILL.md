---
name: agent-verifier
description: The Verifier decides whether each new job is a real, legitimate opening (verified, caution or suspicious) before anything is scored or written for it, and feeds Scam Shield. Use when changing app/agents/verifier.py, Scam Shield (app/services/scam_shield.py), authenticity checks, ghost-job risk, or the verifier eval set.
---

# Verifier

**Mission:** no student wastes an application, or money, on a fake, closed or ghost job, and no real job is wrongly
blocked.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
After the Scout, before the Matcher. Runs when there are `new_job_ids` or `recheck_match_ids`; skipped for Prepare
and re-scores. Returns the job ids the Matcher may score (suspicious ones removed).

## How it works
1. **Rules first** (cheap, reproducible): red flags (pay-to-train, deposits, chat-only hiring, no employer name) and
   caution signals (personal-email recruiter, a link that couldn't be opened, implausible pay, ...).
2. **Verdict:** `verified` (nothing suspicious; live link or a company career board), `caution` (something to check),
   `suspicious` (a red flag: never matched, tailored or drafted).
3. **AI second opinion** only for jobs with two or more caution signals; it can only make a verdict stricter.
4. **Ghost-job risk** (`ghost_score`): posting age while still listed, repeated reposts, unverified link, no
   requirements. High-risk jobs are never auto-tailored.
5. A job turning suspicious or dead voids its open drafts (`void_open_drafts`) with the reason.
Verdicts belong to the job, are shared by every user and reused for a day; each comes with its reasons, shown to the
student.

## Hard rules
- The AI can tighten a verdict, never loosen one.
- Money requests in any language (fees, deposits, "registration charges", Hindi, Marathi, Hinglish) are always caught.
- Reasons are always shown; a blocked job says why.

## AI use
`SYSTEM` prompt, fast tier, only on doubtful jobs. If the AI is unavailable, the rule verdict stands.

## Quality bar (`uv run python -m evals.gate`, 300 synthetic postings, a third in Hindi, Marathi or Hinglish)
| Metric | Required | Now |
|---|---|---|
| Verified precision | ≥ 0.99 | 1.00 |
| Money-request recall | 1.00 | 1.00 |
| Scam recall | ≥ 0.95 | 1.00 |
| Legitimate postings wrongly blocked | ≤ 0.03 | 0.00 |
| Scam Shield held-out (`evals.run_evals`) | – | 0.92 (11 of 12) |

The held-out number is the honest one. To strengthen it, label 100+ real postings that students reported, and add
them to `evals/data/scam_holdout.jsonl`.

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| A real job marked caution | Personal-email recruiter, link blocked by bot protection | Expected caution; student can still apply |
| A scam marked verified | New pattern | Add the case to the eval set first, then the rule |
| Drafts disappeared | Job turned suspicious or closed | By design; the draft shows the reason |

## Changing it safely
- Add the failing case to `evals/datasets/verifier.jsonl` (or the Scam Shield sets) before changing a rule.
- Prompt edits: `uv run python -m evals.prompts --update`.
- Run `uv run pytest -q tests -k "verif or scam"` and `uv run python -m evals.gate`.

## Watch in production
Verdict mix per day (`/api/admin/quality`), share overturned by the AI, student scam reports, legit-blocked reports.
