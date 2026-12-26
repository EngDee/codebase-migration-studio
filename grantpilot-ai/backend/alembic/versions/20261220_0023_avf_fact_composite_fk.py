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

_SCHEMA = "public"
_DOC_FACTS = "document_facts"
_AVF = "application_version_facts"


def _constraint_row(conn, *, schema: str, table: str, name: str):
    return conn.execute(
        text(
            """
            SELECT c.oid, c.contype, c.confrelid
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE n.nspname = :schema
              AND t.relname = :table
              AND c.conname = :name
            LIMIT 1
            """
        ),
        {"schema": schema, "table": table, "name": name},
    ).fetchone()


def _local_columns(conn, oid) -> list[str]:
    rows = conn.execute(
        text(
            """
            SELECT a.attname::text
            FROM pg_constraint c
            JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON true
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
            WHERE c.oid = :oid
            ORDER BY u.ord
            """
        ),
        {"oid": oid},
    ).fetchall()
    return [r[0] for r in rows]


def _foreign_columns(conn, oid) -> list[str]:
    rows = conn.execute(
        text(
            """
            SELECT a.attname::text
            FROM pg_constraint c
            JOIN unnest(c.confkey) WITH ORDINALITY AS u(attnum, ord) ON true
            JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = u.attnum
            WHERE c.oid = :oid
            ORDER BY u.ord
            """
        ),
        {"oid": oid},
    ).fetchall()
    return [r[0] for r in rows]


def _ref_table(conn, confrelid) -> tuple[str, str]:
    row = conn.execute(
        text(
            """
            SELECT n.nspname, t.relname
            FROM pg_class t
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE t.oid = :oid
            """
        ),
        {"oid": confrelid},
    ).fetchone()
    if not row:
        return ("", "")
    return (row[0], row[1])


def _unique_ok(conn, *, schema: str, table: str, name: str, columns: list[str]) -> bool:
    row = _constraint_row(conn, schema=schema, table=table, name=name)
    if not row:
        # Accept any unique on the same table with exact columns (different name)
        found = conn.execute(
            text(
                """
                SELECT c.oid
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = :schema
                  AND t.relname = :table
                  AND c.contype = 'u'
                """
            ),
            {"schema": schema, "table": table},
        ).fetchall()
        for (oid,) in found:
            if _local_columns(conn, oid) == columns:
                return True
        return False
    oid, contype, _conf = row
    if contype != "u":
        raise RuntimeError(
            f"migration 20261220_0023: constraint {name} on {schema}.{table} "
            f"exists but contype={contype!r}, expected unique ('u')"
        )
    actual = _local_columns(conn, oid)
    if actual != columns:
        raise RuntimeError(
            f"migration 20261220_0023: unique {name} on {schema}.{table} has "
            f"columns {actual}, expected {columns}"
        )
    return True


def _check_ok(conn, *, schema: str, table: str, name: str) -> bool:
    row = _constraint_row(conn, schema=schema, table=table, name=name)
    if not row:
        return False
    oid, contype, _conf = row
    if contype != "c":
        raise RuntimeError(
            f"migration 20261220_0023: constraint {name} on {schema}.{table} "
            f"exists but contype={contype!r}, expected check ('c')"
        )
    return True


