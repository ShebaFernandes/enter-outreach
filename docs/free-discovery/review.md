# Free India discovery connection

18 December 2026. Existing workspace, integrations and email records retained.

## Connected

- **Entrackr RSS**: https://entrackr.com/rss — no API key or paid provider. Checks at most 50 feed items; imports up to 15 clear funding announcements per check. Requires a publication date within 30 days and an explicit India-city/company-base statement in the opening company description. Planned raises, unknown bases, foreign bases and undated items are skipped. Old funding observations become historical after 30 days.
- **Employer public job APIs**: Greenhouse and Lever, not a YC scraper. Razorpay is the verified starter company, with its official Bangalore headquarters statement at https://razorpay.com/about/ and its published Greenhouse board. Additional India boards can be registered under Find companies → Track another India company’s job board, with an official website, base evidence URL and explicit India-base confirmation.
- Job checks cover India-located AI/engineering roles. Five boards maximum per run, with additional boards rotated fairly. Up to 15 matching roles per board. This is bounded coverage, not an exhaustive India database.
- No website/domain guessed for funding companies. Missing domains display **Website needed**. A verified official website can be added in the company’s Choose contact step. Registration reuses an existing same-owner, same-name funding record with a missing website rather than creating another company.

## Workflow and safeguards

Workspace → **Find companies** opens connection status, latest counts, manual free checking, daily enable/pause and the next scheduled check. Initial discoveries stay **Needs review**. There is no automatic evidence approval, contact lookup, verification, AI drafting, email approval or email sending.

A dedicated `run_free_discovery --watch` local worker runs only free discovery. It does not invoke the older discovery providers, campaign scheduler, Gmail sync or delivery worker. Daily state, next-run timestamps, cooldown claims and last ten results are stored in existing database-backed state. No new models/migrations. Scheduled checks require this computer and local worker to be running; no system startup installation or production deployment was performed.

HTTPS certificate validation stays enabled with the existing trusted certifi bundle. Network destinations are restricted to the Entrackr feed and public Greenhouse/Lever API paths. Redirects, credentials in URLs, arbitrary hosts, oversize data and unsafe XML declarations are rejected. Provider cooldowns/backoff persist across restarts; no immediate retries or paid fallbacks.

## Live validation

- First free check: **8 funding companies + 1 hiring company = 9 new companies / 9 opportunities**. Both connected source types succeeded; 42 feed items were skipped by the bounded/freshness/identity filters.
- Daily checks enabled for the existing `demo.bd` workspace. First next run: 19 December 2026, approximately 16:30 IST.
- Repeated browser check during cooldown returned “Already checked recently. No new requests were made.”
- Browser checked: real nine-company list, funding source/date, missing-website state, source status, counts, daily controls, expandable board form and 390 × 844 mobile layout. No real record was approved or edited during browser checks.
- Frontend TypeScript/Vite build passed; complete isolated backend suite **276 tests passed**. Mock tests cover India-base versus job-location distinction, freshness, unknown/foreign rejection, no paid/email calls, duplicate reuse, scheduling/restart state, malformed source handling, closed roles and genuine 30-day observation.
- Full-record hashes of existing drafts, approvals, templates, campaigns and outbound messages unchanged. Together AI remains approved at its current revision 4. Global pause ON; EMAIL_SEND_ENABLED=False; REAL_EMAIL_SENDING_APPROVED=False.
- No paid requests, API keys, provider-credit consumption, DNS changes, deployment, recruiter-project changes or Git push.

## Limits / pending sources

YC and Wellfound automatic collection are not connected. YC’s terms restrict automated scraping and commercial reuse; public page access and robots allowance are not API permission: https://www.ycombinator.com/legal . No YC scraping connector was built. Crunchbase and Tracxn remain disconnected, pending separately approved access/costs. Entrackr RSS is a feed, not a complete funding API.

Free job-board API references: https://docs.greenhouse.io/job-board.html and https://github.com/lever/postings-api . No application submission endpoints are used.
