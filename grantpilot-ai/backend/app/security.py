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


def _origin_allowed(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        # Same-origin navigations and some clients omit Origin; require for cookie CSRF path
        # when Sec-Fetch-Site is cross-site.
        site = (request.headers.get("sec-fetch-site") or "").lower()
        if site in ("cross-site", "same-site"):
            return False
        return True
    trusted = get_settings().trusted_origins()
    return origin in trusted


async def get_current_context(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    raw = request.cookies.get(cookie_name())
    vs = await load_valid_session(db, raw, touch_activity=True)
    if not vs:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    # CSRF + Origin on state-changing requests
    if request.method not in SAFE_METHODS:
        if not _origin_allowed(request):
            raise HTTPException(status_code=403, detail="Untrusted Origin")
        csrf_header = request.headers.get("x-csrf-token") or request.headers.get("X-CSRF-Token")
        if not verify_csrf(vs.session, csrf_header):
            raise HTTPException(status_code=403, detail="CSRF validation failed")

    # Expose for logout / org switch
    request.state.auth_session_id = vs.session.id
    request.state.raw_session_token = raw

    return {
        "user_id": vs.user.id,
        "organisation_id": vs.session.organisation_id,
        "role": vs.role,
        "email": vs.user.email,
        "session_id": vs.session.id,
    }
