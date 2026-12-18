# GrantPilot AI — Official Target Architecture

**Status:** Official target product direction approved by owner; detailed engineering specification open for technical review before Sprint 2.  
**Decision date:** 2026-12-18  
**Applies to:** Standalone GrantPilot AI  
**Baseline:** `feature/grantpilot-ai-portal` at `249dbdbd6c7699df1936abf412e2bfb6232ec5a2`  
**Architecture work branch:** `docs/grantpilot-autonomous-target-architecture`

## 1. Product decision

GrantPilot AI is an end-to-end autonomous grant acquisition and award-management platform. Its lifecycle is:

**Discover → Verify → Match → Qualify → Prepare → Review → Authorise → Submit → Monitor → Respond → Decide → Award → Deliver → Report → Close.**

The system automates repeatable, permitted work. It does not guarantee funding, fabricate applicant facts, evade funder controls, or make legally/financially binding decisions without delegated authority.

This document is the target design, not a claim that all capabilities exist today.

## 2. Product outcomes

- Continuously discover opportunities from authoritative funder sources.
- Maintain provenance, freshness, instrument type, deadlines and eligibility criteria.
- Match opportunities to verified organisation profiles and explain the match.
- Identify eligibility gaps and evidence readiness.
- Assemble funder-specific applications, budgets and attachments.
- Operate supported portal workflows through official APIs or permitted browser automation.
- Monitor authorised mailboxes, classify funder messages and manage response deadlines.
- Send only communications covered by an explicit organisation policy or per-message approval.
- Track decisions and manage awards, disbursements, milestones, restrictions and reports.
- Provide a complete, tenant-isolated audit trail.

## 3. Architecture principles

1. **Evidence before inference:** every material claim has provenance; unknown remains unknown.
2. **Source authority:** funder-controlled sources outrank aggregators and third-party summaries.
3. **Human authority:** delegated automation is bounded, revocable and auditable.
4. **Least privilege:** each agent, worker and integration receives only the permissions needed.
5. **Tenant isolation:** organisation scope is enforced at API and database layers.
6. **Idempotent external actions:** retries cannot silently create duplicate applications or emails.
7. **Fail closed:** uncertain identity, portal state, deadline or submission result becomes an exception, not fabricated success.
8. **Adapter architecture:** each funder portal and mailbox provider is an independently versioned integration.
9. **Explainability:** eligibility, ranking and AI-generated content expose evidence and limitations.
10. **No production-by-demo:** fixtures and simulations are clearly labelled and never counted as live results.

## 4. Logical architecture

```mermaid
flowchart TB
  USER[Founder / Reviewer / Finance / Admin] --> WEB[React TypeScript Web App]
  WEB --> API[FastAPI API Gateway]
  API --> IAM[Session, RBAC, Org Context]
  API --> ORCH[Workflow Orchestrator]
  ORCH --> DISC[Discovery & Source Registry]
  ORCH --> MATCH[Matching & Eligibility]
  ORCH --> EVID[Evidence & Document Service]
  ORCH --> GEN[Proposal & Budget Services]
  ORCH --> PORTAL[Portal Integration Service]
  ORCH --> MAIL[Mailbox & Correspondence Service]
  ORCH --> AWARD[Award & Compliance Service]
  API --> DB[(PostgreSQL + RLS)]
  EVID --> OBJ[(Encrypted Object Storage)]
  ORCH --> QUEUE[(Redis / Durable Queue)]
  QUEUE --> WORKERS[Isolated Workers]
  WORKERS --> PORTAL
  WORKERS --> MAIL
  WORKERS --> DISC
  PORTAL --> FUNDERS[Official APIs / Permitted Portals]
  MAIL --> PROVIDERS[Gmail / Microsoft 365 / IMAP where approved]
  GEN --> LLM[Model Gateway + Policy Filters]
  API --> AUDIT[Append-only Audit Events]
  WORKERS --> AUDIT
```

### Services and ownership

