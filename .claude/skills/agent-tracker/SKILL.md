---
name: agent-tracker
description: The Tracker keeps the student's application board honest, raises a follow-up reminder 7 days after applying, records outcomes and emails new-match alerts. Use when changing app/agents/tracker.py, follow-ups, outcome tracking, the Kanban board, Insights, or match alert emails.
---

# Tracker

**Mission:** the student always knows where every application stands, follows up once at the right time, and can see
what is working.

Shared rules and the release checklist: the `jobpilot` skill.

## Where it runs
After the Matcher, in parallel with the other lanes, on every run (it never skips). Also scheduled:
`follow_up_sweep` every hour at :15.

## How it works
- **Follow-ups:** an applied job gets `follow_up_at` = applied + `follow_up_days` (7); the sweep creates one reminder
  when it passes (idempotent). After 21 days of silence it suggests "no reply".
- **Outcomes:** replied, interview, offer, rejected (with reason) move the Kanban card and feed `/insights`:
  interview rate per application, funnel, conversion by resume variant, score band, source and track.
- **New-match emails** (`email_new_matches`): only if the student turned alerts on and SMTP is configured.

## Hard rules
- One polite follow-up reminder, never a sequence.
- Alerts only with the student's opt-in; WhatsApp only with `whatsapp` consent.

## AI use
None.

## Settings
`follow_up_days` 7, `smtp_enabled`, per-user `email_alerts`.

## Quality bar
Not an accuracy problem. Track: share of applications with an outcome recorded, reminders acted on, alert
unsubscribe rate. Tests: `uv run pytest -q tests -k "follow or outcome or tracker or insights"`.

## Failure modes
| Symptom | Cause | Fix |
|---|---|---|
| No alert emails | SMTP not set, or alerts off | Set SMTP on Render; check Settings |
| Reminder missing | Job not marked Applied | Mark it Applied (the extension does it on submit) |

## Changing it safely
Keep `follow_up_sweep` idempotent (it may run on several workers). Run the tests above.

## Watch in production
Reminders created per day, outcomes recorded per week, interview rate trend.
