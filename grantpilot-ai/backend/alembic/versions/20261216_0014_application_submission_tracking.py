"""Application submission tracking for human-led funder submits

Revision ID: 20261216_0014
Revises: 20261215_0013
Create Date: 2026-12-16

Stores funder submission reference and notes after founder-approved
human-led external submit. No portal automation.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_0014"
down_revision: Union[str, None] = "20261215_0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "applications",
        sa.Column("submission_reference", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "applications",
        sa.Column("submission_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "applications",
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("applications", "submitted_at")
    op.drop_column("applications", "submission_notes")
    op.drop_column("applications", "submission_reference")
