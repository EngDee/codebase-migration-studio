"""funding_sources + opportunity enrichment columns

Revision ID: 20261214_0007
Revises: 20261214_0006
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261214_0007"
down_revision: Union[str, None] = "20261214_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "funding_sources",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("official_url", sa.String(length=1000), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("path_prefix", sa.String(length=512), server_default="/"),
        sa.Column("country_codes", sa.String(length=255), nullable=True),
        sa.Column("geographic_coverage", sa.String(length=255), nullable=True),
        sa.Column("categories", sa.String(length=512), nullable=True),
        sa.Column("access_method", sa.String(length=64), server_default="https_get"),
        sa.Column("access_rules", sa.Text(), nullable=True),
        sa.Column("scan_frequency_hours", sa.Integer(), server_default="24"),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("last_successful_scan_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_verification_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reliability_score", sa.Float(), server_default="0.5"),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("slug", name="uq_funding_source_slug"),
    )
    op.create_index("idx_funding_sources_slug", "funding_sources", ["slug"])

    op.add_column("funding_opportunities", sa.Column("source_id", sa.String(length=36), nullable=True))
    op.add_column("funding_opportunities", sa.Column("application_url", sa.String(length=1000), nullable=True))
    op.add_column("funding_opportunities", sa.Column("countries", sa.String(length=512), nullable=True))
    op.add_column("funding_opportunities", sa.Column("sectors", sa.String(length=512), nullable=True))
    op.add_column("funding_opportunities", sa.Column("currency", sa.String(length=8), nullable=True))
    op.add_column("funding_opportunities", sa.Column("amount_min", sa.Integer(), nullable=True))
    op.add_column("funding_opportunities", sa.Column("amount_max", sa.Integer(), nullable=True))
    op.add_column("funding_opportunities", sa.Column("eligibility_text", sa.Text(), nullable=True))
    op.add_column("funding_opportunities", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("funding_opportunities", sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("funding_opportunities", sa.Column("evidence_json", sa.Text(), nullable=True))
    op.add_column("funding_opportunities", sa.Column("content_fingerprint", sa.String(length=64), nullable=True))
    op.add_column("funding_opportunities", sa.Column("status", sa.String(length=32), server_default="active"))
    op.create_index("idx_opp_fingerprint", "funding_opportunities", ["content_fingerprint"])


def downgrade() -> None:
    op.drop_index("idx_opp_fingerprint", table_name="funding_opportunities")
    for col in (
        "status",
        "content_fingerprint",
        "evidence_json",
        "last_checked_at",
        "published_at",
        "eligibility_text",
        "amount_max",
        "amount_min",
        "currency",
        "sectors",
        "countries",
        "application_url",
        "source_id",
    ):
        op.drop_column("funding_opportunities", col)
    op.drop_index("idx_funding_sources_slug", table_name="funding_sources")
    op.drop_table("funding_sources")
