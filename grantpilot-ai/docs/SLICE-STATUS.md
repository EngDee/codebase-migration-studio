# Slice status — GrantPilot AI

Last Stage 1 lock: **S1-05** (discovery → pending SourceEvidence) on SHA `f5de9de17da9b5f8e437213b23e6b6f28bb7da6a` — CI [#766](https://github.com/EngDee/codebase-migration-studio/actions/runs/52084466127) full matrix success.

Prior Stage 1 locks: **S1-04** Phase B (DB immutability) `3010033b` / CI #762; **S1-02/S1-03** `b0241c6f` / CI #742–#743.

| Area | Implemented | Unit | Integration | PostgreSQL | Live network | Staging | Production |
|------|:-----------:|:----:|:-----------:|:----------:|:------------:|:-------:|:----------:|
| Opportunity gate (list/detail/match/app) | yes | yes | yes | — | — | no | no |
| Opportunity gate (agents eligibility/proposal) | yes | yes | yes | — | — | no | no |
| Approval tokens + digest binding | yes | yes | yes | — | — | no | no |
| Transactional email outbox | yes | yes | yes | partial | — | no | no |
| Commit-before-send for funder email | yes | yes | yes | — | — | no | no |
| Outbox auth (no ID-only bypass) | yes | yes | — | — | — | no | no |
| email_outbox RLS | yes | — | — | yes (CI job) | — | no | no |
| SSRF allowlist + DNS re-check | yes | yes | — | — | limited | no | no |
| SSRF TCP IP pinning (connect to validated IP; Host/SNI original) | **yes** | yes (`test_ssrf_ip_pin.py`) | — | — | **no live rebind drill** | no | no |
| Opaque HttpOnly session + CSRF | yes | yes | yes | yes (auth sessions) | — | no | no |
| Live SMTP funder send | **disabled** | dry-run | dry-run | — | no | no | no |
| Automated portal POST/PUT | **forbidden** | yes | yes | — | no | no | no |
| Fixture discovery | yes | yes | yes | — | n/a | no | no |
| **Source evidence append-only (S1-04)** | **yes** | yes | — | **yes** (trigger + revoke) | — | no | no |
| **Discovery → pending SourceEvidence (S1-05)** | **yes** | yes | yes (fixture hunter) | — | — | no | no |
| Live discovery (allowlisted) | partial | mock | — | — | limited | no | no |
| Live ClamAV + quarantine (S1-02/S1-03) | **yes** | yes | yes | yes (scan jobs) | **CI daemon** | no | no |
| Fact/freeze concurrency | yes | — | — | yes (CI) | — | no | no |
| Fact/freeze lock negative-control experiment | instrumentation | — | — | **NOT RUN** | — | no | no |

## Stage 1 acceptance matrix (locked evidence)

| Slice | Requirement | Implementation | CI proof |
|-------|-------------|----------------|----------|
| **S1-02** | Live malware scan; no fake clean | ClamAV LocalSocket `zINSTREAM`; VERSION freshness; fail-closed | `clamav-eicar` EICAR INFECTED + CLEAN |
| **S1-03** | Quarantine lifecycle | `pending_scan` → `available`\|`quarantined`; extract/download gated | backend + e2e |
| **S1-04** | Immutable source evidence | Append-only table; service never UPDATEs; trigger + REVOKE | postgres-rls head `20261227_0029` |
| **S1-05** | Retrieval records evidence; not verification | Hunter/ingest → `record_retrieval_if_changed`; decision=`pending` | backend discovery + source_evidence unit |

**Do not** describe fixture discovery as a live-tested funding intelligence system.

**Do not** declare production readiness solely because automated tests pass.

**Do not** treat unit-tested SSRF IP pinning as a completed live DNS-rebinding exercise.

**Do not** treat HTTP 200 or successful parse as opportunity verification (S1-05 invariant).
