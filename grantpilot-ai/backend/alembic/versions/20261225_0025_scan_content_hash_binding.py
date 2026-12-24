"""Bind scan results to document content_hash (S1-03 security correction)

Revision ID: 20261225_0025
Revises: 20261225_0024
Create Date: 2026-12-25

Adds documents.scan_content_hash so a clean/quarantine result is bound to
the exact bytes that were scanned. Production extraction requires
scan_content_hash == content_hash; a prior result cannot authorise
different document bytes.

Backward compatible: nullable column, existing rows remain readable.
Production policy still fails closed without a genuine bound result.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_0025"
down_revision: Union[str, None] = "20261225_0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("scan_content_hash", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_documents_scan_content_hash", "documents", ["scan_content_hash"])


def downgrade() -> None:
    op.drop_index("ix_documents_scan_content_hash", table_name="documents")
    op.drop_column("documents", "scan_content_hash")