def _fk_ok(
    conn,
    *,
    schema: str,
    table: str,
    name: str,
    local_cols: list[str],
    ref_schema: str,
    ref_table: str,
    ref_cols: list[str],
) -> bool:
    row = _constraint_row(conn, schema=schema, table=table, name=name)
    if not row:
        return False
    oid, contype, confrelid = row
    if contype != "f":
        raise RuntimeError(
            f"migration 20261220_0023: constraint {name} on {schema}.{table} "
            f"exists but contype={contype!r}, expected foreign key ('f')"
        )
    actual_local = _local_columns(conn, oid)
    if actual_local != local_cols:
        raise RuntimeError(
            f"migration 20261220_0023: FK {name} local columns {actual_local}, "
            f"expected {local_cols}"
        )
    rs, rt = _ref_table(conn, confrelid)
    if rs != ref_schema or rt != ref_table:
        raise RuntimeError(
            f"migration 20261220_0023: FK {name} references {rs}.{rt}, "
            f"expected {ref_schema}.{ref_table}"
        )
    actual_ref = _foreign_columns(conn, oid)
    if actual_ref != ref_cols:
        raise RuntimeError(
            f"migration 20261220_0023: FK {name} referenced columns {actual_ref}, "
            f"expected {ref_cols}"
        )
    return True


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    conn = bind

    # --- Prerequisite uniques on document_facts ---
    if not _unique_ok(
        conn,
        schema=_SCHEMA,
        table=_DOC_FACTS,
        name="uq_document_facts_id_org",
        columns=["id", "organisation_id"],
    ):
        op.create_unique_constraint(
            "uq_document_facts_id_org",
            _DOC_FACTS,
            ["id", "organisation_id"],
        )

    if not _unique_ok(
        conn,
        schema=_SCHEMA,
        table=_DOC_FACTS,
        name="uq_document_facts_id_doc_org",
        columns=["id", "document_id", "organisation_id"],
    ):
        op.create_unique_constraint(
            "uq_document_facts_id_doc_org",
            _DOC_FACTS,
            ["id", "document_id", "organisation_id"],
        )

    if not _unique_ok(
        conn,
        schema=_SCHEMA,
        table=_DOC_FACTS,
        name="uq_document_facts_id_doc_org",
        columns=["id", "document_id", "organisation_id"],
    ):
        raise RuntimeError(
            "migration 20261220_0023: failed to establish UNIQUE "
            "document_facts(id, document_id, organisation_id); "
            "cannot create fk_avf_document_fact_doc_org"
        )

    # --- Provenance CHECK ---
    if not _check_ok(
        conn,
        schema=_SCHEMA,
        table=_AVF,
        name="ck_avf_fact_provenance_nullability",
    ):
        op.create_check_constraint(
            "ck_avf_fact_provenance_nullability",
            _AVF,
            "(document_fact_id IS NULL AND document_id IS NULL) "
            "OR (document_fact_id IS NOT NULL AND document_id IS NOT NULL)",
        )

    if not _check_ok(
        conn,
        schema=_SCHEMA,
        table=_AVF,
        name="ck_avf_fact_provenance_nullability",
    ):
        raise RuntimeError(
            "migration 20261220_0023: failed to establish "
            "ck_avf_fact_provenance_nullability"
        )

    # --- Composite FK ---
    if not _fk_ok(
        conn,
        schema=_SCHEMA,
        table=_AVF,
        name="fk_avf_document_fact_doc_org",
        local_cols=["document_fact_id", "document_id", "organisation_id"],
        ref_schema=_SCHEMA,
        ref_table=_DOC_FACTS,
        ref_cols=["id", "document_id", "organisation_id"],
    ):
        op.create_foreign_key(
            "fk_avf_document_fact_doc_org",
            _AVF,
            _DOC_FACTS,
            ["document_fact_id", "document_id", "organisation_id"],
            ["id", "document_id", "organisation_id"],
        )

    if not _fk_ok(
        conn,
        schema=_SCHEMA,
        table=_AVF,
        name="fk_avf_document_fact_doc_org",
        local_cols=["document_fact_id", "document_id", "organisation_id"],
        ref_schema=_SCHEMA,
        ref_table=_DOC_FACTS,
        ref_cols=["id", "document_id", "organisation_id"],
    ):
        raise RuntimeError(
            "migration 20261220_0023: failed to establish "
            "fk_avf_document_fact_doc_org with expected shape"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    conn = bind
    if _constraint_row(conn, schema=_SCHEMA, table=_AVF, name="fk_avf_document_fact_doc_org"):
        op.drop_constraint(
            "fk_avf_document_fact_doc_org", _AVF, type_="foreignkey"
        )
    if _constraint_row(conn, schema=_SCHEMA, table=_AVF, name="ck_avf_fact_provenance_nullability"):
        op.drop_constraint(
            "ck_avf_fact_provenance_nullability", _AVF, type_="check"
        )
    # Do not drop document_facts uniques on downgrade
