"""Stage 2A R1: revoke TRUNCATE on immutable version tables

Revision ID: 20261219_0021
Revises: 20261219_0020
Create Date: 2026-12-19

TRUNCATE does not fire row-level BEFORE DELETE triggers. Runtime roles
must not hold TRUNCATE on append-only version tables.

Privileges before (0020):
  grantpilot_app: SELECT, INSERT on version tables; no UPDATE/DELETE
  grantpilot_worker: SELECT only on version tables

Privileges after (0021):
  Same as above, plus explicit REVOKE TRUNCATE on all three tables
  for both runtime roles.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261219_0021"
down_revision: Union[str, None] = "20261219_0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

IMMUTABLE_TABLES = (
    "application_versions",
    "application_version_documents",
    "application_version_facts",
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
            EXECUTE 'REVOKE TRUNCATE ON application_versions FROM grantpilot_app';
            EXECUTE 'REVOKE TRUNCATE ON application_version_documents FROM grantpilot_app';
            EXECUTE 'REVOKE TRUNCATE ON application_version_facts FROM grantpilot_app';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
            EXECUTE 'REVOKE TRUNCATE ON application_versions FROM grantpilot_worker';
            EXECUTE 'REVOKE TRUNCATE ON application_version_documents FROM grantpilot_worker';
            EXECUTE 'REVOKE TRUNCATE ON application_version_facts FROM grantpilot_worker';
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    # Downgrade does not re-grant TRUNCATE; append-only remains the safe default.
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    # No-op: intentional — do not restore TRUNCATE to runtime roles.
    pass
