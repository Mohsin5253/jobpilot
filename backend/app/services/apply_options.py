"""What Apply now offers for a job: the page to apply on and the recruiter email worth showing.

Nothing here fetches anything or sends anything. The student opens the link themselves, or approves a draft.
"""

import re
from urllib.parse import urlparse

# Job boards JobPilot only ever links to (never fetches or automates). Their pages are listings, not the company's own.
LISTING_ONLY = ("linkedin.com", "glassdoor.", "indeed.", "naukri.com", "wellfound.com", "angel.co", "internshala.com", "unstop.com")
# Hosted application systems: the employer's own board, on a vendor's domain.
ATS_HOSTS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com", "myworkdayjobs.com", "icims.com",
    "jobvite.com", "breezy.hr", "recruitee.com", "bamboohr.com", "teamtailor.com",
)


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _matches(host: str, names: tuple[str, ...]) -> bool:
    labels = host.split(".")
    # "indeed." means the brand label on any TLD (in.indeed.com, indeed.co.uk); "naukri.com" means that domain and subdomains.
    return any((n[:-1] in labels) if n.endswith(".") else (host == n or host.endswith("." + n)) for n in names)


def pick_apply_link(job_url: str, apply_links: list[dict] | None) -> tuple[str | None, str]:
    """The best page to apply on, and what it is: ("url", "company" | "ats" | "listing"), or (None, "none").

    Order: a direct link on the company's own domain, a direct link to its hosted board (Greenhouse, Lever, Ashby...),
    an ATS board link some aggregator passed on, then anything else, which is only ever called a listing.
    LinkedIn, Indeed, Naukri and the other job boards are always a listing, even when a feed marks them direct.
    """
    candidates: list[tuple[str, bool]] = [(a["url"], bool(a.get("direct"))) for a in apply_links or [] if isinstance(a.get("url"), str)]
    candidates.append((job_url or "", False))
    best: tuple[int, str, str] | None = None
    for url, direct in candidates:
        url = url.strip()
        if not re.match(r"^https?://", url, re.I) or not _host(url):
            continue
        host = _host(url)
        if _matches(host, LISTING_ONLY):
            rank, kind = 4, "listing"
        elif direct and not _matches(host, ATS_HOSTS):
            rank, kind = 0, "company"
        elif direct or _matches(host, ATS_HOSTS):
            rank, kind = (1 if direct else 2), "ats"
        else:
            rank, kind = 3, "listing"
        if best is None or rank < best[0]:
            best = (rank, url, kind)
    return (best[1], best[2]) if best else (None, "none")
