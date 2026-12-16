# GrantPilot AI — Product capability inventory

Branch: `feature/grantpilot-ai-portal`  
Milestone HEAD after document facts + model service: see latest commit on branch  
Prior baseline (worker lifecycle): `1380818`

This document tracks what is **working**, **partial**, and **not done** against the Definition of Done.

## Working (evidence-backed)

| Area | Behaviour |
|------|-----------|
| Auth / org membership | Register, login, JWT, org-scoped memberships |
| Startup profile | CRUD basic company fields |
| Document upload/download | Local or S3-backed storage; tenant isolation |
| Document fact extraction (text) | `POST /documents/{id}/extract`; page_ref + confidence; founder confirm/reject |
| Worker DB role + RLS | `grantpilot_app` / `grantpilot_worker`; CI Postgres tests |
| Email outbox | Approve → outbox → dry-run/SMTP; recovery; no portal automation |
| Application state machine | discovered → eligibility → draft → pending_approval → approved → submitted |
| Eligibility (deterministic) | Rule-based assessor with explicit gaps; not keyword-as-confirmed |
| Proposal via model service | Default **deterministic** gap-honest sections; mode labeled; optional LLM when configured |
| Opportunity verification API | Admin verify/reject; gates block unverified external actions |
| Discovery fixtures | Local fixtures + allowlist; record_type discrimination |
| Grants.gov Search2 parser | Structured JSON; only `posted` → `open_call`; US geography explicit |
| AfDB parser | Project portfolio classification (not open call) |
| Discovery job accept | `POST /discovery/run` returns `job_id` + durable `ScanRun` |
| Human submission reference | `submission_reference` / `submitted_at` on external-submit |

## Partial

| Area | Gap |
|------|-----|
| Live discovery | Requires `GRANTPILOT_DISCOVERY_LIVE`; network adapters exist but ops validation incomplete |
| LLM proposal path | Service boundary + HTTP client exist; needs live key, cost controls, and quality eval before calling production-ready |
| Document OCR | Text layer only; scanned images/PDFs without text layer yield no facts (no silent invention) |
| Matching | Deterministic scoring; explainable but limited criteria coverage |
| Billing | Providers + idempotency stubs; dry-run; no full entitlement lifecycle |
| Admin ops dashboard | APIs for scans/settings; no full operational UI for all queues/costs |
| Frontend journey | Portal pages exist; browser E2E against full DoD path not fully proven in CI |

## Not done (blockers for Definition of Done)

1. **P0** — Live LLM evaluation with citation-linked generation under real keys + cost accounting.  
2. **P0** — OCR provider for scanned evidence (with confidence + founder confirmation).  
3. **P0** — Browser E2E of full founder journey on CI.  
4. **P1** — Scheduled recheck + change detection for opportunities.  
5. **P1** — Expanded African source connectors validated against live official pages.  
6. **P1** — Plans/entitlements/payment verification before enabling real charges.  
7. **P2** — Full admin operational dashboard (AI cost, worker health, security events).

## Safety constraints (must remain)

- No merge to `main` / no CCAK integration from this product track.  
- SMTP dry-run until explicit approval.  
- Automated funder-portal submit forbidden.  
- Billing dry-run until payment verification + entitlements pass.  
- Opportunities are never "verified" solely because a page fetch succeeded.  
- Deterministic templates are never labeled as LLM-generated proposals.

## Architecture notes (recent)

- **Worker engine Option B**: dispose distinct worker async engine after each Celery `asyncio.run`.  
- **Discovery jobs**: API persists `ScanRun(status=accepted)` then dispatches Celery (or test inline after commit).  
- **Trust boundary**: `grantpilot_worker` may scan outbox across tenants; delivery authz remains in application code.  
- **Model service**: `app/services/model_service.py` — single entry for proposal generation; fail closed to deterministic.  
- **Document facts**: `document_facts` table + RLS; extraction does not invent missing registration/financial/partnership data.
