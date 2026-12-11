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

## Tests

```bash
pytest -q
```

Tenant isolation tests register two organisations and assert each only reads its own profile.

## API (auth required unless noted)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/register` | Create org + founder user |
| POST | `/api/v1/auth/login` | JWT for membership |
| GET/PUT | `/api/v1/profile` | Startup profile for **caller's org only** |
| GET | `/api/v1/opportunities` | Opportunity catalog (gated) |
| GET | `/health` | Liveness |
