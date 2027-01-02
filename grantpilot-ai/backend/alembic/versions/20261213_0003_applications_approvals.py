"""applications and approval_tokens

Revision ID: 20261213_0003
Revises: 20261212_0002
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261213_0003"
down_revision: Union[str, None] = "20261212_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organisation_id", sa.String(length=36), sa.ForeignKey("organisations.id"), nullable=False),
        sa.Column("opportunity_id", sa.String(length=36), sa.ForeignKey("funding_opportunities.id"), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="discovered"),
        sa.Column("eligibility_json", sa.Text(), nullable=True),
        sa.Column("draft_json", sa.Text(), nullable=True),
        sa.Column("quality_json", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("organisation_id", "opportunity_id", name="uq_application_org_opp"),
    )
    op.create_index("idx_applications_org", "applications", ["organisation_id"])

    op.create_table(
        "approval_tokens",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("application_id", sa.String(length=36), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("organisation_id", sa.String(length=36), sa.ForeignKey("organisations.id"), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False, server_default="external_submit"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("requested_by", sa.String(length=36), nullable=True),
        sa.Column("decided_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("token", name="uq_approval_token"),
    )
    op.create_index("idx_approval_tokens_app", "approval_tokens", ["application_id"])
    op.create_index("idx_approval_tokens_org", "approval_tokens", ["organisation_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        org_expr = "current_setting('app.current_org_id', true)"
        for table in ("applications", "approval_tokens"):
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation ON {table}
                FOR ALL
                USING (organisation_id = {org_expr})
                WITH CHECK (organisation_id = {org_expr})
                """
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in ("applications", "approval_tokens"):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_table("approval_tokens")
    op.drop_table("applications")
