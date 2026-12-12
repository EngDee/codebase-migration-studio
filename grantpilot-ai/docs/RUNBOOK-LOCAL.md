# GrantPilot — local runbook

Isolated stack. Does **not** touch CCAK infrastructure.

## Quick start (Docker)

```bash
cd grantpilot-ai
docker compose up --build
```

| Service | URL |
|---------|-----|
| API | http://localhost:8001/docs |
| Mailpit UI | http://localhost:8025 |
| MinIO console | http://localhost:9001 (grantpilot / grantpilotsecret) |
| Postgres | localhost:5433 |
| Redis | localhost:6380 |

Compose API uses **S3 backend** against MinIO (`GRANTPILOT_STORAGE_BACKEND=s3`).

### Demo login (sample only)

- Email: `demo@grantpilot.local`
- Password: `demo-password-change-me`

Sample opportunities are prefixed `[SAMPLE]` (`verification_status=sample`).

## Storage backends

| Mode | Env |
|------|-----|
| Local FS (default, tests) | `GRANTPILOT_STORAGE_BACKEND=local` + `GRANTPILOT_STORAGE_ROOT` |
| MinIO / S3 | `GRANTPILOT_STORAGE_BACKEND=s3` + endpoint, keys, bucket |

Keys are always `{organisation_id}/{doc_id}_{filename}`. Cross-tenant keys are rejected.

## Migrations

```bash
cd backend
export GRANTPILOT_DATABASE_URL=postgresql+asyncpg://grantpilot:grantpilot@localhost:5433/grantpilot
alembic upgrade head
python -m app.seed
```

## RLS

Postgres RLS uses `app.current_org_id` set via `CurrentContext` (`set_config(..., true)`). App-layer filters remain mandatory.

## Tests

```bash
cd backend
pip install -r requirements.txt
pytest -q
```

Uses in-memory SQLite + local storage backend.

## Security

- Change `GRANTPILOT_JWT_SECRET` before any shared environment.
- Never point compose at the CCAK database.
- Rotate any credentials from a previously tracked `.env`.
