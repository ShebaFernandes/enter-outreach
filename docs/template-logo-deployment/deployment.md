# Official ENTER logo: production deployment, 20 December 2026

Release: enter-outreach-release:20261220-template-logo-polish-01.

Only crm/email_content.py changed: the original generated black text SVG was replaced with the supplied official navy PNG logo, proportionally scaled, and header alt text/dimensions updated. An AST comparison verified all other module code is identical. No template wording, links, database records, saved HTML drafts or approvals changed. Already-saved email bodies were not regenerated.

Fresh AES256 off-host backup and isolated restore matched all 32 tables. Before/after 23 protected CRM tables matched, preserving templates, contacts, drafts, approvals and Together AI. All frontend files unchanged. Of 393 checked backend files, 392 unchanged; the one renderer matched the approved file hash. (The generic validator's backend_files_unchanged count covers files compared after substituting the explicitly approved renderer hash.)

HTTPS readiness and authentication checks passed, 21 Workspace companies retained. Worker unchanged. Pause ON, sending OFF, budgets zero, manual paid requests disabled. No provider calls or emails. Existing local email regression suite: 32 tests passed.

Rollback: restore /etc/enter-outreach/template-logo-predeployment.compose.yaml to /opt/enter-outreach/current/deploy/aws/compose.yaml on the dedicated Outreach host, then from that directory run docker compose --env-file .env.production up -d --no-deps --no-build web. This restores the prior simplified-company image without database changes. Do not remove volumes. Recruitment unchanged.
