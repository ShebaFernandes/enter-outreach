# ENTER Outreach — simplified local MVP

Revised 16 December 2026. This replaces the enterprise-oriented proposal. Aim: a demonstrable local workflow in 3–5 working days, subject to approvals and integration access. This is a working estimate, not a commitment that live Gmail and AI authorization will be available.

## Small architecture

React/TypeScript browser → Django REST API → PostgreSQL. Docker runs only the independent outreach database. Two Django apps: accounts for users/session login; crm for companies, contacts, evidence, signals, leads and their history. Simple services hold business actions; scoped query helpers prevent data leakage. No Celery, Redis, agent frameworks, RAG, vector store or microservices.

The foundation began with the nine approved models. Milestone 2 adds only DiscoverySchedule, Campaign and CampaignRecipient for working features. One company has one lead for this MVP. Company and lead share an owner, and administrators transfer them together. Contacts, evidence and signals inherit company visibility. UUID business identifiers do not replace permission checks.

## Working milestones

| Target | Deliverable | Safety gate |
|---|---|---|
| Day 1: current review milestone | PostgreSQL, authentication/CSRF, owner isolation, compact dashboard, lead table/search/filter/sort, add company/contact/lead, status actions and scores | Verified local database; focused tests; no sending route |
| Day 2 | CSV preview/import, simple campaign recipients and follow-up offsets, templates and per-recipient previews | Dedupe, validation, scoped records |
| Day 3 | Email Studio with mock personalisation, edit/review/approval, mock history and reply classification | Approval tied to exact content revision; editing invalidates approval |
| Day 4 | Minimal outbound-message/suppression records and database-backed due-job command; mock send, replies and follow-ups | Unique send key, limits, global pause, unsubscribe/reply/bounce cancellation; ambiguous sends reconciled rather than blindly retried |
| Day 5, subject to approval | Gmail/Gemini adapter configuration and one permitted discovery source | Explicit approval before credentials, paid calls or real sending; integration tests and budgets |

Milestone 1 was approved. Milestone 2 (Discovery and Campaigns, with CSV import) is now implemented for review; see milestone-2-review.md. Milestone 2 was approved. Milestone 3 Email Studio is implemented for review; see milestone-3-review.md. Stop after Milestone 3 for review. Later rows are planned work, not implemented functionality or authorization to proceed now.

## Minimal future additions

Campaign → recipient enrollments; Template → draft version → approval; Message → send attempt/reply; FollowUp → enrollment; Suppression → normalized address; EmailAccount → encrypted OAuth credential. Add each model only with its working feature. A command claims due database jobs and checks pause, approval, suppression, reply state and sending limits immediately before sending. No queue service initially. Define ambiguous Gmail timeout handling to avoid duplicate sends.

Use Gemini for grounded drafting/classification only. Dates, scores, dedupe, limits and permissions stay deterministic Python. Begin discovery with a fictional mock feed; choose one licensed/permitted real feed after review, rather than building a provider platform. Keep future recruiter integration API-only.

## Cost and security boundaries

No live integrations or API keys are configured. Gemini pricing and contact/discovery provider fees must be checked before selection; Gmail needs approved Workspace OAuth setup/scopes. Do not purchase data or scrape restricted sites. All current companies and contacts are fictional. No AWS, production deployment, recruiter access or Git push.

The local Django secret was rotated. Its old value remains in the initial Git commit; history was not rewritten or pushed. Environment credentials are ignored and private. Do not reuse the old secret. HTTPS and production hardening, OAuth encryption, sending safeguards and scheduler are future work; no sending endpoint exists yet.

See phase-1-learning-guide.md for the request flow and local review instructions, and openapi.json for the API contract.
