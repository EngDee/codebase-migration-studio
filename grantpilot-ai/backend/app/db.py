from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()
engine = create_async_engine(settings.GRANTPILOT_DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

# Lazy worker engine — separate role/DSN for outbox Celery tasks under Postgres.
# When the worker URL equals the app URL (SQLite tests / single-DSN dev), reuse
# the same engine so in-memory schemas remain shared.
_worker_engine = None
_worker_session_factory = None


def reset_worker_session_factory() -> None:
    """Drop cached worker engine/factory (e.g. before a new asyncio event loop)."""
    global _worker_engine, _worker_session_factory
    _worker_engine = None
    _worker_session_factory = None


def get_worker_session_factory():
    """Session factory bound to GRANTPILOT_WORKER_DATABASE_URL (or dev fallback).

    Must be called from the same asyncio event loop that will use the sessions
    when the worker DSN is a distinct async engine (PostgreSQL).
    """
    global _worker_engine, _worker_session_factory
    if _worker_session_factory is not None:
        return _worker_session_factory

    cfg = get_settings()
    url = cfg.worker_database_url()
    app_url = cfg.GRANTPILOT_DATABASE_URL

    if url == app_url:
        # Same DSN (including sqlite+aiosqlite:///:memory:) — share engine/schema
        _worker_engine = engine
        _worker_session_factory = SessionLocal
        return _worker_session_factory

    _worker_engine = create_async_engine(url, echo=False)
    _worker_session_factory = async_sessionmaker(
        _worker_engine, class_=AsyncSession, expire_on_commit=False
    )
    return _worker_session_factory


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


async def set_tenant_guc(session: AsyncSession, organisation_id: str) -> None:
    """Set transaction-local GUC used by Postgres RLS policies.

    No-op on non-Postgres (e.g. SQLite tests).
    """
    if session.bind is not None and session.bind.dialect.name != "postgresql":
        return
    try:
        dialect = session.get_bind().dialect.name
    except Exception:
        dialect = engine.dialect.name
    if dialect != "postgresql":
        return
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"),
        {"org_id": organisation_id},
    )


async def init_db() -> None:
    """Dev/test helper — production should use Alembic only."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
