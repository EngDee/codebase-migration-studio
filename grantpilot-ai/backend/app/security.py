"""Password hashing and session-based request authentication."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from passlib.context import CryptContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.services.sessions import (
    cookie_name,
    load_valid_session,
    verify_csrf,
)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
settings = get_settings()

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def origin_allowed(request: Request) -> bool:
    """Fail-closed Origin allowlist for browser cookie/CSRF paths.

    A trusted Origin header is **required**. Missing Origin is rejected so that
    non-browser clients cannot silently skip the browser protection model.
    Sec-Fetch-Site cross-site / same-site without a matching Origin is also rejected.
    """
    origin = request.headers.get("origin")
    if not origin:
        return False
    trusted = get_settings().trusted_origins()
    if origin not in trusted:
        return False
    site = (request.headers.get("sec-fetch-site") or "").lower()
    if site == "cross-site":
        # Cross-site requests must still present an allowlisted Origin (already checked).
        # Keep allowlisted Origin valid for SPA↔API cross-origin on the same trust list.
        return True
    return True


# Back-compat alias used by auth routes
_origin_allowed = origin_allowed


async def get_current_context(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    raw = request.cookies.get(cookie_name())
    vs = await load_valid_session(db, raw, touch_activity=True)
    if not vs:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    # CSRF + Origin on state-changing requests (fail-closed Origin)
    if request.method not in SAFE_METHODS:
        if not origin_allowed(request):
            raise HTTPException(status_code=403, detail="Untrusted Origin")
        csrf_header = request.headers.get("x-csrf-token") or request.headers.get("X-CSRF-Token")
        if not verify_csrf(vs.session, csrf_header):
            raise HTTPException(status_code=403, detail="CSRF validation failed")

    request.state.auth_session_id = vs.session.id
    request.state.raw_session_token = raw
    # Exposed for RbacGateMiddleware and route helpers
    request.state.org_role = vs.role
    request.state.organisation_id = vs.session.organisation_id
    request.state.user_id = vs.user.id

    return {
        "user_id": vs.user.id,
        "organisation_id": vs.session.organisation_id,
        "role": vs.role,
        "email": vs.user.email,
        "session_id": vs.session.id,
    }
