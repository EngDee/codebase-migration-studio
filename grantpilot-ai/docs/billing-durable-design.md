# Durable billing verification design (future workstream)

Status: **not implemented**. Stage 2A keeps `GRANTPILOT_BILLING_DRY_RUN` and the process-local
`_CHECKOUT_EXPECTATIONS` map. That map is **not** durable and **not** multi-replica safe.
Do not claim independent provider verification until authenticated provider status APIs are called.

## Goals

- Persistent checkout/order records in PostgreSQL
- Unique provider transaction references
- Bind organisation, amount, currency, expected status
- Idempotent event ingestion and replay-safe processing
- Authenticated Daraja transaction-status verification
- Authenticated Pesapal transaction-status verification
- Strict rejection of missing or mismatched amounts
- Provider-side final status as authority (not IPN body alone)
- Correct behaviour across process restart and multiple API replicas

## Proposed tables (outline)

### `billing_checkouts`

- `id` (uuid PK)
- `organisation_id` (tenant FK)
- `provider` (`daraja` | `pesapal` | `stripe`)
- `provider_ref` (unique per provider)
- `amount_cents`, `currency`
- `status` (`created` | `pending` | `paid` | `failed` | `expired`)
- `idempotency_key` (unique)
- `created_at`, `updated_at`

### `billing_provider_events`

- append-only event log
- unique `(provider, event_id)` for replay safety
- store raw payload hash; never treat IPNCHANGE alone as paid

## Verification rules

1. Look up checkout by provider_ref + organisation binding.
2. Call provider status API with server credentials (not client-supplied status).
3. Require amount + currency match before `paid`.
4. Reject forged/missing/mismatched callbacks with explicit reason codes.
5. Entitlements activation remains a separate Stage 2B decision.

## Explicit non-claims for Stage 2A

- No durable checkout table
- No authenticated provider status query
- No entitlement activation
- Process-local checkout map only
