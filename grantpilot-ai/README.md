# GrantPilot AI

Standalone development workspace for GrantPilot AI. This project is intentionally isolated from the CCAK website application.

## Non-integration rule
- Do not add GrantPilot routes to the CCAK site's route tree.
- Do not add GrantPilot links to the CCAK navigation.
- Do not modify the existing site's authentication, database schema, or deployment configuration.
- Do not merge this work into `main` until the owner explicitly approves integration.

## Current stage
Frontend foundation only. The interface uses clearly labelled illustrative demo records. It does not yet connect to a live grant database, AI model, email account, startup records, or submission portals.

## Run locally
```bash
npm install
npm run dev
```

## Planned build sequence
1. Standalone user experience and navigation.
2. Startup profiles and secure document handling.
3. Verified opportunity ingestion with source URLs, deadlines, and provenance.
4. Eligibility rules and explainable matching.
5. Proposal drafting grounded only in founder-provided verified facts.
6. Application pipeline, reminders, and follow-up preparation.
7. Human approval gate for every external submission.
8. Security review, tests, and deployment readiness.

## Safety and trust requirements
- Never invent grants, deadlines, eligibility rules, or applicant facts.
- Clearly distinguish grants from loans, equity investments, prizes, and competitions.
- Keep each startup's data isolated from every other startup.
- Require explicit founder approval before any external application is submitted.
- Never bypass CAPTCHA, MFA, portal access controls, or website terms.
- Keep secrets out of source control and browser code.
