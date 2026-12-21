# Proposed combined Phase 3 + completed Phase 4 deployment

20 December 2026. **Prepared locally; NOT deployed.** This approval is for paused free company discovery and Settings improvements, not live outreach or paid requests.

## Reviewable release

- Target: existing dedicated Outreach host 65.1.161.196, https://outreach.enter.careers only. No Recruitment changes, purchases, DNS or OAuth changes.
- Base: currently deployed `enter-outreach-release:20261219-hunter-improvements-01`, image ID `sha256:d36f1b61a82dc0b0e1afca27e904b9e89bc1292da8dabb146798de0b90e6133a`.
- Proposed release: `enter-outreach-release:20261220-phase34-free-discovery-settings-01`.
- `release-manifest.json` pins 13 backend files and three compiled frontend assets by checksum; existing production hashes are recorded where applicable. This is an overlay on the verified base, not a full rebuild from all uncommitted workstation changes.
- `phase34-reviewed-overlay.tar.gz` and `overlay.sha256` are prepared. `Dockerfile.overlay` extends the existing image with reviewed code/assets, without installing dependencies. No credentials, .env, database export, local launcher, fixtures or test records are included. Assets/source passed a private credential-value scan.
- `phase34.env.example` contains only the proposed explicit opt-in `OUTREACH_FREE_BROAD_DISCOVERY_ENABLED=true`. Production settings default this feature OFF unless deliberately enabled. Paid authority and both sending flags remain independent and disabled.

## What automatic discovery will do

The existing worker claims Sheba's enabled account schedule in IST. Public requests remain bounded, cached and subject to durable cooldown/backoff. Matching records are saved directly using existing Company, Evidence, BusinessSignal, Lead and audit/history models. There is no new module/model/infrastructure.

| Source | Workspace behavior | Boundary |
|---|---|---|
| Entrackr RSS | Save newly reported India-based funding companies and source evidence automatically. Corrected parsing includes investor-led headlines and two explicit Indian base cities. | Only explicit company-base and recent source publication evidence; no invented website, funding completion date or hiring demand. |
| Greenhouse/Lever | Save relevant current India technical vacancies for eligible reviewed employer boards, including source URLs and actual observation history. | These check registered boards; they are not a comprehensive new-company directory. Job location does not prove company HQ. |
| Jobicy public API | Discover unknown employer candidates using a supported India location if available, otherwise a documented engineering/data-science India keyword query; strict explicit India vacancy-location matching still applies. | Current public taxonomy lacks India and live keyword results were foreign; those were rejected. Unknown employer HQ/domain remains pending review; no automatic outreach eligibility. |
| GDELT | Bounded named-company leadership, technical hiring and India-expansion news candidates, saved unverified. Shared daily successful snapshot. | External 429s remain possible. One request/day, existing Retry-After/backoff, no immediate retry, proxy or paid fallback. First-seen is not event date. |

Funding parsing demonstrably found and saved five additional companies locally (Prozo, Hylan Power One, Kello, humanizetech.ai, Skillmatics). This validates the ingestion path, not production execution. Greenhouse/Lever previously observed 11 existing matches locally. No claim of new live India hiring yield or comprehensive six-trigger discovery is made.

Existing evidence/identity/HQ review, decision-maker selection, verification and recipient approval gates remain. No contact lookup, email verification, AI draft, email approval, queueing or send is performed by free discovery. A funding company is not automatically a qualified recruitment client.

## Other included behavior

- Account-specific IST schedule, persistent last/next run, most recent ten run summaries, accurate source failures, leases/overlap prevention and restart recovery. Inactive accounts are skipped. Missed days do not trigger catch-up loops.
- Advisory direct-employer/intermediary assessment and targeted AI/ML/LLM/engineering role matching; ambiguous records retained for review. India-HQ rules and reviewed US-to-India exceptions preserved.
- Existing recurring campaign preparation connected to worker, with approved eligibility/duplicate protection and no paid drafting/automatic approval/sending. **It stays blocked while global pause is ON.**
- Existing 4/7/14-day follow-ups, cancellation/suppression and new overdue-queue review protection. Sending and mailbox processing remain gated OFF.
- Latest user-approved compact Settings: **Discovery, Integrations, Email**. Advanced tab, board-registration form and extra coverage prose remain removed. Backend safeguards are retained. Honest configured/locked/simulated status and read-only budgets; no provider balance requests. Developer simulation hidden in production. No further UI redesign.

