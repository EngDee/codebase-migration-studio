# GrantPilot AI — Product capability inventory

Branch: `feature/grantpilot-ai-portal`  
Baseline after worker lifecycle: `1380818`  
This document tracks what is **working**, **partial**, and **not done** against the Definition of Done.

## Working (evidence-backed)

| Area | Behaviour |
|------|-----------|
| Auth / org membership | Register, login, JWT, org-scoped memberships |
| Startup profile | CRUD basic company fields |
| Document upload/download | Local or S3-backed storage; tenant isolation |
| Worker DB role + RLS | `grantpilot_app` / `grantpilot_worker`; CI Postgres tests |
| Email outbox | Approve → outbox → dry-run/SMTP; recovery; no portal automation |
| Application state machine | discovered → eligibility → draft → pending_approval → approved → submitted |
| Eligibility (deterministic) | Rule-based assessor with explicit gaps; not keyword-as-confirmed |
| Proposal draft (template) | Gap-honest structured sections; quality gate blocks fabrication flags |
| Opportunity verification API | Admin verify/reject; gates block unverified external actions |
| Discovery fixtures | Local fixtures + allowlist; record_type discrimination |
| Grants.gov Search2 parser | Structured JSON; only `posted` → `open_call`; US geography explicit |
| AfDB parser | Project portfolio classification (not open call) |
| Discovery job accept (new) | `POST /discovery/run` returns `job_id` + durable `ScanRun` |
| Human submission reference (new) | `submission_reference` / `submitted_at` on external-submit |

## Partial

| Area | Gap |
|------|-----|
| Live discovery | Requires `GRANTPILOT_DISCOVERY_LIVE`; network adapters exist but ops validation incomplete |
| Proposal "AI" | Deterministic template engine — **not** an LLM-backed model service |
| Document OCR / fact extraction | Upload only; no page-level extracted facts or founder confirmation |
| Matching | Deterministic scoring; explainable but limited criteria coverage |
| Billing | Providers + idempotency stubs; dry-run; no full entitlement lifecycle |
| Admin ops dashboard | APIs for scans/settings; no full operational UI for all queues/costs |
| Frontend journey | Portal pages exist; browser E2E against full DoD path not fully proven in CI |

## Not done (blockers for Definition of Done)

1. **P0** — Real LLM model service with citation-linked generation and non-fabrication guarantees.  
2. **P0** — Document OCR + structured facts with confidence + founder confirmation.  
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

## Architecture notes (recent)

- **Worker engine Option B**: dispose distinct worker async engine after each Celery `asyncio.run`.  
- **Discovery jobs**: API persists `ScanRun(status=accepted)` then dispatches Celery (or test inline after commit).  
- **Trust boundary**: `grantpilot_worker` may scan outbox across tenants; delivery authz remains in application code.
