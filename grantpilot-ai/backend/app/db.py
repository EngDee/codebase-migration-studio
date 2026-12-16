from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()
engine = create_async_engine(settings.GRANTPILOT_DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

# Outbox Celery path — separate DSN / role (grantpilot_worker in Postgres).
# Lazy init so import-time settings remain testable.
_worker_engine = None
_WorkerSessionLocal = None


def _ensure_worker_session_factory():
    global _worker_engine, _WorkerSessionLocal
    if _WorkerSessionLocal is not None:
        return _WorkerSessionLocal
    url = get_settings().worker_database_url()
    _worker_engine = create_async_engine(url, echo=False)
    _WorkerSessionLocal = async_sessionmaker(
        _worker_engine, class_=AsyncSession, expire_on_commit=False
    )
    return _WorkerSessionLocal


def get_worker_session_factory():
    """Session factory bound to the worker DB role (not the API role)."""
    return _ensure_worker_session_factory()


class WorkerSessionLocal:
    """Context-manager compatible proxy matching SessionLocal usage.

    async with WorkerSessionLocal() as db:
        ...
    """

    def __call__(self):
        return get_worker_session_factory()()

    def __getattr__(self, name):
        return getattr(get_worker_session_factory(), name)


# Module-level name used by workers (callable sessionmaker-like)
WorkerSessionLocal = get_worker_session_factory  # type: ignore[misc,assignment]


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
