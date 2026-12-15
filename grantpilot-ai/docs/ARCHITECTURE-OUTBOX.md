# Outbox dispatch and worker access

## Architecture

```
┌─────────────┐     commit      ┌──────────────┐
│ FastAPI     │ ───────────────▶│ email_outbox │
│ follow-up   │                 │ status=pending│
└──────┬──────┘                 └──────▲───────┘
       │ after commit                  │ claim
       ▼                               │
┌─────────────┐                 ┌──────┴───────┐
│ Celery task │ ───────────────▶│ process_row  │
│ send_comm   │  organisation_id│ authz+send   │
└─────────────┘                 └──────────────┘
       ▲                               ▲
       │                               │
┌──────┴──────┐                        │
│ Beat recover│  stale reclaim + scan ─┘
│ outbox      │
└─────────────┘
```

## Threat model (worker)

| Threat | Control |
|--------|---------|
| API crashes after commit | Recovery beat lists pending and processes |
| Task payload org forged | Row `organisation_id` must match; else permanent fail |
| Outbox ID without approval | `_verify_outbox_authorization` |
| Concurrent workers double-send | Atomic claim `pending/retryable → processing` |
| Worker crash mid-send | Stale processing → retryable after timeout |
| Cross-tenant read via app role | FORCE RLS + GUC |
| Superuser bypass | Forbidden; worker role NOSUPERUSER NOBYPASSRLS |
| Direct SMTP without outbox | Worker rejects missing `outbox_id` |

## Residual

Provider-accepted message + failed DB status update can yield a later retry → **possible duplicate**. Not exactly-once.
