# GrantPilot AI — Product capability inventory

Branch: `feature/grantpilot-ai-portal`  
Baseline reference (docs reconciliation): Stage 1 S1-04/S1-06  
This document tracks what is **working**, **partial**, and **not done** against the Definition of Done.

## Working (evidence-backed)

| Area | Behaviour |
|------|-----------|
| Auth / org membership | Register, login, logout; **opaque HttpOnly session cookies**; CSRF synchronizer tokens; Origin checks; org switch; server-side session revoke/idle/absolute expiry |
| Startup profile | CRUD basic company fields |
| Document upload/download | Local or S3-backed storage; tenant isolation; download uses authenticated session (not Bearer localStorage) |
| Document fact extraction (text) | text/plain, pypdf, python-docx; pending → confirm/reject |
| Document facts UI | Upload, extract, confidence, excerpt, confirm/reject |
| Worker DB role + RLS | `grantpilot_app` / `grantpilot_worker`; CI Postgres tests |
| Email outbox | Approve → outbox → dry-run/SMTP; recovery; no portal automation |
| Application state machine | discovered → eligibility → draft → pending_approval → approved → submitted |
| Eligibility (deterministic) | Rule-based assessor with explicit gaps |
| Proposal draft | Uses **confirmed** document facts on deterministic path; mode labeled |
| Proposal section editor | Founder can edit sections and save draft |
| Approval package preview | Opportunity, eligibility, draft, docs, warnings before approve |
| Immutable versions | Freeze + package hash + object integrity routes; human-led external submit only |
| Discovery job accept | `POST /discovery/run` returns `job_id` + durable `ScanRun` |
| Discovery job access | Owner (`triggered_by`) or platform admin only |

## Partial

| Area | Gap |
|------|-----|
| Live discovery | Requires `GRANTPILOT_DISCOVERY_LIVE`; ops validation incomplete |
| Proposal "AI" | Deterministic default; LLM only if configured and still constrained |
| OCR | Feature-flagged; not implemented as a provider |
| Matching | Deterministic scoring; limited criteria |
| Billing | Dry-run stubs; no entitlements |
| Browser E2E | Playwright CI green; full discovery→verify journey still uses or is replacing the `/dev/seed-e2e-opportunity` shortcut |
| Extraction version history | Re-extract replaces pending; confirmed/rejected retained |
| Malware scanning | Not integrated; quarantine foundation may land fail-closed without a vendor |

## Not done (blockers for full commercial DoD)

1. OCR provider with founder confirmation UX for scans  
2. Live LLM evaluation (cost, citations, non-fabrication under load)  
3. Full browser journey proof including discovery fixture verification without seed shortcut  
4. Scheduled opportunity recheck  
5. Expanded African connectors validated live  
6. Plans/entitlements before real charges  
7. Full admin operational dashboard  
8. Operational credential rotation evidence (owner action)  
9. Backup restore drill evidence  

## Safety constraints (must remain)

- No merge to `main` / no CCAK integration from this product track.  
- SMTP dry-run until explicit approval.  
- Automated funder-portal submit forbidden.  
- Billing dry-run until payment verification + entitlements pass.  
- Opportunities are never "verified" solely because a page fetch succeeded.  
- Heuristic quality checker is **not** proof of zero fabrication.  
- Browser auth is **not** JWT-in-localStorage; historical JWT design docs are superseded.  
