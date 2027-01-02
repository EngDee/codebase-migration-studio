"""A1: lease_token on document_scan_jobs for worker fencing.

Revision ID: 20261228_0030
Revises: 20261227_0029
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261228_0030"
down_revision: Union[str, None] = "20261227_0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "document_scan_jobs",
        sa.Column("lease_token", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("document_scan_jobs", "lease_token")
