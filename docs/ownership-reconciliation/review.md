# Phase 1 — ownership and company identity reconciliation

Prepared 19 December 2026 (India time). **Local implementation only. Production remains unchanged.**

## Findings and exact proposed data changes

The production inspection and dry run were executed through an existing SSH connection with PostgreSQL `default_transaction_read_only=on`. No code was installed on the server and no business rows were written. No provider requests were made.

Source account: **1 / demo.bd / disabled**. Target and approving actor: **2 / sheba@enterrecruitment.com / active administrator**.

| Retained operational company | Official domain | Proposed owner change | Duplicate retained as linked history |
| --- | --- | --- | --- |
| ASTRM Intelligence Labs | astrm.in | 1 → 2 | 1 |
| Dynolt | dynolt.com | 1 → 2 | 1 |
| FreeFly | befreefly.in | 1 → 2 | 1 |
| GenWorks Health | genworkshealth.com | 1 → 2 | 1 |
| Meesho | meesho.com | 1 → 2 | 0 |
| Plush Miles | plushmiles.com | 1 → 2 | 1 |
| Plutas.ai | plutas.ai | 1 → 2 | 1 |
| Razorpay | razorpay.com | 1 → 2 | 0 |
| Solara | solara.in | 1 → 2 | 1 |
| Sugar.fit | sugarfit.com | 1 → 2 | 1 |

The [explicit manifest](production-manifest.json) identifies every company by UUID, not an inferred name match. The [production dry-run result](production-dry-run.json) includes the exact ten lead IDs, preservation hashes and plan hash:

`2e3adc769d68c3a1d81b0876d1e3dfa6ee744d103ee744ee746f5289981aed5c`

**Writes proposed after approval:**

- Change `Company.owner_id` on exactly ten reviewed records and `Lead.owner_id` on their ten foundation leads, from 1 to 2.
- Set `canonical_company_id` on eight domain-less duplicate records, linking each to its reviewed, domain-confirmed counterpart.
- Append ten ownership events, eight identity-link events and one reconciliation receipt. Do not rewrite original audit entries, reviewer IDs, actors, timestamps or status histories.
- The additive migration adds a nullable self-reference and prevents a company linking to itself. Migration alone links no companies and transfers no ownership.
- No deletion, child-record reparenting, source-key rewriting, evidence verification changes or contact/email mutations. The two records' evidence and signals retain their original IDs and company references. They represent one operational identity; the duplicate is retained history, not a second lead.

The ten reviewed companies currently have **zero contacts**, so no contacts, campaign recipients, drafts or approvals need to be moved. The tool refuses this Phase 1 plan if contacts/provider history or qualified/changed leads appear. A later complex merge requires a separately reviewed plan.

Expected current workspace result: **19 → 11 operational rows**, comprising ten reviewed businesses plus the existing unverified Squarelys candidate. The physical company count remains 52. Historical duplicate source records remain accessible through the main company’s collapsed **Retained source history** section and original read-only detail URLs.

## Root causes and local fixes

1. Funding discovery formerly looked up company/source identity only within the current owner. Sheba therefore received new copies of the former BD account's funding records. It now checks existing canonical source identities across owners, under a shared transactional lock. Another owner's record is held for authorised review, never silently adopted and never recreated. Name-only matches never trigger an automatic merge.
2. Razorpay's public starter board required exact ownership but reported every exception as “Board unavailable”. Ownership is checked before a source request and now yields an explicit ownership-review reason. HTTP, connection, response-format and processing failures have distinct safe messages; raw exception payloads are not exposed. Existing Settings results show these reasons.
3. Additional monitored boards are owner-scoped. The explicit handover makes Meesho and Razorpay eligible for Sheba while keeping this isolation rule. Tests prove both boards can then be checked with mocked source responses.
4. Retained duplicates are excluded from operational lists/audiences. Their evidence is readable as history. Company/lead/evidence/contact mutation paths reject retained identities; access remains scoped to authorised users. Original audit attribution stays intact.

No schedules are enabled, moved or resumed by reconciliation. The disabled account remains disabled. Sheba's daily schedule remains off until separately chosen. No other companies, users, templates, sending flags or Recruitment resources are changed.

## Approval gate and proposed execution procedure

**Do not execute the following production procedure until the owner explicitly approves the Phase 1 deployment and the listed data changes.**

