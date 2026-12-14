"""approval_tokens.content_digest for funder-email binding

Revision ID: 20261215_0009
Revises: 20261214_0008
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261215_0009"
down_revision: Union[str, None] = "20261214_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "approval_tokens",
        sa.Column("content_digest", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("approval_tokens", "content_digest")
