"""Durable document malware scan jobs (S1-02)

Revision ID: 20261226_0026
Revises: 20261225_0025
Create Date: 2026-12-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0026"
down_revision: Union[str, None] = "20261225_0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "document_scan_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organisation_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scanner_id", sa.String(length=64), nullable=True),
        sa.Column("scanner_version", sa.String(length=128), nullable=True),
        sa.Column("signature_version", sa.String(length=128), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("policy_version", sa.String(length=32), nullable=True),
        sa.Column("leased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"]),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_document_scan_jobs_doc_org",
        ),
    )
    op.create_index("ix_document_scan_jobs_organisation_id", "document_scan_jobs", ["organisation_id"])
    op.create_index("ix_document_scan_jobs_document_id", "document_scan_jobs", ["document_id"])
    op.create_index("ix_document_scan_jobs_content_hash", "document_scan_jobs", ["content_hash"])
    op.create_index("ix_document_scan_jobs_status", "document_scan_jobs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_document_scan_jobs_status", table_name="document_scan_jobs")
    op.drop_index("ix_document_scan_jobs_content_hash", table_name="document_scan_jobs")
    op.drop_index("ix_document_scan_jobs_document_id", table_name="document_scan_jobs")
    op.drop_index("ix_document_scan_jobs_organisation_id", table_name="document_scan_jobs")
    op.drop_table("document_scan_jobs")