| Service | Responsibilities | Must not |
|---|---|---|
| Identity & tenancy | Sessions, membership, roles, organisation context | Trust client-supplied tenant IDs |
| Opportunity intelligence | Source registry, fetch, parse, deduplicate, verify, expire | Label a fixture/live fetch as verified without evidence |
| Matching | Explainable ranking and hard eligibility rules | Equate score with eligibility or award probability |
| Evidence | Upload, scan, extract, version, confirm, cite | Treat unconfirmed extraction as a fact |
| Application | Funder-specific forms, sections, attachments, versions | Submit a draft |
| Proposal & budget | Draft, validate, reconcile, export | Invent experience, outcomes, costs or co-funding |
| Workflow orchestrator | State transitions, deadlines, retries, compensation | Execute arbitrary agent instructions |
| Portal adapters | API/browser form interactions and confirmation | Bypass CAPTCHA/MFA, access controls or portal terms |
| Mailbox adapters | OAuth scopes, ingest, classify, thread matching | Send from an unapproved mailbox |
| Communications | Drafts, approvals, send policies, delivery evidence | Send material/contractual commitments without authority |
| Award management | Agreement, funds, milestones, reports, restrictions | Authorise spending or sign legal agreements |
| Audit & observability | Actor, action, input/output references, status, trace IDs | Store raw secrets or unnecessary sensitive content |

## 5. End-to-end lifecycle and state model

Canonical application states:

`discovered → verified → matched → eligibility_review → evidence_collection → drafting → budget_review → quality_review → awaiting_authorisation → authorised → submission_in_progress → submitted_pending_confirmation → submitted_confirmed → under_review → clarification_required → decision_pending → awarded | unsuccessful | withdrawn | expired`

Post-award states:

`award_offer_received → due_diligence → agreement_review → agreement_executed → active_delivery → reporting_due → reporting_submitted → closed`

Every transition records actor, timestamp, prior state, next state, reason, evidence references and correlation ID. State changes are performed by domain services, never by an LLM directly.

## 6. Autonomous submission model

Portal capability levels:

- **Tier A — Official API:** use funder-published API and documented scopes.
- **Tier B — Permitted browser automation:** use an approved portal adapter with explicit permission, stable selectors, screenshots/DOM evidence and change detection.
- **Tier C — Assisted handoff:** prepare fields and attachments; a human completes steps that require interactive identity verification or where automation is not permitted.
- **Unsupported:** no automation. Provide an export package and instructions.

A portal adapter has a capability manifest: supported actions, allowed domains, authentication method, required human steps, rate limits, upload constraints, terms review date and owner.

Before external submission:
1. Freeze a versioned application package.
2. Validate it against the opportunity's schema and required documents.
3. Compare portal values to the approved package.
4. Confirm the authorised actor, scope, opportunity and package hash.
5. Apply the organisation's authorisation policy.
6. Execute once using an idempotency key where supported.
7. Capture portal response, confirmation page/email and reference.
8. Verify status independently where possible.
9. If result is ambiguous, enter `submission_unknown` and reconcile; never blindly resubmit.

CAPTCHA, MFA, passkeys and identity checks are human steps. No bypass, stealth, fingerprint evasion or credential sharing.

## 7. Email and follow-up model

Mailbox access is delegated using provider OAuth, minimum scopes and tenant-owned connections. Ingestion stores provider message/thread IDs, headers, timestamps, attachment metadata and encrypted content references. Messages are matched to applications using sender identity, grant reference, thread history and explicit confidence thresholds.

Automation policy:
- Read, classify, extract deadlines and create tasks: automatic within granted scopes.
- Draft routine acknowledgements: automatic.
- Send routine acknowledgement: only under an explicit, revocable organisation policy.
- Draft substantive responses: automatic.
- Send clarification, revised budgets, declarations or commitments: approval by an authorised person.
- Sign agreements, accept terms, withdraw, or change bank/payment details: never autonomous.

Inbound email is untrusted data. Treat prompt-injection content and attachments as hostile; never allow an email to change agent permissions or trigger arbitrary tool execution.

