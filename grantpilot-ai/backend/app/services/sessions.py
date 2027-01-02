"""Opaque server-managed browser sessions.

Only hashes of session and CSRF secrets are persisted. Raw secrets are returned
once to the transport layer (Set-Cookie / JSON CSRF) and never logged.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import set_tenant_guc
from app.models import AuthSession, Membership, User

# Throttle idle/activity stamp writes (seconds)
_ACTIVITY_WRITE_MIN_INTERVAL = 60


class SessionRotationError(ValueError):
    """Raised when rotation is refused (expired, revoked, or invalid state)."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_secret(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def cookie_name() -> str:
    settings = get_settings()
    if settings.normalized_env() == "production":
        return "__Host-grantpilot_session"
    return settings.SESSION_COOKIE_NAME_DEV


def cookie_secure() -> bool:
    return get_settings().normalized_env() == "production" or get_settings().SESSION_COOKIE_SECURE


@dataclass
class IssuedSession:
    session_id: str
    raw_token: str
    raw_csrf: str
    user_id: str
    organisation_id: str
    idle_expires_at: datetime
    absolute_expires_at: datetime


async def create_session(
    db: AsyncSession,
    *,
    user_id: str,
    organisation_id: str,
    rotated_from_id: str | None = None,
    absolute_expires_at: datetime | None = None,
) -> IssuedSession:
    """Issue a new opaque session.

    When *absolute_expires_at* is provided (rotation), the replacement inherits
    the original absolute lifetime so org-switch cannot extend it.
    """
    settings = get_settings()
    now = _utcnow()
    raw_token = new_secret(32)
    raw_csrf = new_secret(32)
    absolute = _as_utc(absolute_expires_at) if absolute_expires_at is not None else (
        now + timedelta(minutes=settings.SESSION_ABSOLUTE_MINUTES)
    )
    idle = now + timedelta(minutes=settings.SESSION_IDLE_MINUTES)
    # Idle must never exceed absolute
    if idle > absolute:
        idle = absolute
    row = AuthSession(
        token_hash=hash_token(raw_token),
        csrf_token_hash=hash_token(raw_csrf),
        user_id=user_id,
        organisation_id=organisation_id,
        created_at=now,
        last_activity_at=now,
        idle_expires_at=idle,
        absolute_expires_at=absolute,
        rotated_from_id=rotated_from_id,
    )
    db.add(row)
    await db.flush()
    return IssuedSession(
        session_id=row.id,
        raw_token=raw_token,
        raw_csrf=raw_csrf,
        user_id=user_id,
        organisation_id=organisation_id,
        idle_expires_at=idle,
        absolute_expires_at=absolute,
    )


async def revoke_session(db: AsyncSession, session_id: str) -> None:
    now = _utcnow()
    await db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def revoke_user_sessions(db: AsyncSession, user_id: str) -> None:
    now = _utcnow()
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def rotate_session(
    db: AsyncSession,
    *,
    old: AuthSession,
    organisation_id: str | None = None,
) -> IssuedSession:
    """Revoke old session and issue a new secret (fixation + org-switch).

    The replacement inherits *old.absolute_expires_at* so repeated rotations
    cannot extend the original absolute lifetime. Both session and CSRF secrets
    are rotated. Revocation and replacement share the caller's transaction
    (atomic on commit; rolled back together on failure).
    """
    now = _utcnow()
    if old.revoked_at is not None:
        raise SessionRotationError("session already revoked")
    abs_exp = _as_utc(old.absolute_expires_at)
    idle_exp = _as_utc(old.idle_expires_at)
    if now >= abs_exp:
        raise SessionRotationError("session absolute lifetime expired")
    if now >= idle_exp:
        raise SessionRotationError("session idle lifetime expired")

    await revoke_session(db, old.id)
    return await create_session(
        db,
        user_id=old.user_id,
        organisation_id=organisation_id or old.organisation_id,
        rotated_from_id=old.id,
        absolute_expires_at=abs_exp,
    )


@dataclass
class ValidSession:
    session: AuthSession
    user: User
    membership: Membership
    role: str


async def load_valid_session(
    db: AsyncSession,
    raw_token: str | None,
    *,
    touch_activity: bool = True,
) -> ValidSession | None:
    if not raw_token:
        return None
    th = hash_token(raw_token)
    result = await db.execute(select(AuthSession).where(AuthSession.token_hash == th))
    sess = result.scalar_one_or_none()
    if not sess:
        return None
    now = _utcnow()
    if sess.revoked_at is not None:
        return None
    idle_exp = _as_utc(sess.idle_expires_at)
    abs_exp = _as_utc(sess.absolute_expires_at)
    if now >= abs_exp or now >= idle_exp:
        return None

    user = await db.get(User, sess.user_id)
    if not user or not user.is_active:
        return None

    # memberships are FORCE RLS'd; set org GUC from the session before the read.
    await set_tenant_guc(db, sess.organisation_id)

    mem_r = await db.execute(
        select(Membership).where(
            Membership.user_id == sess.user_id,
            Membership.organisation_id == sess.organisation_id,
            Membership.status == "active",
        )
    )
    membership = mem_r.scalar_one_or_none()
    if not membership:
        return None

    if touch_activity:
        settings = get_settings()
        last = _as_utc(sess.last_activity_at)
        if (now - last).total_seconds() >= _ACTIVITY_WRITE_MIN_INTERVAL:
            new_idle = now + timedelta(minutes=settings.SESSION_IDLE_MINUTES)
            # Cap idle by absolute
            if new_idle > abs_exp:
                new_idle = abs_exp
            sess.last_activity_at = now
            sess.idle_expires_at = new_idle
            await db.flush()

    return ValidSession(session=sess, user=user, membership=membership, role=membership.role)


def verify_csrf(session: AuthSession, presented: str | None) -> bool:
    if not presented:
        return False
    expected = session.csrf_token_hash
    return hmac.compare_digest(expected, hash_token(presented))
