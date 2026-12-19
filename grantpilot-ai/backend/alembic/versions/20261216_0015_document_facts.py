"""Document extracted facts with founder confirmation

Revision ID: 20261216_0015
Revises: 20261216_0014
Create Date: 2026-12-16

Stores candidate facts extracted from uploaded evidence. Important facts
require founder confirmation. Extraction never invents registration numbers,
financials, or partnerships that are not present in the source text.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_0015"
down_revision: Union[str, None] = "20261216_0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "document_facts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organisation_id", sa.String(length=36), sa.ForeignKey("organisations.id"), nullable=False),
        sa.Column("document_id", sa.String(length=36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("fact_key", sa.String(length=128), nullable=False),
        sa.Column("fact_value", sa.Text(), nullable=False),
        sa.Column("page_ref", sa.String(length=64), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("confirmed_by", sa.String(length=36), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("extractor_version", sa.String(length=32), nullable=False, server_default="text-v1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_document_facts_organisation_id", "document_facts", ["organisation_id"])
    op.create_index("ix_document_facts_document_id", "document_facts", ["document_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        org_expr = "current_setting('app.current_org_id', true)"
        op.execute("ALTER TABLE document_facts ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE document_facts FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON document_facts")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON document_facts
            FOR ALL
            USING (organisation_id = {org_expr})
            WITH CHECK (organisation_id = {org_expr})
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON document_facts")
        op.execute("ALTER TABLE document_facts DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_document_facts_document_id", table_name="document_facts")
    op.drop_index("ix_document_facts_organisation_id", table_name="document_facts")
    op.drop_table("document_facts")
