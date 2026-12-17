"""Eligibility shared by dashboard counts, match lists and follow-up scoring."""

from datetime import datetime, timedelta

from sqlalchemy import and_, or_

from app.models import Job, JobMatch, Stage


def visible_match(now: datetime, max_age_days: int):
    # Preserve application history even after a posting closes.
    return or_(
        JobMatch.stage.in_((Stage.applied, Stage.interview, Stage.offer)),
        and_(
            Job.link_status.is_distinct_from("dead"),
            Job.legit_status.is_distinct_from("suspicious"),
            Job.last_seen_at >= now - timedelta(days=4),
            or_(JobMatch.stage == Stage.shortlisted, Job.posted_at.is_(None),
                Job.posted_at >= now - timedelta(days=max_age_days)),
        ),
    )
