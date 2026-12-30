"""F-03: permanent tenant-bound relational integrity

Revision ID: 20261230_0032
Revises: 20261228_0031
Create Date: 2026-12-30

Closes cross-tenant reference holes at the database layer:

1. post_submission_incidents
   - composite FK (application_id, organisation_id) -> applications
   - composite FK (document_id, organisation_id) -> documents
   - composite FK (application_version_id, application_id, organisation_id)
     -> application_versions (NULL version rows remain valid via MATCH SIMPLE)

2. document_scan_attempts
   - supporting unique uq_document_scan_jobs_id_org on document_scan_jobs
   - composite FK (job_id, organisation_id) -> document_scan_jobs

Pre-constraint validation: if any existing row would violate a new FK, the
migration aborts with a clear error. No silent repair or delete.

Single-column FKs are retained (existence checks); composites enforce
organisation consistency. RLS / RBAC / grants are not modified.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20261230_0032"
down_revision: Union[str, None] = "20261228_0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _assert_no_violations(conn, sql: str, label: str) -> None:
    rows = conn.execute(text(sql)).fetchall()
    if rows:
        sample = ", ".join(str(r[0]) for r in rows[:5])
        raise RuntimeError(
            f"migration 20261230_0032: cannot add {label}: "
            f"{len(rows)} existing row(s) violate the constraint "
            f"(sample ids: {sample}). Resolve data before upgrading."
        )


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    conn = bind

    _assert_no_violations(
        conn,
        """
        SELECT i.id
        FROM post_submission_incidents i
        LEFT JOIN applications a
          ON a.id = i.application_id AND a.organisation_id = i.organisation_id
        WHERE a.id IS NULL
        """,
        "fk_post_submission_incidents_app_org",
    )
    _assert_no_violations(
        conn,
        """
        SELECT i.id
        FROM post_submission_incidents i
        LEFT JOIN documents d
          ON d.id = i.document_id AND d.organisation_id = i.organisation_id
        WHERE d.id IS NULL
        """,
        "fk_post_submission_incidents_doc_org",
    )
    _assert_no_violations(
        conn,
        """
        SELECT i.id
        FROM post_submission_incidents i
        LEFT JOIN application_versions v
          ON v.id = i.application_version_id
         AND v.application_id = i.application_id
         AND v.organisation_id = i.organisation_id
        WHERE i.application_version_id IS NOT NULL
          AND v.id IS NULL
        """,
        "fk_post_submission_incidents_version_app_org",
    )
    _assert_no_violations(
        conn,
        """
        SELECT a.id
        FROM document_scan_attempts a
        LEFT JOIN document_scan_jobs j
          ON j.id = a.job_id AND j.organisation_id = a.organisation_id
        WHERE j.id IS NULL
        """,
        "fk_document_scan_attempts_job_org",
    )

    existing_uq = conn.execute(
        text("SELECT 1 FROM pg_constraint WHERE conname = 'uq_document_scan_jobs_id_org'")
    ).scalar()
    if not existing_uq:
        op.create_unique_constraint(
            "uq_document_scan_jobs_id_org",
            "document_scan_jobs",
            ["id", "organisation_id"],
        )

    op.create_foreign_key(
        "fk_post_submission_incidents_app_org",
        "post_submission_incidents",
        "applications",
        ["application_id", "organisation_id"],
        ["id", "organisation_id"],
    )
    op.create_foreign_key(
        "fk_post_submission_incidents_doc_org",
        "post_submission_incidents",
        "documents",
        ["document_id", "organisation_id"],
        ["id", "organisation_id"],
    )
    op.create_foreign_key(
        "fk_post_submission_incidents_version_app_org",
        "post_submission_incidents",
        "application_versions",
        ["application_version_id", "application_id", "organisation_id"],
        ["id", "application_id", "organisation_id"],
    )

    op.create_foreign_key(
        "fk_document_scan_attempts_job_org",
        "document_scan_attempts",
        "document_scan_jobs",
        ["job_id", "organisation_id"],
        ["id", "organisation_id"],
    )

    op.create_index(
        "ix_post_submission_incidents_app_org",
        "post_submission_incidents",
        ["application_id", "organisation_id"],
    )
    op.create_index(
        "ix_post_submission_incidents_doc_org",
        "post_submission_incidents",
        ["document_id", "organisation_id"],
    )
    op.create_index(
        "ix_document_scan_attempts_job_org",
        "document_scan_attempts",
        ["job_id", "organisation_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.drop_index("ix_document_scan_attempts_job_org", table_name="document_scan_attempts")
    op.drop_index("ix_post_submission_incidents_doc_org", table_name="post_submission_incidents")
    op.drop_index("ix_post_submission_incidents_app_org", table_name="post_submission_incidents")

    op.drop_constraint(
        "fk_document_scan_attempts_job_org",
        "document_scan_attempts",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_post_submission_incidents_version_app_org",
        "post_submission_incidents",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_post_submission_incidents_doc_org",
        "post_submission_incidents",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_post_submission_incidents_app_org",
        "post_submission_incidents",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_document_scan_jobs_id_org",
        "document_scan_jobs",
        type_="unique",
    )