## Compatibility and validation already completed

- Production read-only inspection: CRM migrations through 0014 applied, **zero pending migrations**. Local model state: `makemigrations --check --dry-run` reports no changes, zero pending migrations. New release has no model changes or new migration files.
- 187 targeted isolated backend tests passed: scheduling, free discovery, source fixes, ownership/canonical identity, Settings status/security, production gates, functional workflow and delivery/follow-ups. External sockets blocked; mock source/provider fixtures only.
- `VITE_OUTREACH_DATA=real npm run build` passed. Production payload has real-workspace selection. No package/dependency additions.
- Read-only production preflight saved in `production-preflight.json`: paused true, sending false, daily/monthly paid and Gemini request limits zero. One active authorised user, Sheba. Existing production source hashes and 23 business-model counts/fingerprints captured without raw data or credentials.
- Important: candidate-container import/check and migration dry-run against the actual production environment must pass after approval, before image switch. Local tests are not represented as candidate production execution.

## Exact proposed production configuration/data changes — require approval

1. Replace only the image selector for web/worker with the reviewed immutable release; retain the existing PostgreSQL volume, proxy configuration, server credentials, ownership reconciliation and API keys.
2. Add `OUTREACH_FREE_BROAD_DISCOVERY_ENABLED=true` to the existing private production environment. Keep manual provider approval false, manual allowlist empty, every paid/Gemini budget zero, PredictLeads disabled/credentials absent, worker paid keys blank and both sending flags false. Global pause stays true.
3. In the existing discovery JSON only, disable the stale `free-discovery:1` schedule belonging to the disabled former account and clear its next-run pointer. Preserve its historical run/source records, account and ownership attribution. Do not reassign any companies.
4. Enable `free-discovery:2` for active Sheba at **09:00 Asia/Kolkata** through the existing scheduling function, preserving her prior history/cooldowns. This computes the next future daily time instead of replaying missed days.
5. After preservation/security checks, perform **one initial bounded free discovery check** under Sheba's scope, only if existing cooldowns allow. No retries or cooldown reset. Report actual names/counts/source errors, including zero results if applicable. Thereafter normal daily checks continue on the server, independent of a laptop.
6. **Do not copy or merge the local database or manually import the five local companies.** Production will discover eligible records through its own source run and duplicate prevention. Prozo may be saved automatically if still present and qualifying in that source response. No guarantee of a particular result is made before execution.

## Deployment sequence after approval

