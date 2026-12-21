"""Composite FK: application_version_facts → document_facts (id, document_id, org)

Revision ID: 20261220_0023
Revises: 20261220_0022
Create Date: 2026-12-20

Enforces that a frozen fact row can only reference a document_fact that belongs
to the same document and organisation. Nullable provenance allowed only when
document_fact_id is null (pure snapshot without live fact link).

Prerequisite: document_facts must have UNIQUE (id, document_id, organisation_id).
Earlier migrations never created that constraint (model-only), so this revision
establishes it before the FK.
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20261220_0023"
down_revision: Union[str, None] = "20261220_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _pg_constraint_exists(conn, name: str) -> bool:
    row = conn.execute(
        text(
            "SELECT 1 FROM pg_constraint "
            "WHERE conname = :name "
            "LIMIT 1"
        ),
        {"name": name},
    ).fetchone()
    return row is not None


def _pg_unique_covers(conn, table: str, columns: list[str]) -> bool:
    """True when a unique constraint already covers the exact column list."""
    row = conn.execute(
        text(
            """
            SELECT c.conname
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE n.nspname = 'public'
              AND t.relname = :table
              AND c.contype = 'u'
              AND (
                SELECT array_agg(a.attname::text ORDER BY u.ord)
                FROM unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord)
                JOIN pg_attribute a
                  ON a.attrelid = c.conrelid AND a.attnum = u.attnum
              ) = CAST(:cols AS text[])
            LIMIT 1
            """
        ),
        {"table": table, "cols": columns},
    ).fetchone()
    return row is not None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # SQLite test path relies on SQLAlchemy model metadata
        return

    conn = bind

    # --- Prerequisite unique constraints on document_facts ---
    # (id, organisation_id) supports composite FKs that only need id+org
    if not _pg_constraint_exists(conn, "uq_document_facts_id_org") and not _pg_unique_covers(
        conn, "document_facts", ["id", "organisation_id"]
    ):
        op.create_unique_constraint(
            "uq_document_facts_id_org",
            "document_facts",
            ["id", "organisation_id"],
        )

    # (id, document_id, organisation_id) is required for the AVF composite FK
    if not _pg_constraint_exists(conn, "uq_document_facts_id_doc_org") and not _pg_unique_covers(
        conn, "document_facts", ["id", "document_id", "organisation_id"]
    ):
        op.create_unique_constraint(
            "uq_document_facts_id_doc_org",
            "document_facts",
            ["id", "document_id", "organisation_id"],
        )

    # Fail visibly if the FK prerequisite is still missing
    if not _pg_constraint_exists(conn, "uq_document_facts_id_doc_org") and not _pg_unique_covers(
        conn, "document_facts", ["id", "document_id", "organisation_id"]
    ):
        raise RuntimeError(
            "migration 20261220_0023: failed to establish UNIQUE "
            "document_facts(id, document_id, organisation_id); "
            "cannot create fk_avf_document_fact_doc_org"
        )

    # Nullable-provenance CHECK: all-or-nothing for fact link columns
    if not _pg_constraint_exists(conn, "ck_avf_fact_provenance_nullability"):
        op.create_check_constraint(
            "ck_avf_fact_provenance_nullability",
            "application_version_facts",
            "(document_fact_id IS NULL AND document_id IS NULL) "
            "OR (document_fact_id IS NOT NULL AND document_id IS NOT NULL)",
        )

    if not _pg_constraint_exists(conn, "fk_avf_document_fact_doc_org"):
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
    conn = bind
    if _pg_constraint_exists(conn, "fk_avf_document_fact_doc_org"):
        op.drop_constraint(
            "fk_avf_document_fact_doc_org", "application_version_facts", type_="foreignkey"
        )
    if _pg_constraint_exists(conn, "ck_avf_fact_provenance_nullability"):
        op.drop_constraint(
            "ck_avf_fact_provenance_nullability", "application_version_facts", type_="check"
        )
    # Do not drop document_facts uniques on downgrade — model and future FKs rely on them
