# Simplified company view: deployed 20 December 2026

Frontend-only release: enter-outreach-release:20261220-simple-company-polish-01.

Removed numbered company workflow accordions and Pending/Next labels. Contact and email readiness remain visible; company evidence is collapsed and accessible. Funding opportunities with the existing no-confirmed-hiring assessment display “Funding opportunity · Hiring not confirmed.” No backend decisions or evidence/verification/approval gates changed.

Fresh AES256 off-host backup and isolated restore passed for 32 tables. Before/after 23 protected CRM tables and 393 backend files matched; all 21 companies, contacts including the saved Prozo contact, drafts, templates, approvals and Together AI preserved. Worker unchanged. HTTPS readiness, authenticated reads and anonymous denial passed. Pause ON, sending OFF, budgets zero. No provider requests or emails.

Production browser opened Prozo and verified the simplified Contact/Email view and new funding wording. Frontend build passed. Existing Prozo contact designation/source were left exactly as entered, without silent correction.

Rollback: on the dedicated Outreach host restore /etc/enter-outreach/simple-company-predeployment.compose.yaml to /opt/enter-outreach/current/deploy/aws/compose.yaml and run docker compose --env-file .env.production up -d --no-deps --no-build web from that directory. Retained previous UI branding image; no database restore or migration needed. Never remove volumes.

See validation.json and live-prozo.png. Recruitment infrastructure unchanged.
