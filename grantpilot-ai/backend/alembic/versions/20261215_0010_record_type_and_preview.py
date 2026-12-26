"""record_type on opportunities; message_preview on approval tokens

Revision ID: 20261215_0010
Revises: 20261215_0009
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261215_0010"
down_revision: Union[str, None] = "20261215_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "funding_opportunities",
        sa.Column("record_type", sa.String(length=64), server_default="other", nullable=False),
    )
    op.add_column(
        "approval_tokens",
        sa.Column("message_preview_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("approval_tokens", "message_preview_json")
    op.drop_column("funding_opportunities", "record_type")
