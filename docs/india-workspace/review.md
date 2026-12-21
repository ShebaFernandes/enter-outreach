> Source availability update: the free Entrackr RSS and employer job-board connections are now implemented. See [free discovery validation](../free-discovery/review.md). The report below records the earlier workspace-only stage.

# India-only workspace — validation

Implemented 18 December 2026.

- One Workspace navigation item, plus existing Settings. Companies and Sent report are the two main views. Templates, replies and source information remain accessible under Options; no separate Outreach, Inbox or approval page.
- Company email opens in the existing composer. Manual writing, existing templates, mail merge, AI confirmation, evidence and follow-ups remain available. The final explicit Send action uses the existing submit, approval snapshot and delivery services in one transaction. It does not auto-send on draft creation or saving.
- Strict India company-country and explicit base-confirmation checks on workspace lists, detail access, imports, email context and sending. Unknown/foreign bases and unconfirmed old country labels are excluded without deleting records. Base confirmations use the existing audit history; no new models or migrations. India-based means company base, not merely an India job location. US-to-India expansion is excluded for this scope.
- Confirmed sent report: unique recipients, emails, companies and received replies; search, IST date range, pagination and CSV export. Default real workspace excludes mock, queued, failed and uncertain deliveries.
- Mobile company cards and responsive composer/report. Existing replies remain available in a workspace panel.

## Checks

- Complete isolated backend suite: **264 tests passed** (254 existing plus 10 workspace tests).
- Frontend TypeScript/Vite build: passed.
- Browser: disposable PostgreSQL fixture with fictional India companies and mock providers only; company-to-email, template selection/application and personalised preview, disabled sending, confirmed mock sent report and conversation access checked. Desktop and 390 × 844 mobile checked.
- Existing real EmailDraft, EmailApproval, EmailTemplate, Campaign and OutboundMessage records compared by full-record hashes: unchanged. Together AI remains approved at its current revision 4; earlier historical approvals retained.
- Global pause ON; EMAIL_SEND_ENABLED and REAL_EMAIL_SENDING_APPROVED remain False. No live email, paid API request, provider credits, deployment, DNS change or Git push.
- Screenshots ending in `-mock.png` show only the disposable browser fixture, never seeded data in the normal workspace.

## Still pending / external dependencies

- Automatic Entrackr, Tracxn, Crunchbase, Wellfound and YC Jobs connections are **not implemented or enabled by this change**. Source evidence and reviewed CSV import are available. Authorized access, licensing and supported integration methods must be established before automatic discovery. No paid access was exercised. “Lindership” still needs an exact source URL.
- Foreign/unknown-base records, including Together AI, are retained but excluded from India-only views. Existing country data may need factual review before eligible records appear. An India job location alone never confirms headquarters/base; reviewed manual additions or CSV imports record explicit base confirmation.
- Live sending still requires separate explicit approval and the existing deliverability/public HTTPS unsubscribe configuration. Existing DNS/Workspace blockers were not changed.
- Near-instant Gmail production updates remain pending. Manual sync is retained.
- This is manual, explicit sending after review; automatic background sending has not been enabled.
