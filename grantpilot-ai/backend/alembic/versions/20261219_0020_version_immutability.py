"""Stage 2A R1/R2: version append-only + application_documents association

Revision ID: 20261219_0020
Revises: 20261219_0019
Create Date: 2026-12-19

R1 — Database-enforced immutability for frozen package tables:
- BEFORE UPDATE OR DELETE triggers reject mutations (SQLSTATE 42501).
- REVOKE UPDATE, DELETE from grantpilot_app and grantpilot_worker.
- Runtime roles may INSERT/SELECT only; no application bypass.

R2 — Application-specific evidence association:
- application_documents links selected documents to an application.
- Freeze uses this association (not org-wide document dump).

Privileged recovery (superuser / table owner) is outside runtime roles;
see docs/stage2a-version-immutability.md.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0020"
down_revision: Union[str, None] = "20261219_0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

IMMUTABLE_TABLES = (
    "application_versions",
    "application_version_documents",
    "application_version_facts",
)


def upgrade() -> None:
    op.create_table(
        "application_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organisation_id",
            sa.String(length=36),
            sa.ForeignKey("organisations.id"),
            nullable=False,
        ),
        sa.Column(
            "application_id",
            sa.String(length=36),
            sa.ForeignKey("applications.id"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("documents.id"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=64), nullable=False, server_default="other"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint(
            "application_id", "document_id", name="uq_application_document"
        ),
        sa.ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_application_documents_app_org",
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_application_documents_doc_org",
        ),
    )
    op.create_index("idx_app_docs_app", "application_documents", ["application_id"])
    op.create_index("idx_app_docs_org", "application_documents", ["organisation_id"])

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    org_expr = "current_setting('app.current_org_id', true)"
    op.execute("ALTER TABLE application_documents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE application_documents FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON application_documents")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation ON application_documents
        FOR ALL
        USING (organisation_id = {org_expr})
        WITH CHECK (organisation_id = {org_expr})
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION grantpilot_reject_version_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
          RAISE EXCEPTION
            'application version tables are append-only; UPDATE/DELETE is not permitted'
            USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    for table in IMMUTABLE_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
        op.execute(
            f"""
            CREATE TRIGGER {table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW
            EXECUTE FUNCTION grantpilot_reject_version_mutation()
            """
        )

    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
            EXECUTE 'REVOKE UPDATE, DELETE ON application_versions FROM grantpilot_app';
            EXECUTE 'REVOKE UPDATE, DELETE ON application_version_documents FROM grantpilot_app';
            EXECUTE 'REVOKE UPDATE, DELETE ON application_version_facts FROM grantpilot_app';
            EXECUTE 'GRANT SELECT, INSERT ON application_versions TO grantpilot_app';
            EXECUTE 'GRANT SELECT, INSERT ON application_version_documents TO grantpilot_app';
            EXECUTE 'GRANT SELECT, INSERT ON application_version_facts TO grantpilot_app';
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON application_documents TO grantpilot_app';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
            EXECUTE 'REVOKE UPDATE, DELETE ON application_versions FROM grantpilot_worker';
            EXECUTE 'REVOKE UPDATE, DELETE ON application_version_documents FROM grantpilot_worker';
            EXECUTE 'REVOKE UPDATE, DELETE ON application_version_facts FROM grantpilot_worker';
            EXECUTE 'GRANT SELECT ON application_versions TO grantpilot_worker';
            EXECUTE 'GRANT SELECT ON application_version_documents TO grantpilot_worker';
            EXECUTE 'GRANT SELECT ON application_version_facts TO grantpilot_worker';
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in IMMUTABLE_TABLES:
            op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS grantpilot_reject_version_mutation()")
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON application_documents")
        op.execute("ALTER TABLE application_documents DISABLE ROW LEVEL SECURITY")
        op.execute(
            """
            DO $$
            BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
                EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON application_versions TO grantpilot_app';
                EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON application_version_documents TO grantpilot_app';
                EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON application_version_facts TO grantpilot_app';
              END IF;
            END
            $$;
            """
        )

    op.drop_table("application_documents")
