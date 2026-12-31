"""P0-R1/R2: parameterize claimable max attempts; explicit privilege model.

Revision ID: 20261231_0035
Revises: 20261231_0034
Create Date: 2026-12-31

- Replace grantpilot_list_claimable_scan_jobs(integer) with
  (p_limit integer, p_max_attempts integer) so discovery matches
  GRANTPILOT_SCAN_MAX_ATTEMPTS used by claim paths.
- Explicit REVOKE EXECUTE from PUBLIC and grantpilot_app on both
  worker discovery functions; GRANT EXECUTE only to grantpilot_worker
  when the role exists.
Does not rewrite 0032–0034. Preserves search_path hardening and
return shape (job_id, organisation_id only).
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20261231_0035"
down_revision: Union[str, None] = "20261231_0034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DEFAULT_MAX_ATTEMPTS = 5
_DEFAULT_STALE_SECONDS = 300


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(text("DROP FUNCTION IF EXISTS grantpilot_list_claimable_scan_jobs(integer)"))

    op.execute(
        text(
            f"""
            CREATE OR REPLACE FUNCTION grantpilot_list_claimable_scan_jobs(
                p_limit integer DEFAULT 50,
                p_max_attempts integer DEFAULT {_DEFAULT_MAX_ATTEMPTS}
            )
            RETURNS TABLE (job_id text, organisation_id text)
            LANGUAGE sql
            SECURITY DEFINER
            SET search_path = public
            AS $$
                SELECT j.id::text, j.organisation_id::text
                FROM document_scan_jobs j
                WHERE j.status IN ('pending', 'failed')
                  AND j.attempts < GREATEST(1, LEAST(COALESCE(p_max_attempts, {_DEFAULT_MAX_ATTEMPTS}), 100))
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
            REVOKE ALL ON FUNCTION grantpilot_list_claimable_scan_jobs(integer, integer) FROM PUBLIC;
            REVOKE ALL ON FUNCTION grantpilot_list_stale_scan_jobs(integer, integer) FROM PUBLIC;
            """
        )
    )

    op.execute(
        text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
                    REVOKE ALL ON FUNCTION grantpilot_list_claimable_scan_jobs(integer, integer)
                        FROM grantpilot_app;
                    REVOKE ALL ON FUNCTION grantpilot_list_stale_scan_jobs(integer, integer)
                        FROM grantpilot_app;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
                    GRANT EXECUTE ON FUNCTION grantpilot_list_claimable_scan_jobs(integer, integer)
                        TO grantpilot_worker;
                    GRANT EXECUTE ON FUNCTION grantpilot_list_stale_scan_jobs(integer, integer)
                        TO grantpilot_worker;
                END IF;
            END
            $$;
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(text("DROP FUNCTION IF EXISTS grantpilot_list_claimable_scan_jobs(integer, integer)"))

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
    op.execute(text("REVOKE ALL ON FUNCTION grantpilot_list_claimable_scan_jobs(integer) FROM PUBLIC"))
    op.execute(
        text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
                    GRANT EXECUTE ON FUNCTION grantpilot_list_claimable_scan_jobs(integer)
                        TO grantpilot_worker;
                END IF;
            END
            $$;
            """
        )
    )
