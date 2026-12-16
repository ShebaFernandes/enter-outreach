# Milestone 2 — Discovery and Campaigns

Review: http://127.0.0.1:59738/ (refresh your existing tab). Use the existing demo.bd login; passwords remain in ignored .env.demo. API docs: http://127.0.0.1:8001/api/v1/docs/ after signing into the backend.

## Try it

1. Open Discovery. Seven new fictional companies cover all seven business triggers; existing Milestone 1 signals are also shown. Search/filter, open a company to review evidence and decision-maker details, then click Run Discovery twice: repeated signals are skipped.
2. Use Manual entry, or Import CSV → Download fictional CSV template → select/paste CSV → Validate & preview → Import. Import is all-or-nothing, with row errors. Limits: 500 rows, 1 MB, UTF-8; CSV columns must match the template. Dates must include a timezone or be ISO dates. Discovery never fetches a source URL.
3. Open Campaigns → the paused “Milestone 2 demo · Funding” campaign, or create your own. Select matching company/contact rows, save frequency and follow-up offsets, activate, pause and resume. Adding the same recipient again skips it. Funding/hiring default daily; dormant clients default monthly. All eight requested campaign types exist.
4. Talent campaigns can be saved as drafts but cannot activate or select recipients. Talent-tagged companies are conservatively excluded from every campaign, including newsletters. Talent discovery stores research only, without candidate PII or implied consent.
5. Enable Scheduled discovery and choose daily/weekly/monthly. Its first run is due immediately; the running local scheduler checks every 30 seconds. Last/next run appear on refresh. Disable the checkbox to stop future discovery for your account.

## How it works

The same Company, Contact, Evidence, BusinessSignal and Lead records power Discovery. Only three small new tables were added: DiscoverySchedule, Campaign and CampaignRecipient. No new Django apps, services outside Django or infrastructure were introduced. Per-user discovery settings and ownership scopes keep BD records private. Evidence stays unverified until administrator review; “mock verified” email status is explicitly simulated, not a mailbox verification result.

Dedupe: normalized company domain, case-insensitive contact email per company, and company + trigger + canonical source URL for signals. Tracking query parameters and URL fragments are ignored. Existing records/evidence are preserved on repeat imports; new evidence must use a distinct source URL when it represents another event of the same type. Conflicting company ownership blocks manual/CSV imports; mock runs skip unavailable companies without exposing their records.

Campaign audiences persist independently of cadence. Database constraints prevent duplicate contact ids or normalized email snapshots within a campaign; locks prevent concurrent requests from adding duplicates. Changing contact email, campaign frequency or pause state does not reset enrollment. This is audience dedupe, not a claim that future Gmail sends are already protected: actual send idempotency, approval enforcement, global cross-campaign cooldown/suppression and provider-timeout reconciliation must be added with the email milestone. No sending route exists now.

Campaign recipient lists are scoped again to current company ownership. Audience matching uses the corresponding trigger; newsletters allow general contacts except invalid addresses and talent-tagged companies. Unverified/mock contacts are selectable for planning, never approved for sending by that selection.

The scheduler is a normal Django management command with database row locks. Due discovery and the next-run timestamp commit together; a competing scheduler cannot run the same due schedule twice. Monthly dates use the next calendar month, clamped at month-end. Stored dates are UTC, displayed in the browser's local timezone. Cadence is for discovery/configuration only; no recurring send jobs are created.

```sh
# From the project root; run once instead of starting a second watcher if one is already running.
backend/.venv/bin/python backend/manage.py run_discovery_scheduler --watch --interval 30
# One tick, suitable for a future local OS scheduler:
backend/.venv/bin/python backend/manage.py run_discovery_scheduler
```

Current local sessions: Django on 8001, React on 59738 and scheduler polling every 30 seconds. These are development processes and must be restarted after closing the session or restarting the computer. The scheduler does not install an OS service.

## Validation

41 tests passed on isolated PostgreSQL test_enter_outreach_phase1 (1.830 seconds). Covers the Milestone 1 safeguards plus seven triggers, normalized dedupe, CSV preview/atomic import/errors/ownership conflicts, forged verification, future dates, campaign defaults/edits/matching, audience snapshots/dedupe, direct endpoint isolation, candidate blocking, schedule scope/due/month-end behavior, CSRF and concurrent schedule/audience requests. PostgreSQL migration applied; migration drift check reports no changes. React TypeScript + Vite build passed. Live HTTP smoke through the frontend proxy passed discovery, repeat-run dedupe, campaign creation, recipient selection/repeat skip, activate/pause, schema and readiness. Authenticated browser interaction was not automated; the browser login page was verified. Review these visual flows manually.

Main changes: crm/models.py, migration 0002, discovery.py, discovery_views.py, campaigns.py, scheduler command, model serializers/admin, API routes, milestone tests, frontend Discovery.tsx/Campaigns.tsx/api.ts and existing shell/styles. OpenAPI is updated. Existing records and uncommitted project files were preserved. No Gmail connection, emails, paid calls, scraping, recruiter changes, deployment or push.

## Providers to consider later — checked 16 December 2026

**Company discovery: Crunchbase API**, initially for funding/company profiles. API access requires a licensed package and provisioned key. Pricing is custom by use case, volume and dataset; a web subscription price is not an API quote. Request a written API license/price before approval. This is a proposed starting funding source, not coverage of all seven triggers; hiring and internal-client/consent signals still need permitted/manual data. [Official API FAQ](https://support.crunchbase.com/hc/en-us/articles/32319290128019-Crunchbase-API-FAQ), [key/access instructions](https://data.crunchbase.com/docs/make-your-first-api-request).

**Contacts: Apollo API**, for decision-maker search/enrichment. Needs an Apollo workspace plus API key (or supported OAuth scopes); endpoint access and quotas depend on plan. Free-plan search/enrichment requires a work email. Standard people enrichment currently costs 1 credit for demographic/email data, with phone data adding 8 credits; waterfall lookups can cost more. For an illustrative 100 standard email enrichments, budget about 100 credits when chargeable results are returned, plus the applicable subscription/credits purchase. Email validation is separately up to 1 credit per email and requires a unified-credit workspace. Exact dollar cost and entitlements must be confirmed for ENTER's chosen plan; no universal per-credit dollar price is assumed. [API access](https://knowledge.apollo.io/hc/en-us/articles/4416173158541-Automate-Your-GTM-with-Apollo-API), [credit costs](https://docs.apollo.io/docs/api-pricing), [email validation requirements](https://docs.apollo.io/reference/validate-emails-and-phone-numbers), [plans](https://www.apollo.io/pricing).

Neither provider is connected. No credentials or subscription purchase is needed to review this milestone.
