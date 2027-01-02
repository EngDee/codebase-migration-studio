"""A1: document trust resolution columns + post_submission_incidents + RLS.

Revision ID: 20261228_0031
Revises: 20261228_0030
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261228_0031"
down_revision: Union[str, None] = "20261228_0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rls(table: str) -> None:
    org_expr = "current_setting('app.current_org_id', true)"
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation ON {table}
        FOR ALL
        USING (
            organisation_id = {org_expr}
            AND {org_expr} IS NOT NULL
            AND {org_expr} <> ''
        )
        WITH CHECK (
            organisation_id = {org_expr}
            AND {org_expr} IS NOT NULL
            AND {org_expr} <> ''
        )
        """
    )


def upgrade() -> None:
    # Additive trust-resolution fields (original revocation remains immutable)
    op.add_column("documents", sa.Column("trust_revoked_by", sa.String(length=36), nullable=True))
    op.add_column(
        "documents", sa.Column("trust_resolution_status", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "documents",
        sa.Column("trust_resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("documents", sa.Column("trust_resolved_by", sa.String(length=36), nullable=True))
    op.add_column(
        "documents",
        sa.Column("trust_resolution_content_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("trust_resolution_policy_version", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("trust_resolution_scan_job_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "documents", sa.Column("trust_resolution_note", sa.String(length=500), nullable=True)
    )

    op.create_table(
        "post_submission_incidents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organisation_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("application_version_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("revocation_reason", sa.String(length=255), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.String(length=36), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"]),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
    )
    op.create_index(
        "ix_post_submission_incidents_org",
        "post_submission_incidents",
        ["organisation_id"],
    )
    op.create_index(
        "ix_post_submission_incidents_status",
        "post_submission_incidents",
        ["organisation_id", "status"],
    )
    op.create_index(
        "ix_post_submission_incidents_app_doc",
        "post_submission_incidents",
        ["organisation_id", "application_id", "document_id", "status"],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        _rls("post_submission_incidents")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON post_submission_incidents")
        op.execute("ALTER TABLE post_submission_incidents DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_post_submission_incidents_app_doc", table_name="post_submission_incidents")
    op.drop_index("ix_post_submission_incidents_status", table_name="post_submission_incidents")
    op.drop_index("ix_post_submission_incidents_org", table_name="post_submission_incidents")
    op.drop_table("post_submission_incidents")
    op.drop_column("documents", "trust_resolution_note")
    op.drop_column("documents", "trust_resolution_scan_job_id")
    op.drop_column("documents", "trust_resolution_policy_version")
    op.drop_column("documents", "trust_resolution_content_hash")
    op.drop_column("documents", "trust_resolved_by")
    op.drop_column("documents", "trust_resolved_at")
    op.drop_column("documents", "trust_resolution_status")
    op.drop_column("documents", "trust_revoked_by")
