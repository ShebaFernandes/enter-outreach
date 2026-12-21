# Phase 2 — production deployment completed

19 December 2026, India time. Live: https://outreach.enter.careers/

Only the approved Phase 2 integration configuration was deployed. **Global pause ON; real sending OFF; all paid-provider request/spending limits zero; automatic paid usage disabled.** No subscriptions, infrastructure purchases, Recruitment changes, DNS changes, billable provider calls, real emails or Phase 3 work.

## Integration state

| Integration | Production configuration | Usage authority |
| --- | --- | --- |
| Hunter | Existing approved key privately loaded in web; source/loading match verified | Locked; empty manual allowlist and zero budgets |
| TheirStack | Existing approved key privately loaded in web; source/loading match verified | Locked; no hiring search executed |
| Gemini | Existing approved key and model loaded in web | Unavailable pending separate approval; no generation/classification executed |
| PredictLeads | No credentials transferred; keys/token remain local | Disabled |
| Worker | All paid-provider keys explicitly blank | No paid-provider/manual AI activation authority |

Credential loading is **not** a live provider-operation validation. No provider endpoint, including balance endpoints, was called during this deployment. Later live testing requires separate approval.

Production mock generation is blocked at the backend, including simulated preview fallback. Unapproved genuine Gemini generation is also blocked. Capability responses report **AI unavailable** rather than pretending Gemini is live. Templates and manual editing remain available. No API key appeared in frontend assets, API responses, tool output or Git. Private environment/checkpoint permissions are root-owned 0600; credentials were transferred only through verified encrypted SSH stdin and never placed in command arguments or the image/build context.

## Fresh backup and rollback readiness

The existing backup service succeeded. The first restore comparison detected two legitimate Sheba login/logout audit entries created while the application was still live. No code/configuration had been switched at that point. Outreach alone was placed in maintenance, a new backup was taken, and all existing audit entries were preserved.

The consistent backup was downloaded from the approved Outreach-only S3 prefix, its **AES256** encryption and SHA256 checksum verified, and restored into the new isolated `outreach_restore_phase2_locked_20261219` database. **All 32 tables matched production.** The app role cannot connect to the restore database. No live database was overwritten and no previous restore target was deleted.

- Backup: `outreach/production/backups/20261219T063929Z-29818b86-aaf7-4bac-9e7d-1b5800186951.dump`
- Bytes: 239,921
- SHA256: `23a093669cff2c037fae8159e305be4e08f8fed23439f7101c2a0d65730dc933`
- Restore validation completed: 19 December 2026, 12:10:54 IST.

Previous Phase 1 image and root-private environment/Compose checkpoints were verified and retained. **No rollback was needed.**

## Minimal release

- Image: `enter-outreach-release:20261219-phase2-integrations-01`
- Image ID: `sha256:d8fd985c8ef61e7cbd88f32512464aa3edcde7907e95536df30127b1473f0840`
- Base retained: `enter-outreach-release:20261219-phase1-ownership-01`
- [Exact release-file hashes](release-files.json)

Existing-file baselines matched the deployed Phase 1 image. The release extends that image with only the reviewed Phase 2 backend files and compiled frontend assets. Compose differs only by the reviewed worker overrides. There were **no schema migrations or business-data changes**. No new packages, frameworks or infrastructure were installed.

## Completed production checks

| Validation | Result |
| --- | --- |
| Public HTTPS / certificate | HTTP 200; verification passed |
| Readiness | `ready` |
| Existing health monitor | Success / exit 0 |
| Database, web, proxy, worker | Running; database healthy |
| Sheba password authentication | Passed privately; credentials not displayed/changed |
| Existing signed-in Chrome session | Loads workspace as Sheba |
| Anonymous / disabled account access | Blocked |
| Non-owner scope | Cannot list/retrieve Sheba's companies or retained identities; no test account created |
| Database preservation | All 32 tables unchanged against the consistent restored checkpoint |
| Active workspace | 11 unique company names |
| Phase 1 identity links | Eight retained; original ownership handover preserved |
| Meesho / Razorpay | Still owned by Sheba and eligible for permitted discovery checks |
| Together AI | Content and approval unchanged; approved revision 4 |
| Contacts, evidence, templates, drafts, approvals | Preserved |
| Provider / AI ledgers | Still 9 / 3 records; unchanged after restart |
| Hunter/TheirStack request gates | Unavailable until separately approved |
| Gemini / simulated generation | Both unapproved live use and production simulation blocked |
| API/frontend credential scans | Passed |
| Worker paid credentials | Absent |
| Discovery schedules | Not enabled, moved or resumed |

Browser review of Meesho confirms **Contact checks paused** and a disabled **Find contacts** control. Opening the company details used saved data only; no lookup was attempted.

The previously approved 97 targeted tests/build checks were not unnecessarily repeated. Deployment checks ran against the actual production configuration without contacting providers. [Machine-readable results](deployment-validation.json).

## Rollback procedure

On the dedicated Outreach host only, stop worker/web/proxy while keeping the database and volumes intact. Restore `/etc/enter-outreach/phase2-predeployment.env` to the current deployment's `.env.production` and `/etc/enter-outreach/phase2-predeployment.compose.yaml` to its `compose.yaml`, retaining root ownership and 0600 permissions. Start the retained Phase 1 image through that configuration and recheck HTTPS, readiness, global pause and both sending flags. Do not run `down -v`, reverse the Phase 1 migration or overwrite the production database.

This release requires no business-data rollback. The fresh verified off-host backup remains the separate disaster-recovery fallback. No rollback was executed.

## Next separate approval

Recommend starting with **one Hunter domain search for Meesho (`meesho.com`)**, using the existing filters and at most five returned contacts, with no retry, pagination, enrichment, verification, Gemini call or email send. Use cached results first.

The existing app reserves up to **five credits** conservatively; the expected provider charge is **one pooled credit** for up to five results under the previously checked plan/rules. Verify current free account allowance before an approved request. This live test is **not authorised by the deployment approval**, and all production spending gates remain zero until it is separately approved.

Email verification requires a separate approval after a suitable person is selected. TheirStack and Gemini validations also need their own later approvals and eligible business context; [proposed costs and prerequisites](review.md#proposed-live-validations--not-approved-or-executed). PredictLeads and Phase 3 remain untouched.

![Paid contact requests remain paused](live-phase2-locked-contact.jpg)
