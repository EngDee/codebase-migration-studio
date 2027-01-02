"""S1-04: immutable source_evidence table (append-only versions).

Revision ID: 20261227_0028
Revises: 20261226_0027
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261227_0028"
down_revision: Union[str, None] = "20261226_0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "source_evidence",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("opportunity_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("supersedes_id", sa.String(length=36), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("captured_representation", sa.Text(), nullable=True),
        sa.Column("evidence_spans_json", sa.Text(), nullable=True),
        sa.Column("extractor_version", sa.String(length=64), nullable=True),
        sa.Column(
            "verification_decision",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("verified_by", sa.String(length=36), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_notes", sa.Text(), nullable=True),
        sa.Column("checklist_json", sa.Text(), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["funding_opportunities.id"],
            name="fk_source_evidence_opportunity",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["source_evidence.id"],
            name="fk_source_evidence_supersedes",
        ),
    )
    op.create_index("ix_source_evidence_opportunity_id", "source_evidence", ["opportunity_id"])
    op.create_index("ix_source_evidence_content_hash", "source_evidence", ["content_hash"])
    op.create_index(
        "ix_source_evidence_verification_decision",
        "source_evidence",
        ["verification_decision"],
    )
    op.create_index("ix_source_evidence_supersedes_id", "source_evidence", ["supersedes_id"])
    op.create_index(
        "ix_source_evidence_opp_version",
        "source_evidence",
        ["opportunity_id", "version_number"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_source_evidence_opp_version", table_name="source_evidence")
    op.drop_index("ix_source_evidence_supersedes_id", table_name="source_evidence")
    op.drop_index("ix_source_evidence_verification_decision", table_name="source_evidence")
    op.drop_index("ix_source_evidence_content_hash", table_name="source_evidence")
    op.drop_index("ix_source_evidence_opportunity_id", table_name="source_evidence")
    op.drop_table("source_evidence")
