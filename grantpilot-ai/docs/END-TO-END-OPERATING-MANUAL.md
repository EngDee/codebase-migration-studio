# GrantPilot AI — End-to-End Operating Manual

**Audience:** founders, organisation administrators, grant officers, finance officers, reviewers and platform operators.  
**Status:** Target operating manual for the proposed autonomous platform. It describes intended behaviour; it is not a user guide for features that are not yet implemented.

## 1. What GrantPilot does

GrantPilot manages the funding lifecycle for an organisation: it discovers grants, evaluates fit, prepares evidence-backed applications, submits through supported funder channels, monitors authorised funder email, coordinates follow-up and manages awards and reporting.

It improves process quality and speed. It cannot guarantee an award or override funder decisions.

## 2. Roles and responsibilities

- **Organisation Owner:** controls organisation, connections, autonomy policies and final authority.
- **Grant Manager:** manages opportunities and applications within delegated scope.
- **Evidence Contributor:** uploads and confirms documents/facts.
- **Finance Reviewer:** checks budgets, financial evidence and reporting.
- **Application Approver:** authorises a frozen application package and submission.
- **Award Manager:** tracks agreement obligations, milestones and reports.
- **Platform Administrator:** manages service health and platform-level controls; cannot casually access tenant content.

One person may hold multiple roles, but permissions remain explicit.

## 3. First-time organisation setup

1. Register the organisation workspace and verify the account.
2. Add legal name, country, registration type/number, mission, sectors, locations, operating history and contact details.
3. Add team members and assign least-privilege roles.
4. Upload registration certificate, constitution, strategic plan, accounts, annual reports, project records and relevant CVs.
5. Allow document processing and malware scanning to complete.
6. Review each extracted fact against the original document; confirm, correct or reject it.
7. Mark facts as verified only when an authorised person confirms them.
8. Set funding preferences: sectors, geographies, funding size, instruments, project stages and excluded opportunities.
9. Configure notification preferences and responsible mailbox.
10. Review privacy, retention and delegation settings.

Do not upload passwords, bank credentials or unnecessary personal data into the evidence vault.

## 4. Configure automation safely

Before enabling any external integration:

- Connect a mailbox through provider OAuth with minimum requested scopes.
- Connect a funder portal only through an approved adapter and authorised account.
- Review what each connection can read, create or submit.
- Set who may approve applications and communications.
- Configure routine acknowledgement rules separately from substantive responses.
- Set daily/weekly automation limits and notification recipients.
- Confirm that CAPTCHA, MFA and identity challenges will be handled by an authorised human.
- Test in sandbox or simulation mode first.

Automation is off by default for external submission and outbound email until an organisation owner explicitly configures and approves it.

## 5. Discover opportunities

1. Open **Discover Funding**.
2. Search by sector, country, funder, amount, instrument and deadline.
3. Review the opportunity source, last checked time and verification status.
4. Exclude loans, equity or prizes if only grants are wanted.
5. Save relevant opportunities.
6. Review alerts for expired, changed or withdrawn opportunities.

Opportunity statuses:
- Candidate: discovered but not yet verified.
- Verified: authoritative source evidence checked.
- Unverified: insufficient or conflicting evidence.
- Expired: deadline passed or funder closed the call.
- Rejected: not a valid/appropriate opportunity.
- Sample: synthetic test data; never actionable.

Never rely on an aggregator summary alone when the funder's original call is available.

## 6. Understand matching and eligibility

A match score prioritises relevance; it is not a probability of winning and does not prove eligibility.

Open the match explanation and inspect:
- Sector and geography alignment.
- Organisation type and operating history.
- Project stage and beneficiaries.
- Funding size and co-funding requirements.
- Eligibility criteria and evidence citations.
- Missing or conflicting facts.

Each criterion should be marked:
- Meets requirement — supported by confirmed evidence.
- Does not meet — confirmed disqualifier.
- Unknown — evidence absent or unclear.
- Needs human interpretation — ambiguous funder language.

