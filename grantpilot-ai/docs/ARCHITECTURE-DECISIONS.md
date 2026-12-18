# Architecture Decision Record — Autonomous Funding Operations

- **ID:** ADR-002
- **Status:** Accepted as the official target product direction; detailed technical review and implementation gates remain required.
- **Date:** 2026-12-18
- **Supersedes:** No existing decision; extends the standalone GrantPilot direction
- **Scope:** GrantPilot only

## Context

GrantPilot is intended to manage the complete grant lifecycle. The product owner has explicitly requested automated portal submissions and automated funder-email follow-up, alongside discovery, matching, application preparation and post-award management.

A manual-only submission tracker does not meet this product vision. Conversely, unrestricted agents that can submit, email or accept legal terms without controls would expose applicants to duplicate submissions, unauthorised commitments, privacy breaches and funder-policy violations.

## Decision

The owner has approved this autonomous end-to-end product direction. The following decisions define the target; they do not authorise live integrations or implementation without the gates below.

Adopt an autonomous-by-default-for-low-risk-work, human-authorised-for-consequential-work architecture.

1. Build a per-funder integration registry supporting official APIs, permitted browser automation and assisted handoff.
2. Automate form completion and submission where the funder permits it and the applicant has authorised the portal connection and submission policy.
3. Require explicit approval of the frozen application package before first submission. An organisation may later configure narrowly scoped delegated submission authority with limits, audit and revocation.
4. Treat CAPTCHA, MFA, passkeys and identity challenges as human handoffs.
5. Monitor connected mailboxes using delegated OAuth and minimum scopes.
6. Automate message classification, deadline extraction, task creation and response drafting.
7. Permit routine messages only under explicit organisation policy; require approval for substantive responses, changed budgets, declarations and commitments.
8. Never autonomously sign agreements, accept award conditions, withdraw applications or authorise spending.
9. Verify external actions and reconcile ambiguous outcomes before retrying.
10. Keep all external integrations disabled in development until security, provider permissions, sandbox validation and explicit owner approval.

## Consequences

**Positive**
- End-to-end workflow matches product vision.
- Human effort focuses on judgement, evidence and consequential decisions.
- Portal and email integrations can be developed independently.
- Auditability and failure recovery are explicit.

**Costs and risks**
- Each portal requires capability discovery, terms review, adapter tests and maintenance.
- Browser automation is vulnerable to UI drift and anti-automation controls.
- Email content and attachments are untrusted and can contain prompt injection or phishing.
- OAuth scopes and stored portal credentials require strong security controls.
- Submission ambiguity requires reconciliation and can delay retry.
- Jurisdictional, contractual and funder-specific rules must be reviewed.

## Alternatives considered

- Manual-only submission: rejected because it does not satisfy the product requirement.
- One generic browser agent for all portals: rejected because portal capability, policy and interface differ.
- Unrestricted autonomous email and contract acceptance: rejected due to legal, financial and security risk.
- Official APIs only: insufficient coverage; retain as preferred option when available.

## Acceptance criteria

- A portal capability manifest and integration test suite exist for each supported portal.
- Simulation covers successful submission, rejection, timeout-after-submit, duplicate prevention, MFA handoff, upload failure and portal drift.
- A submission receipt is recorded only from portal/API evidence.
- Mailbox OAuth scopes are documented, revocable and tested.
- Email classification tests include spoofing, phishing and prompt-injection attempts.
- Outbound message policy is enforced server-side and audited.
- All consequential state transitions require the correct actor/policy.
- No live integration is enabled without a separate production-readiness gate.

## Boundaries

No change to `main`, no PR merge, no production deployment, no live funder submission, no real outbound funder communication and no CCAK integration are authorised by this ADR.
