"""Immutable application versions + document content hashes + approval binds

Revision ID: 20261219_0019
Revises: 20261219_0018
Create Date: 2026-12-19

Stage 2A:
- documents.content_hash (SHA-256 of bytes at upload; nullable for legacy rows)
- application_versions (append-only package snapshots)
- application_version_documents / application_version_facts (frozen refs)
- approval_tokens.application_version_id + package_hash (nullable for legacy tokens only)
- RLS on new tenant tables
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0019"
down_revision: Union[str, None] = "20261219_0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("content_hash", sa.String(length=64), nullable=True),
    )
    op.create_index("idx_documents_content_hash", "documents", ["content_hash"])

    op.create_table(
        "application_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organisation_id",
            sa.String(length=36),
            sa.ForeignKey("organisations.id"),
            nullable=False,
        ),
        sa.Column(
            "application_id",
            sa.String(length=36),
            sa.ForeignKey("applications.id"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="frozen"),
        sa.Column("package_hash", sa.String(length=64), nullable=False),
        sa.Column("opportunity_snapshot_json", sa.Text(), nullable=True),
        sa.Column("eligibility_snapshot_json", sa.Text(), nullable=True),
        sa.Column("proposal_snapshot_json", sa.Text(), nullable=True),
        sa.Column("quality_snapshot_json", sa.Text(), nullable=True),
        sa.Column("budget_snapshot_json", sa.Text(), nullable=True),
        sa.Column("declarations_json", sa.Text(), nullable=True),
        sa.Column("generator_meta_json", sa.Text(), nullable=True),
        sa.Column("freeze_note", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "application_id", "version_number", name="uq_application_version_number"
        ),
        sa.UniqueConstraint("id", "organisation_id", name="uq_application_versions_id_org"),
        sa.ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_application_versions_app_org",
        ),
    )
    op.create_index("idx_application_versions_org", "application_versions", ["organisation_id"])
    op.create_index("idx_application_versions_app", "application_versions", ["application_id"])
    op.create_index("idx_application_versions_hash", "application_versions", ["package_hash"])

    op.create_table(
        "application_version_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organisation_id",
            sa.String(length=36),
            sa.ForeignKey("organisations.id"),
            nullable=False,
        ),
        sa.Column(
            "version_id",
            sa.String(length=36),
            sa.ForeignKey("application_versions.id"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("documents.id"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("filename", sa.String(length=512), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False, server_default="other"),
        sa.ForeignKeyConstraint(
            ["version_id", "organisation_id"],
            ["application_versions.id", "application_versions.organisation_id"],
            name="fk_avd_version_org",
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_avd_document_org",
        ),
    )
    op.create_index("idx_avd_version", "application_version_documents", ["version_id"])
    op.create_index("idx_avd_org", "application_version_documents", ["organisation_id"])

    op.create_table(
        "application_version_facts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organisation_id",
            sa.String(length=36),
            sa.ForeignKey("organisations.id"),
            nullable=False,
        ),
        sa.Column(
            "version_id",
            sa.String(length=36),
            sa.ForeignKey("application_versions.id"),
            nullable=False,
        ),
        sa.Column("document_fact_id", sa.String(length=36), nullable=True),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("fact_key", sa.String(length=128), nullable=False),
        sa.Column("fact_value", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("page_ref", sa.String(length=64), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["version_id", "organisation_id"],
            ["application_versions.id", "application_versions.organisation_id"],
            name="fk_avf_version_org",
        ),
    )
    op.create_index("idx_avf_version", "application_version_facts", ["version_id"])
    op.create_index("idx_avf_org", "application_version_facts", ["organisation_id"])

    op.add_column(
        "approval_tokens",
        sa.Column("application_version_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "approval_tokens",
        sa.Column("package_hash", sa.String(length=64), nullable=True),
    )
    op.create_foreign_key(
        "fk_approval_tokens_version",
        "approval_tokens",
        "application_versions",
        ["application_version_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_approval_tokens_version_org",
        "approval_tokens",
        "application_versions",
        ["application_version_id", "organisation_id"],
        ["id", "organisation_id"],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        org_expr = "current_setting('app.current_org_id', true)"
        for table in (
            "application_versions",
            "application_version_documents",
            "application_version_facts",
        ):
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation ON {table}
                FOR ALL
                USING (organisation_id = {org_expr})
                WITH CHECK (organisation_id = {org_expr})
                """
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in (
            "application_version_facts",
            "application_version_documents",
            "application_versions",
        ):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.drop_constraint("fk_approval_tokens_version_org", "approval_tokens", type_="foreignkey")
    op.drop_constraint("fk_approval_tokens_version", "approval_tokens", type_="foreignkey")
    op.drop_column("approval_tokens", "package_hash")
    op.drop_column("approval_tokens", "application_version_id")
    op.drop_table("application_version_facts")
    op.drop_table("application_version_documents")
    op.drop_table("application_versions")
    op.drop_index("idx_documents_content_hash", table_name="documents")
    op.drop_column("documents", "content_hash")
