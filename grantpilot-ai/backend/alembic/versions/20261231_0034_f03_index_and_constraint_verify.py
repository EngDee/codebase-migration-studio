"""P0 corrective: version composite index + unique constraint definition verify.

Revision ID: 20261231_0034
Revises: 20261231_0033
Create Date: 2026-12-31

Does NOT rewrite applied migration 20261230_0032.
Adds the missing child-side version supporting index declared on the ORM.
Verifies uq_document_scan_jobs_id_org is on public.document_scan_jobs (id, organisation_id).
Preserves NO ACTION composite FK semantics from 0032.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20261231_0034"
down_revision: Union[str, None] = "20261231_0033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    conn = bind

    # Fail closed if the unique constraint exists by name but not on the expected
    # schema/table/columns. Do not drop or rewrite; require operator resolution.
    row = conn.execute(
        text(
            """
            SELECT
              n.nspname AS schema_name,
              t.relname AS table_name,
              (
                SELECT array_agg(a.attname::text ORDER BY x.ordinality)
                FROM unnest(c.conkey) WITH ORDINALITY AS x(attnum, ordinality)
                JOIN pg_attribute a
                  ON a.attrelid = c.conrelid AND a.attnum = x.attnum
              ) AS cols
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE c.contype = 'u'
              AND c.conname = 'uq_document_scan_jobs_id_org'
            """
        )
    ).fetchall()

    if not row:
        op.create_unique_constraint(
            "uq_document_scan_jobs_id_org",
            "document_scan_jobs",
            ["id", "organisation_id"],
        )
    else:
        for schema_name, table_name, cols in row:
            cols_list = list(cols) if cols is not None else []
            if (
                schema_name != "public"
                or table_name != "document_scan_jobs"
                or cols_list != ["id", "organisation_id"]
            ):
                raise RuntimeError(
                    "migration 20261231_0034: uq_document_scan_jobs_id_org exists but "
                    f"does not match expected public.document_scan_jobs(id, organisation_id); "
                    f"found {schema_name}.{table_name}{cols_list}. Resolve manually."
                )

    existing_idx = conn.execute(
        text(
            """
            SELECT 1
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'post_submission_incidents'
              AND indexname = 'ix_post_submission_incidents_version_app_org'
            """
        )
    ).scalar()
    if not existing_idx:
        op.create_index(
            "ix_post_submission_incidents_version_app_org",
            "post_submission_incidents",
            ["application_version_id", "application_id", "organisation_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        text(
            """
            DROP INDEX IF EXISTS public.ix_post_submission_incidents_version_app_org
            """
        )
    )
    # Do not drop uq_document_scan_jobs_id_org here; it belongs to 0032 lifecycle.