## 8. AI agent model

Agents are constrained services, not unrestricted autonomous principals.

| Agent | Inputs | Outputs | Permissions |
|---|---|---|---|
| Discovery | Source allowlist, query schedule | Candidate opportunities + source refs | Read approved sources |
| Verification | Candidate + official source evidence | Verification decision + reasons | Read; queue for human verification |
| Matching | Confirmed org facts + opportunity criteria | Explainable fit result | Read tenant-scoped data |
| Eligibility | Criteria + confirmed evidence | Criterion-level outcome/gaps | Read; create assessment |
| Evidence | Uploaded docs | Extracted facts with page/quote provenance | Read/write document workspace |
| Proposal | Approved facts + funder questions | Versioned draft sections | Draft only |
| Budget | Project plan + funder rules + user inputs | Reconciled budget and justification | Draft only |
| Quality | Full application package | Findings and readiness report | Read/recommend |
| Portal | Approved package + adapter manifest | Submission attempt and evidence | Narrow portal-scoped execution |
| Correspondence | Mailbox messages + application state | Classification, tasks, drafts | Read; send only via policy gate |
| Award | Award terms + delivery evidence | Milestones, reporting tasks, variance alerts | Read/write award records, no spend authority |

LLM outputs must be schema-validated, source-grounded and treated as untrusted. Deterministic validators enforce arithmetic, required fields, dates, policy and state transitions.

## 9. Data architecture

Core entities (organisation-scoped unless explicitly global):
- `users`, `organisations`, `memberships`, `auth_sessions`
- `opportunity_sources`, `source_runs`, `opportunities`, `opportunity_versions`, `eligibility_criteria`, `verification_events`
- `organisation_profiles`, `profile_facts`, `evidence_documents`, `document_versions`, `extracted_facts`, `fact_confirmations`
- `matches`, `eligibility_assessments`, `applications`, `application_versions`, `application_sections`, `application_attachments`
- `budgets`, `budget_lines`, `quality_reviews`, `approvals`
- `portal_connections`, `portal_adapter_versions`, `submission_attempts`, `submission_receipts`
- `mailbox_connections`, `email_messages`, `email_threads`, `communication_drafts`, `communication_approvals`
- `workflow_jobs`, `scheduled_tasks`, `outbox_events`, `audit_events`
- `awards`, `award_agreements`, `disbursements`, `expenditures`, `milestones`, `reports`, `compliance_obligations`
- `plans`, `subscriptions`, `usage_events`, `billing_webhook_events`

Every tenant-owned row includes `organisation_id`; RLS policies and service-level checks enforce the same tenant. Global opportunity data is read-only to tenant users; organisation-specific notes, applications and evidence remain isolated.

Documents live in encrypted object storage; PostgreSQL stores metadata and cryptographic hashes. Use malware scanning, MIME sniffing, size limits, retention policies and signed, short-lived download URLs.

## 10. API boundaries (target)

- `/api/v1/opportunities`, `/sources`, `/discovery-runs`, `/verification`
- `/api/v1/organisations/{id}/profile`, `/evidence`, `/facts`
- `/api/v1/matches`, `/eligibility-assessments`
- `/api/v1/applications`, `/versions`, `/budgets`, `/reviews`, `/approvals`
- `/api/v1/portal-connections`, `/portal-capabilities`, `/submission-attempts`
- `/api/v1/mailbox-connections`, `/messages`, `/communication-drafts`, `/send-approvals`
- `/api/v1/awards`, `/milestones`, `/reports`, `/compliance`
- `/api/v1/audit-events`, `/workflow-runs`, `/admin/health`

Use versioned schemas, pagination, rate limits, idempotency keys for mutations and correlation IDs across async work. This is a target API catalogue, not a claim these routes currently exist.

## 11. Security and privacy controls

