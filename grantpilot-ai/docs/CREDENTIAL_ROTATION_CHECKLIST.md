# Credential rotation checklist (Stage 2A)

Deleting a local `.env` file is **not** evidence of credential rotation.

## Scope

Rotate and invalidate every secret that may have been exposed in developer machines, CI logs, chat history, or prior commits:

1. `GRANTPILOT_JWT_SECRET` / session signing material
2. `GRANTPILOT_SETTINGS_ENCRYPTION_KEY`
3. Database passwords for migration, API, and worker roles (separately)
4. Stripe secret key + webhook signing secret
5. Daraja consumer key/secret + passkey
6. Pesapal consumer key/secret
7. SMTP credentials (if ever configured)
8. Object storage credentials (if not local filesystem)
9. Any personal access tokens used for CI deploy (out of Stage 2A scope to activate)

## Required evidence per secret

For each item above, record (in the ops ticket — **not** in git):

- [ ] Old credential revoked/disabled at the provider
- [ ] New credential generated with least privilege
- [ ] New credential stored only in the approved secret manager / CI secret store
- [ ] Application/worker config updated to reference the new secret
- [ ] Smoke test proves auth still works with the new secret
- [ ] Confirmation that the old secret fails authentication

## Explicit non-claims

- Removing `.env` from disk does **not** rotate cloud provider keys.
- Rotating only the JWT secret without re-issuing sessions leaves old sessions valid until expiry — prefer session table revoke.
- Migration DB role credentials must not be reused as API or worker runtime credentials (see S2A-FI-06 preflight).

## Stage 2A boundary

This checklist is documentation only. Live provider activation, production deploy, and CCAK are out of scope.
