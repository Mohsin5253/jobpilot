"""Match list visibility for closed postings, and the Apply now data: a vetted recruiter email and the career page."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db import session_scope
from app.models import CompanyContact, Job, JobMatch, User
from app.schemas import ContactOut, JobOut
from app.services.apply_options import pick_apply_link

NOW = datetime.now(UTC)


async def _match(company: str, *, stage: str = "found", seen_days_ago: float = 0, applied: bool = False, **job) -> str:
    async with session_scope() as s:
        me = (await s.execute(select(User))).scalar_one()
        j = Job(source="t", external_id=company, company=company, title=f"{company} Intern", url=f"https://{company.lower()}.example/jobs/1",
                last_seen_at=NOW - timedelta(days=seen_days_ago), posted_at=NOW - timedelta(days=2), **job)
        s.add(j)
        await s.flush()
        m = JobMatch(user_id=me.id, job_id=j.id, score=70.0, semantic_score=70, skill_score=60, strengths=[], gaps=[], stage=stage,
                     applied_at=NOW - timedelta(days=9) if applied else None)
        s.add(m)
        await s.flush()
        return str(m.id)


async def _companies(c, query: str) -> set[str]:
    page = (await c.get(f"/api/matches?{query}&limit=100")).json()
    return {i["job"]["company"] for i in page["items"]}


# ---------------------------------------------------------------- list visibility


async def test_closed_posting_hides_open_matches_but_keeps_application_history(authed):
    await _match("Openco", stage="found")
    await _match("Closedco", stage="found", seen_days_ago=6)
    await _match("Rejectedco", stage="rejected", seen_days_ago=6, applied=True)
    await _match("Appliedco", stage="applied", seen_days_ago=6, applied=True)
    # A rejection the student dragged on the board, with no email ever sent.
    await _match("Boardrejectedco", stage="rejected", seen_days_ago=6)

    assert await _companies(authed, "") == {"Openco", "Rejectedco", "Appliedco", "Boardrejectedco"}
    assert await _companies(authed, "stage=rejected") == {"Rejectedco", "Boardrejectedco"}
    counts = (await authed.get("/api/stats/overview")).json()["stage_counts"]
    assert counts["rejected"] == 2 and counts["applied"] == 1 and counts["found"] == 1


async def test_a_match_moved_back_to_an_open_stage_is_not_history_when_its_posting_closed(authed):
    # Applied once, then dragged back to "found": it is an open lane again, so a closed posting is hidden there. Scout's
    # recheck of open matches (and so the Tailor and Outreach) must never pick it up.
    await _match("Movedbackco", stage="found", seen_days_ago=9, applied=True)
    await _match("Stillopenco", stage="found", applied=True)
    assert await _companies(authed, "stage=found&stage=shortlisted") == {"Stillopenco"}
    from app.services.match_visibility import visible_match

    async with session_scope() as s:
        ids = (await s.execute(
            select(JobMatch.id).join(Job, Job.id == JobMatch.job_id).where(JobMatch.stage.in_(["found", "shortlisted"]), visible_match(NOW, 14))
        )).scalars().all()
        companies = {(await s.get(Job, (await s.get(JobMatch, i)).job_id)).company for i in ids}
    assert companies == {"Stillopenco"}


async def test_skipped_tab_lists_skipped_jobs_even_after_they_close(authed):
    await _match("Skippedco", stage="archived", seen_days_ago=9)
    await _match("Openskipped", stage="archived")
    assert await _companies(authed, "stage=archived") == {"Skippedco", "Openskipped"}
    # Skipped jobs stay out of the default list and the dashboard counts.
    assert await _companies(authed, "") == set()
    assert (await authed.get("/api/stats/overview")).json()["total_matches"] == 0


async def test_closed_jobs_are_not_offered_for_restore_in_open_lists(authed):
    await _match("Staleco", stage="shortlisted", seen_days_ago=6)
    await _match("Deadco", stage="found", link_status="dead")
    assert await _companies(authed, "stage=found&stage=shortlisted") == set()


# ---------------------------------------------------------------- the career page link


def test_career_link_prefers_direct_company_then_ats_then_listing():
    links = [
        {"publisher": "LinkedIn", "url": "https://www.linkedin.com/jobs/view/1", "direct": False},
        {"publisher": "Naukri", "url": "https://www.naukri.com/job-listings-1", "direct": False},
        {"publisher": "Greenhouse", "url": "https://boards.greenhouse.io/acme/jobs/1", "direct": True},
        {"publisher": "Acme", "url": "https://careers.acme.com/jobs/1", "direct": True},
    ]
    assert pick_apply_link("https://www.linkedin.com/jobs/view/1", links) == ("https://careers.acme.com/jobs/1", "company")
    assert pick_apply_link("", links[:3]) == ("https://boards.greenhouse.io/acme/jobs/1", "ats")
    # An aggregator link that is really an ATS board still counts as the board.
    assert pick_apply_link("", [links[0], {"url": "https://jobs.lever.co/acme/1", "direct": False}]) == ("https://jobs.lever.co/acme/1", "ats")


def test_career_link_never_calls_a_job_board_a_career_page():
    kind = pick_apply_link("https://www.linkedin.com/jobs/view/1", [{"publisher": "LinkedIn", "url": "https://www.linkedin.com/jobs/view/1", "direct": False}])
    assert kind == ("https://www.linkedin.com/jobs/view/1", "listing")
    assert pick_apply_link("https://in.indeed.com/viewjob?jk=1", [])[1] == "listing"
    assert pick_apply_link("https://unstop.com/o/abc", [{"url": "https://unstop.com/o/abc", "direct": True}])[1] == "listing"


def test_career_link_refuses_unsafe_or_empty_urls():
    assert pick_apply_link("", []) == (None, "none")
    assert pick_apply_link("javascript:alert(1)", [{"url": "data:text/html,x", "direct": True}]) == (None, "none")
    assert pick_apply_link("http://careers.acme.com/1", [{"url": "ftp://x.acme.com/1", "direct": True}]) == ("http://careers.acme.com/1", "listing")


def _job(**kw) -> JobOut:
    base = dict(id="00000000-0000-0000-0000-000000000001", source="greenhouse", company="Acme", title="Intern", location="", remote=False,
                url="https://boards.greenhouse.io/acme/jobs/1", description="", salary_min=None, salary_max=None, recruiter_email=None,
                skills=[], track="technical", posted_at=None, last_seen_at=NOW)
    return JobOut(**{**base, **kw})


def test_job_out_exposes_career_link_and_hides_it_when_the_link_is_dead():
    job = _job(apply_links=[{"publisher": "Greenhouse", "url": "https://boards.greenhouse.io/acme/jobs/1", "direct": True}])
    assert (job.apply_url, job.apply_kind) == ("https://boards.greenhouse.io/acme/jobs/1", "ats")
    dead = _job(link_status="dead")
    assert dead.apply_url is None and dead.apply_kind == "none"


# ---------------------------------------------------------------- the recruiter email


def test_job_out_shows_only_a_publishable_recruiter_email():
    assert _job(recruiter_email="Talent@Acme.com", company_domain="acme.com").public_recruiter_email == "talent@acme.com"
    assert _job(recruiter_email="talent@acme.com").public_recruiter_email == "talent@acme.com"
    # Accommodation / fraud-report inboxes, free mail, lookalikes and other companies' domains are not recruiters.
    for bad in ("accommodations@acme.com", "report-fraud@acme.com", "someone@gmail.com", "talent@acme-careers.xyz", "no-reply@acme.com"):
        assert _job(recruiter_email=bad, company_domain="acme.com").public_recruiter_email is None, bad
    assert _job(recruiter_email="hr@other.com", company_domain="acme.com").public_recruiter_email is None
    assert _job(recruiter_email=None).public_recruiter_email is None


def _contact(**kw) -> ContactOut:
    base = dict(id="00000000-0000-0000-0000-000000000002", domain="acme.com", email="x@acme.com", kind="person", first_name="", last_name="",
                position="", seniority="", department="", source="website", confidence=0, verification="", sources=[{"uri": "https://acme.com/careers"}], linkedin=None)
    return ContactOut(**{**base, **kw})


def test_contact_flags_hiring_inboxes_and_recruiters_and_the_policy_basis():
    assert _contact(email="careers@acme.com", kind="generic").hiring is True
    assert _contact(email="priya@acme.com", position="Senior Talent Acquisition Partner", source="hunter", verification="valid", confidence=95).hiring is True
    assert _contact(email="dev@acme.com", position="Staff Engineer", department="it", source="hunter", verification="valid", confidence=95).hiring is False
    assert _contact(email="hello@acme.com", kind="generic").hiring is False
    assert _contact(email="jobs@acme.com", kind="generic", source="posting").basis == "posting"
    assert _contact(email="careers@acme.com", kind="generic").basis == "company_page"
    # Hunter contacts without a 'valid' verdict are not allowed as recipients, and so are never shown as one.
    assert _contact(email="priya@acme.com", source="hunter", verification="accept_all", confidence=99).basis == "rejected"
    assert _contact(email="careers@gmail.com", kind="generic").basis == "rejected"


async def test_contacts_endpoint_only_returns_addresses_the_recipient_policy_allows(authed):
    mid = await _match("Acme", company_domain="acme.com", recruiter_email="talent@acme.com")
    async with session_scope() as s:
        for email, source, verification, conf in [
            ("careers@acme.com", "website", "", 0),
            ("someone@gmail.com", "website", "", 0),
            ("guess@acme.com", "hunter", "accept_all", 99),
            ("priya@acme.com", "hunter", "valid", 99),
        ]:
            s.add(CompanyContact(domain="acme.com", company="Acme", email=email, kind="person" if source == "hunter" else "generic", source=source,
                                 verification=verification, confidence=conf, sources=[{"uri": "https://acme.com/careers", "last_seen_on": None}]))
    out = (await authed.get(f"/api/matches/{mid}/contacts")).json()
    emails = {c["email"] for c in out["contacts"]}
    assert emails == {"careers@acme.com", "priya@acme.com"}
    assert all(c["basis"] != "rejected" for c in out["contacts"])
    # The posting's own address is part of the answer even before any lookup ran, with its source.
    posting = (await authed.get(f"/api/matches/{mid}")).json()["job"]
    assert posting["public_recruiter_email"] == "talent@acme.com"


# ---------------------------------------------------------------- employer boards vs the freshness window


async def test_freshness_window_applies_to_feeds_but_not_to_employer_boards(authed):
    for name, source, age in [("Boardco", "greenhouse", 40), ("Leverco", "lever", 40), ("Feedco", "adzuna", 40),
                              ("Oldboardco", "greenhouse", 120), ("Newfeedco", "adzuna", 3)]:
        mid = await _match(name, stage="found")
        async with session_scope() as s:
            m = await s.get(JobMatch, mid)
            j = await s.get(Job, m.job_id)
            j.source, j.posted_at = source, NOW - timedelta(days=age)
    # Default window is 14 days: only the feed posting older than that is hidden, and the board posting past 90 days.
    assert await _companies(authed, "stage=found") == {"Boardco", "Leverco", "Newfeedco"}


async def test_scout_candidates_include_old_employer_board_postings(authed):
    from app.agents.scout import shared_candidates
    from app.schemas import Preferences

    async with session_scope() as s:
        me = (await s.execute(select(User))).scalar_one()
        for name, source, age in [("Boardco", "greenhouse", 40), ("Feedco", "adzuna", 40), ("Oldboardco", "lever", 120)]:
            s.add(Job(source=source, external_id=name, company=name, title="Software Engineering Intern", location="Bengaluru, India",
                      url=f"https://{name.lower()}.example/1", last_seen_at=NOW, posted_at=NOW - timedelta(days=age), embedding=[0.1] * 384))
    prefs = Preferences(max_age_days=14, locations=[])
    got = await shared_candidates(me.id, prefs, [0.1] * 384, None, NOW)
    assert {j.company for j in got} == {"Boardco"}
