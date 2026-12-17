"""Eligibility shared by dashboard counts, match lists and follow-up scoring."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import and_, or_

from app.models import Job, JobMatch, Stage

# Employers' own boards keep a posting open until they take it down, so its published date says little about whether it
# is still open: the "listed by a source in the last 4 days" rule decides that. They are held to this age limit instead
# of the student's freshness window (aggregator and feed postings keep that window). Ingest stores board jobs up to
# the same limit.
EMPLOYER_BOARDS = ("greenhouse", "lever", "ashby", "career_page")
BOARD_MAX_AGE_DAYS = 90

# A student's own record outlives the posting: applications and their outcomes (rejections included). Selected by
# stage only: a match moved back to Found or Shortlisted is an open lane again, so Scout and the dashboard's open list
# never re-tailor or show a closed posting.
HISTORY_STAGES = (Stage.applied, Stage.interview, Stage.offer, Stage.rejected)


def visible_match(now: datetime, max_age_days: int, stages: Sequence[str] | None = None):
    """Which matches are shown.

    History is always visible, even after the posting closes: applications, interviews, offers and rejections by stage. Skipped jobs are visible when the student asks for them by stage (the Skipped tab), so a
    skip can still be restored. Everything else must still be an open posting: listed by a source in the last 4 days,
    not a dead link, not flagged as a scam, and inside the freshness window unless the student shortlisted it (employer
    board postings use the board limit instead of the window).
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
            or_(JobMatch.stage == Stage.shortlisted, fresh_enough(now, max_age_days)),
        ),
    )


def fresh_enough(now: datetime, max_age_days: int):
    """The posting's age is inside the student's window, or it is an employer board posting under the board limit."""
    return or_(
        Job.posted_at.is_(None),
        Job.posted_at >= now - timedelta(days=max_age_days),
        and_(Job.source.in_(EMPLOYER_BOARDS), Job.posted_at >= now - timedelta(days=BOARD_MAX_AGE_DAYS)),
    )
