# GrantPilot AI — Backend

Isolated FastAPI service. **Not** connected to the CCAK website or CCAK Supabase.

## Setup

```bash
cd grantpilot-ai/backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with FRESH secrets only
uvicorn app.main:app --reload --port 8001
```

API docs: http://localhost:8001/docs

## Postgres (optional)

```bash
createdb grantpilot
psql grantpilot < migrations/001_initial.sql
# set GRANTPILOT_DATABASE_URL=postgresql+asyncpg://...
```

SQLite is used automatically in tests via in-memory URL.

## Tests

```bash
pytest -q
```

Covers register/login, profile tenant isolation, saved opportunities, and document access checks.

## API surface

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/register` | Create org + founder |
| POST | `/api/v1/auth/login` | JWT |
| GET/PUT | `/api/v1/profile` | Org-scoped startup profile |
| GET | `/api/v1/opportunities` | Catalog (auth gated) |
| GET/POST/DELETE | `/api/v1/saved-opportunities` | Per-org pipeline |
| GET/POST | `/api/v1/documents` | List / upload |
| GET | `/api/v1/documents/{id}/download` | Tenant-checked download |
| GET | `/health` | Liveness |

Uploads are validated (type + 10MB) and stored under `GRANTPILOT_STORAGE_ROOT/{organisation_id}/`.
