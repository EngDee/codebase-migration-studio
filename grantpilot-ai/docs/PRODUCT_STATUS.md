# GrantPilot AI — Product capability inventory

Branch: `feature/grantpilot-ai-portal`  
Baseline: Stage 1 **S1-02…S1-05** accepted on SHA `f5de9de17da9b5f8e437213b23e6b6f28bb7da6a` (CI [#766](https://github.com/EngDee/codebase-migration-studio/actions/runs/52084466127) full matrix).  
This document tracks what is **working**, **partial**, and **not done** against the Definition of Done.

## Working (evidence-backed)

| Area | Behaviour |
|------|-----------|
| Auth / org membership | Register, login, logout; **opaque HttpOnly session cookies**; CSRF; Origin checks; org switch; server-side session revoke/idle/absolute expiry |
| Startup profile | CRUD basic company fields |
| Document upload/download | Local or S3-backed storage; tenant isolation; authenticated session download |
| Document fact extraction (text) | text/plain, pypdf, python-docx; pending → confirm/reject |
| **Upload quarantine (S1-03)** | `pending_scan` → `available` \| `quarantined`; production always starts pending; extract/download/associate/freeze require bound clean result |
| **Malware scanning (S1-02)** | Live ClamAV LocalSocket `zINSTREAM`; VERSION freshness; durable scan jobs; fail-closed; CI proves EICAR INFECTED + clean CLEAN |
| **Immutable source evidence (S1-04)** | Append-only `source_evidence`; DB trigger + privilege revoke; verification API appends decision versions |
| **Discovery retrieval evidence (S1-05)** | Hunter/fixture ingest call `record_retrieval_if_changed`; decision always `pending`; identical content hash is idempotent; never auto-verifies |
| Worker DB role + RLS | `grantpilot_app` / `grantpilot_worker`; CI Postgres including scan-job + source_evidence grants |
| Email outbox | Approve → outbox → dry-run/SMTP; recovery; no portal automation |
| Application state machine | discovered → eligibility → draft → pending_approval → approved → submitted |
| Eligibility / proposal / approval | Deterministic paths; confirmed facts; human-led external submit only |
| Immutable application versions | Freeze + package hash + object integrity |
| Discovery job accept | `POST /discovery/run` → durable `ScanRun` |

## Partial

| Area | Gap |
|------|-----|
| Live discovery | Requires `GRANTPILOT_DISCOVERY_LIVE`; ops validation incomplete |
| Proposal "AI" | Deterministic default; LLM only if configured |
| OCR | Feature-flagged; not implemented as a provider |
| Matching | Deterministic scoring; limited criteria |
| Billing | Dry-run stubs; no entitlements |
| Production scanner ops | ClamAV CI-proven; production needs socket + CVD monitoring |
| OpportunityVersion entity | Not a separate immutable opportunity snapshot table |

## Not done (blockers for full commercial DoD)

1. OCR provider with founder confirmation UX  
2. Live LLM evaluation under load  
3. Scheduled opportunity recheck  
4. Expanded African connectors validated live  
5. Plans/entitlements before real charges  
6. Full admin operational dashboard  
7. Operational credential rotation evidence (owner)  
8. Backup restore drill evidence  

## Safety constraints (must remain)

- No merge to `main` / no CCAK integration from this product track.  
- SMTP dry-run until explicit approval.  
- Automated funder-portal submit forbidden.  
- Billing dry-run until payment verification + entitlements pass.  
- Opportunities are never "verified" solely because a page fetch or parse succeeded.  
- Heuristic quality checker is **not** proof of zero fabrication.  
- **"Scanner disabled" is not "clean"** in production (S1-03).  
- Source evidence corrections are **new versions only** (S1-04/S1-05).  
