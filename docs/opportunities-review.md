# Opportunities local review

Open http://127.0.0.1:59738/ → Opportunities.

- Companies: four database-backed filter metrics; real records by default, optional Demo only / All records. Search, trigger/status filters, sorting and pagination.
- Discovery: one row per company; expand for individual signals. Run, CSV, manual entry and the existing daily scheduler remain available.
- Shared 530px drawer: Overview, Signals, Contacts, History. Evidence review requires an administrator and a review note. Qualification alone does not make a company ready.
- Ready requires active reviewed evidence, BD qualification, selected/confirmed decision-maker, matching professional domain, recent Hunter verification, no suppression or candidate restriction. Accept-all/unknown/mock/stale verification is blocked. Prepare Outreach enrolls the existing contact in an existing campaign; it does not draft or send.
- Previous-client CSV headers: `company_name,domain`; optional `country,sector,greenhouse_board,lever_board`. It marks supplied companies as prior clients and creates reactivation signals from their active hiring evidence. It does not assume every imported client is hiring. Known board tokens can also be edited in Overview.
- Evidence changes recalculate the lead score. Provider observations retain individual source URLs and job IDs, reset continuity after a gap/reopening, and never infer original posting dates. Daily observations must accrue before 30+ day signals exist.

## Live versus tested with fixtures

- Greenhouse live check: 15 existing signals across Together AI, Scale AI and Databricks, all duplicate-safe. Existing evidence remains unverified until administrator review.
- Lever public API: Spotify board responded with an empty list. This verifies API transport only, not non-empty live ingestion. Non-empty ingestion/closure/deduplication are tested with provider-shaped fixtures.
- GDELT: prior application run returned HTTP 429; a single free diagnostic subsequently returned HTTP 200. The upstream cause of intermittent 429 responses is unconfirmed. Shared database cooldown (one hour), six requests/day, exponential backoff across later runs and Retry-After handling prevent immediate retries or user-based bypass. Searches known company identities for candidate funding, CTO/engineering leadership and US-to-India expansion headlines. It does not guess a company's domain from a publisher URL or claim market-wide discovery. Broader new-company hiring discovery uses the separately gated TheirStack adapter.
- Hunter: subsequently approved domain search for together.ai returned HTTP 200, one actual contact (Vipul Ved, Cofounder), actual usage 1 shared credit. The user selected Vipul as primary and separately approved email verification. Hunter verification returned HTTP 200, verified, actual 0.5 credit. Total actual Hunter usage: 1.5 shared credits. No additional Hunter search or TheirStack search was made. TheirStack: one explicitly approved request returned HTTP 200, five companies and five hiring signals; estimated five free credits. A separately approved revised AI/ML/Python/Backend/Full-Stack search also returned HTTP 200: five results, three new companies, four saved signals, one closed posting skipped, estimated five additional credits. Total estimate across the two approved searches: ten credits. Source evidence remains unverified and may represent intermediary employers; review before qualification. Both keys are configured privately. Automatic credit-consuming requests remain disabled.
- Opportunities live pilot passed for Together AI: real hiring source reviewed through the existing administrator role, BD qualification, primary contact selected by the user, Hunter email verification, and duplicate-safe Prepare Outreach (HTTP 200 twice; first added one recipient, second skipped the duplicate). A draft active-hiring campaign, Together AI · Hiring pilot, holds the existing contact. No email draft, outbound message or additional provider request was created during handoff. This validates the one-company Opportunities path, not production readiness or the separate sending workflow.

