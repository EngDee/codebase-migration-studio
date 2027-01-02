# Runbook: when a GrantPilot guardrail triggers

GrantPilot prefers **blocking unsafe automation** over “being helpful.”

## Categories

| Signal | Typical cause | Operator action |
|--------|----------------|-----------------|
| `403` external-submit / follow-up | Missing or unconsumed approval token | Founder must `request-approval` → `decide: approved` for the **correct action** |
| Quality Officer `approved_for_pending=false` | Draft contains high-risk quantitative claims without document sources | Edit draft / add real evidence; re-run proposal + quality |
| Eligibility `insufficient_data` | Opportunity summary too thin or profile incomplete | Improve profile; do not invent opportunity rules |
| Discovery `insufficient_source` | Fixture/page lacked structured title | Fix source or mark skipped — never invent a call |
| `429` rate limit | Burst traffic or abuse | Back off; check logs for IP; raise limits only intentionally |
| Stripe webhook `400` signature | Wrong secret or replay/skew | Verify `STRIPE_WEBHOOK_SECRET`; check clock skew |
| Billing dry_run | `GRANTPILOT_BILLING_DRY_RUN=true` | Expected in dev; set false only with real keys in secret store / Admin CMS |

## Never do

- Bypass founder approval to “just send the email.”
- Mark SAMPLE opportunities as verified without human review.
- Commit `.env` or paste live provider secrets into git/issues.
- Point GrantPilot at the CCAK production database.

## Audit trail

Check `audit_events` for `application.*`, `communication.*`, `billing.*`, `admin.*`, `agent.*`.

## Recovery checklist

1. Identify blocking response body (`detail`).
2. Confirm tenant (`organisation_id`) and actor (`user_id`).
3. Re-run the legitimate human step (approval decide).
4. If provider webhook: confirm idempotent `payment_events` row (`duplicate: true` is OK).
5. Document incident in internal ops log (not in the repo).
