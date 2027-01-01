"""F03: migration proof — constraints, version index, definer functions at head."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text

SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = SUPER_URL.startswith("postgresql")

EXPECTED_HEAD = "20261231_0035"
EXPECTED_FK_NAMES = (
    "fk_post_submission_incidents_app_org",
    "fk_post_submission_incidents_doc_org",
    "fk_post_submission_incidents_version_app_org",
    "fk_document_scan_attempts_job_org",
)
EXPECTED_UQ = "uq_document_scan_jobs_id_org"
EXPECTED_VERSION_INDEX = "ix_post_submission_incidents_version_app_org"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_DATABASE_URL (superuser) for catalog checks",
)


def _sync_url(url: str) -> str:
    return (
        url.replace("postgresql+asyncpg://", "postgresql://")
        .replace("postgresql+psycopg://", "postgresql://")
    )


def _constraint_exists(conn, name: str) -> bool:
    row = conn.execute(
        text("SELECT 1 FROM pg_constraint WHERE conname = :n"), {"n": name}
    ).fetchone()
    return row is not None


def _index_exists(conn, name: str) -> bool:
    row = conn.execute(
        text("SELECT 1 FROM pg_indexes WHERE indexname = :n"), {"n": name}
    ).fetchone()
    return row is not None


@pytest.mark.asyncio
async def test_f03_constraints_and_index_present_at_head():
    eng = create_engine(_sync_url(SUPER_URL), isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert rev == EXPECTED_HEAD, rev
        for name in EXPECTED_FK_NAMES:
            assert _constraint_exists(conn, name), f"missing {name}"
        assert _constraint_exists(conn, EXPECTED_UQ), f"missing {EXPECTED_UQ}"
        assert _index_exists(conn, EXPECTED_VERSION_INDEX), f"missing {EXPECTED_VERSION_INDEX}"
        # RETURNS TABLE functions include OUT columns in identity-args text;
        # resolve by to_regprocedure on the two IN integer parameters only.
        for reg in (
            "grantpilot_list_claimable_scan_jobs(integer,integer)",
            "grantpilot_list_stale_scan_jobs(integer,integer)",
        ):
            row = conn.execute(
                text(
                    "SELECT p.prosecdef "
                    "FROM pg_proc p WHERE p.oid = to_regprocedure(:reg)"
                ),
                {"reg": reg},
            ).fetchone()
            assert row is not None, f"missing function {reg}"
            assert row[0] is True, f"not SECURITY DEFINER: {reg}"
    eng.dispose()


@pytest.mark.asyncio
async def test_unique_constraint_definition_scoped():
    eng = create_engine(_sync_url(SUPER_URL), isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT
                  n.nspname,
                  t.relname,
                  (
                    SELECT array_agg(a.attname::text ORDER BY x.ordinality)
                    FROM unnest(c.conkey) WITH ORDINALITY AS x(attnum, ordinality)
                    JOIN pg_attribute a
                      ON a.attrelid = c.conrelid AND a.attnum = x.attnum
                  ) AS cols
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE c.conname = :n AND c.contype = 'u'
                """
            ),
            {"n": EXPECTED_UQ},
        ).fetchone()
        assert row is not None, "unique constraint missing"
        assert row[0] == "public"
        assert row[1] == "document_scan_jobs"
        assert list(row[2]) == ["id", "organisation_id"]
    eng.dispose()
