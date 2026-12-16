"""Your proof-of-skills pack, and its public page."""

import secrets
import hashlib
from base64 import urlsafe_b64encode
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import RedirectResponse
from app.config import settings
from app.logging import log
from app.api.routes.google_auth import make_state, read_state
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select

from app.api.deps import RealUserDep, SessionDep, UserDep
from app.models import Profile
from app.schemas import ResumeData
from app.services.consent import grant, has, withdraw
from app.services.evidence import (
    ITEM_KINDS,
    EvidenceError,
    check_item,
    evidenced_skills,
    fetch_codeforces,
    fetch_github,
    new_verify_code,
    public_view,
)
from app.services.ratelimit import hit
from app.sources.base import USER_AGENT
from app.safety import egress

router = APIRouter(tags=["evidence"])


class HandleIn(BaseModel):
    handle: str = Field(min_length=1, max_length=100)


class ItemIn(BaseModel):
    kind: str = Field(default="project")
    title: str = Field(min_length=1, max_length=120)
    url: HttpUrl


class PublicIn(BaseModel):
    public: bool


async def _profile(session, user_id) -> Profile:
    p = (await session.execute(select(Profile).where(Profile.user_id == user_id))).scalar_one()
    return p


async def _out(session, p: Profile) -> dict:
    ev = dict(p.evidence or {})
    public = bool(p.proof_slug) and await has(session, p.user_id, "public_proof")
    return {
        "github_oauth": bool(settings.github_client_id and settings.github_client_secret),
        "github": ev.get("github"),
        "codeforces": ev.get("codeforces"),
        "items": ev.get("items", []),
        "verify_code": ev.get("verify_code"),
        "skills": evidenced_skills(ev),
        "public": public,
        "slug": p.proof_slug if public else None,
    }


def _client() -> httpx.AsyncClient:
    return egress.client("evidence", headers={"User-Agent": USER_AGENT}, follow_redirects=True)


@router.get("/evidence")
async def get_evidence(user: UserDep, session: SessionDep) -> dict:
    return await _out(session, await _profile(session, user.id))


@router.put("/evidence/github")
async def link_github(body: HandleIn, user: RealUserDep, session: SessionDep) -> dict:
    await hit("evidence", str(user.id))
    p = await _profile(session, user.id)
    try:
        async with _client() as c:
            gh = await fetch_github(c, body.handle)
    except EvidenceError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Couldn't reach GitHub ({type(exc).__name__})") from exc
    ev = dict(p.evidence or {})
    old = ev.get("github") or {}
    same = old.get("username", "").lower() == gh["username"].lower() and old.get("account_id") == gh.get("account_id")
    gh["verified"] = bool(same and gh.get("account_id") and old.get("verified"))
    if not same or not ev.get("verify_code"):
        ev["verify_code"] = new_verify_code()
    gh["verified_at"] = old.get("verified_at") if gh["verified"] else None
    ev["github"] = gh
    p.evidence = ev
    await session.commit()
    return await _out(session, p)


@router.post("/evidence/github/verify")
async def verify_github(user: RealUserDep, session: SessionDep) -> dict:
    """Ownership check: the one-time code must be in the account's public bio right now."""
    await hit("evidence", str(user.id))
    p = await _profile(session, user.id)
    ev = dict(p.evidence or {})
    if not ev.get("github"):
        raise HTTPException(409, "Link your GitHub first")
    try:
        async with _client() as c:
            gh = await fetch_github(c, ev["github"]["username"])
    except (EvidenceError, httpx.HTTPError) as exc:
        raise HTTPException(502, "Could not refresh GitHub. Please retry.") from exc
    if not ev.get("verify_code") or ev["github"].get("account_id") != gh.get("account_id"):
        raise HTTPException(409, "Sync GitHub again to get a new verification code.")
    if ev.get("verify_code", "") not in (gh.get("bio") or ""):
        raise HTTPException(400, f"Add {ev.get('verify_code')} to your GitHub bio (github.com/settings/profile), save, then try again.")
    gh["verified"], gh["verified_at"] = True, datetime.now(UTC).isoformat()
    ev["github"] = gh
    p.evidence = ev
    await session.commit()
    return await _out(session, p)


@router.put("/evidence/codeforces")
async def link_codeforces(body: HandleIn, user: RealUserDep, session: SessionDep) -> dict:
    await hit("evidence", str(user.id))
    p = await _profile(session, user.id)
    try:
        async with _client() as c:
            cf = await fetch_codeforces(c, body.handle)
    except EvidenceError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Couldn't reach Codeforces") from exc
    p.evidence = {**(p.evidence or {}), "codeforces": cf}
    await session.commit()
    return await _out(session, p)


@router.delete("/evidence/{source}")
async def unlink(source: str, user: RealUserDep, session: SessionDep) -> dict:
    if source not in ("github", "codeforces"):
        raise HTTPException(404, "Unknown source")
    p = await _profile(session, user.id)
    p.evidence = {k: v for k, v in (p.evidence or {}).items() if k != source}
    await session.commit()
    return await _out(session, p)


@router.post("/evidence/items")
async def add_item(body: ItemIn, user: RealUserDep, session: SessionDep) -> dict:
    if body.kind not in ITEM_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(sorted(ITEM_KINDS))}")
    p = await _profile(session, user.id)
    items = list((p.evidence or {}).get("items", []))
    if len(items) >= 20:
        raise HTTPException(409, "Up to 20 items")
    async with _client() as c:
        item = await check_item(c, {"id": secrets.token_hex(4), "kind": body.kind, "title": body.title.strip(), "url": str(body.url), "self_reported": True})
    p.evidence = {**(p.evidence or {}), "items": [*items, item]}
    await session.commit()
    return await _out(session, p)


