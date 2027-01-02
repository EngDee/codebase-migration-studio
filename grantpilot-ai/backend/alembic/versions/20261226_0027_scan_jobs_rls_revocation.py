"""Scan-job RLS, append-only attempts, document trust revocation columns.

Revision ID: 20261226_0027
Revises: 20261226_0026
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0027"
down_revision: Union[str, None] = "20261226_0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rls(table: str) -> None:
    org_expr = "current_setting('app.current_org_id', true)"
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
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
    op.add_column("documents", sa.Column("trust_revoked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("trust_revoke_reason", sa.String(length=255), nullable=True))

    op.create_table(
        "document_scan_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organisation_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("worker_lease", sa.String(length=64), nullable=True),
        sa.Column("leased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("scanner_id", sa.String(length=64), nullable=True),
        sa.Column("scanner_version", sa.String(length=128), nullable=True),
        sa.Column("signature_version", sa.String(length=128), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"]),
        sa.ForeignKeyConstraint(["job_id"], ["document_scan_jobs.id"]),
        sa.UniqueConstraint("job_id", "attempt_number", name="uq_scan_attempt_number"),
    )
    op.create_index("ix_document_scan_attempts_org", "document_scan_attempts", ["organisation_id"])
    op.create_index(
        "ix_document_scan_jobs_identity",
        "document_scan_jobs",
        ["document_id", "content_hash", "policy_version"],
        unique=True,
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        _rls("document_scan_jobs")
        _rls("document_scan_attempts")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON document_scan_attempts")
        op.execute("ALTER TABLE document_scan_attempts DISABLE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON document_scan_jobs")
        op.execute("ALTER TABLE document_scan_jobs DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_document_scan_jobs_identity", table_name="document_scan_jobs")
    op.drop_index("ix_document_scan_attempts_org", table_name="document_scan_attempts")
    op.drop_table("document_scan_attempts")
    op.drop_column("documents", "trust_revoke_reason")
    op.drop_column("documents", "trust_revoked_at")
