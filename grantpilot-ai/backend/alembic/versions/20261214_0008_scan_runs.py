"""discovery scan_runs metrics + opportunity verification columns

Revision ID: 20261214_0008
Revises: 20261214_0007
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261214_0008"
down_revision: Union[str, None] = "20261214_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "scan_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sources_scanned", sa.Integer(), server_default="0"),
        sa.Column("sources_ok", sa.Integer(), server_default="0"),
        sa.Column("sources_failed", sa.Integer(), server_default="0"),
        sa.Column("opportunities_created", sa.Integer(), server_default="0"),
        sa.Column("opportunities_updated", sa.Integer(), server_default="0"),
        sa.Column("opportunities_skipped", sa.Integer(), server_default="0"),
        sa.Column("triggered_by", sa.String(length=36), nullable=True),
        sa.Column("detail_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="running"),
    )
    op.create_index("idx_scan_runs_started", "scan_runs", ["started_at"])

    op.add_column("funding_opportunities", sa.Column("verified_by", sa.String(length=36), nullable=True))
    op.add_column("funding_opportunities", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("funding_opportunities", sa.Column("verification_notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("funding_opportunities", "verification_notes")
    op.drop_column("funding_opportunities", "verified_at")
    op.drop_column("funding_opportunities", "verified_by")
    op.drop_index("idx_scan_runs_started", table_name="scan_runs")
    op.drop_table("scan_runs")
