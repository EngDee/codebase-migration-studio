# ADR-002 — Stage 1 architecture amendments

**Status:** Accepted as design direction (Stage 1 S1-09)  
**Date:** 2026-12-25  
**Branch:** `feature/grantpilot-ai-portal`  
**Does not authorise implementation of agent runtime, knowledge versions, awards, or a malware scanner vendor.**

This ADR records six decisions that constrain future work. Existing security controls (RLS, sessions, freeze, approval binding, human-led submit) remain in force.

---

## Decision 1 — Durable agent-task dispatch

When agent tasks are introduced:

1. Persist the agent task row and an outbox (or equivalent durable dispatch) event in the **same database transaction**.
2. Use Celery/Redis as a **wake-up and transport**, not the authoritative record of work.
3. Enqueue only **after commit**.
4. Provide recovery for undispatched or stranded tasks (mirror email outbox recovery).
5. Workers are **idempotent**, with bounded retries and dead-letter handling.

Rationale: matches the existing funder-email outbox pattern and prevents lost work after API crashes.

---

## Decision 2 — Global versus tenant knowledge

**Global funding intelligence** (admin-written, not tenant-writable via ordinary tenant APIs):

- `FundingSource`
- `FundingOpportunity`
- Future `SourceEvidence` / `OpportunityVersion`

**Tenant-private** (RLS + membership):

- `StartupProfile`
- `Document` / `DocumentFact`
- `Application` / `ApplicationVersion` and related rows

Matching may **read** both scopes under explicit authorisation. Tenant operations must not mutate global opportunity truth.

---

## Decision 3 — Immutable source evidence

Verified funding evidence preserves:

- Original source URL
- Retrieval timestamp
- Content hash
- Captured representation
- Evidence spans
- Extractor/parser version
- Verification decision and actor
- Effective dates / expiry
- Corrections and supersession history

New retrieved content creates a **new version**. It must not silently rewrite previously verified evidence. HTTP 200 alone is not verification.

---

## Decision 4 — Malware quarantine

Intended document lifecycle:

```
pending_scan → available
pending_scan → quarantined
```

Extraction and fact confirmation **reject** documents that are not `available`.

Quarantined objects are inaccessible on ordinary founder download/extract paths.

A scanner integration must not be simulated by a configuration flag that marks files clean without a real scan result. **Production must not treat "scanner disabled" as "clean".** Test fixtures may simulate outcomes only under `GRANTPILOT_ENV=test`.

---

## Decision 5 — Agent task lifecycle

Intended states:

```
queued → leased → running → succeeded | failed | cancelled | dead
```

Include: lease expiry, bounded retries, dead-letter, idempotency keys, correlation/parent task ids, tenant vs global scope, and policy/tool-permission version pins.

An agent **cannot** modify its own permissions, tools, or governing policies.

---

## Decision 6 — Separate lifecycle entities

| Entity | Role |
|--------|------|
| `Application` | Mutable working workspace |
| `ApplicationVersion` | Immutable frozen package |
| `SubmissionEvent` | Human-recorded external submission |
| `Award` | Future post-decision record |
| `Deliverable` | Future delivery commitment |
| `Report` | Future reporting artefact |
| `Closeout` | Future closure record |

Post-submission entities **must not** mutate frozen application versions.

---

## Explicit non-claims

- This ADR does not ship agent workers, knowledge tables, awards, or antivirus.
- This ADR does not change production freeze, approval, RLS, or billing activation.
- Implementation requires a later, scoped execution order with tests and CI evidence.
