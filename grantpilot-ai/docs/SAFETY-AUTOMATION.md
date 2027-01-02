# Safety automation (GrantPilot)

## Invariants (enforced in code + tests)

1. **External submit / funder email** requires an **approved** token that is **atomically consumed** (`status → consumed`). Replay is rejected.
2. **No automated portal posting.** Tasks/actions such as `portal_submit`, `auto_submit_application`, `scrape_and_submit` are denylisted. `external-submit` only *records* a human-led outcome.
3. **CI / scheduled discovery stays offline by default.** Celery beat runs fixture discovery. Live scans require `GRANTPILOT_DISCOVERY_LIVE=true` and `GRANTPILOT_DISCOVERY_SCHEDULE_FIXTURES=false`.

## Celery

```bash
celery -A app.workers.celery_app worker -Q default,discovery,communications -l info
celery -A app.workers.celery_app beat -l info
```

- `app.workers.run_discovery` — fixtures unless live env enabled
- `app.workers.send_communication` — requires `approval_already_consumed` + `approval_token_id`
- `app.workers.forbidden_portal_submit` — always rejects

## Founder notifications

On `request-approval`, GrantPilot emails the founder (SMTP dry-run in test/CI) with action, expiry, and token. On decide, a short decision email is sent.

## Follow-ups

`POST /api/v1/communications/follow-up` consumes `send_funder_email` approval then sends (or queues) email.
