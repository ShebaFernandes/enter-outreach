# Local ownership reconciliation preview — 20 December 2026 IST

**Read-only inspection. No changes applied. No provider requests. Production untouched.**

Database-enforced read-only transaction on `enter_outreach` at `127.0.0.1:5434`. Existing protected-table, affected-graph, user and audit fingerprints were compared before/after and remained identical. Global pause ON; both sending flags OFF; configured provider budgets zero. The running free-only launcher additionally removes provider credentials and sets all paid/AI budgets to zero.

## Confirmed causes

- The latest saved Entrackr snapshot contains eight candidate source URLs. Each matches funding signals on **two active, unlinked company identities**. `save_funding` correctly refuses ambiguous source identity before creating evidence or companies. These eight cases are duplicate-identity holds, not eight proven headquarters failures; the UI currently combines identity and headquarters errors into one generic message.
- Razorpay's existing `razorpay.com` identity belongs to local user **1 / demo.bd**, whereas the signed-in local manager is **2 / demo.manager**. Its starter board is stopped before any job request. Meesho has the same ownership mismatch for its configured board scope.
- Unlike the previously reconciled production system, this older local database still has **demo.bd active**. Production's Sheba account rename/deactivation was not copied into local. The existing reconciliation tool correctly blocks an ownership handover from an active account.

## Exact proposed local-only changes — approval required

| Company retained as operational | Reviewed domain | Owner change proposed | Domain-less duplicate retained as linked history |
| --- | --- | --- | --- |
| ASTRM Intelligence Labs | astrm.in | demo.bd → demo.manager | 1 |
| Dynolt | dynolt.com | demo.bd → demo.manager | 1 |
| FreeFly | befreefly.in | demo.bd → demo.manager | 1 |
| GenWorks Health | genworkshealth.com | demo.bd → demo.manager | 1 |
| Meesho | meesho.com | demo.bd → demo.manager | 0 |
| Plush Miles | plushmiles.com | demo.bd → demo.manager | 1 |
| Plutas.ai | plutas.ai | demo.bd → demo.manager | 1 |
| Razorpay | razorpay.com | demo.bd → demo.manager | 0 |
| Solara | solara.in | demo.bd → demo.manager | 1 |
| Sugar.fit | sugarfit.com | demo.bd → demo.manager | 1 |

1. Set only local `demo.bd.is_active=False`, subject to explicit approval. Do not delete or rename either user, change passwords or change roles. Historical attribution retains the existing user ID.
2. Transfer the ten listed Company owner IDs and their ten foundation Lead owner IDs from 1 to 2.
3. Link eight domain-less duplicates to the corresponding domain-confirmed identity using the existing nullable canonical relationship. Keep every physical company, evidence, signal and history row.
4. Append the existing ten ownership events, eight identity-link events and reconciliation receipt, plus an explicit account-deactivation audit event. Do not rewrite existing audit entries or reviewer/actor IDs.

All ten operational companies already have reviewed India-base evidence. Their lead states are unchanged `discovered` foundation leads, with no selected contact. Each alias matches the exact reviewed funding source URL/key and company identity; none has independent operational domain/board/client data. The entire affected graph has no contacts or provider history requiring a complex merge. **Zero record-level blockers** found; the still-active source account is the separate execution prerequisite.

Expected operational workspace change: **19 → 11 visible matching rows** (the ten reviewed identities plus Squarelys). Physical company count stays **52**. Together AI is outside this manifest; its drafts, revisions, approvals and all templates remain protected and unchanged.

Exact company UUIDs, lead IDs, alias UUIDs, evidence/signal counts, cached source URLs, local account IDs and preservation fingerprints are in `preview.json`. The proposed spec reuses the existing reviewed Phase 1 IDs, checked against actual local records. No production manifest has been executed locally and no approved apply hash exists yet.

## If approved

Take a fresh encrypted local backup and verify an isolated restore. Recheck that the complete local graph still matches this preview. Record the narrowly approved local account deactivation and obtain a fresh guarded plan with the existing tool; refuse any unexpected changes or new contacts/history. Apply only the ten company/lead transfers and eight identity links using the fresh plan hash. No provider request or discovery rerun is part of reconciliation.

Validate visible deduplication, manager scope for Meesho/Razorpay, all protected records, account isolation, pause and budgets. Do not disable account-isolation checks to permit discovery.

## Rollback

Use the existing reconciliation receipt to prepare and review rollback. It restores prior company/lead owner IDs and alias links without deleting historical rows. It refuses rollback if affected data changed meanwhile. Restore `demo.bd.is_active=True` only if account state still matches the approved deactivation and that restoration is approved; append recovery audit history. Keep an encrypted pre-change backup for full recovery, but do not overwrite newer business data automatically. No credentials or records are deleted by the proposed reconciliation.

**Current state: preview only. Awaiting explicit approval for the local account deactivation and reconciliation.**