@router.delete("/evidence/items/{item_id}")
async def remove_item(item_id: str, user: RealUserDep, session: SessionDep) -> dict:
    p = await _profile(session, user.id)
    p.evidence = {**(p.evidence or {}), "items": [i for i in (p.evidence or {}).get("items", []) if i.get("id") != item_id]}
    await session.commit()
    return await _out(session, p)


@router.put("/evidence/public")
async def set_public(body: PublicIn, user: RealUserDep, session: SessionDep) -> dict:
    """Publishing needs the `public_proof` consent; unpublishing withdraws it."""
    p = await _profile(session, user.id)
    if body.public:
        await grant(session, user.id, "public_proof")
        p.proof_slug = p.proof_slug or secrets.token_urlsafe(8).lower().replace("_", "").replace("-", "")[:10]
    else:
        await withdraw(session, user.id, "public_proof")
    await session.commit()
    return await _out(session, p)


@router.get("/public/proof/{slug}")
async def public_proof(slug: str, session: SessionDep) -> dict:
    """The shareable proof page (no sign-in). Evidence only: no email, phone or resume."""
    p = (await session.execute(select(Profile).where(Profile.proof_slug == slug))).scalar_one_or_none()
    if p is None or not await has(session, p.user_id, "public_proof"):
        raise HTTPException(404, "This proof page isn't published")
    resume = ResumeData.model_validate(p.resume or {})
    edu = resume.education[0] if resume.education else None
    headline = " · ".join(x for x in [(edu.degree if edu else ""), (edu.school if edu else "")] if x)
    view = public_view(p.evidence or {}, resume.name or "JobPilot candidate", headline)
    # Entries the student's college verified and the student chose to show: "Verified by <college>". Never stipends.
    from sqlalchemy import text as _text

    rows = (
        await session.execute(
            _text("SELECT a.kind, a.sub_type, a.category, a.title, a.organisation, a.level, a.position, a.start_date, a.end_date, a.ongoing, c.name AS college "
                  "FROM student_achievements a JOIN campuses c ON c.id = a.campus_id WHERE a.user_id = :u AND a.status = 'verified' AND a.show_on_proof_page "
                  "ORDER BY a.start_date DESC NULLS LAST LIMIT 30"),
            {"u": p.user_id},
        )
    ).all()
    view["college_verified"] = [
        {"kind": r.kind, "type": r.sub_type or r.category, "title": r.title, "organisation": r.organisation, "level": r.level, "position": r.position,
         "start": r.start_date.isoformat() if r.start_date else None, "end": r.end_date.isoformat() if r.end_date else None, "ongoing": r.ongoing,
         "verified_by": r.college}
        for r in rows
    ]
    return view


def _callback_url():
    return settings.app_url.rstrip("/") + "/api/evidence/github/callback"


def _challenge(verifier: str):
    return urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


@router.get("/evidence/github/start")
async def github_start(user: RealUserDep):
    if not settings.github_client_id or not settings.github_client_secret:
        raise HTTPException(503, "Use your public GitHub username instead.")
    verifier = secrets.token_urlsafe(48)
    challenge = _challenge(verifier)
    params = urlencode(dict(client_id=settings.github_client_id, redirect_uri=_callback_url(),
                            state=make_state({"github": str(user.id), "challenge": challenge}),
                            code_challenge=challenge, code_challenge_method="S256", scope=""))
    response = RedirectResponse("https://github.com/login/oauth/authorize?" + params, status_code=303)
    response.set_cookie("jp_gh", verifier, httponly=True, secure=settings.cookie_secure, samesite="lax", max_age=600)
    return response


@router.get("/evidence/github/callback")
async def github_callback(request: Request, user: RealUserDep, session: SessionDep, code: str = "", state: str = ""):
    def back(status: str):
        response = RedirectResponse(settings.app_url.rstrip("/") + "/proof?github=" + status, status_code=303)
        response.delete_cookie("jp_gh")
        return response

    verifier = request.cookies.get("jp_gh", "")
    data = read_state(state) if state.isascii() else None
    if not (code and verifier and data and data.get("github") == str(user.id)
            and data.get("challenge") == _challenge(verifier) and settings.github_client_secret):
        return back("failed")
    await hit("evidence", str(user.id))
    try:
        async with egress.client("evidence", follow_redirects=False) as c:
            stage = "exchange"
            token = await c.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"},
                                 data=dict(code=code, code_verifier=verifier, client_id=settings.github_client_id,
                                           client_secret=settings.github_client_secret, redirect_uri=_callback_url()))
            result = token.raise_for_status().json()
            if not result.get("access_token"):
                log.warning("github.exchange_failed", reason=result.get("error", "unknown")[:60])
                return back("failed")
            access = result["access_token"]
            stage = "identity"
            account = await c.get("https://api.github.com/user", headers={"Authorization": f"Bearer {access}"})
            identity = account.raise_for_status().json()
            stage = "repositories"
            gh = await fetch_github(c, identity["login"], token=access)
            if not gh.get("account_id") or gh["account_id"] != identity["id"]:
                return back("failed")
    except (httpx.HTTPError, ValueError, KeyError, EvidenceError) as exc:
        log.warning("github.verify_failed", stage=stage, error=type(exc).__name__, status=getattr(getattr(exc, "response", None), "status_code", None))
        return back("failed")
    profile = await _profile(session, user.id)
    gh.update(verified=True, verified_at=datetime.now(UTC).isoformat())
    profile.evidence = {**(profile.evidence or {}), "github": gh, "verify_code": new_verify_code()}
    await session.commit()
    return back("connected")
