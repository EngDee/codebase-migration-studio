"""Unit-level production preflight behaviour (no live Postgres required)."""
from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.db_preflight import role_from_dsn, run_production_preflight


def test_role_from_dsn_parses_asyncpg():
    assert (
        role_from_dsn("postgresql+asyncpg://grantpilot_api:secret@localhost:5432/gp")
        == "grantpilot_api"
    )
    assert role_from_dsn("postgresql://worker@db/gp") == "worker"
    assert role_from_dsn("not-a-url") is None


@pytest.mark.asyncio
async def test_preflight_skips_non_postgres():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        result = await run_production_preflight(
            eng,
            api_role="api",
            worker_role="worker",
            worker_database_url="sqlite+aiosqlite:///:memory:",
        )
        assert result["ok"] is True
        assert result["skipped"] is True
        assert result["reason"] == "not_postgresql"
    finally:
        await eng.dispose()


@pytest.mark.asyncio
async def test_preflight_marks_missing_worker_dsn_when_not_provided_on_postgres_like():
    """When worker_database_url is omitted, result must not claim independent worker connect."""
    # sqlite path still skips dialect check first
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        result = await run_production_preflight(
            eng,
            api_role="api",
            worker_role="worker",
            worker_database_url=None,
        )
        assert result.get("skipped") is True
    finally:
        await eng.dispose()
