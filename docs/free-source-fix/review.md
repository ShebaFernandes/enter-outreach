# Free discovery source fixes — local only, 20 December 2026

## Result

Five genuinely new company records were saved in the main local workspace using the existing funding ingestion service: Prozo, Hylan Power One, Kello, humanizetech.ai and Skillmatics. Workspace API returns HTTP 200 and 16 visible companies. Eight existing funding opportunities were detected and skipped, with no duplicate companies. See results.json for dates, India-base statements and original source links.

These are unverified funding opportunities. Dates are RSS publication/announcement dates, not asserted closing dates. No current vacancy, verified official website, decision-maker, mandate or recruitment demand was invented. Kello is an AI recruiting business and requires particular intermediary/competitor relevance review. Skillmatics is a toys/games brand, with less direct evidence of technical recruitment need.

## Fixed

- Funding parsing now supports investor-led headlines by extracting the recipient company from the explicit `India-city-based ... company has raised` opening sentence and requiring the identical name in the headline. It does not adopt the investor as the company.
- Two explicitly named Indian bases, such as Noida and Bengaluru, are supported. Foreign bases, investor geography, IPO/acquisition/planned funding, historical `had raised`, future publication dates and mismatched company names remain excluded.
- Jobicy's live taxonomy truly omits India. When absent, use only the documented public `count=50&industry=engineering,data-science&tag=India` keyword query, rather than submitting an unsupported geo slug. Every returned vacancy must still explicitly include India in jobGeo and match a relevant technical occupation. Company headquarters remain unverified. No worldwide feed, paid ATS links, token or API key is used.
- A supplied future expiry date no longer incorrectly marks a job as closed. Expired jobs are still rejected.
- GDELT uses a shared, bounded daily snapshot and at most one new request/day, retaining existing Retry-After/exponential backoff. No immediate retry, alternate host, proxy, paid fallback or cooldown reset. A 429 cannot be repaired inside ENTER; the external availability limitation remains.

## Live checks and safeguards

Read the unauthenticated public Entrackr RSS feed for diagnosis/validation. A private captured snapshot was reused for the local import, with no network calls during ingestion. The import is explicitly manual validation, not a fabricated successful scheduled run; scheduled history, next-run time and cooldowns were not rewritten. Daily discovery remains at 09:00 IST.

A bounded public Jobicy keyword research query returned four roles, all with foreign vacancy locations. None was saved. This does not demonstrate dependable India hiring coverage. No extra GDELT request was made after its 429; existing backoff remains intact.

Fresh encrypted local database export was decrypted and verified before ingestion; backup.json holds archive metadata only. Every pre-existing CRM/account model row (excluding mutable discovery settings) was compared before/after the import and was unchanged. Existing evidence, contacts, drafts, templates, approvals, Together AI, provider/AI usage and ownership records were preserved. Five new funding companies/evidence/signals/leads and expected audit records were added. No schema changes.

84 targeted backend tests passed with external sockets blocked in an isolated local database. Tests cover the corrected funding formats, false positives, Jobicy absent taxonomy, foreign matches, future/expired jobs, GDELT shared cache and 429 Retry-After preservation, scheduler/cooldown behavior and reconciliation. No frontend code changed, so no redundant frontend build was required.

Local backend/worker restarted with the existing safe launcher. Sending OFF, global pause ON, all paid/Gemini budgets zero and credentials blank in these local processes. No deployment, production changes, paid requests, emails, subscriptions or other infrastructure.

## Remaining limitations

Funding discovery now demonstrably finds previously missed companies. Free hiring coverage remains limited: Jobicy currently has poor India coverage, while Greenhouse/Lever cover reviewed registered boards. News availability remains subject to GDELT throttling. No claim of comprehensive six-trigger coverage is made. Previous-client reactivation needs genuine client records; 30-day vacancies require continuous observation; leadership/expansion/HQ need evidence review.

Official source references: [Jobicy public API and optional keyword/category filters](https://jobicy.com/jobs-rss-feed), [current location taxonomy](https://jobicy.com/api/jobs?get=locations), [existing Entrackr RSS](https://entrackr.com/rss).

## Production and recovery

Not deployed. Production release requires separate approval after review; it must retain its own data and safety gates. Local import was additive; do not restore over later work or delete the five records casually. The encrypted checkpoint is a disaster-recovery source for an isolated restore, not an automatic overwrite instruction. To roll back code, restore only the reviewed source changes while preserving unrelated uncommitted work; no migration rollback is needed.
