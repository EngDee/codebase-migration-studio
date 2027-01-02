# GrantPilot AI

Standalone development workspace for GrantPilot AI. Intentionally isolated from the CCAK website.

## Non-integration rule
- Do not add GrantPilot routes to the CCAK site.
- Do not reuse CCAK credentials or database.
- Do not merge into `main` until the owner explicitly approves.

## Quick start

```bash
# Full stack
docker compose up --build

# Frontend (host)
npm install && npm run dev
```

API: http://localhost:8001/docs  
See [docs/RUNBOOK-LOCAL.md](docs/RUNBOOK-LOCAL.md).

## Layout
- `src/` — React/Vite UI
- `backend/` — FastAPI, Alembic, Celery skeleton
- `docs/` — ADR, security, runbook

## Safety
- Never invent grants, deadlines, or applicant facts.
- Label instrument types (grant / loan / equity / prize).
- Tenant isolation is mandatory; sample seed data is marked `[SAMPLE]`.
