"""Scout: hands the Matcher the real, open, relevant jobs this user hasn't seen, from the shared index.

Fetching is shared (app/services/ingest.py): each board, feed and search is fetched once for every user
who wants it, scam-filtered, link-checked, de-duplicated across boards and embedded once. The Scout makes
sure this user's own boards and searches are in that index (fetching any that are due right now, so a new
account's first run finds jobs immediately), then reads it: nearest to the resume first, through this
user's own filters. Refresh runs, started by the ingester when a new job is close to the resume, only
look at jobs indexed since the last look.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, exists, or_, select

from app.agents.common import PipelineState, agent_step, bump_stats, load_profile
from app.config import settings
from app.db import session_scope
from app.models import Job, JobMatch, Profile, Stage
from app.schemas import Preferences
from app.services.ingest import claim_due, ensure_user_targets, ingest, widest
from app.services.match_visibility import BOARD_MAX_AGE_DAYS, EMPLOYER_BOARDS, fresh_enough, visible_match
from app.services.job_store import job_as_posting
from app.sources.base import is_relevant

RECHECK_LIMIT = 25  # open matches re-checked when a run finds nothing new
OPEN_DAYS = 4  # a job no source has listed for this long is treated as closed (as on the dashboard)


async def shared_candidates(user_id: uuid.UUID, prefs, profile_vec: list[float], since: datetime | None, now: datetime) -> list[Job]:
    filters = [
        Job.last_seen_at >= now - timedelta(days=OPEN_DAYS),
        or_(Job.link_status.is_(None), Job.link_status != "dead"),
        fresh_enough(now, prefs.max_age_days),
        ~exists().where(and_(JobMatch.job_id == Job.id, JobMatch.user_id == user_id)),
    ]
    if since:
        filters.append(Job.fetched_at > since)
    # Jobs a college posted are for its own students only.
    from app.models import OrgMember

    mine = select(OrgMember.org_id).where(OrgMember.user_id == user_id).scalar_subquery()
    filters.append(or_(Job.org_id.is_(None), Job.org_id == mine))
    async with session_scope() as s:
        # Nearest first via the HNSW index, then this user's exact filters in Python.
        rows = (
            await s.execute(select(Job).where(*filters).order_by(Job.embedding.cosine_distance(profile_vec)).limit(settings.scout_candidates * 4))
        ).scalars().all()
        # Employer boards are held to the board limit, not the freshness window (see match_visibility).
        board_prefs = prefs.model_copy(update={"max_age_days": max(prefs.max_age_days, BOARD_MAX_AGE_DAYS)})

        def relevant(j: Job) -> bool:
            return is_relevant(job_as_posting(j), board_prefs if j.source in EMPLOYER_BOARDS else prefs, now)

        keep = [j for j in rows if relevant(j)]
        if len(keep) < settings.scout_candidates:
            # HNSW post-filtering can exhaust its window on seen or inaccessible jobs.
            # Page through exact distances, retaining the same tenant and freshness rules.
            exact = select(Job).where(*filters).order_by(Job.embedding.cosine_distance(profile_vec) + 0.0, Job.id)
            keep = []
            stream = await s.stream_scalars(exact.execution_options(yield_per=100))
            try:
                async for job in stream:
                    if relevant(job):
                        keep.append(job)
                        if len(keep) >= settings.scout_candidates:
                            break
            finally:
                await stream.close()
    return keep[: settings.scout_candidates]


async def run_scout(state: PipelineState) -> dict:
    from app.agents.matcher import ensure_profile_embedding

    async with agent_step(state, "scout") as step:
        profile, resume, prefs = await load_profile(state["user_id"])
        research = dict(profile.research or {})
        now = datetime.now(UTC)
        refresh = bool(state.get("refresh"))

        report: dict[str, str] = {}
        merged = dead = 0
        if not refresh:
            # This user's boards and searches join the shared index; any that are due are fetched now.
            mine = await ensure_user_targets(prefs, resume.skills)
            claimed = await claim_due(len(mine) + 2, only=mine)
            # Shared target settings can lag a preference edit until the next sync.
            # Expand this fetch without losing any other user's coverage or bypassing leases.
            for target in claimed:
                target.fetch_prefs = widest([prefs, Preferences.model_validate(target.fetch_prefs)])
            fetched = await ingest(claimed)
            report, merged, dead = fetched.report, fetched.merged, fetched.dead

        profile_vec = list(profile.embedding) if profile.embedding is not None else await ensure_profile_embedding(profile.id, resume)
        cursor = research.get("match_cursor")
        since = datetime.fromisoformat(cursor) if refresh and cursor else None
        jobs = await shared_candidates(uuid.UUID(state["user_id"]), prefs, profile_vec, since, now)

        # Preserve concurrent profile updates: re-read it under a row lock
        # and change only the Scout's own key, so neither overwrites the other.
        async with session_scope() as s:
            row = (await s.execute(select(Profile).where(Profile.id == profile.id).with_for_update())).scalar_one()
            row.research = {**(row.research or {}), "match_cursor": now.isoformat()}

        new_ids = [str(j.id) for j in jobs]
        # Nothing new: the rest of the crew works on your open matches instead (re-verify links, re-rank against
        # your current resume, tailor and draft whatever is still missing), so every agent still does its job.
        recheck: list[str] = []
        if not refresh:  # also used if the Verifier blocks every new posting
            async with session_scope() as s:
                recheck = [
                    str(m)
                    for m in (
                        await s.execute(
                            select(JobMatch.id)
                            .join(Job, Job.id == JobMatch.job_id)
                            .where(
                                JobMatch.user_id == uuid.UUID(state["user_id"]),
                                JobMatch.stage.in_([Stage.found, Stage.shortlisted]),
                                visible_match(now, prefs.max_age_days),
                            )
                            .order_by(JobMatch.score.desc())
                            .limit(RECHECK_LIMIT)
                        )
                    ).scalars()
                ]
        step.detail = (f"{len(new_ids)} new for you" if new_ids else "No new postings") + " from the shared index"
        if recheck and not new_ids:
            step.detail += f" · re-checking your {len(recheck)} open match{'es' if len(recheck) != 1 else ''}"
        if not new_ids and not recheck:
            step.detail += f" · No open matches within {prefs.max_age_days} days. Try a wider date range or fewer keywords."
            if prefs.internships_only:
                step.detail += (" Only internship and entry-level titles are kept: turn off 'Internships & entry-level only' in"
                                " Settings to see every role (senior ones still rank low).")
        if not refresh and not report:
            step.detail += " · Searched the current index while boards are between refreshes"
        if report:
            step.detail += " · " + ", ".join(f"{k}: {v}" for k, v in report.items())
        extras = [f"{merged} merged from other boards" if merged else "", f"{dead} closed listings dropped" if dead else ""]
        if any(extras):
            step.detail += " · " + " · ".join(x for x in extras if x)
        await bump_stats(state["run_id"], jobs_fetched=len(jobs), new_jobs=len(new_ids))
        return {"new_job_ids": new_ids, "recheck_match_ids": recheck, "done": ["scout"]}
