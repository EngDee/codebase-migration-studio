# Sprint 1 — Phase 0 repository audit

**Branch:** `feature/grantpilot-ai-portal`  
**Baseline SHA:** `ac126a324233b941cbce61836595934b611eeb75`  
**PR #4:** open, draft, unmerged  
**Scope:** `grantpilot-ai/` only  
**Date:** 2026-12-17

This audit verifies claims in ADR-001, ARCHITECTURE-MAP, ARCHITECTURE-OUTBOX, and SECURITY-REMEDIATION against the implementation. No authentication model was changed in this phase.

---

## 1. Baseline verification

| Item | Status |
|------|--------|
| Branch HEAD | `ac126a324233b941cbce61836595934b611eeb75` |
| PR #4 | open, draft, not merged into `main` |
| Boundary | All product code under `grantpilot-ai/` |
| CCAK | Not integrated |
| SMTP / billing | Dry-run defaults (`GRANTPILOT_SMTP_DRY_RUN=True`, `GRANTPILOT_BILLING_DRY_RUN=True`) |
| LLM | Disabled by default |
| External submit | Human-led; no automated portal submission |

---

## 2. Existing authentication architecture (as implemented)

### 2.1 Browser → API

1. Frontend (`grantpilot-ai/src/api.ts`) stores the access token in **`localStorage`** under key `grantpilot_token`.
2. Every authenticated `fetch` sets `Authorization: Bearer <token>`.
3. Register/login return JSON `TokenResponse` with `access_token`, `organisation_id`, `user_id`.
4. There is **no logout API**. Client only calls `clearToken()` (removes localStorage).
5. There is **no refresh token**, **no session table**, and **no server-side revocation** of issued JWTs.

### 2.2 Backend token lifecycle

| Component | Location | Behaviour |
|-----------|----------|-----------|
| Issue | `app/security.py` `create_access_token` | HS256 JWT; claims `sub` (user_id), `org` (organisation_id), `exp` |
| Expiry | `ACCESS_TOKEN_EXPIRE_MINUTES` default **1440** (24h) | Stateless |
| Validate | `get_current_context` | HTTPBearer; decode JWT; load User; require Membership for `org` |
| Tenant GUC | `app/deps.py` | Sets Postgres tenant GUC from JWT `org` after auth |
| Password | bcrypt via passlib | Register/login |

### 2.3 Auth endpoints

| Route | Auth | Notes |
|-------|------|-------|
| `POST /api/v1/auth/register` | Public | Creates org + user + founder membership; returns JWT |
| `POST /api/v1/auth/login` | Public | First membership wins; returns JWT |
| Logout / refresh / me / csrf | **Absent** | |

### 2.4 Protected route pattern

Most tenant routes depend on `CurrentContext` (`deps.get_current_context`), which:

1. Requires Bearer JWT
2. Resolves user + membership
3. Sets RLS tenant GUC

Admin routes additionally call `require_platform_admin` (`is_platform_admin` flag or bootstrap email list).

Organisation identity for data access is taken from the **token claim `org`**, not from a client-supplied organisation ID in the path for most handlers (handlers filter by `ctx["organisation_id"]`). Client cannot freely switch org without a token that embeds that org.

---

## 3. Confirmed security controls that work

| Control | Evidence |
|---------|----------|
| Password hashing | bcrypt |
| JWT signature + expiry checks | `test_auth_and_uploads.py` (expired/tampered → 401) |
| Membership required for token org | `get_current_context` |
| Platform admin separated from founder | `require_platform_admin` + tests |
| Tenant isolation tests | `test_tenant_isolation.py` and related suites |
| Evidence integrity / section-scoped quality | Prior security sprint; tests present |
| Production fail-closed for weak JWT, encryption key, worker DSN | `Settings.fail_closed_in_production` |
| Dev/seed endpoints fail-closed | `dev_endpoints_enabled()`; router conditional |
| Worker role model documented + partial CI | ARCHITECTURE-OUTBOX; postgres-rls job |
| Rate limits on login/register | `RateLimitMiddleware` (in-process) |
| CORS allowlist (not `*`) with credentials | Explicit localhost origins in settings |
| SMTP/billing dry-run defaults | Settings |
| Audit events on register/login and some admin actions | `write_audit` |

---

## 4. Confirmed weaknesses and gaps

### Critical / high

