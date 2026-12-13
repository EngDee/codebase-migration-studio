# Runbook: production-shaped deploy (isolated from CCAK)

## Non-negotiables

- Separate Postgres, Redis, MinIO, secrets — **never** CCAK credentials or DB.
- Feature branch / dedicated deploy only until owner merges.
- `GRANTPILOT_JWT_SECRET` long random; rotate if ever exposed.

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
# migrations
docker compose exec api alembic upgrade head
docker compose exec api python -m app.seed
```

## Reverse proxy notes

- Terminate TLS at proxy; forward `X-Forwarded-For` for rate limits.
- Expose only: API, frontend; keep Postgres/Redis/MinIO private.
- Webhook routes must be public HTTPS:
  - `/api/v1/billing/webhooks/stripe`
  - `/api/v1/billing/webhooks/daraja`
  - `/api/v1/billing/webhooks/pesapal`

## Env

Copy `backend/.env.example`. Prefer Admin CMS for rotatable provider keys after boot with a bootstrap JWT secret.

## Backups

- Nightly Postgres dump of the **grantpilot** database only.
- MinIO/S3 versioning for `grantpilot-docs`.
- Retain audit_events ≥ 1 year if policy requires.

## Rate limits

In-process limits (see `app/middleware/rate_limit.py`). For multi-replica, replace with Redis token bucket.

Disable in tests: `GRANTPILOT_RATE_LIMIT=0`.
