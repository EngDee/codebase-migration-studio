"""Session rotation absolute-lifetime and atomicity tests (R1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.models import AuthSession, Membership, Organisation, User
from app.services.sessions import (
    SessionRotationError,
    create_session,
    hash_token,
    load_valid_session,
    rotate_session,
)


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed_user_org(db):
    org = Organisation(name="Rot Org")
    user = User(
        email="rotate-life@example.com",
        password_hash="x",
        is_active=True,
    )
    db.add(org)
    db.add(user)
    await db.flush()
    db.add(
        Membership(
            user_id=user.id,
            organisation_id=org.id,
            role="founder",
            status="active",
        )
    )
    await db.flush()
    return user, org


@pytest.mark.asyncio
async def test_rotation_inherits_absolute_expires_at():
    async with SessionLocal() as db:
        user, org = await _seed_user_org(db)
        issued = await create_session(db, user_id=user.id, organisation_id=org.id)
        await db.commit()

        row = (
            await db.execute(select(AuthSession).where(AuthSession.id == issued.session_id))
        ).scalar_one()
        original_abs = row.absolute_expires_at

        rotated = await rotate_session(db, old=row, organisation_id=org.id)
        await db.commit()

        new_row = (
            await db.execute(select(AuthSession).where(AuthSession.id == rotated.session_id))
        ).scalar_one()
        # Compare as UTC-aware
        def utc(dt):
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

        assert utc(new_row.absolute_expires_at) == utc(original_abs)
        assert utc(rotated.absolute_expires_at) == utc(original_abs)
        assert new_row.token_hash != row.token_hash
        assert new_row.csrf_token_hash != row.csrf_token_hash
        assert row.revoked_at is not None or (
            await db.execute(select(AuthSession).where(AuthSession.id == row.id))
        ).scalar_one().revoked_at is not None


@pytest.mark.asyncio
async def test_repeated_rotation_cannot_extend_absolute_lifetime():
    async with SessionLocal() as db:
        user, org = await _seed_user_org(db)
        issued = await create_session(db, user_id=user.id, organisation_id=org.id)
        await db.commit()

        current = (
            await db.execute(select(AuthSession).where(AuthSession.id == issued.session_id))
        ).scalar_one()
        original_abs = current.absolute_expires_at

        for _ in range(5):
            current = (
                await db.execute(
                    select(AuthSession).where(
                        AuthSession.token_hash == current.token_hash
                        if hasattr(current, "token_hash")
                        else AuthSession.id == current.id
                    )
                )
            ).scalar_one()
            # Reload active session by id chain
            if current.revoked_at is not None:
                current = (
                    await db.execute(
                        select(AuthSession)
                        .where(AuthSession.rotated_from_id == current.id)
                        .order_by(AuthSession.created_at.desc())
                    )
                ).scalars().first()
            rotated = await rotate_session(db, old=current, organisation_id=org.id)
            await db.commit()
            current = (
                await db.execute(
                    select(AuthSession).where(AuthSession.id == rotated.session_id)
                )
            ).scalar_one()

        def utc(dt):
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

        assert utc(current.absolute_expires_at) == utc(original_abs)


@pytest.mark.asyncio
async def test_rotation_rejects_revoked_session():
    async with SessionLocal() as db:
        user, org = await _seed_user_org(db)
        issued = await create_session(db, user_id=user.id, organisation_id=org.id)
        await db.commit()
        row = (
            await db.execute(select(AuthSession).where(AuthSession.id == issued.session_id))
        ).scalar_one()
        row.revoked_at = datetime.now(timezone.utc)
        await db.flush()

        with pytest.raises(SessionRotationError):
            await rotate_session(db, old=row)


@pytest.mark.asyncio
async def test_rotation_rejects_absolutely_expired_session():
    async with SessionLocal() as db:
        user, org = await _seed_user_org(db)
        issued = await create_session(db, user_id=user.id, organisation_id=org.id)
        await db.commit()
        row = (
            await db.execute(select(AuthSession).where(AuthSession.id == issued.session_id))
        ).scalar_one()
        row.absolute_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.flush()

        with pytest.raises(SessionRotationError):
            await rotate_session(db, old=row)


@pytest.mark.asyncio
async def test_rotation_rollback_if_replacement_fails():
    """If create_session fails after revoke, transaction rollback restores prior state."""
    async with SessionLocal() as db:
        user, org = await _seed_user_org(db)
        issued = await create_session(db, user_id=user.id, organisation_id=org.id)
        await db.commit()

        row = (
            await db.execute(select(AuthSession).where(AuthSession.id == issued.session_id))
        ).scalar_one()
        old_id = row.id
        old_hash = row.token_hash

        with patch(
            "app.services.sessions.create_session",
            new_callable=AsyncMock,
            side_effect=RuntimeError("inject failure"),
        ):
            with pytest.raises(RuntimeError):
                await rotate_session(db, old=row)
            await db.rollback()

        restored = (
            await db.execute(select(AuthSession).where(AuthSession.id == old_id))
        ).scalar_one()
        assert restored.token_hash == old_hash
        assert restored.revoked_at is None


@pytest.mark.asyncio
async def test_load_valid_after_rotation_uses_new_secret():
    async with SessionLocal() as db:
        user, org = await _seed_user_org(db)
        issued = await create_session(db, user_id=user.id, organisation_id=org.id)
        await db.commit()

        row = (
            await db.execute(select(AuthSession).where(AuthSession.id == issued.session_id))
        ).scalar_one()
        rotated = await rotate_session(db, old=row)
        await db.commit()

        assert await load_valid_session(db, issued.raw_token) is None
        vs = await load_valid_session(db, rotated.raw_token)
        assert vs is not None
        assert vs.session.id == rotated.session_id
