# Prozo readiness fix: deployed 20 December 2026

Release enter-outreach-release:20261220-prozo-readiness-polish-01. Only crm/workspace_views.py code changed. Exact-source comparison proved the two reviewed campaign activation blocks were the only code additions. Frontend and other 392 checked backend files unchanged; the changed module matched its approved hash (generic validator count 393 includes that expected replacement). Worker unchanged, no migrations/environment/DNS/Recruitment changes.

Review & send can activate only its draft-status, single-recipient, one-time campaign after all existing guards, approval and successful queue creation. The transaction does not resume paused/shared/recurring inactive campaigns or schedule new audience runs. It refuses other prior campaign deliveries. All mutations roll back on failure; pause/real-send checks run first. Actual activation was tested locally with mock providers only: 34 targeted regression tests passed.

Fresh AES256 off-host backup and isolated restore matched all 32 tables. Before/after code deployment all 23 protected CRM tables matched; 21 companies retained. HTTPS readiness, authenticated scope and anonymous denial passed. Paid/Gemini budgets zero, manual provider requests disabled, pause ON, real sending OFF.

Approved wording correction: exact match to Prozo draft revision 2 verified, then normal edit_draft changed only “team! and wanted” to “team! I wanted”. Draft is revision 3, status draft. Subject, CTA, links and all other content unchanged. Existing drafts/approvals/templates/Together AI preserved. All 21 other CRM table fingerprints and other EmailDraft rows matched within the transaction. Existing audit rows unchanged; one normal draft_edit event added. No new approval or message, no campaign activation. Prozo campaign remains draft. No paid-provider/Gmail call during deployment.

Production browser verified the corrected paragraph, official ENTER logo and disabled Review & send button. Screenshot live-prozo.png.

Rollback code: restore /etc/enter-outreach/prozo-readiness-predeployment.compose.yaml to /opt/enter-outreach/current/deploy/aws/compose.yaml, then run docker compose --env-file .env.production up -d --no-deps --no-build web from that directory on the dedicated host. Retain the correct wording; it is compatible with the prior release. If specifically authorised to undo wording, use normal revision-checked edit_draft from current revision, preserving history; never decrement a revision or overwrite the production database. Private reviewed correction remains under /home/ubuntu/prozo-wording-correction-20261220.json. No volume deletion or schema rollback required.

Remaining live-send prerequisites: separately approve sending/unpause and confirm sender DKIM/DMARC. Gmail refresh/profile authentication passed in the preceding authorised no-send check; Testing-mode limitations remain. Live email not authorised by this deployment.
