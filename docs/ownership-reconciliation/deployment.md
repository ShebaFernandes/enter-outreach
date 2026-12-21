# Phase 1 production deployment — completed

19 December 2026, India time. Live: https://outreach.enter.careers/

Only the explicitly approved Phase 1 release and reconciliation were applied. No Phase 2 work, provider requests, real emails, Recruitment changes, DNS changes, infrastructure purchases or Git push.

## Deployment and data result

| Check | Result |
| --- | --- |
| Fresh approved-plan comparison | Exact match before deployment and again after the additive migration |
| Approved plan | `2e3adc769d68c3a1d81b0876d1e3dfa6ee744d103ee744ee746f5289981aed5c` |
| Company / lead handovers | Exactly 10 + 10, former disabled BD account → Sheba |
| Retained duplicate links | Exactly 8; no child records reparented |
| Active workspace | 11 rows / 11 distinct names; previously 19 rows |
| Physical companies | 52 retained; zero deletions |
| Discovery eligibility | Meesho and Razorpay are owned by Sheba and included in her permitted board selection |
| Historical attribution | Original audit/history rows unchanged; 10 handover events, 8 identity-link events and 1 receipt appended |
| Contacts, evidence, signals, drafts and approvals | Verified unchanged against the fresh restored backup |
| Together AI | Content unchanged; approved revision 4 retained |
| Production settings | Exact predeployment content retained except the release-image setting |

Receipt: `066cb8a6-07b2-4f20-b796-333d4620a6b0`.

Applied additive migration: `crm.0014_company_canonical_company`. Existing evidence, source keys, review actors, dates and email relationships were not rewritten. The duplicate rows remain read-only history under their original IDs.

## Backup and restore before application changes

The existing encrypted off-host backup service completed successfully. Downloaded only the new object from the approved Outreach prefix, verified AES256 encryption and its SHA256 checksum, and restored it into `outreach_restore_phase1_20261219` on the existing PostgreSQL server. All **32 tables** matched production before migration/application changes. The application role has no CONNECT permission to the isolated restore database.

Backup object: `outreach/production/backups/20261219T061639Z-3fe86b64-ae07-406b-b8ee-1096cea12fa6.dump` (213,511 bytes).

SHA256: `ce87c6e588899722a666f7737b4607ba364c969b0c31aa569fd11d3557080ea2`.

The verification comparison was corrected to support tables without an `id` column; the same completed restore was then checked successfully. No production restore or overwrite occurred.

## Release isolation

The nine modified existing backend files were compared with the deployed image's original files; their baseline hashes matched. All unchanged frontend build inputs matched the previous release archive. A minimal image extends the existing immutable production image and copies only the reviewed Phase 1 backend changes and compiled frontend assets. No dependencies or frameworks were installed.

- New tag: `enter-outreach-release:20261219-phase1-ownership-01`
- New image: `sha256:bbc6228207d3d023e535676d3b207603fb45045788f01a156c4a0948bac45ed7`
- Previous tag retained: `enter-outreach-release:20261218-outreach-paused-01`
- [Exact release-file hashes](release-files.json)

The dedicated Outreach web/proxy/worker were stopped for maintenance; its PostgreSQL and storage stayed intact. The new services were started only after preservation and safety checks passed. No Recruitment service was operated on.

## Post-deployment validation

- Public HTTPS returned 200 with successful certificate verification; readiness returned `ready`.
- Database, web, proxy and worker are running; existing health-monitor service completed with success / exit 0.
- Sheba's existing password authenticated privately against the production backend; no credential was displayed, changed or exported.
- Official ENTER Chrome session loads the authenticated workspace as Sheba and displays 11 companies with no duplicate names.
- Production API scope checks passed: anonymous and disabled users blocked; an unsaved non-owner BD test principal could not list or retrieve Sheba's canonical or retained records. No test account was created.
- Canonical company details expose retained source history; original retained detail URLs remain readable to authorised users.
- All 32 tables were checked against the restored backup after reconciliation: only the precise Company/Lead changes, 19 appended audit events and one migration row differed. Protected-data hashes were rechecked after startup and still matched.
- ProviderUsage remains 9 and AIUsage remains 3, unchanged from the predeployment baseline. No live source refresh was invoked to test eligibility.

## Safeguards and rollback

Global pause **ON**. Both real-sending flags **OFF**. Paid-provider keys absent and budgets disabled. Sheba's daily discovery remains **OFF**, and the former BD account remains disabled. No schedules were transferred or resumed.

No rollback was needed. The previous immutable image, fresh off-host backup, original root-private configuration checkpoint and database reconciliation receipt are retained. The [reviewed rollback procedure](review.md#rollback-procedure) remains applicable; the owner's deployment approval also authorises a safe rollback if deployment validation fails. A rollback must refuse to overwrite intervening business changes. Do not delete volumes, reverse the additive migration or restore over the live database.

[Machine-readable validation](deployment-validation.json).

![Live workspace after Phase 1](live-phase1-workspace.png)
