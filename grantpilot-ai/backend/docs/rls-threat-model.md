# RLS and privilege threat model (Stage 1)

This document justifies access design for tables that are not pure tenant rows.
Runtime roles are `grantpilot_app` and `grantpilot_worker` (both `NOSUPERUSER`, `NOBYPASSRLS`).

## Global `auth_sessions`

- **Model:** Not tenant-RLS scoped. Sessions are looked up by token hash before an org GUC is known.
- **App role:** `SELECT`, `INSERT`, `UPDATE`, `DELETE` (create, touch activity, revoke, rotate).
- **Worker role:** **No** privileges on `auth_sessions` (proven in `test_postgres_auth_sessions.py`).
- **Risk accepted:** A compromised app role can read all session hashes (not raw secrets). Mitigation: only hashes stored; HttpOnly cookies; absolute/idle expiry; rotation on org switch.

## Payment events

- **Model:** Provider webhook ledger. `organisation_id` is nullable until matched.
- **RLS:** Not forced with tenant GUC (webhooks arrive without a browser session). App-layer filters by org when serving tenant views.
- **Integrity:** FK `organisation_id` → `organisations` when set (migration `20261219_0018`).
- **Worker:** No payment table grants.

## Platform and tenant system settings

- **Model:** `system_settings` is platform-global (key/value). Secrets marked `is_secret` are not returned to non-admin API consumers.
- **RLS:** Not applied — settings are not organisation-scoped rows. Access is gated in API by platform-admin checks.
- **Worker:** No grants on `system_settings`.

## Worker cross-tenant outbox recovery

- **Model:** Intentional exception. Policy `worker_outbox_dispatch` grants `grantpilot_worker` `USING (true)` on `email_outbox` so recovery can list/claim pending rows without a tenant GUC.
- **Privileges:** Worker has `SELECT`, `UPDATE` on `email_outbox`; `SELECT` only on `applications` and `approval_tokens`. No `INSERT` on outbox; no token mutation.
- **Application defence:** `process_outbox_row` still enforces approval token, application status, content digest, and organisation match before delivery.
- **Do not** expand worker grants without a new security review.

## Audit events

- **Model:** Append-only. Policies allow `SELECT`/`INSERT` under tenant GUC (or null org for platform actions). `UPDATE`/`DELETE` revoked from runtime roles; trigger rejects mutations.
- **Worker:** No privileges on `audit_events`.

## Proving privileges

CI job `postgres-rls` creates restricted roles, runs Alembic, applies grants, and executes:

- `tests/test_postgres_rls.py`
- `tests/test_postgres_worker_role.py`
- `tests/test_postgres_worker_lifecycle.py`
- `tests/test_postgres_auth_sessions.py`
- `tests/test_postgres_audit_integrity.py`