1. Retain the existing approved release/image and configuration for rollback. Build a new release from the deployed baseline plus the reviewed Phase 1 changes only; do not blindly publish unrelated working-tree edits.
2. Enter a short Outreach-only maintenance window. Stop its worker and public web/proxy, leaving its database running. This prevents discovery, browser edits or read-state changes from invalidating the reviewed preservation baseline. Do not touch Recruitment services.
3. Take the existing approved off-host backup and verify its successful checksum. No new storage or infrastructure is required. Preserve signing/encryption configuration privately.
4. Stage the approved image; apply additive migration `crm.0014_company_canonical_company`. Use the restricted app account, not a recovery superuser.
5. Run a fresh dry run. Example inside the approved management container:

   ```sh
   python manage.py reconcile_company_ownership --manifest /approved/production-manifest.json
   ```

   Compare all IDs, counts and hashes with this reviewed plan. If any business data changed, **stop and obtain approval for the new plan**. A schema-only nullable column normalises to the same pre-migration plan; unrelated business/audit changes do not.

6. Only with approval of the matching plan, apply it:

   ```sh
   python manage.py reconcile_company_ownership --manifest /approved/production-manifest.json --apply-plan 2e3adc769d68c3a1d81b0876d1e3dfa6ee744d103ee744ee746f5289981aed5c
   ```

   The operation is atomic, locks affected records, rechecks all conditions and aborts on any mismatch. Save the returned receipt ID. The database receipt retains the precise before-state and original ownership attribution.

7. Verify the ten owners and leads, eight links, zero deletions, original source/history hashes, protected-mail hashes, Together AI content/revision and the two available owned boards. Do not invoke live Find companies or contact/AI requests merely to test the handover.
8. Start the approved web/proxy/worker only after checking pause ON, both sending flags OFF and paid automation unchanged. Confirm the normal authenticated workspace, retained source history and accurate error rendering. No automatic schedule is newly enabled.

The deployment, migration, backup execution and production data application above have **not** been performed in this task.

## Rollback procedure

Keep the maintenance window until essential preservation checks pass. For a post-apply issue:

1. Stop only Outreach's worker/web/proxy again and retain PostgreSQL/storage.
2. Using the Phase 1 management image and saved receipt ID, request a rollback dry run:

   ```sh
   python manage.py reconcile_company_ownership --rollback-receipt RECEIPT_ID --actor 2
   ```

3. Review that it restores only ten company owners, ten lead owners and eight null identity links. It does not delete audit records or overwrite email records. Obtain explicit rollback approval and use its returned hash:

   ```sh
   python manage.py reconcile_company_ownership --rollback-receipt RECEIPT_ID --actor 2 --apply-rollback APPROVED_ROLLBACK_SHA256
   ```

4. The transaction restores original owner/link fields and appends a rollback event. It refuses if affected source data, protected records or original audit entries changed after the handover. **Do not override that refusal or restore a backup over newer production data**; prepare a new delta reconciliation instead.
5. Verify preservation; revert to the saved previous app image if necessary. Leave the nullable database column in place: the previous image ignores it. Do not reverse the migration and discard identity metadata/receipts. Restart only after the original paused/sending-off safeguards pass.

No automatic full-database restore or volume deletion is part of rollback. Off-host backup is the separate disaster-recovery fallback, not the normal rollback method.

## Validation

- 231 selected affected-area regression tests passed in an isolated PostgreSQL test database: reconciliation, free/provider discovery, Opportunities, workspace, functional workflow, foundation permissions, campaign/email milestones and production configuration.
- 36 final reconciliation/foundation checks passed after tightening the legacy lead mutation path. A further focused test passed with an otherwise valid transition request, confirming that retained-history protection is the reason it is rejected. These runs overlap the 231-test selection and are not additional unique-test totals.
- Tests include concurrent cross-owner imports, no-write dry runs, exact-source matching, preservation of an unrelated approved revision-2 email, stale-plan refusal, source/owner mismatch refusal, full transactional rollback and refusal to overwrite newer observations.
- All external Python sockets are blocked by the isolated runner; provider credentials are blanked and mock providers used. No real mail or credits.
- Frontend TypeScript/Vite production build passed. Existing compact layout is retained; only error reasons and a collapsed source-history disclosure are added.
- Migration drift check reports no missing model changes; no migration has been applied to the local business database or production. Whitespace check passed.
- Production inspection/dry run only; production data, installed application and live flags remain unchanged.