- Public news alternatives: live HTTP 200 operations saved four real candidate signals: Mnzil funding (PR Newswire software RSS, published 17 December 2026), Stavtar CTO appointment (official newsroom, publication date unknown), Harness India engineering expansion (official announcement, published 24 December 2025), Kapture funding (official announcement, published 30 June 2026). All remain unverified. Historical announcements are labelled and cannot satisfy the 90-day readiness rule. These are bounded company watchlists/public feeds, not comprehensive market-wide discovery. Official pages respect robots restrictions and metadata exclusions; only headline/summary/link metadata is stored.
- News sources have shared hourly cooldown and four calls/day/source; failures persist, respect Retry-After and back off without automatic retries. Configure `DISCOVERY_NEWS_SOURCES` / `DISCOVERY_NEWS_COMPANIES` in Django settings to extend the permitted watchlist. No API keys or subscription are required for these configured sources.
- Continuous 30-day observation, gap/reopening resets, previous-client import/matching and closure handling passed isolated PostgreSQL tests. Real 30-day observations have not yet elapsed. No actual ENTER client CSV was supplied: import `company_name,domain` with optional board tokens to validate real reactivation coverage. No real company was arbitrarily marked a previous client.
- Together AI pilot snapshot is unchanged. Hunter and TheirStack usage counts remain two each; no additional provider credits were consumed.

## Provider setup and credit controls

1. Hunter: create a free account, obtain a key at https://hunter.io/api-keys and add `HUNTER_API_KEY` to the root `.env`.
2. TheirStack: create a free account, obtain a key at https://app.theirstack.com/settings/api-key and add `THEIRSTACK_API_KEY` to `.env`.
3. Check the allowance and overage/billing status in each provider account before approving a request. Free allowance and credit units vary by provider plan; do not purchase a subscription.
4. Restart the local Django backend after key changes. Browser controls never return keys.
5. Contacts → Find contacts: explicit approval reserves up to 5 credits for up to 5 found business contacts. Verify email: separately approved request reserves up to 1 credit. Imported contacts are not automatically verified or confirmed decision-makers.
6. Discovery → Broader search: one confirmed TheirStack request, at most 5 AI/software engineering jobs in India/US; reserve 5 credits. No credit requests run in the scheduler.
7. Pilot limits: `OPPORTUNITY_PROVIDER_DAILY_REQUESTS=5` per provider; `OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=20` per provider. Global DB locking, 60-second per-user/provider interval, durable reservations and no automatic retries. Unknown charge outcomes retain the reservation; reconcile manually rather than resending. Credit values are estimates unless returned by provider headers and are not a provider-side billing cap.

Public discovery runs through `backend/.venv/bin/python backend/manage.py run_discovery_scheduler --watch --interval 30`. Run only one local instance. This is a local worker; it stops when the process/computer stops. No new infrastructure is introduced.

SPF/DKIM/DMARC, Gmail sending, email studio and inbox behavior are outside this change. Global pause and both real-sending gates remain off/on respectively: pause **on**, sending **off**. Reply classification remains mocked. No deployment or push.

## Validation

- Isolated PostgreSQL regression: 186 tests passed in 21.230s, including news parsing, candidate classification, historical-date readiness, concurrent provider claims, cooldown/daily limits, duplicate prevention, scheduler failure persistence, continuous vacancy observation and previous-client matching.
- Final Opportunities focused checks: 38 passed in 6.954s after final refinements. TypeScript/Vite build passed.
- Migration 0009 applied locally; no pending model changes. OpenAPI regenerated.
- Global pause ON; real sending OFF; no Outreach changes, paid requests, deployment or push in this discovery completion.

## Final UI review

Companies and Discovery remain separate. Companies uses database-backed Companies / Needs review / Needs contact / Ready for outreach metrics and backend-derived next actions. Discovery has evidence columns, grouped signals, recent-default and explicit historical/demo filters, a compact schedule and collapsed source details (Hunter remains in Contacts). Overview shows one next action and readiness checklist; campaign selection appears only when ready. Existing handoffs open their existing campaign without enrolling again. History groups discovery activity for display; audit records remain intact. Previous-client imports have a downloadable template, upload, no-write preview and explicit confirm; raw CSV is optional advanced input.

Final regression: 192 PostgreSQL tests passed in 22.582s. Final focused checks: 27 passed in 5.795s after the CSV message refinement. TypeScript/Vite build passed. Desktop, 768px tablet and 390px mobile browser checks passed. Together AI pilot snapshot unchanged; Hunter/TheirStack usage records unchanged; pause ON and real sending OFF. Production blockers described above remain, including limited news coverage, elapsed vacancy observations and real previous-client data.
