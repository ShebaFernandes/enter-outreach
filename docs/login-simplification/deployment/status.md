# Sign-in UI deployed — 21 December 2026

SSH access was restored by the user. Deployment resumed under the existing approval.

Release: enter-outreach-release:20261221-login-ui-polish-01, based on existing prozo-readiness image. Compiled frontend only. Sign-in now has one centered form with official ENTER logo, blank username, masked password and Sign in. Promotional panel, demo hints and demo.bd default removed. Login request handler, endpoints, session/CSRF configuration and authorization unchanged.

Fresh AES256 off-host backup and isolated restore matched all 32 tables. Before/after 23 protected CRM tables and 393 backend files unchanged, preserving Prozo revision 3, approvals, templates, Together AI and all other records. Workspace count remains 21. Worker unchanged; no migrations, schedule, DNS, Recruitment or infrastructure changes. No provider requests or emails.

HTTPS readiness passed, authenticated Workspace reads passed and anonymous access denied. Pause ON, real sending OFF and budgets zero. Frontend build passed. Live browser verified official logo, no promotional panel/demo values, correct title, required username/password fields and existing autocomplete attributes. Mobile 390px had no horizontal overflow. Screenshots live-desktop.png and live-mobile.png.

Rollback: restore /etc/enter-outreach/login-ui-predeployment.compose.yaml to /opt/enter-outreach/current/deploy/aws/compose.yaml on the dedicated Outreach host and run docker compose --env-file .env.production up -d --no-deps --no-build web from that directory. Previous prozo-readiness image retained. No database restore or schema rollback required; never remove volumes.
