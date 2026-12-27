"""S1-04 Phase B: source_evidence append-only at the database.

Revision ID: 20261227_0029
Revises: 20261227_0028

ADR-002 Decision 3: verified funding evidence must not be silently rewritten.
Phase A added the table + service inserts; Phase B enforces immutability for
runtime roles the same way application version tables are locked down.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261227_0029"
down_revision: Union[str, None] = "20261227_0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        CREATE OR REPLACE FUNCTION grantpilot_reject_source_evidence_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
          RAISE EXCEPTION
            'source_evidence is append-only; UPDATE/DELETE is not permitted'
            USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute("DROP TRIGGER IF EXISTS source_evidence_immutable ON source_evidence")
    op.execute(
        """
        CREATE TRIGGER source_evidence_immutable
        BEFORE UPDATE OR DELETE ON source_evidence
        FOR EACH ROW
        EXECUTE FUNCTION grantpilot_reject_source_evidence_mutation()
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
            EXECUTE 'REVOKE UPDATE, DELETE, TRUNCATE ON source_evidence FROM grantpilot_app';
            EXECUTE 'GRANT SELECT, INSERT ON source_evidence TO grantpilot_app';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
            EXECUTE 'REVOKE UPDATE, DELETE, TRUNCATE ON source_evidence FROM grantpilot_worker';
            EXECUTE 'GRANT SELECT, INSERT ON source_evidence TO grantpilot_worker';
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("DROP TRIGGER IF EXISTS source_evidence_immutable ON source_evidence")
    op.execute("DROP FUNCTION IF EXISTS grantpilot_reject_source_evidence_mutation()")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON source_evidence TO grantpilot_app';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON source_evidence TO grantpilot_worker';
          END IF;
        END
        $$;
        """
    )
