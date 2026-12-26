# Phase 2 — Global Funding Intelligence

## Operational

### Allowlisted live HTTP
- `GRANTPILOT_DISCOVERY_LIVE=true` enables live mode
- Fetches only hosts in `app/discovery/allowlist.json` (or Admin CMS allowlist)
- User-Agent identified; timeouts; no CAPTCHA/MFA bypass
- Endpoint: `POST /api/v1/discovery/run-live` (platform admin)

### Multi-region adapter network
Regions: `africa`, `americas`, `europe`, `asia`, `global`  
Catalog: `GET /api/v1/discovery/sources`  
Official portals include Grants.gov, EC Funding & Tenders, AfDB, World Bank, UNDP, ADB, USAID, GOV.UK, GIZ, IFC, UNIDO, Innovation Canada.

### Scan metrics
Table `scan_runs` — sources ok/failed, created/updated/skipped  
`GET /api/v1/discovery/scans` (platform admin)

### Human verification queue
- Candidates land as `verification_status=unverified` (or `sample` for fixtures)
- **Parse success does not set verified**
- `GET /api/v1/admin/verification/queue`
- `POST /api/v1/admin/verification/queue/{id}` with `{ "decision": "verified"|"rejected" }`
- Admin UI: Verification queue + Run live scan

### Extraction rules
- Prefer structured `data-*` / h1 fixture markup
- Else funding-related same-host links (title + URL only)
- Never invent amounts, deadlines, or eligibility

## Fixture mode (CI default)
`POST /api/v1/discovery/run` — local fixtures only, no network.
