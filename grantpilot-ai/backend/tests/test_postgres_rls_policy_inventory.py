"""P0 SEC-01/SEC-02: RLS policy inventory vs expected tenant contract."""
from __future__ import annotations

import os

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.db_preflight import TENANT_RLS_TABLES
from app.services.rls_policy_inventory import verify_policy_inventory

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql") or SUPER_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires PostgreSQL (GRANTPILOT_RLS_DATABASE_URL or GRANTPILOT_DATABASE_URL)",
)


@pytest_asyncio.fixture
async def catalog_engine():
    url = SUPER_URL if SUPER_URL.startswith("postgresql") else APP_URL
    eng = create_async_engine(url, echo=False)
    yield eng
    await eng.dispose()


@pytest.mark.asyncio
async def test_policy_inventory_covers_all_tenant_tables(catalog_engine):
    async with catalog_engine.connect() as conn:
        result = await verify_policy_inventory(conn)

    assert len(TENANT_RLS_TABLES) == 15, "TENANT_RLS_TABLES size changed — update inventory"
    assert result["ok"], (
        f"policy inventory failed: missing={result['missing']} "
        f"unexpected_permissive={result['unexpected_permissive']}"
    )
    assert not result["missing"]
    assert not result["unexpected_permissive"]
    covered = set(result["tables_covered"])
    for table in TENANT_RLS_TABLES:
        assert table in covered, f"no policies for {table}"


@pytest.mark.asyncio
async def test_no_worker_scan_using_true_policies(catalog_engine):
    async with catalog_engine.connect() as conn:
        result = await verify_policy_inventory(conn)

    for issue in result["unexpected_permissive"]:
        assert "worker_scan" not in issue, issue
    for p in result["policies"]:
        if p["tablename"] in ("document_scan_jobs", "document_scan_attempts"):
            name = p.get("policyname") or ""
            if name.startswith("worker_scan"):
                pytest.fail(f"unexpected worker_scan policy still present: {p}")


@pytest.mark.asyncio
async def test_outbox_using_true_is_documented_exception(catalog_engine):
    async with catalog_engine.connect() as conn:
        result = await verify_policy_inventory(conn)

    outbox_true = [
        p
        for p in result["policies"]
        if p["tablename"] == "email_outbox"
        and (p.get("using_expr") or "").strip().lower() in ("true", "(true)")
    ]
    for p in outbox_true:
        assert p["policyname"] == "worker_outbox_dispatch", p
