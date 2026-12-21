# ENTER Outreach — AWS deployment package

**Live paused internal deployment:** https://outreach.enter.careers/ . [Current validation, limitations and rollback](../../docs/production-deployment/review.md) supersede historical launch estimates and pending status below. Do not repeat provisioning or database imports.

**Current plan:** [Production preparation and approval procedure](PRODUCTION-PLAN.md), 18 December 2026. The current proposal is a dedicated 4 GB/$24 Lightsail host plus variable backup costs; it supersedes the older 2 GB pilot estimate below. Operations scripts/timers are prepared but not installed or executed. No deployment authorised.

Target: **https://outreach.enter.careers**, on a separate AWS instance. No changes to `enter.careers`, the recruiter project, its database, its server or existing DNS.

The existing Mumbai test EC2 server was inspected read-only; its console currently marks it under-provisioned. Do not add this stack to that server without a separate capacity review. Proposed initial small pilot: a separate 2 GB Linux Lightsail instance, currently US$12/month before taxes, snapshots, usage overages and other optional services. https://aws.amazon.com/lightsail/pricing/

## Package

`Dockerfile` builds React and Django into one release image, using Gunicorn/WhiteNoise. `compose.yaml` runs the web service, a free-discovery worker, private PostgreSQL and a Caddy HTTPS proxy in a separate project. PostgreSQL has no published port. Secrets and database dumps are excluded from the build context and Git. No Celery, Redis, new framework or new database model.

Production has its own explicit Django configuration and database. Local configuration remains locked to the existing Outreach database at port 5434. Both production sending flags are fixed False; automatic paid AI/contact requests have zero budgets. The worker never runs legacy discovery or paid providers and does not process email while sending is disabled or paused. This is a paused launch candidate, not authorization to send emails.

The launch needs explicit approval for additional AWS spend, new Outreach resources, the subdomain DNS record and the production Google OAuth redirect. None were changed during preparation. No Git push or image push performed.

## Steps after approval

1. Provision the separate host. Do not stop, resize or edit the existing website instance. Install Docker/Compose from the official vendor source. Use a static address and allow only necessary application ports; PostgreSQL stays private.
2. Transfer this repository/release privately, excluding local `.env`, `.env.demo`, the separate recruiter project and backups. Build using `docker build -f deploy/aws/Dockerfile -t enter-outreach-release:review .`.
3. Create `deploy/aws/.env.production` privately from `env.example`; use a new strong Django secret/database password. Copy the existing token encryption key privately if retaining existing encrypted Gmail credentials. Never put secrets in chat, screenshots, Git or logs. The template's placeholder values are not production secrets.
4. Before copying any data, create a private local Outreach backup using `sh deploy/aws/backup-local.sh /PRIVATE/PATH/outreach.dump`. Preserve the original database and all records; do not migrate or rewrite the recruiter database.
5. Start only the new database: from `deploy/aws`, run `docker compose --env-file .env.production up -d db`. Verify the target is `enter_outreach_production` and empty. Restore the private dump into that empty target using `pg_restore --exit-on-error --no-owner --no-acl` inside the new database container; do not use destructive `--clean` or drop commands. Preserve user roles, templates, drafts, approval revisions, history and paused sending state.
6. Run `docker compose --env-file .env.production run --rm web python manage.py migrate --noinput`. Verify row counts, the current Together AI revision/content/approval, private token decryption and global pause ON. Take another private backup before further changes.
7. Add **only** the approved `outreach.enter.careers` DNS record pointing to the new host; leave the main website's records untouched. Start the web/proxy/worker services, obtain HTTPS and check login, health, company discovery, templates and the public unsubscribe route using mock data.
8. Add the exact callback `https://outreach.enter.careers/api/v1/email-accounts/oauth/callback/` to the existing authorized Google OAuth application's allowed redirects (separate approval). Keep existing redirects. Reconnect the ENTER Gmail account if needed; do not use an unapproved sender account.
9. Live email still requires a separately approved pilot: SPF/DKIM/DMARC review, reachable HTTPS unsubscribe, eligible and recently verified recipient, reviewed content, duplicate/suppression checks and an explicit sending authorization. The retired restricted send script cannot run. Do not flip flags to bypass these checks.

Daily free discovery state is stored in the database, not the laptop. Automatic sending is not enabled by this package. Broad hiring coverage still depends on registered employer boards, and decision-maker email discovery/verification needs either researched contacts or separately approved provider credits. A company funding article alone cannot produce a verified business recipient.

## Operational limits

This is a single-host pilot with a PostgreSQL volume, not a high-availability managed database. Before ongoing production use, arrange a tested off-host backup/restore process and monitoring; snapshots/storage can add charges. Keep real sending off while validating. Gmail near-instant push updates remain a separate improvement; manual sync is retained.

## Local validation

- Complete isolated suite: 280 tests passed, including production origin validation, secure launch defaults, static app routing and no delivery/mailbox calls from the paused worker.
- Release Docker image built locally; Compose configuration validated without secrets or starting the stack.
- No AWS resources, paid service calls, DNS changes, public deployment, Git push or real emails were performed.
- Production-image smoke test passed with networking disabled: frontend and static assets load, health route responds, unauthenticated workspace access is blocked, and sending/paid gates remain off.
