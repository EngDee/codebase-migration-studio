"""Composite FK: application_version_facts → document_facts (id, document_id, org)

Revision ID: 20261220_0023
Revises: 20261220_0022
Create Date: 2026-12-20

Enforces that a frozen fact row can only reference a document_fact that belongs
to the same document and organisation. Nullable provenance allowed only when
document_fact_id is null (pure snapshot without live fact link).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0023"
down_revision: Union[str, None] = "20261220_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # SQLite test path relies on SQLAlchemy model metadata
        return

    # Nullable-provenance CHECK: all-or-nothing for fact link columns
    op.create_check_constraint(
        "ck_avf_fact_provenance_nullability",
        "application_version_facts",
        "(document_fact_id IS NULL AND document_id IS NULL) "
        "OR (document_fact_id IS NOT NULL AND document_id IS NOT NULL)",
    )

    op.create_foreign_key(
        "fk_avf_document_fact_doc_org",
        "application_version_facts",
        "document_facts",
        ["document_fact_id", "document_id", "organisation_id"],
        ["id", "document_id", "organisation_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.drop_constraint(
        "fk_avf_document_fact_doc_org", "application_version_facts", type_="foreignkey"
    )
    op.drop_constraint(
        "ck_avf_fact_provenance_nullability", "application_version_facts", type_="check"
    )
