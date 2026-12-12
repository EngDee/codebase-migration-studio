from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()
engine = create_async_engine(settings.GRANTPILOT_DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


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
    # Prefer dialect name from sync_engine when bind is not populated yet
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
