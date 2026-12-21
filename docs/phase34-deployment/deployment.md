# Combined Phase 3 + Phase 4 — production deployment completed

20 December 2026. Live: https://outreach.enter.careers/. **Paused discovery-only operation; real outreach is not authorised.**

## Release

Approved overlay deployed on the existing dedicated Mumbai Outreach host. Running web/worker: `enter-outreach-release:20261220-phase34-free-discovery-settings-01`, image ID `sha256:068e7ce1eb40f3706e776e36d7cd6802b14345b4076ba8c1fa5884d74107efd8`. Previous Hunter-improvements image retained. Only the reviewed 13 backend files and three compiled frontend assets were packaged; no dependencies, models or migrations were added. Existing schema through crm.0014 already matched; migration checks passed. No local database/fixtures were copied into production.

## Backup, restore and safe recovery

The first consistent encrypted backup restored into `outreach_restore_phase34_20261220`; all 32 tables matched and the app role could not connect to that database. A deployment validator then encountered its obsolete expectation of 11 visible companies; actual production already contained 16, including the five previously authorised TheirStack results. Services were automatically restored to the prior healthy image/configuration before any schedule activation. No records were removed to satisfy that check.

The operator validator was corrected to compare the actual current 16-company names/count rather than the obsolete snapshot. The retry retained the original rollback checkpoint and verified a new consistent backup in a separate restore target:

- Backup object: `outreach/production/backups/20261220T065101Z-48c4c2e9-a70b-4933-ab25-9020e4962963.dump`.
- Encryption: AES256; bytes 254,782.
- SHA256: `6395b0f3eff058e326567c585ed6cfad4e5f2073b27b60bf052c9191a2aee8ae`.
- Isolated database: `outreach_restore_phase34_retry_20261220`; **32 tables matched**, app CONNECT denied.
- Verified at 06:51:23 UTC / 12:21:23 IST.

Only the existing approved Outreach S3 prefix was used; no Recruitment object was opened/changed and no shared bucket configuration was changed. Normal existing backup storage/request usage applies; no infrastructure was purchased. Fresh restoration and the initial automatic return to the healthy previous release both completed.

## Initial approved free discovery

Exactly one initial production source run, completed **20 December 2026 at 12:23:17 IST**. Saved five new funding companies/evidence/signals directly to production Workspace. Existing source/account cooldowns were not erased or bypassed; no provider retries or paid fallback.

| Company | Reported India base | Announcement publication date | Status |
|---|---|---|---|
| Prozo | Gurugram | 18 Dec 2026 | Funding evidence needs human review; official website not auto-guessed |
| Hylan Power One | Bengaluru | 17 Dec 2026 | Funding evidence needs human review |
| Kello | Bengaluru | 16 Dec 2026 | Funding evidence needs human review; AI recruiting business warrants relevance/intermediary review |
| humanizetech.ai | Noida/Bengaluru | 15 Dec 2026 | Funding evidence needs human review |
| Skillmatics | Mumbai | 14 Dec 2026 | Funding evidence needs human review; technical hiring not established |

All five retain original Entrackr URLs and supplied publication dates. These dates are not claimed as funding-closing dates. No AI/ML vacancy or recruitment mandate is inferred from funding. None was automatically qualified, assigned a contact, drafted, approved or queued. Prozo's earlier researched domain/contact were not silently copied from chat or the local database; its AI/ML vacancy remains unconfirmed.

| Source | Actual outcome |
|---|---|
| Entrackr RSS | Five new companies/opportunities; eight existing funding records skipped. |
| Greenhouse / Lever | Eleven existing technical matches observed: Razorpay 1, Meesho 10. No duplicate opportunities added. |
| Jobicy vacancy monitoring | No saved Jobicy vacancies to monitor. |
| Jobicy public jobs | Supported India keyword search returned seven records; all rejected by eligibility/role/date checks. No eligible new company saved. |
| GDELT | HTTP 429. Error recorded; no retry or paid fallback. |

Overall status is correctly **partial**, not a claimed all-source success. **19 existing opportunities recognised**; Workspace grew from 16 to **21** visible companies. A replay of one existing funding identity through the ingestion function returned duplicate=1 without creating any row or making a network request. No duplicate canonical company/kind/source-key combinations were found.

## Scheduling

- Active user: Sheba (`sheba@enterrecruitment.com`, retained account ID 2).
- Enabled: daily **09:00 Asia/Kolkata**.
- Next run: **21 December 2026, 09:00 IST**.
- Last run/history: initial result saved in Sheba's existing history and visible in Settings.
- Former disabled account's stale schedule disabled, next-run pointer cleared; its prior history remains intact.
- Worker running with persistent database schedule and restart policy; no missed-day catch-up loop.
- Only the local laptop worker was stopped after cutover to prevent duplicate scheduled development checks. Local database/frontend/backend and all their records were left intact.

