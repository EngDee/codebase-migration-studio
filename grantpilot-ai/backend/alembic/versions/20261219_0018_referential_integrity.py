"""Referential integrity for outbox, payments, facts, approvals

Revision ID: 20261219_0018
Revises: 20261219_0017
Create Date: 2026-12-19

R4 — Referential integrity:
- email_outbox: organisation_id -> organisations; application_id -> applications;
  approval_token_id -> approval_tokens; composite (application_id, organisation_id)
  and (approval_token_id, organisation_id) where present.
- payment_events: organisation_id -> organisations (nullable FK).
- document_facts: composite (document_id, organisation_id) -> documents.
- approval_tokens: composite (application_id, organisation_id) -> applications.

Supporting UNIQUE constraints on referenced (id, organisation_id) pairs are
added where the primary key alone is insufficient for composite FKs.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0018"
down_revision: Union[str, None] = "20261219_0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Supporting uniqueness for composite FKs (id is already PK; pair must be unique)
    op.create_unique_constraint(
        "uq_applications_id_org", "applications", ["id", "organisation_id"]
    )
    op.create_unique_constraint(
        "uq_documents_id_org", "documents", ["id", "organisation_id"]
    )
    op.create_unique_constraint(
        "uq_approval_tokens_id_org", "approval_tokens", ["id", "organisation_id"]
    )

    # ApprovalToken must belong to the same org as its application
    op.create_foreign_key(
        "fk_approval_tokens_app_org",
        "approval_tokens",
        "applications",
        ["application_id", "organisation_id"],
        ["id", "organisation_id"],
    )

    # DocumentFact must reference a document in the same organisation
    op.create_foreign_key(
        "fk_document_facts_doc_org",
        "document_facts",
        "documents",
        ["document_id", "organisation_id"],
        ["id", "organisation_id"],
    )

    # EmailOutbox organisation ownership + optional application / approval refs
    op.create_foreign_key(
        "fk_email_outbox_organisation",
        "email_outbox",
        "organisations",
        ["organisation_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_email_outbox_application",
        "email_outbox",
        "applications",
        ["application_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_email_outbox_approval_token",
        "email_outbox",
        "approval_tokens",
        ["approval_token_id"],
        ["id"],
    )
    # Composite consistency when application_id is set
    # (application_id, organisation_id) -> applications(id, organisation_id)
    # Nullable application_id: Postgres allows NULL components to skip the check.
    op.create_foreign_key(
        "fk_email_outbox_app_org",
        "email_outbox",
        "applications",
        ["application_id", "organisation_id"],
        ["id", "organisation_id"],
    )
    op.create_foreign_key(
        "fk_email_outbox_token_org",
        "email_outbox",
        "approval_tokens",
        ["approval_token_id", "organisation_id"],
        ["id", "organisation_id"],
    )

    # PaymentEvent organisation ownership (nullable — some provider events may be unmatched)
    op.create_foreign_key(
        "fk_payment_events_organisation",
        "payment_events",
        "organisations",
        ["organisation_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_payment_events_organisation", "payment_events", type_="foreignkey")
    op.drop_constraint("fk_email_outbox_token_org", "email_outbox", type_="foreignkey")
    op.drop_constraint("fk_email_outbox_app_org", "email_outbox", type_="foreignkey")
    op.drop_constraint("fk_email_outbox_approval_token", "email_outbox", type_="foreignkey")
    op.drop_constraint("fk_email_outbox_application", "email_outbox", type_="foreignkey")
    op.drop_constraint("fk_email_outbox_organisation", "email_outbox", type_="foreignkey")
    op.drop_constraint("fk_document_facts_doc_org", "document_facts", type_="foreignkey")
    op.drop_constraint("fk_approval_tokens_app_org", "approval_tokens", type_="foreignkey")
    op.drop_constraint("uq_approval_tokens_id_org", "approval_tokens", type_="unique")
    op.drop_constraint("uq_documents_id_org", "documents", type_="unique")
    op.drop_constraint("uq_applications_id_org", "applications", type_="unique")
