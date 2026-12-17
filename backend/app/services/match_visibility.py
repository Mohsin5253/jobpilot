"""Eligibility shared by dashboard counts, match lists and follow-up scoring."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import and_, or_

from app.models import Job, JobMatch, Stage

# A student's own record outlives the posting: applications and their outcomes (rejections included). Selected by
# stage only: a match moved back to Found or Shortlisted is an open lane again, so Scout and the dashboard's open list
# never re-tailor or show a closed posting.
HISTORY_STAGES = (Stage.applied, Stage.interview, Stage.offer, Stage.rejected)


def visible_match(now: datetime, max_age_days: int, stages: Sequence[str] | None = None):
    """Which matches are shown.

    History is always visible, even after the posting closes: applications, interviews, offers and rejections by stage. Skipped jobs are visible when the student asks for them by stage (the Skipped tab), so a
    skip can still be restored. Everything else must still be an open posting: listed by a source in the last 4 days,
    not a dead link, not flagged as a scam, and inside the freshness window unless the student shortlisted it.
    """
    history = JobMatch.stage.in_(HISTORY_STAGES)
    if stages and Stage.archived in stages:
        history = or_(history, JobMatch.stage == Stage.archived)
    return or_(
        history,
        and_(
            Job.link_status.is_distinct_from("dead"),
            Job.legit_status.is_distinct_from("suspicious"),
            Job.last_seen_at >= now - timedelta(days=4),
            or_(JobMatch.stage == Stage.shortlisted, Job.posted_at.is_(None),
                Job.posted_at >= now - timedelta(days=max_age_days)),
        ),
    )
