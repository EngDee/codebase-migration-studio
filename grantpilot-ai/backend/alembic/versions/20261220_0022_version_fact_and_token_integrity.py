"""Version fact document-org integrity + approval token version-application binding

Revision ID: 20261220_0022
Revises: 20261219_0021
Create Date: 2026-12-20

R1: Composite FK so approval_tokens.application_version_id is constrained with
    organisation_id (already present) — add defensive unique on (application_id,
    application_version_id, action, status) is not required; identity is enforced
    in workflow. Add FK from approval_tokens (application_version_id, application_id,
    organisation_id) is not possible without unique on application_versions
    (id, application_id, organisation_id) — add that unique and composite FK.

R2: application_version_facts.document_id + organisation_id must reference
    documents (id, organisation_id). When document_fact_id is set, prefer
    document_facts composite if uq exists.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0022"
down_revision: Union[str, None] = "20261219_0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    # R1: allow composite FK token → version with application identity
    op.create_unique_constraint(
        "uq_application_versions_id_app_org",
        "application_versions",
        ["id", "application_id", "organisation_id"],
    )

    # Drop prior version_org-only FK if present so we can replace with stronger one
    # (idempotent: ignore if name differs on sqlite tests)
    try:
        op.drop_constraint(
            "fk_approval_tokens_version_org", "approval_tokens", type_="foreignkey"
        )
    except Exception:
        pass

    op.create_foreign_key(
        "fk_approval_tokens_version_app_org",
        "approval_tokens",
        "application_versions",
        ["application_version_id", "application_id", "organisation_id"],
        ["id", "application_id", "organisation_id"],
    )

    # R2: frozen facts must reference documents within the same organisation
    # document_id is nullable for pure snapshot rows without a live document
    if bind.dialect.name == "postgresql":
        op.create_foreign_key(
            "fk_avf_document_org",
            "application_version_facts",
            "documents",
            ["document_id", "organisation_id"],
            ["id", "organisation_id"],
        )
    else:
        # SQLite: create only when supported; tests use create_all from models
        try:
            op.create_foreign_key(
                "fk_avf_document_org",
                "application_version_facts",
                "documents",
                ["document_id", "organisation_id"],
                ["id", "organisation_id"],
            )
        except Exception:
            pass


def downgrade() -> None:
    try:
        op.drop_constraint("fk_avf_document_org", "application_version_facts", type_="foreignkey")
    except Exception:
        pass
    try:
        op.drop_constraint(
            "fk_approval_tokens_version_app_org", "approval_tokens", type_="foreignkey"
        )
    except Exception:
        pass
    try:
        op.create_foreign_key(
            "fk_approval_tokens_version_org",
            "approval_tokens",
            "application_versions",
            ["application_version_id", "organisation_id"],
            ["id", "organisation_id"],
        )
    except Exception:
        pass
    try:
        op.drop_constraint(
            "uq_application_versions_id_app_org", "application_versions", type_="unique"
        )
    except Exception:
        pass
