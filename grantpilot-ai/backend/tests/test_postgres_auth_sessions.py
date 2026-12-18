"""PostgreSQL privilege checks for auth_sessions and restricted roles.

Requires GRANTPILOT_RLS_DATABASE_URL + GRANTPILOT_WORKER_DATABASE_URL (CI postgres-rls job).
"""
from __future__ import annotations

import os

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
WORKER_URL = os.getenv("GRANTPILOT_WORKER_DATABASE_URL", "")
SEED_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")

READY = (
    APP_URL.startswith("postgresql")
    and WORKER_URL.startswith("postgresql")
    and SEED_URL.startswith("postgresql")
)

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_{DATABASE,RLS,WORKER}_DATABASE_URL on PostgreSQL",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def worker_engine():
    eng = create_async_engine(WORKER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _sqlstate(exc: BaseException) -> str | None:
    """Extract PostgreSQL SQLSTATE from SQLAlchemy/asyncpg exceptions."""
    orig = getattr(exc, "orig", None)
    if orig is not None:
        code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if code:
            return str(code)
        # asyncpg.exceptions.InsufficientPrivilegeError
        if type(orig).__name__ in (
            "InsufficientPrivilegeError",
            "UndefinedTableError",
            "FeatureNotSupportedError",
        ):
            return getattr(orig, "sqlstate", None) or "42501"
    if isinstance(exc, (ProgrammingError, DBAPIError)):
        return "42501"
    return None


@pytest.mark.asyncio
async def test_app_connection_user_is_grantpilot_app(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        user = (await session.execute(text("SELECT current_user"))).scalar()
        assert user == "grantpilot_app"


@pytest.mark.asyncio
async def test_worker_connection_user_is_grantpilot_worker(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        user = (await session.execute(text("SELECT current_user"))).scalar()
        assert user == "grantpilot_worker"


@pytest.mark.asyncio
async def test_roles_not_superuser_or_bypassrls(app_engine, worker_engine):
    for eng, label in ((app_engine, "grantpilot_app"), (worker_engine, "grantpilot_worker")):
        factory = _factory(eng)
        async with factory() as session:
            is_super = (
                await session.execute(text("SELECT current_setting('is_superuser')"))
            ).scalar()
            assert is_super == "off", f"{label} must not be superuser"
            bypass = (
                await session.execute(
                    text(
                        "SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user"
                    )
                )
            ).scalar()
            assert bypass is False, f"{label} must not have BYPASSRLS"


@pytest.mark.asyncio
async def test_app_role_has_auth_sessions_privileges(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            ok = (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, 'auth_sessions', :p)"),
                    {"p": priv},
                )
            ).scalar()
            assert ok is True, f"grantpilot_app missing {priv} on auth_sessions"


@pytest.mark.asyncio
async def test_worker_role_has_no_auth_sessions_access(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            ok = (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, 'auth_sessions', :p)"),
                    {"p": priv},
                )
            ).scalar()
            assert ok is False, f"grantpilot_worker must not have {priv} on auth_sessions"

        with pytest.raises((ProgrammingError, DBAPIError, Exception)) as ei:
            await session.execute(text("SELECT * FROM auth_sessions LIMIT 1"))
            await session.commit()
        # Prefer SQLSTATE 42501 insufficient_privilege when available
        state = _sqlstate(ei.value)
        if state is not None:
            assert state in ("42501", "42000"), f"unexpected SQLSTATE {state}"
        await session.rollback()


@pytest.mark.asyncio
async def test_worker_has_outbox_application_token_select(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'email_outbox', 'SELECT')")
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'email_outbox', 'UPDATE')")
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'applications', 'SELECT')")
            )
        ).scalar() is True
        assert (
            await session.execute(
                text(
                    "SELECT has_table_privilege(current_user, 'approval_tokens', 'SELECT')"
                )
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'applications', 'INSERT')")
            )
        ).scalar() is False
        assert (
            await session.execute(
                text(
                    "SELECT has_table_privilege(current_user, 'approval_tokens', 'INSERT')"
                )
            )
        ).scalar() is False
