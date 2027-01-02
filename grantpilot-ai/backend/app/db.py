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
#
# Lifecycle (Option B): Celery tasks run asyncio.run per invocation. The worker
# engine must not retain asyncpg connections across event-loop lifetimes.
# dispose_worker_engine() is called after each task's async work; the next task
# recreates the engine on the new loop. Never dispose the shared app engine.
_worker_engine = None
_worker_session_factory = None


def reset_worker_session_factory() -> None:
    """Drop cached worker factory pointers without disposing connections.

    Prefer dispose_worker_engine() when an event loop is available so pooled
    connections are released. This sync helper is only for test setup that
    cannot await, or when the engine was never opened.
    """
    global _worker_engine, _worker_session_factory
    _worker_engine = None
    _worker_session_factory = None


async def dispose_worker_engine() -> None:
    """Dispose a distinct worker async engine and clear the session factory cache.

    Safe to call repeatedly. Does not dispose the application engine when the
    worker DSN is shared (SQLite / single-DSN dev).
    """
    global _worker_engine, _worker_session_factory
    eng = _worker_engine
    _worker_engine = None
    _worker_session_factory = None
    if eng is not None and eng is not engine:
        await eng.dispose()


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


def _is_postgresql(session: AsyncSession) -> bool:
    if session.bind is not None and session.bind.dialect.name != "postgresql":
        return False
    try:
        dialect = session.get_bind().dialect.name
    except Exception:
        dialect = engine.dialect.name
    return dialect == "postgresql"


async def set_tenant_guc(session: AsyncSession, organisation_id: str) -> None:
    """Set transaction-local GUC used by Postgres RLS policies.

    No-op on non-Postgres (e.g. SQLite tests).
    """
    if not _is_postgresql(session):
        return
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"),
        {"org_id": organisation_id},
    )


async def set_user_guc(session: AsyncSession, user_id: str) -> None:
    """Set transaction-local user GUC for membership SELECT during auth bootstrap.

    Used so login can list a user's memberships before an organisation context
    exists. Write policies on memberships still require app.current_org_id.
    No-op on non-Postgres.
    """
    if not _is_postgresql(session):
        return
    await session.execute(
        text("SELECT set_config('app.current_user_id', :user_id, true)"),
        {"user_id": user_id},
    )


async def init_db() -> None:
    """Dev/test helper — production should use Alembic only."""
    # Register all ORM tables (including DocumentScanJob) before create_all
    import app.models_registry  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
