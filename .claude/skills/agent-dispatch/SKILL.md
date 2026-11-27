---
name: agent-dispatch
description: The approval gate pauses a run until the student approves or rejects every draft, and Dispatch sends approved applications from the student's own mailbox with the tailored resume attached. Use when changing app/agents/approval.py, app/services/applications.py, approval grants (app/safety/mandates.py), mail sending (app/services/mailer.py), drafts routes, or Approvals UI.
---

# Dispatch (approval gate + sending)

**Mission:** exactly what the student approved is sent, once, from their own mailbox; anything else waits.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
After Outreach. `approval` interrupts the graph (LangGraph) until every draft from the run is decided; the run shows
`awaiting_approval`, possibly for days. `dispatch` then sends approved drafts only.

## How it works
1. **Approve:** the student confirms the recipient; the server issues a single-use grant bound to a hash of the exact
   payload (recipient, subject, body, attachment), valid 30 minutes. Editing the draft voids the grant. Rejecting
   needs a reason.
2. **Send** (`send_application`): claims the grant, rebuilds the payload and checks its hash, then sends through the
   student's own mailbox (Gmail OAuth with `gmail.send` only, or an app password), spaced between sends. The
   attachment is the tailored resume file.
3. No connected mailbox: approved drafts are ready to send manually (copy, mailto, LinkedIn note).
4. A send that fails leaves the draft approved-but-unsent for the student to retry.

## Hard rules
- No grant, no send. A grant is single use, payload-bound and expires.
- Never from a JobPilot address on the student's behalf; always their own mailbox.
- Recipient policy is re-checked at send time.
- Plan limits: Free 10 sends a day, Pro 50; weekly application cap (default 10).
- The kill switch stops all sending.

## AI use
None.

## Quality bar
Tests: `uv run pytest -q tests -k "approve or grant or send or dispatch or draft"` (edit voids grant, replayed grant
refused, reject needs a reason, recipient re-check). Production: zero sends without a grant (audited).

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| "Approval expired" | Grant older than 30 minutes | Approve again |
| Approved but not sent | Mailbox not connected or the send failed | Connect Gmail, or send manually |
| Run stuck "awaiting approval" | Drafts still pending | Decide them in Approvals |

## Changing it safely
Never add a path that sends without claiming a grant. Run the tests above and `evals.gate` (recipients suite).

## Watch in production
`dispatch.send_failed` logs, sends per user per day, bounce rate, grants issued vs claimed vs expired.