1. **XSS → session theft via localStorage JWT**  
   Any script on the app origin can read `grantpilot_token`. Documented residual risk from prior review; not mitigated.

2. **No server-side session revocation**  
   Logout is client-only. Stolen or discarded tokens remain valid until `exp` (up to 24h).

3. **No CSRF defence**  
   Acceptable for pure Bearer header auth today; **mandatory** if cookies become the browser credential.

4. **No security response headers**  
   No CSP, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors`, or HSTS middleware observed in `main.py`.

5. **Membership has no active/revoked flag**  
   `Membership` model is only `user_id`, `organisation_id`, `role`. Revocation requires row delete; no soft-revoke, no inactive user flag on `User`.

6. **Login selects first membership only**  
   Multi-org users cannot choose organisation; token always embeds arbitrary first membership.

### Medium

7. **Long-lived access token (24h)** with no rotation.  
8. **Download URLs** (`api.downloadUrl`) do not attach Bearer token — residual R14.  
9. **In-process rate limiter** not multi-replica safe (R13).  
10. **Docker Compose** still convenient for shared DB URLs in local/dev; production worker DSN fail-closed exists in Settings but local topology must not be mistaken for production.  
11. **No TrustedHost middleware**.  
12. **ARCHITECTURE-MAP** still says “Postgres RLS CI job (next)” while a postgres-rls CI job exists — doc drift.

### Incomplete relative to Sprint 1 acceptance

| S1 theme | Current state |
|----------|---------------|
| HttpOnly session cookie | Not implemented |
| CSRF + Origin allowlist enforcement | Not implemented |
| Logout invalidates server credential | Not implemented |
| Session idle/absolute timeouts | JWT `exp` only |
| Soft membership / account suspension | Not modelled |
| Security headers verified in HTTP responses | Not implemented |
| Playwright asserts no token in storage | Not present (E2E uses localStorage token flow) |

---

## 5. Database / worker (summary)

- Documented roles: `grantpilot_app`, `grantpilot_worker` (NOSUPERUSER, NOBYPASSRLS).  
- Production requires `GRANTPILOT_WORKER_DATABASE_URL`.  
- Worker privileges intended narrow (outbox + limited reads).  
- App startup `create_all` disabled when `GRANTPILOT_ENV=production`.  
- No `sessions` (or equivalent) table in `models.py`.

---

## 6. Frontend surface area affected by any auth change

| File | Role |
|------|------|
| `src/api.ts` | Token get/set/clear; all API calls |
| `src/App.tsx` | Login/register UI; `hasToken` guards |
| `src/ApplicationPipeline.tsx` | Authenticated workflow |
| `src/AdminPanel.tsx` | Admin calls |
| `src/DocumentsPanel.tsx` / `MatchesPanel.tsx` | Authenticated data |
| `e2e/*` | Playwright journeys assume Bearer + localStorage |

Backend callers of `HTTPBearer` / `CurrentContext` / register-login tests all assume JWT body responses.

---

## 7. Tests that exist and can be extended

| Suite | Relevant coverage |
|-------|-------------------|
| `test_auth_and_uploads.py` | Expired/tampered JWT |
| `test_tenant_isolation.py` | Cross-tenant API isolation |
| `test_admin_settings.py` | Platform admin gate |
| `test_dev_endpoints_security.py` | Env fail-closed |
| postgres-rls CI job | Role/RLS behaviour |
| Playwright e2e | Founder journey (token-based) |

Missing today: logout, CSRF, Origin, cookie absence in storage, membership revocation, production cookie flags.

---

## 8. Architectural inconsistency (docs vs code)

| Document claim | Code |
|----------------|------|
| ADR-001: JWT bearer | Matches |
| ARCHITECTURE-MAP: HTTP/JWT | Matches |
| Preferred Sprint 1 target: HttpOnly opaque session | **Not implemented** — requires ADR change |
| ARCHITECTURE-OUTBOX worker model | Largely implemented; verify continuously under restricted roles |
| SECURITY-REMEDIATION localStorage residual | Still accurate |

---

## 9. Proposed next step (Gate 1)

Do **not** implement dual auth systems.  
See **`docs/ADR-001-session-architecture-proposal.md`** for comparison of retaining JWT vs moving to opaque HttpOnly sessions, migration impact, and a single recommended browser model.

**Gate 1:** Project owner approval of the session architecture is required before any irreversible authentication migration.