Do not proceed as eligible when a mandatory criterion is unknown. Obtain clarification or additional evidence.

## 7. Prepare the application

1. Create an application from a verified opportunity.
2. Select the project and responsible team.
3. Review funder-specific questions and instructions.
4. Generate a draft from confirmed organisation facts and approved project information.
5. Review every generated statement and source.
6. Correct inaccurate or generic text.
7. Add objectives, activities, outcomes, beneficiaries, implementation plan, sustainability, risk and monitoring arrangements.
8. Link evidence to material claims.
9. Save a new version after substantive edits.

AI-generated content is a draft. The organisation is responsible for accuracy.

## 8. Prepare and validate the budget

1. Enter costs using the funder's permitted categories and currency.
2. Link each cost to an activity and period.
3. Record quantities, unit costs, assumptions and source evidence.
4. Identify co-funding, in-kind contributions and other income separately.
5. Reconcile line items to totals and narrative.
6. Check ceilings, indirect cost limits, taxes, exchange rates and ineligible costs.
7. Have the finance reviewer sign off.

Never invent supplier quotations, salaries, exchange rates or committed co-funding. Use estimates only when clearly labelled and permitted.

## 9. Quality review and application freeze

Run the completeness and consistency review. Resolve:
- Missing mandatory answers.
- Unconfirmed facts.
- Unsupported claims.
- Missing or expired documents.
- Budget arithmetic and policy violations.
- Inconsistent project dates or beneficiary numbers.
- Unmet eligibility criteria.
- Funder-specific formatting and file-size constraints.

Create a frozen application version with a package hash. The approver sees the exact content, budget, attachments, source evidence and unresolved warnings. Any edit after approval invalidates the prior approval and requires a new review.

## 10. Authorise and submit

The submission agent selects the permitted method for the portal:

- Official API.
- Permitted browser automation.
- Assisted human handoff.
- Unsupported — export-only.

Before submitting, the authorised approver confirms the opportunity, applicant identity, package version/hash, declarations and portal account. The system then:
1. Checks portal capability and adapter health.
2. Opens the correct opportunity.
3. Completes fields and uploads approved attachments.
4. Reconciles entered data with the frozen package.
5. Pauses for CAPTCHA/MFA or any required human declaration.
6. Submits only when authorised.
7. Captures confirmation and reference.
8. Verifies the status or records an unresolved exception.

Possible submission statuses:
- Prepared.
- Awaiting authorisation.
- In progress.
- Human action required.
- Submitted pending confirmation.
- Submitted confirmed.
- Rejected by portal.
- Submission unknown — reconciliation required.
- Failed before submission.

A timeout is not proof of failure. Do not resubmit until the portal is checked for an existing submission.

## 11. Monitor funder email and correspondence

The connected mailbox is monitored only within the authorised scope. GrantPilot classifies messages and associates them with an application. Review the match confidence and message evidence when uncertain.

Message categories:
- Acknowledgement.
- Additional information request.
- Clarification.
- Interview/invitation.
- Due diligence.
- Decision.
- Award offer.
- Unsuccessful notice.
- Administrative notice.
- Suspicious/unrelated.

The system extracts response deadlines, creates tasks and drafts responses. Routine acknowledgements may be sent only under a configured policy. Substantive answers, revised budgets, declarations and commitments require approval unless a narrowly defined delegation has been explicitly granted.

Treat unexpected links and attachments cautiously. Never follow payment/bank-detail change instructions from an email without independent verification through known official channels.

## 12. Follow-up schedule

Follow-up dates must come from funder instructions or an organisation-approved schedule, not arbitrary repeated messages. The platform should:
- Record acknowledgement and stated review timelines.
- Create a reminder when the funder's stated response window passes.
- Draft a courteous status enquiry.
- Check that no decision or recent correspondence has already arrived.
- Require approval before sending unless an approved routine-follow-up policy explicitly applies.
- Record delivery, reply and next action.

