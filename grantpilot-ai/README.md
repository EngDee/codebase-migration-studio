# GrantPilot AI

Standalone development workspace for GrantPilot AI. This project is intentionally isolated from the CCAK website application.

## Non-integration rule
- Do not add GrantPilot routes to the CCAK site's route tree.
- Do not add GrantPilot links to the CCAK navigation.
- Do not modify the existing site's authentication, database schema, or deployment configuration.
- Do not merge this work into `main` until the owner explicitly approves integration.
- Do not reuse CCAK credentials. GrantPilot uses its own backend and database.

## Layout
- `src/` — React/Vite frontend preview
- `backend/` — FastAPI multi-tenant API (Issue #2)
- `docs/` — ADR and security remediation notes

## Frontend
```bash
npm install
npm run dev
```

## Backend
See [backend/README.md](backend/README.md).

```bash
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload --port 8001
```

## Safety and trust requirements
- Never invent grants, deadlines, eligibility rules, or applicant facts.
- Clearly distinguish grants from loans, equity investments, prizes, and competitions.
- Keep each startup's data isolated from every other startup.
- Require explicit founder approval before any external application is submitted.
- Never bypass CAPTCHA, MFA, portal access controls, or website terms.
- Keep secrets out of source control and browser code.
