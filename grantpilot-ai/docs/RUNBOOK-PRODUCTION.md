# Runbook: production-shaped deploy (isolated from CCAK)

## Non-negotiables

- Separate Postgres, Redis, MinIO, secrets — **never** CCAK credentials or DB.
- Feature branch / dedicated deploy only until owner merges.
- Session and settings secrets: long random values; rotate if ever exposed. Browser auth is **opaque HttpOnly sessions**, not JWT-in-localStorage.
- **Live SMTP for funder email remains disabled** until explicit owner enablement.
- **No automated portal POST/PUT** from workers.
- Billing remains **dry-run** until verification + entitlements are proven.
- Schema changes via **Alembic only** in production (`GRANTPILOT_ENV=production` disables `create_all`).
- Runtime DB roles: `grantpilot_app` (API) and `grantpilot_worker` (outbox) — NOSUPERUSER, NOBYPASSRLS. Preflight must pass before serving.

## Evidence discipline

Do not call the system production-proven because unit tests pass. Track evidence as:
implemented → unit-tested → integration-tested → PostgreSQL-tested → live-network-tested → staging-tested → production-proven.

Fixture discovery is **not** live funding intelligence.

## Stack (Docker Compose reference)

See `grantpilot-ai/docker-compose.yml`:

- API `:8001`
- Postgres `:5433`
- Redis `:6380`
- MinIO `:9000` / console `:9001`
- Mailpit `:8025`
- Celery worker + beat

```bash
cd grantpilot-ai
docker compose up --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.seed
```

## Secrets architecture (no values in git)

| Secret | Role |
|--------|------|
| Session signing / cookie material | Opaque browser sessions |
| `GRANTPILOT_SETTINGS_ENCRYPTION_KEY` | Encrypted system settings (not derived from session secret) |
| Database passwords | Separate for migration owner, `grantpilot_app`, `grantpilot_worker` |
| Stripe / Daraja / Pesapal | Provider keys; dry-run until authorised |
| SMTP | Unset / dry-run for funder path |

Deleting a local `.env` is **not** credential rotation. See `CREDENTIAL_ROTATION_CHECKLIST.md`.

## Funder email outbox (dispatch architecture)

```
API request
  → build final message + digest
  → consume approval token + INSERT email_outbox (same txn)
  → COMMIT
  → Celery send_communication({outbox_id, organisation_id})
       OR deferred if broker down
Celery beat recover_outbox (every ~60s)
  → reclaim stale processing → retryable_failed
  → list pending/retryable → claim → authorise → send
```

1. Build immutable final message + content digest at approval request.
2. On send: consume approval token + insert `email_outbox` in one transaction; **commit**.
3. **After commit**, dispatch Celery with `outbox_id` + `organisation_id` (from DB at enqueue).
4. Worker sets `app.current_org_id` from payload, re-validates against row, claims, verifies token/app/digest, then sends.
5. Mark `delivered` only after provider acceptance (dry-run in CI).
6. Periodic recovery prevents stranded pending rows after API crash / lost dispatch.
7. Residual SMTP duplicate risk remains if provider accepted and DB update failed; do **not** claim exactly-once.

### Worker database access (selected design)

**Option B + narrow worker role:**

- API role (`grantpilot_app`): FORCE RLS + `tenant_isolation` on `organisation_id = app.current_org_id`.
- Optional worker role (`grantpilot_worker`): NOSUPERUSER, NOBYPASSRLS; policy `worker_outbox_dispatch` allows outbox recovery SELECT/UPDATE without arbitrary tenant GUC (migration `20261215_0013`). Application still enforces approval + org match.
- Payload `organisation_id` is treated as a hint; mismatch → permanently_failed.
- Never use superuser for workers. Never disable FORCE RLS.

Ops: create role before/after migration as needed:

```sql
CREATE ROLE grantpilot_worker LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
-- then alembic upgrade head (applies worker policy if role exists)
```

## Operational visibility

`GET /api/v1/admin/ops/status` (platform admin only):

- Outbox counts by status, oldest pending, last delivered
- Last in-process worker activity stamps
- Last discovery scan summary
- Never returns email bodies, credentials, or approval secrets

## Reverse proxy notes

- Terminate TLS at proxy; forward `X-Forwarded-For` for rate limits.
- Expose only: API, frontend; keep Postgres/Redis/MinIO private.
- Webhook routes must be public HTTPS:
  - `/api/v1/billing/webhooks/stripe`
  - `/api/v1/billing/webhooks/daraja`
  - `/api/v1/billing/webhooks/pesapal`

## Env

Copy `backend/.env.example`. Prefer Admin CMS for rotatable provider keys after boot with bootstrap secrets in a secret manager.

Relevant flags:

- `GRANTPILOT_DEMO_MODE` — default false; samples never for external/funder actions
- `GRANTPILOT_DISCOVERY_LIVE` — default false; scheduled discovery uses fixtures
- `GRANTPILOT_OUTBOX_STALE_SECONDS` — default 300
- `GRANTPILOT_OUTBOX_RECOVERY_INTERVAL_SECONDS` — default 60
- SMTP credentials unset / dry-run for funder path
- `GRANTPILOT_BILLING_DRY_RUN` — true until entitlements and provider verification are proven

## Backups

- Nightly Postgres dump of the **grantpilot** database only.
- MinIO/S3 versioning for `grantpilot-docs`.
- Retain audit_events ≥ 1 year if policy requires.
- **Restore drill is NOT VERIFIED** until an actual restore is recorded outside git.

## Rate limits

In-process limits (see `app/middleware/rate_limit.py`). **Not multi-replica safe.** For multi-replica, replace with Redis token bucket before scaling API replicas.

Disable in tests: `GRANTPILOT_RATE_LIMIT=0`.

## SSRF (discovery fetch)

Allowlisted HTTPS only. Transport resolves DNS, rejects private/metadata answers, connects to a validated public IP while presenting the original hostname for TLS SNI/cert verification. Redirects re-validated. A live DNS-rebinding drill has not been performed unless separately evidenced.