Avoid spamming funders. Respect communication limits and unsubscribe/opt-out instructions.

## 13. Decisions and award offers

When a decision arrives, GrantPilot records the message and updates the pipeline. For an award offer:
1. Verify authenticity through an official channel.
2. Extract amount, currency, conditions, start/end dates and reporting requirements.
3. Compare offer terms with the submitted proposal and approved budget.
4. Flag material differences and conditions.
5. Assign legal/finance/leadership review.
6. Obtain authorised human approval before accepting or signing.
7. Store the executed agreement and version.
8. Create the award delivery plan.

The AI must not accept an award, sign a contract or agree to changed conditions autonomously.

## 14. Award delivery and compliance

For each award:
- Set up the approved budget and restrictions.
- Record each disbursement and reconcile receipts.
- Track spending against approved budget lines.
- Maintain procurement and supporting evidence.
- Create milestones, owners and due dates.
- Track outputs, outcomes and beneficiary data.
- Schedule narrative and financial reports.
- Flag variances, delays and compliance risks.
- Prepare reports from verified delivery evidence.
- Obtain finance and authorised leadership review before submission.

GrantPilot is not a bank or accounting authority. Financial records should reconcile with the organisation's accounting system.

## 15. Exceptions and human handoffs

| Exception | Required response |
|---|---|
| Portal login expires | Re-authenticate through approved provider flow |
| MFA/CAPTCHA appears | Human completes challenge |
| Portal layout changes | Pause adapter; raise integration incident |
| Upload rejected | Record error, validate file and seek human correction |
| Submission outcome ambiguous | Reconcile portal state before retry |
| Email-to-application match uncertain | Human confirms association |
| Conflicting funder deadlines | Flag and verify official source |
| Eligibility unclear | Ask funder or qualified reviewer |
| Budget mismatch | Block approval until reconciled |
| Suspected phishing | Quarantine, notify security owner, do not act |
| OAuth token revoked | Pause integration and request reconnection |
| Tenant access anomaly | Suspend affected action and investigate |

## 16. Audit and accountability

The organisation can inspect who:
- Changed profile facts.
- Uploaded or downloaded evidence.
- Generated or edited application content.
- Approved a package.
- Connected a mailbox or portal.
- Triggered a portal action.
- Sent or approved an email.
- Changed an award record.
- Submitted a report.

Audit records include actor/service identity, organisation, timestamp, action, object/version, outcome, correlation ID and evidence references. Secrets and unnecessary sensitive content are never written to logs.

## 17. Daily and weekly operating routine

**Daily**
- Review urgent funder email and deadlines.
- Review portal exceptions and failed integrations.
- Resolve submission-unknown cases.
- Check upcoming application and report deadlines.

**Weekly**
- Review newly discovered and verified opportunities.
- Review high-fit matches and eligibility gaps.
- Review active application progress.
- Review pending approvals and follow-ups.
- Check mailbox/portal connection health.

**Monthly**
- Review funding pipeline and outcomes.
- Review data quality and stale evidence.
- Review automation policies and connected accounts.
- Review award budget variances and reporting obligations.
- Review usage, billing and organisation access.

## 18. What success means

Operational measures include relevant verified opportunities, time from discovery to decision, evidence completeness, application quality findings, on-time submissions, confirmed submission receipts, follow-up response rates, portal exception rates, award conversion and on-time reporting.

A high match score or completed application is not a grant win. A win is counted only when a funder issues a verified award decision. Funds received and project impact are tracked separately.

## 19. Current implementation caveat

This manual defines the target operating model. Current code does not yet provide the complete autonomous portal integration, live mailbox ingestion, general-purpose follow-up engine, full budget studio or award-management lifecycle. Those require approved design, implementation, tests and controlled live validation.
