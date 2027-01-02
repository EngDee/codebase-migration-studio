# Stage 2A — Application version immutability & budget scope

## R1 Database append-only

Tables `application_versions`, `application_version_documents`, and
`application_version_facts` are append-only for runtime roles:

- PostgreSQL trigger `grantpilot_reject_version_mutation` raises SQLSTATE `42501`
  on UPDATE or DELETE.
- `grantpilot_app` and `grantpilot_worker` have UPDATE/DELETE revoked.
- Application code must never provide a routine bypass.

### Privileged recovery (out-of-band)

Only a database superuser or table owner may repair corrupt rows after an
incident. Recovery is a documented ops procedure, not an API:

1. Disable the immutable trigger on the affected table.
2. Apply the minimal corrective DML under change control.
3. Re-enable the trigger and re-verify package hashes.
4. Record the incident in the ops runbook.

## R6 Budget scope (Stage 2A)

**Budget snapshots are out of scope for Stage 2A.**

- `budget_snapshot_json` remains nullable and is not populated by freeze.
- Package hash includes `budget: null` only; there is no verified budget object.
- Frozen packages must not be represented as submission-ready solely because a
  version exists. Submission readiness remains a later-stage concern (Stage 2B+).
- Do not invent budget line items or imply OMB compliance from Stage 2A alone.
