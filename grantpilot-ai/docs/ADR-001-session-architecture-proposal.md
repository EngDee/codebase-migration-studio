# ADR-001 revision proposal — Browser session architecture (HISTORICAL)

**Status:** **HISTORICAL / SUPERSEDED** — opaque HttpOnly sessions were implemented on `feature/grantpilot-ai-portal`.  
**Authoritative current architecture:** `docs/ADR-001-architecture.md`  
**Implementation:** `app/services/sessions.py`, `app/api/auth.py`, migration `20261216_0016_auth_sessions.py`, Playwright session tests  
**Do not treat this document as the live browser auth model.**

---

## 1. Original proposal context (preserved)

This file proposed replacing browser JWT-in-localStorage with opaque server-managed sessions. That change landed. The sections below remain as design history; wording that describes JWT as "current" is no longer accurate.

## 2. Current implementation (summary)

- Opaque session identifier in an HttpOnly cookie (credentials: include).
- Server `auth_sessions` table stores hashed session secret, user, organisation, idle/absolute expiry, revoke.
- CSRF synchronizer token; Origin allowlist on unsafe methods.
- Logout and privilege changes revoke server-side.
- Browser does not store a JWT access token in localStorage for the product path.
- Postgres tenant GUC is derived from the authenticated session organisation.

## 3. Historical comparison tables

The original JWT vs session comparison and migration checklist are retained only for audit trail. Prefer `ADR-001-architecture.md` and `ARCHITECTURE-MAP.md` for operators.

## 4. What this historical note does not authorize

- Merging PR #4 or modifying `main`
- CCAK integration, live SMTP, live billing, automated external submission
- Dual competing browser auth systems
