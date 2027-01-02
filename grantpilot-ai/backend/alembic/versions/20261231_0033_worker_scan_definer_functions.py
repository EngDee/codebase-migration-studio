"""P0 SEC-03: least-privilege worker scan discovery via SECURITY DEFINER.

Revision ID: 20261231_0033
Revises: 20261230_0032
Create Date: 2026-12-31

Worker role must not rely on CI-only USING (true) policies for
document_scan_jobs / document_scan_attempts.

Instead:
- SECURITY DEFINER functions return only (job_id, organisation_id) for
  claimable or stale jobs (no full row, no cross-tenant content).
- Worker sets app.current_org_id per job and processes under existing
  tenant_isolation policies.
- GRANT EXECUTE only; no blanket USING (true) on scan tables in migrations.

Preserves NO ACTION composite FK semantics from 0032.
Does not require FORCE RLS for non-owning runtime roles.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20261231_0033"
down_revision: Union[str, None] = "20261230_0032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DEFAULT_MAX_ATTEMPTS = 5
_DEFAULT_STALE_SECONDS = 300


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        text(
            f"""
            CREATE OR REPLACE FUNCTION grantpilot_list_claimable_scan_jobs(
                p_limit integer DEFAULT 50
            )
            RETURNS TABLE (job_id text, organisation_id text)
            LANGUAGE sql
            SECURITY DEFINER
            SET search_path = public
            AS $$
                SELECT j.id::text, j.organisation_id::text
                FROM document_scan_jobs j
                WHERE j.status IN ('pending', 'failed')
                  AND j.attempts < {_DEFAULT_MAX_ATTEMPTS}
                ORDER BY j.created_at ASC
                LIMIT GREATEST(1, LEAST(COALESCE(p_limit, 50), 500));
            $$;
            """
        )
    )

    op.execute(
        text(
            f"""
            CREATE OR REPLACE FUNCTION grantpilot_list_stale_scan_jobs(
                p_stale_seconds integer DEFAULT {_DEFAULT_STALE_SECONDS},
                p_limit integer DEFAULT 50
            )
            RETURNS TABLE (job_id text, organisation_id text)
            LANGUAGE sql
            SECURITY DEFINER
            SET search_path = public
            AS $$
                SELECT j.id::text, j.organisation_id::text
                FROM document_scan_jobs j
                WHERE j.status = 'processing'
                  AND j.leased_at IS NOT NULL
                  AND j.leased_at < (now() AT TIME ZONE 'utc')
                    - make_interval(secs => GREATEST(30, COALESCE(p_stale_seconds, {_DEFAULT_STALE_SECONDS})))
                ORDER BY j.leased_at ASC
                LIMIT GREATEST(1, LEAST(COALESCE(p_limit, 50), 500));
            $$;
            """
        )
    )

    op.execute(
        text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
                    GRANT EXECUTE ON FUNCTION grantpilot_list_claimable_scan_jobs(integer)
                        TO grantpilot_worker;
                    GRANT EXECUTE ON FUNCTION grantpilot_list_stale_scan_jobs(integer, integer)
                        TO grantpilot_worker;
                END IF;
            END
            $$;
            """
        )
    )

    op.execute(
        text(
            """
            REVOKE ALL ON FUNCTION grantpilot_list_claimable_scan_jobs(integer) FROM PUBLIC;
            REVOKE ALL ON FUNCTION grantpilot_list_stale_scan_jobs(integer, integer) FROM PUBLIC;
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(text("DROP FUNCTION IF EXISTS grantpilot_list_stale_scan_jobs(integer, integer)"))
    op.execute(text("DROP FUNCTION IF EXISTS grantpilot_list_claimable_scan_jobs(integer)"))
