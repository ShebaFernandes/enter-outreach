# Local reconciliation completed — 20 December 2026 IST

Only the user's approved local reconciliation was applied. Production was not accessed.

- Fresh encrypted backup created privately and restored into an isolated database in the existing local PostgreSQL container; all 32 table fingerprints matched before changes.
- Approved graph and protected-table fingerprints still matched the read-only preview.
- One atomic transaction disabled `demo.bd`, transferred the listed ten companies and ten foundation leads to `demo.manager`, and linked the eight domain-less aliases to their reviewed canonical identities.
- `demo.manager` is the only active local account and retains administrator access. `demo.bd` remains as disabled history; no user records/passwords/roles were deleted or changed.
- Workspace API returns 11 unique matching names, down from 19. All 52 physical company records remain. No evidence, source signal or lead-status history was moved, deleted or rewritten.
- All protected tables remain byte-for-byte equivalent by canonical row fingerprint: contacts, email drafts/revisions, approvals, templates, campaigns, recipients, messages, replies, provider usage, AI usage, suppressions, notifications, mail accounts and conversation read state. Together AI is unchanged and outside the manifest.
- Original audit rows are unchanged; deactivation, ownership/link events and a reconciliation receipt were appended.
- Only four approved tables changed: accounts_user, crm_company, crm_lead and crm_auditevent. The other 28 tables are unchanged.
- Existing local manager authentication succeeds; disabled BD authentication is rejected. Meesho and Razorpay now occur in the manager's existing board scope. This is an eligibility check, not a live board request.
- Global pause ON; both real-sending flags OFF; paid-provider and Gemini budgets zero. Free-only launcher keeps provider/OAuth keys unavailable. No source/provider requests, discovery reruns or emails were made. No scheduler was started.

Receipt ID: `93626602-cb65-4f2b-ae8b-5f6b150b566d`.

Application: http://127.0.0.1:59738/ . Backend restarted with the existing `scripts/local_free_workspace.py web` launcher.

## Rollback readiness

The existing guarded rollback preview passed immediately after application. Receipt and rollback hash are saved in `rollback-preview.json`; full applied plan, protected hashes and backup location are recorded in `applied.json` and `applied-plan.json`. Backup key is private under git-ignored `.local-backups/` and is not displayed.

Do not execute rollback without approval. Re-run its preview first; the existing tool refuses intervening business-record or protected-table changes. Its receipt restores company/lead owners and canonical links without deleting records. Separately restore `demo.bd.is_active=True` only if approved and no intervening account changes exist, and append the corresponding audit record. Never overwrite newer business data from the backup automatically.
