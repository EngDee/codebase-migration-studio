# GrantPilot AI — Product capability inventory

Branch: `feature/grantpilot-ai-portal`  
This document tracks what is **working**, **partial**, and **not done** against the Definition of Done.

## Working (evidence-backed)

| Area | Behaviour |
|------|-----------|
| Auth / org membership | Register, login, JWT, org-scoped memberships |
| Startup profile | CRUD basic company fields |
| Document upload/download | Local or S3-backed storage; tenant isolation |
| Document fact extraction (text) | text/plain, pypdf, python-docx; pending → confirm/reject |
| Document facts UI | Upload, extract, confidence, excerpt, confirm/reject |
| Worker DB role + RLS | `grantpilot_app` / `grantpilot_worker`; CI Postgres tests |
| Email outbox | Approve → outbox → dry-run/SMTP; recovery; no portal automation |
| Application state machine | discovered → eligibility → draft → pending_approval → approved → submitted |
| Eligibility (deterministic) | Rule-based assessor with explicit gaps |
| Proposal draft | Uses **confirmed** document facts on deterministic path; mode labeled |
| Proposal section editor | Founder can edit sections and save draft |
| Approval package preview | Opportunity, eligibility, draft, docs, warnings before approve |
| Human submission reference | `submission_reference` / `submitted_at` on external-submit |
| Discovery job accept | `POST /discovery/run` returns `job_id` + durable `ScanRun` |
| Discovery job access | Owner (`triggered_by`) or platform admin only |

## Partial

| Area | Gap |
|------|-----|
| Live discovery | Requires `GRANTPILOT_DISCOVERY_LIVE`; ops validation incomplete |
| Proposal "AI" | Deterministic default; LLM only if configured and still constrained |
| OCR | Feature-flagged; not implemented as a provider |
| Matching | Deterministic scoring; limited criteria |
| Billing | Dry-run stubs |
| Browser E2E | Playwright scaffold + CI job; full journey depends on API seed/verify path |
| Extraction version history | Re-extract replaces pending; confirmed/rejected retained |

## Not done (blockers for full commercial DoD)

1. OCR provider with founder confirmation UX for scans  
2. Live LLM evaluation (cost, citations, non-fabrication under load)  
3. Full browser journey proof including discovery fixture verification without DB side-channel  
4. Scheduled opportunity recheck  
5. Expanded African connectors validated live  
6. Plans/entitlements before real charges  
7. Full admin operational dashboard  

## Safety constraints (must remain)

- No merge to `main` / no CCAK integration from this product track.  
- SMTP dry-run until explicit approval.  
- Automated funder-portal submit forbidden.  
- Billing dry-run until payment verification + entitlements pass.  
- Opportunities are never "verified" solely because a page fetch succeeded.  
- Heuristic quality checker is **not** proof of zero fabrication.  