- Opaque server-managed sessions, HttpOnly/Secure/SameSite cookies, CSRF and strict Origin validation.
- RBAC plus organisation membership and explicit role checks.
- PostgreSQL RLS; app and worker DB roles separated; workers receive narrow table permissions.
- Secrets in a managed vault/KMS; envelope encryption for provider tokens; rotate/revoke connections.
- OAuth minimum scopes; no mailbox password collection.
- Portal credentials per organisation, encrypted, isolated, never exposed to LLM context or logs.
- SSRF protection, egress allowlists, DNS/IP validation and redirect revalidation for source fetchers.
- File malware scanning, safe parsing, encrypted storage and access logs.
- Prompt-injection defence: treat webpages, emails and files as untrusted; tools are allowlisted and policy-gated.
- Append-only audit trail for external actions; redact secrets and minimise personal data.
- Backups, restore drills, retention/deletion controls and incident response.
- Production HTTPS, secure cookie, domain and OAuth redirect validation before live integrations.

## 12. Reliability, observability and recovery

Metrics: discovery freshness, source error rate, parser drift, duplicate rate, verified-opportunity ratio, match-to-eligible conversion, application completeness, portal success/exception rate, ambiguous submission count, email classification precision, send approval rate, queue age, worker retries, deadline misses, storage scan failures and tenant access denials.

Every workflow has bounded retries, exponential backoff, dead-letter handling, timeouts, circuit breakers and human exception queues. External actions use idempotency and reconciliation. Portal screenshots/DOM traces and email evidence are retained under policy and privacy constraints.

Recovery runbooks cover: portal UI change, expired OAuth, MFA challenge, upload rejection, ambiguous submission, duplicate risk, email misclassification, provider outage, compromised token, tenant isolation alert and failed report deadline.

## 13. Scaling strategy

Start as a modular monolith with separately deployed workers and adapter packages. Split services only when scale, reliability or security boundaries justify it. Partition high-volume audit/workflow events by time; index tenant keys and due dates; use object storage for files; queue source-specific work with per-domain concurrency limits. Apply per-tenant quotas and fairness. Use read replicas for analytics when required.

## 14. Monetisation and entitlements

Plans may meter organisation seats, active applications, discovery volume, document storage, AI usage, mailbox connections and portal automation runs. Institutional licensing supports multi-organisation administration with strict tenant boundaries. Do not charge success fees until legal, funder and jurisdictional restrictions are reviewed. Billing entitlements must not weaken data isolation or authorisation.

## 15. Delivery gates — no Sprint 2 implementation until blueprint review and acceptance

1. Confirm technical details and autonomy policy against the owner's approved product direction.
2. Architecture review resolves data model, state machine, provider integrations and threat model.
3. Prototype walkthrough and acceptance criteria approved.
4. API/data contracts agreed.
5. Portal and mailbox integration policies reviewed.
6. Test strategy and synthetic environments agreed.
7. Sprint plan is broken into small, independently testable vertical slices.

## 16. Explicit non-goals and boundaries

- No guaranteed grant awards.
- No fabricated eligibility, evidence, statistics, budgets or submission receipts.
- No CAPTCHA/MFA bypass, stealth browser automation or prohibited portal access.
- No sending legally/materially consequential communications without explicit delegated authority.
- No autonomous agreement signing, acceptance of award conditions or expenditure authorisation.
- No production portal/email integration until security review, provider consent, owner approval and sandbox evidence.
- No CCAK production integration, credentials or data in this standalone build without separate explicit approval.
- No merge to `main`, production deployment or PR #4 merge as part of this documentation work.

## 17. Current implementation versus target

The current branch provides a React/FastAPI foundation, server-managed sessions, tenant-aware data access, document upload/extraction and founder confirmation, discovery framework, deterministic matching/eligibility/proposal foundations, approval workflow and CI tests. The following are target capabilities requiring design/build/validation: general portal adapter framework, live portal submission, mailbox OAuth and ingestion, autonomous follow-up policy engine, full LLM orchestration, budget studio, award management, production observability and live integration validation.

**Acceptance rule:** no item is considered implemented because it appears in this target document or prototype. Implementation status requires code, tests and operational evidence on a named SHA.
