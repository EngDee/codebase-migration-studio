# GrantPilot AI — Target Architecture Pack

This directory contains the owner-review package for the autonomous GrantPilot target.

## Read in this order

1. [Official target architecture](TARGET-ARCHITECTURE.md) — product decision, service boundaries, state model, data architecture, integrations, security, reliability and delivery gates.
2. [Interactive visual prototype](GRANTPILOT-VISUAL-PROTOTYPE.html) — standalone HTML prototype with navigable screens and simulated sample data. Download the file and open it in a modern browser. It has no backend connection and performs no external actions.
3. [End-to-end operating manual](END-TO-END-OPERATING-MANUAL.md) — organisation setup, grant discovery, qualification, evidence, application preparation, approval, portal submission, email monitoring, follow-up and award management.
4. [ADR-002](ARCHITECTURE-DECISIONS.md) — records the autonomous submission and funder-email direction and its control requirements.

## Status and safety

This is the **official target design package**, not a completed implementation or production-readiness claim. The owner has approved the product direction; detailed technical acceptance is the gate before Sprint 2. The prototype uses illustrative data and disabled external actions. No portal or mailbox is connected.

The architecture branch was created from the reviewed Sprint 1 baseline:
`249dbdbd6c7699df1936abf412e2bfb6232ec5a2`.

Branch: `docs/grantpilot-autonomous-target-architecture`

This work does not modify `main`, merge PR #4, deploy production, integrate CCAK, submit a live application or send funder email.

## Review gate before Sprint 2

Owner review must confirm:
- Product scope and lifecycle.
- Portal automation tiers and funder terms policy.
- Human/delegated authorisation matrix.
- Mailbox provider scopes and outbound email policy.
- Data model, tenant isolation and retention.
- Prototype navigation and workflows.
- Integration test strategy, failure recovery and monitoring.

Only after these decisions are approved should Sprint 2 be decomposed into implementation stories.
