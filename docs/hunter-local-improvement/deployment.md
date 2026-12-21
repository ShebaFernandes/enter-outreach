# Hunter improvements — production deployment

19 December 2026. Live: https://outreach.enter.careers/

Only the reviewed Hunter change was deployed: two backend files and compiled frontend assets, extending the retained Phase 2 image. No configuration credentials, schema migrations, packages or infrastructure were added. Phase 3 was not started.

## Release and validation

- Release: `enter-outreach-release:20261219-hunter-improvements-01`.
- Image ID: `sha256:d36f1b61a82dc0b0e1afca27e904b9e89bc1292da8dabb146798de0b90e6133a`.
- Prior image: `enter-outreach-release:20261219-phase2-integrations-01`, retained.
- Previously completed 64 targeted mock-provider tests and TypeScript/Vite build passed; not unnecessarily repeated.
- Candidate production imports and migration compatibility check passed; no migrations applied.
- Domain search has no mandatory decision-maker or seniority filters, remains capped at five personal/public-found addresses and makes only one explicitly approved request.
- Context ranking and the advisory Hunter authority signal are deployed. Cached lookup/verification, duplicate prevention, domain/professional/suppression validation, manual selection and credit approval remain intact.
- Diagnostic messages distinguish empty provider results, application-filtered contacts and provider errors. Counts, reason categories and actual credits are collapsed under Search details. Historical Meesho diagnostics remain unavailable rather than invented.
- Password authentication, anonymous/disabled-account denial and non-owner company/alias isolation passed.
- Existing eleven active companies and eight retained identities, Phase 1 ownership, Meesho/Razorpay eligibility, templates, drafts and approvals preserved. Together AI remains approved at revision 4.
- Public HTTPS returns 200, readiness passes, existing health monitoring passes. Web and worker use the approved image.
- Standing provider and Gemini budgets remain zero; empty manual provider allowlist; global pause ON; real sending OFF; PredictLeads absent; worker paid credentials absent.
- Provider/AI usage ledgers remain 10/3. No live Hunter requests, provider balance requests, credits, emails, purchases or Recruitment changes.
- API/frontend credential checks passed. Existing private server environment and Compose remain intact except the authorised release-image selector.

## Fresh backup

Backup `outreach/production/backups/20261219T070356Z-3d64fb33-5fb5-4511-ab35-bbd582b51289.dump` uses verified `AES256` encryption, size 240,247 bytes, SHA256 `714e0db58a64996033056a44430c9adf38ce3717d9f7002adee226b19b918443`. Download and checksum verification passed. Restored into isolated `outreach_restore_hunter_20261219`; all 32 tables matched production before switching. The app role cannot connect to the recovery database. No live database was overwritten.

## Rollback

On the dedicated Outreach host, restore root-private `/etc/enter-outreach/hunter-predeployment.env` to the current deployment's `.env.production` (root 0600), which selects the retained Phase 2 image. Recreate web, worker and proxy using the existing Compose deployment, retaining PostgreSQL and all volumes; verify HTTPS readiness, pause ON, sending OFF and zero budgets. The unchanged Compose checkpoint is `/etc/enter-outreach/hunter-predeployment.compose.yaml`. No schema/data rollback is required. Never run `down -v` or overwrite business data. Verified encrypted backup is the separate disaster-recovery fallback.

The first attempted backup procedure was rejected by automatic approval review before execution because success could leave services stopped. The revised procedure guarantees service restart and HTTPS validation, with restoration of the prior image on failure. It completed successfully; no rollback was needed.

Any live Hunter lookup still requires separate approval. A production deployment cannot establish whether the revised filters improve actual Meesho contact coverage without that later request.

Final post-start preservation check: all 32 production table fingerprints still match the fresh restored checkpoint. Both running web and worker image IDs match the approved release. Existing health monitor reports success; rollback checkpoint is present. See `post-start-preservation.json`.