## Preservation and safeguards

All 32 production tables matched the fresh isolated restore before schedule activation. After the initial free run, every pre-existing CRM/user row was still present. Sixteen protected model groups (including accounts/contacts, templates, campaigns/recipients, drafts/approvals, Gmail accounts, outbound/reply history, suppressions, notifications and usage ledgers) were compared and remained unchanged. Existing Company and AuditEvent rows also remained unchanged; expected new source/schedule/audit records were appended.

The only existing source-record changes were source observation updates: eleven employer Evidence rows received current excerpts and lost previous verification, requiring renewed review; BusinessSignal summaries/last-seen/active fields were updated as appropriate. No old evidence row was deleted. One observation period reset instead of inventing uninterrupted vacancy age. This is normal source-refresh behavior and must not be described as preserving old verification status unchanged.

Together AI remains **approved revision 4**, with its original content/history unchanged. Phase 1 ownership/canonical links preserved, including eight retained aliases. ProviderUsage remains **13** rows and AIUsage **4** rows, unchanged by this deployment/run. No paid-provider request or message delivery occurred.

Production web and worker both remain globally paused for outreach; `EMAIL_SEND_ENABLED=False`, `REAL_EMAIL_SENDING_APPROVED=False`. All daily/monthly provider/Gemini limits and budgets remain zero. Empty manual paid-provider allowlist; Gemini usage unapproved; production simulation blocked; PredictLeads credentials absent/disabled. Worker paid-provider keys absent. Free discovery does not invoke contacts, verification, Gemini or Gmail. Recurring preparation remains blocked while globally paused; overdue email backlog safeguards are deployed but no delivery worker branch was enabled.

## Validation

- Approved local release checks: 187 isolated targeted backend tests and real-data frontend build passed. No unnecessary full-suite rerun or paid integration test.
- Candidate production imports/system compatibility and migration checks passed without schema changes.
- Actual password authentication passed privately; anonymous, disabled-user and non-owner access denied. No new users/passwords/permissions were created.
- Workspace/API visibility passed for all five new companies; UI shows 21 companies.
- Employer assessment: Meesho/Razorpay are direct-employer candidates; CHC possible intermediary; AKS ProTalent/SYMPHONI HR manual review. No automatic qualification. Relevant AI/LLM/backend/full-stack/MLOps matching accepted, sales/recruitment/product matching excluded in production pure-function checks; broader fixture tests already passed locally.
- Browser verified the simplified **Discovery / Integrations / Email** tabs; Discovery ON, 09:00 IST, correct last/next run and latest history (5 new / 19 existing); paid providers configured/locked or disabled with zero budgets; real sending OFF and global pause ON. No settings changed through the browser and no extra Find companies/Sync requests clicked.
- HTTPS readiness returns ready; database healthy; web/worker/proxy running on approved release; existing health service success/exit 0; backup and health timers active.
- UI screenshots saved: live-workspace.png, live-discovery.png, live-integrations.png, live-email-safety.png, live-prozo.png (when present).

## Remaining limitations

Free hiring discovery is still bounded to reviewed ATS boards and Jobicy's current limited India coverage. GDELT's external throttling remains. Previous-client opportunities require actual client records; 30-day opportunities require genuine observation history. New funding records still require evidence/domain/relevance review, suitable decision-maker selection and separately authorised email verification before outreach preparation. Paid AI/contact automation is intentionally unavailable at zero budgets.

This release does not resolve sender DKIM/custom-selector confirmation, missing DMARC, Gmail Testing-token durability, current no-send Gmail authentication validation or the separately approved live-email pilot. It does not change the existing combined-composer approval UX. Near-instant Gmail updates remain pending. No real outreach is enabled.

## Rollback

On the dedicated Outreach host only, stop worker/web/proxy while retaining PostgreSQL and volumes. Restore `/etc/enter-outreach/phase34-predeployment.env` and `/etc/enter-outreach/phase34-predeployment.compose.yaml` (root 0600), selecting the retained `20261219-hunter-improvements-01` image. Restore only `free-discovery:1` and `free-discovery:2` entries from `/etc/enter-outreach/phase34-predeployment-schedules.json`, preserving all other current discovery/source state, business data and audit history. Start the old web/proxy/worker, recheck HTTPS/authentication and paused/zero-budget gates.

No schema rollback is required. Retain the five genuinely discovered companies and their evidence; do not blindly overwrite the live database or delete later work. The verified backup is an isolated disaster-recovery fallback, not permission to restore over production. Never `down -v`, change Recruitment resources or delete shared S3 objects.

Evidence: candidate.json, backup_restore.json, deployment_validation.json, switch.json, initial_discovery.json, release-manifest.json, plus root-private server checkpoints/operator logs under `/var/lib/enter-outreach/phase34-*`.
