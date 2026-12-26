# Slice status — GrantPilot AI

Last reliability sprint: **Reliability and Tenant Safety** (agent gate, outbox durability, email_outbox RLS, SSRF documentation).

Stage 1 docs reconciliation updated SSRF IP-pinning status to match `app/discovery/http_fetch.py`.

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
| Live discovery (allowlisted) | partial | mock | — | — | limited | no | no |
| Fact/freeze concurrency | yes | — | — | yes (CI) | — | no | no |
| Fact/freeze lock negative-control experiment | instrumentation | — | — | **NOT RUN** | — | no | no |

**Do not** describe fixture discovery as a live-tested funding intelligence system.

**Do not** declare production readiness solely because automated tests pass.

**Do not** treat unit-tested SSRF IP pinning as a completed live DNS-rebinding exercise.
