# Slice status — GrantPilot AI

Last reliability sprint: **Reliability and Tenant Safety** (agent gate, outbox durability, email_outbox RLS, SSRF documentation).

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
| SSRF TCP IP pinning | **no** | — | — | — | — | no | no |
| Live SMTP funder send | **disabled** | dry-run | dry-run | — | no | no | no |
| Automated portal POST/PUT | **forbidden** | yes | yes | — | no | no | no |
| Fixture discovery | yes | yes | yes | — | n/a | no | no |
| Live discovery (allowlisted) | partial | mock | — | — | limited | no | no |

**Do not** describe fixture discovery as a live-tested funding intelligence system.

**Do not** declare production readiness solely because automated tests pass.
