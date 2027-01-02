"""Document upload quarantine scan_status foundation (S1-03)

Revision ID: 20261225_0024
Revises: 20261220_0023
Create Date: 2026-12-25

Adds scan_status / scan_result / scanned_at on documents.
Default scan_status=available preserves legacy behaviour when the
upload-scan feature flag is OFF. When GRANTPILOT_UPLOAD_SCAN_ENABLED
is true, new uploads start as pending_scan and stay fail-closed until
a genuine scan result is recorded.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_0024"
down_revision: Union[str, None] = "20261220_0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "scan_status",
            sa.String(length=32),
            nullable=False,
            server_default="available",
        ),
    )
    op.add_column(
        "documents",
        sa.Column("scan_result", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_documents_scan_status", "documents", ["scan_status"])


def downgrade() -> None:
    op.drop_index("ix_documents_scan_status", table_name="documents")
    op.drop_column("documents", "scanned_at")
    op.drop_column("documents", "scan_result")
    op.drop_column("documents", "scan_status")
