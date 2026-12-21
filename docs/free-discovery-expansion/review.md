# Expanded free company discovery — local, 20 December 2026 IST

## What changed

The existing daily free-discovery run now supports discovering previously unknown employers, not just checking Meesho and Razorpay. No new UI module, framework, database model, credential, paid plan or production deployment was added.

Existing Entrackr, Greenhouse and Lever checks remain. The **public, unauthenticated Jobicy Jobs API** discovers additional employers advertising technical roles available in India; its public status endpoint monitors saved vacancies. The existing **GDELT DOC API architecture** is extended with a general India/technical hiring/CTO/engineering-expansion query rather than a fixed company list.

Official references: [Jobicy public API, attribution and fair use](https://jobicy.com/jobs-rss-feed), [GDELT DOC API](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/). Public Jobicy source links and attribution are retained. No Authorization header, API token or paid ATS/direct-link facility is used. No article, company website, YC, Wellfound or LinkedIn page is scraped.

## Six-trigger coverage

| Trigger | How it works | Evidence prerequisite / limitation |
| --- | --- | --- |
| Recent funding | Existing Entrackr RSS discovers new qualifying India-based companies. | Explicit company base and a recent dated announcement required; funding does not imply hiring. News first-seen is never a funding/event date. |
| AI / engineering hiring | Jobicy's broad India-eligible public feed discovers new employer names. Existing registered boards continue. | Technical role matching is reused. Job eligibility is NOT headquarters; new companies without HQ/domain evidence appear as candidates requiring review. Worldwide-only, sales, stale/expired or malformed feed rows are skipped. |
| Vacancy continuously open 30+ days | Saved Jobicy IDs are monitored independently of the feed window; existing board observation remains. | Real continuous observations required. Unknown/closed states and >2-day gaps break the observation period. Before creating a long-open signal, free vacancy detail must confirm the same employer/title/URL. No backfilled or invented dates. At most three eligible older detail confirmations/run. |
| New CTO | General GDELT news query extracts conservative named-company appointment headlines. | Candidate only. Company identity, appointment, event date and HQ require review. An Indian publisher is never treated as India headquarters. |
| US startup expands into India | General GDELT query detects named-company India engineering/technology-centre headlines. | Candidate only. US HQ is not inferred from a US publisher, an India vacancy, or an Indian news source. A verified US-to-India exception remains required before outreach. |
| Previous client resumes hiring | Existing reactivation matching runs on new hiring evidence for recorded previous clients. | **No real previous clients are currently recorded.** Requires the user's actual client names/domains via the existing CSV workflow. Public sources cannot establish a private ENTER client relationship. |

This expands discovery paths across the six triggers; it does not establish exhaustive coverage or guarantee new matches each day. A previous-client opportunity cannot be a genuinely unknown relationship, and a new 30-day observation cannot exist immediately without history.

## Safety and identity

- New names, source URLs, excerpts and supplied publication dates use existing Company/Evidence/BusinessSignal/Lead/AuditEvent records. Domains and decision-makers are never invented.
- Unknown headquarters uses the existing HQ-review workflow. New evidence is unverified; no email generation/approval/queueing is performed.
- A single owned name may receive unverified candidate evidence; this does not verify the external identity. Conflicting names, ambiguous identities or another owner's record are held rather than duplicated/reassigned. Canonical aliases are never relinked automatically. Existing HQ/domain/client flags are not overwritten.
- Stable source keys and the existing singleton/user locks prevent duplicates and overlapping ownership writes.
- Strict HTTPS source/path/filter allowlists; response size caps; no redirects, automatic retries, pagination, credentialed requests or paid fallbacks. Daily/source cooldowns remain enforced.
- Local-only launcher enables `FREE_BROAD_DISCOVERY_ENABLED`; it defaults disabled elsewhere, including existing production. Keys are blank in this process, paid/Gemini budgets zero, global pause ON, real sending OFF.

## Schedule and validation

- Daily time remains **09:00 IST**.
- One attempted normal validation run was **held by the existing account cooldown**. It made **no source requests**; its returned last-result data is historical, from before reconciliation, not a new failure.
- First expanded automatic check queued for **20 December 2026 at 11:42:42 IST**, after the existing cooldown. After that run, the normal next daily time resumes. See `schedule.json` and later actual Settings history for results. No cooldown was erased or bypassed.
- Local web and worker processes restarted with the expansion. Machine must remain awake and worker running; no new OS startup service or production hosting was configured.
- **81 targeted backend tests passed** (new source ingestion, scheduler, original free discovery, status security and reconciliation), external I/O mocked/blocked. TypeScript/Vite build passed.
- Fresh encrypted local backup verified; existing company IDs and all protected record fingerprints still match. Together AI, drafts, approvals, templates, contacts and provider/AI ledgers unchanged. No subscriptions, real emails, paid calls or production changes.
- Broad-source live availability and India result yield remain **pending the first cooldown-permitted run**. Do not label an implemented adapter as live-validated yet.

Evidence: `backup.json`, `preservation-before.json`, `live-result.json` (held), `schedule.json`; test log `/tmp/enter-free-expansion-tests.log`.
