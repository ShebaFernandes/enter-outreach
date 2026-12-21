# Functional completion and validation

18 December 2026. The compact Outreach/Inbox layout is retained.

## Fixed

- Discovery regressions: the Greenhouse/GDELT test fixture inherited a configured Lever company from the local environment. It now explicitly isolates Lever configuration. All original exact call-count, deduplication, cooldown and error assertions remain; production discovery adapters and Opportunities behaviour were not removed or bypassed.
- Lifecycle: new/generated and edited emails remain Draft until explicitly submitted. Only Pending approval revisions can be approved. Saving changed approved content creates a new revision and invalidates its approval. Sent content remains immutable. Status filters distinguish approved unsent emails from sent deliveries.
- Replies: persisted reply drafts reuse the existing email review and outbox pipeline. They require explicit submission, approval and Send. The original authorised account, Gmail thread ID, incoming Message-ID, In-Reply-To and References are retained. Missing threading data, wrong sender accounts, stale approval, suppression and disabled live gates block dispatch. Reply sends do not generate new automated follow-ups.
- Inbox: per-user database read state, actual unread conversation counts, read/unread actions, exact conversation navigation, current message previews/times, persistent reply drafts, chronological history, manual correction/history and BD notification acknowledgement work. Unread state is local to this workspace; it does not change Gmail labels or request broader OAuth scopes.
- Campaigns: persistent next/last run times, a monthly schedule anchor, template selection and execution history are available. Active frequency edits recalculate the next run. Runs select newly eligible contacts from qualified, reviewed Opportunities; previous-client reactivation also requires the previous-client record. Cross-campaign enrollment checks, suppression, bounded batches, transaction locks and stored due times prevent duplicate runs and repeated audience enrollment. Interrupted local preparation rolls back; recorded failures advance to the next cadence rather than immediately retrying.
- Campaign preparation uses local reviewed records and optional template mail merge. It never calls discovery/enrichment providers, paid AI, queues mail or approves mail automatically. Every prepared email still requires review and explicit sending.
- Follow-ups: days 4/7/14 remain approval-gated. Replies, unsubscribes and permanent bounces deterministically cancel pending follow-ups. Manual correction never removes suppression or resumes cancelled outreach.
- Options groups supporting evidence, generation/merge controls and follow-up settings. More contains working read/unread, company details, notification and correction controls. Technical details remain collapsed. No Outcome dashboard or unsupported send placeholder was introduced.

## Validation

- Complete backend suite: **247 tests passed**, 32.530 seconds, isolated PostgreSQL test database, subsequently removed.
- Repeatable command: `backend/.venv/bin/python scripts/test_isolated.py`.
- Test process uses mock defaults, disables live approvals, removes provider credentials from its settings and blocks external Python socket connections. Individual provider-response unit tests use mocks. No external paid request or real delivery was made.
- Existing regression assertions were retained. Older review/delivery fixtures now explicitly submit drafts before approval, and edited-draft assertions reflect the new Draft state. New tests separately assert that approval without submission fails.
- Added coverage includes draft submission/stale revisions, edited approval invalidation, sent filters, same-thread reply delivery, missing threading headers, original-account checks, pause/suppression, persistent per-user unread state and scope, daily funding/hiring, monthly previous clients/month-end anchors, active frequency changes, rollback/restart recovery and restricted-worker isolation.
- Browser: a separate local frontend and temporary Django live-test server used only disposable fictional `.example` data and separate cookies. The normal Generate → Draft → Submit → Approve → Send → Sent → exact Inbox conversation flow passed. A simulated incoming reply was classified, all 3 follow-ups were cancelled, a manually written response was submitted/approved/sent in the same conversation, and history, read/unread counts/filter, manual classification correction and BD notification acknowledgement worked. The temporary servers/tab and test database were removed afterward.
- TypeScript/Vite build passed. Django checks passed, no migration drift, and `git diff --check` passed. The API contract was regenerated.
- Migrations 0011/0012 were applied locally. Before/after checksums match for **all 16 pre-existing drafts and all 8 approval records**. Together AI remains **approved at revision 2**, unchanged. Existing records were not replaced with test data.
- Final safeguards: global pause **ON**, `EMAIL_SEND_ENABLED=False`, `REAL_EMAIL_SENDING_APPROVED=False`.

## Remaining functional gaps

None identified in the requested functional scope. This is a local, mock-validated completion, not approval to send live mail or deploy.

## External dependencies and live testing

- The recorded public HTTPS unsubscribe endpoint and DKIM/DMARC deliverability work still need resolution and verification before live outreach. No DNS, Workspace or deployment changes were made.
- Live Gmail threading/delivery and real follow-up timing require a separately approved end-to-end pilot. Existing imported replies without an incoming Message-ID require an authorised Gmail sync before they can be answered; sending fails closed until threading metadata is available.
- Live Gemini classification/drafting and credit-based discovery/enrichment still require explicit paid-request confirmation and the existing shared limits. Campaign schedules do not grant that approval.
- The previously identified restricted real test-send script remains outside this task and should be retired before production.

## Worker mode and automatic review

Automatic approval review rejected restarting the unrestricted worker because it could call live providers. A tested `--local-only` mode is running instead: it skips discovery, excludes Gmail polling and real delivery, and permits only local campaign preparation and fictional mock processing. Global pause remains ON. Unrestricted polling was not restarted, and no provider-credit use was authorised.

No paid API calls, provider credit consumption, real emails, DNS changes, deployment, Git push or separate recruiter-project changes were performed.
