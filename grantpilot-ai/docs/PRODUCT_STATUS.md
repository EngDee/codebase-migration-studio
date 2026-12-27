# GrantPilot AI — Product capability inventory

Branch: `feature/grantpilot-ai-portal`  
Baseline reference: Stage 1 **S1-04** Phase B accepted on SHA `3010033b` (CI #762); **S1-05** wires discovery retrieval → pending SourceEvidence.  
This document tracks what is **working**, **partial**, and **not done** against the Definition of Done.

## Working (evidence-backed)

| Area | Behaviour |
|------|-----------|
| Auth / org membership | Register, login, logout; **opaque HttpOnly session cookies**; CSRF synchronizer tokens; Origin checks; org switch; server-side session revoke/idle/absolute expiry |
| Startup profile | CRUD basic company fields |
| Document upload/download | Local or S3-backed storage; tenant isolation; download uses authenticated session (not Bearer localStorage) |
| Document fact extraction (text) | text/plain, pypdf, python-docx; pending → confirm/reject |
| Document facts UI | Upload, extract, confidence, excerpt, confirm/reject |
| **Upload quarantine (S1-03)** | `pending_scan` → `available` \| `quarantined`; production always starts pending; extract/download/associate/freeze require bound clean result; `scan_content_hash` binds identity; test-only `test-apply-scan` under `GRANTPILOT_ENV=test` |
| **Malware scanning (S1-02)** | Live ClamAV via LocalSocket `zINSTREAM`; VERSION freshness gate; durable `document_scan_jobs`; fail-closed unavailable adapter; CI `clamav-eicar` job proves EICAR INFECTED + clean CLEAN |
| **Immutable source evidence (S1-04/S1-05)** | Append-only `source_evidence` (version_number + supersedes_id); DB trigger + privilege revoke; verification API appends decision versions; **discovery/fixture retrieval records pending evidence** without marking verified; identical rescan is idempotent on content hash |
| Worker DB role + RLS | `grantpilot_app` / `grantpilot_worker`; CI Postgres tests including scan-job grants |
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
| Browser E2E | Playwright CI green; full discovery→verify journey without seed |
| Extraction version history | Re-extract replaces pending; confirmed/rejected retained |
| Production scanner ops | ClamAV CI-proven; production deploy still needs socket/DB age config + monitoring |
| OpportunityVersion entity | Not yet a separate immutable opportunity snapshot table |

## Not done (blockers for full commercial DoD)

1. OCR provider with founder confirmation UX for scans  
2. Live LLM evaluation (cost, citations, non-fabrication under load)  
3. Scheduled opportunity recheck  
4. Expanded African connectors validated live  
5. Plans/entitlements before real charges  
6. Full admin operational dashboard  
7. Operational credential rotation evidence (owner action)  
8. Backup restore drill evidence  

## Safety constraints (must remain)

- No merge to `main` / no CCAK integration from this product track.  
- SMTP dry-run until explicit approval.  
- Automated funder-portal submit forbidden.  
- Billing dry-run until payment verification + entitlements pass.  
- Opportunities are never "verified" solely because a page fetch succeeded.  
- Heuristic quality checker is **not** proof of zero fabrication.  
- Browser auth is **not** JWT-in-localStorage; historical JWT design docs are superseded.  
- **"Scanner disabled" is not "clean"** in production (S1-03 invariant).  
