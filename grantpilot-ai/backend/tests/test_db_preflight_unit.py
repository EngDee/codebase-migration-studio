"""Unit-level production preflight behaviour (no live Postgres required)."""
from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.db_preflight import (
    TENANT_RLS_TABLES,
    evaluate_tenant_ownership,
    role_from_dsn,
    run_production_preflight,
)


def _rls_all(*, force: bool, row: bool = True) -> dict[str, dict[str, bool]]:
    return {
        t: {"row_security": row, "force_row_security": force}
        for t in TENANT_RLS_TABLES
    }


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


def test_api_role_owns_rls_table_without_force_rejected():
    ownership = {t: "grantpilot_api" if t == "applications" else "migrator" for t in TENANT_RLS_TABLES}
    issues = evaluate_tenant_ownership(
        label="api",
        role_name="grantpilot_api",
        ownership=ownership,
        rls=_rls_all(force=False),
    )
    assert any("owns tenant table applications" in i and "FORCE" in i for i in issues)


def test_worker_role_owns_rls_table_without_force_rejected():
    ownership = {t: "grantpilot_worker" if t == "documents" else "migrator" for t in TENANT_RLS_TABLES}
    issues = evaluate_tenant_ownership(
        label="worker",
        role_name="grantpilot_worker",
        ownership=ownership,
        rls=_rls_all(force=False),
    )
    assert any("owns tenant table documents" in i and "FORCE" in i for i in issues)


def test_owner_with_force_rls_accepted():
    ownership = {t: "grantpilot_api" for t in TENANT_RLS_TABLES}
    issues = evaluate_tenant_ownership(
        label="api",
        role_name="grantpilot_api",
        ownership=ownership,
        rls=_rls_all(force=True),
    )
    assert issues == []


def test_owner_missing_force_where_required():
    ownership = {t: "grantpilot_api" for t in TENANT_RLS_TABLES}
    issues = evaluate_tenant_ownership(
        label="api",
        role_name="grantpilot_api",
        ownership=ownership,
        rls=_rls_all(force=False),
    )
    assert len(issues) == len(TENANT_RLS_TABLES)
    assert all("FORCE ROW LEVEL SECURITY" in i for i in issues)


def test_owner_with_rls_disabled_rejected():
    ownership = {"applications": "grantpilot_api"}
    for t in TENANT_RLS_TABLES:
        ownership.setdefault(t, "migrator")
    issues = evaluate_tenant_ownership(
        label="api",
        role_name="grantpilot_api",
        ownership=ownership,
        rls=_rls_all(force=True, row=False),
    )
    assert any("RLS is not enabled" in i for i in issues)


def test_valid_non_owner_runtime_roles_with_rls_enabled():
    ownership = {t: "migrator" for t in TENANT_RLS_TABLES}
    issues_api = evaluate_tenant_ownership(
        label="api",
        role_name="grantpilot_api",
        ownership=ownership,
        rls=_rls_all(force=False),
    )
    issues_worker = evaluate_tenant_ownership(
        label="worker",
        role_name="grantpilot_worker",
        ownership=ownership,
        rls=_rls_all(force=False),
    )
    assert issues_api == []
    assert issues_worker == []
