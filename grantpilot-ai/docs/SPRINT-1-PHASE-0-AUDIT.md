# Sprint 1 Phase 0 audit — HISTORICAL

**Status:** **SUPERSEDED for authentication.**  
**Do not use this document as the current browser auth model.**

Opaque HttpOnly sessions, CSRF, and `auth_sessions` are implemented. See:

- `docs/ADR-001-architecture.md`
- `docs/ARCHITECTURE-MAP.md`
- `docs/ADR-001-session-architecture-proposal.md` (historical proposal)

The remainder of this file is retained as an audit snapshot of an earlier JWT-era codebase and is intentionally not rewritten line-by-line. Statements that claim there is no session table or that Bearer JWT is the live browser path are **obsolete**.

---

## Original audit body (frozen historical text)

Operators should prefer live code under `grantpilot-ai/backend/app/api/auth.py` and `app/services/sessions.py` over the narrative below.

This Phase 0 audit originally documented JWT bearer tokens in localStorage, absence of a session table, and related Sprint 1 findings. Those auth findings were addressed on `feature/grantpilot-ai-portal`. Residual operational risks (credential rotation, malware scanning, backup restore, dry-run billing/SMTP) remain tracked in `docs/RISKS-OUTSTANDING.md`.