1. Recheck current production base image/hash, paused sending gates, budgets, owner identity, migrations and all manifest baseline hashes. Stop if production drift requires review. Verify the existing prior image remains available.
2. Verify existing backup/health timer status and latest successful backup age. Use the existing encrypted, prefix-scoped S3 backup system; no new resource. Prepare root-private environment/Compose and discovery-schedule checkpoints for rollback without displaying credentials.
3. Build/tag the candidate overlay on the dedicated Outreach server after archive checksum validation, with no credential-bearing build context or dependency download. Verify imports, Django system checks and `migrate --plan` without starting any candidate worker or executing a provider request. Assert no migration is needed; abort on unexpected schema changes.
4. Briefly quiesce only Outreach web/worker/proxy for a consistent **fresh pre-switch production backup**. Arrange trap/finally recovery so any failure restarts the unchanged prior release. Do not leave services stopped after a rejected/failed check.
5. Run the existing backup service, verify the object's encryption metadata and checksum in `s3://enter-prod-mumbai-backups-431988153216/outreach/production/backups/`, download only this Outreach object, and restore into a new isolated validation database. Compare all application/auth/audit tables, including record hashes and current Together AI approval, with the consistent source. Confirm app login cannot access the restore database. Stop on mismatch; never restore over live production. No Recruitment object access or shared bucket-policy change.
6. Preserve old environment/Compose/schedule checkpoints; apply the non-secret free feature opt-in and approved schedule-only changes while no worker is running. Do not change paid/send/global-pause controls. Switch web first; keep worker stopped until validation passes.
7. Check HTTPS/readiness, Sheba login and anonymous/disabled/non-owner access denial. Validate Settings tabs, credential-redacted capability responses, free feature configuration, zero budgets and production simulation blocking. Compare pre-existing companies/contacts/evidence/templates/drafts/approvals/usage/suppressions with the backup checkpoint; only explicit schedule metadata may differ at this stage. No Together AI mutation.
8. Start the single production worker. Confirm restart/lease handling and saved next-run time. Run the separately included initial free check only as described above. Compare pre-existing records by ID afterward; permit only genuine new/updated source observations and their audit/run metadata. Paid and AI usage ledgers, approvals and delivery history must not change.
9. Verify existing health monitor/backup timers remain successful. Report live URL, actual automatic discovery results, next run and residual source limitations. No email, paid provider, deployment-pilot or OAuth publishing test is implied.

## Rollback

- Stop only Outreach worker/web/proxy; retain PostgreSQL and all volumes. Restore the saved root-private pre-release environment/Compose, selecting `20261219-hunter-improvements-01`, and restore only the two approved account-schedule entries from their checkpoint to prevent a surprise immediate daily run.
- Recreate the old web/proxy/worker, verify HTTPS/readiness and authentication, confirm pause ON, both sending flags OFF, zero budgets, and the old feature flag absent/false. Existing health monitor continues to expect the paused state.
- **No schema rollback is expected**: no migrations or model changes. Keep any genuinely added source records and audits unless a separate data-recovery decision is authorised; do not erase later business work or silently overwrite the database.
- If data integrity fails, stop the affected worker and retain the evidence/checkpoints. Use an isolated restored database for diagnosis; switching production to a restored database requires a reviewed recovery decision. Never `down -v`, drop production, restore over live data, reverse Phase 1 ownership, or touch Recruitment infrastructure.

## Genuine remaining limitations / blockers

| Item | Deployment effect |
|---|---|
| Explicit production feature opt-in and Sheba schedule | Included in this proposed release/configuration; until approved, expanded automation is local only. |
| Fresh consistent backup/isolated restore and baseline checks | Mandatory deployment gate, to run after approval. Prior successful restores do not substitute for the new checkpoint. |
| India hiring breadth | Not solved comprehensively. Jobicy yield is currently poor and registered ATS boards are bounded. Does not block deploying useful free funding discovery; must not be sold as all-market hiring search. |
| GDELT 429 | External limitation; caching/backoff handles it safely, but cannot guarantee news access. Does not justify paid fallback. |
| Real previous-client list / 30-day history | Still needed for those trigger types; no invented relationships or dates. |
| Human review and contact/email preparation | Remain required. Zero budgets deliberately prevent Hunter verification and Gemini use. Saved manually reviewed templates remain available, subject to recipient eligibility. |
| Combined composer approval UX | Existing unified composer combines review/approval/queue confirmation with Send and is disabled under pause. No separate approval-only UI change is included. This is a later business-workflow decision, not a free-discovery deployment blocker. |
| Live sending readiness | DKIM/custom-selector confirmation, missing DMARC, current Gmail authentication, verified recipient, safe test envelope and separate sending approval remain. OAuth External/Testing is still a durability limitation. None blocks a paused discovery-only release. |

## Approval requested

Approve this exact combined release, enabling Sheba's **free-only 09:00 IST daily discovery**, the one initial cooldown-respecting free check, and the narrowly scoped schedule correction after fresh backup/restore checks. Paid-provider/AI budgets remain zero, PredictLeads disabled, global pause ON, real sending OFF. No local data import, real emails, provider credits, DNS/Workspace changes, new infrastructure or Recruitment changes.
