# Frontend-only production deployment

20 December 2026. Live: https://outreach.enter.careers/

Deployed compiled frontend assets only, in image `enter-outreach-release:20261220-ui-brand-polish-01`, derived from the unchanged Phase 3/4 image. Only the web service was recreated. Worker, proxy, database, environment credentials, schedules and backend files were not changed. No migrations ran.

Validation passed:

- Fresh AES256 off-host database backup and isolated restore: all 32 tables matched; restoration database inaccessible to the application role. See validation.json for backup object/checksum.
- Before/after checks: 23 protected CRM tables and 393 backend files unchanged. All 21 Workspace companies preserved, including drafts, approvals, templates and Together AI within the protected table checks.
- Authorised Workspace and Settings reads passed; anonymous access denied. HTTPS readiness returns ready.
- Global pause ON, real sending OFF, provider/Gemini limits zero, manual paid requests unavailable, PredictLeads disabled.
- Public logo and all SVG/PNG favicon bytes match the approved compiled assets. Title ENTER Outreach.
- Signed-in production browser verified official logo, dropdown selection, simplified Settings and safety statuses. Mobile 390px: all six company fields visible, page width equals viewport (no horizontal page overflow). Desktop 1512px passed.
- Existing backup and health timers active. Worker container unchanged. No discovery run, provider request or email was triggered.
- Frontend TypeScript/Vite build passed.

Operator-only preflight issues were corrected before the release switch: a test logout attempted a write in a read-only transaction; Docker interpreted an image ID as a registry reference. These did not change the live application or database. The verified existing local release tag was used after checking its exact image ID.

## Rollback

On the dedicated Outreach server, restore `/etc/enter-outreach/ui-brand-predeployment.compose.yaml` to `/opt/enter-outreach/current/deploy/aws/compose.yaml`, then from that directory run:

```
sudo docker compose --env-file .env.production up -d --no-deps --no-build web
```

This selects the retained Phase 3/4 web image; worker and database stay untouched. Verify HTTPS readiness and paused/zero-budget settings. No database restore or schema rollback is required. Never remove volumes. No Recruitment infrastructure was touched.

Screenshots: live-workspace.png, live-mobile.png, live-email-safety.png, live-integrations.png.
