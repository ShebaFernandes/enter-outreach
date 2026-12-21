# ENTER Outreach — current production status

## Latest release — 20 December 2026

Combined Phase 3 automation and completed Phase 4 Settings are deployed as `enter-outreach-release:20261220-phase34-free-discovery-settings-01`. Sheba's free discovery is enabled daily at 09:00 IST; next run 21 December 2026. The initial approved free run saved five new funding companies directly into Workspace (21 visible companies total); 19 existing opportunities were recognised without duplicates. Source outcome is partial because GDELT returned 429; Jobicy had no qualifying India matches. Global pause ON, real sending OFF, paid budgets zero. No new infrastructure, paid provider requests, emails or Recruitment changes.

Fresh encrypted off-host backup and isolated restore matched all 32 tables. An obsolete validator count was corrected after automatic recovery to the previous healthy release; the subsequent deployment completed. No schema migration or local-data import. [Completed report, evidence and rollback](../../docs/phase34-deployment/deployment.md). Older staging/current-release notes below are historical and superseded by this report.

**Current status: LIVE, paused internal deployment.** See [the completed validation and rollback report](../../docs/production-deployment/review.md). The staging notes below are historical; their pending items have been superseded where recorded in the current report. Gmail Testing/publishing is intentionally deferred.

18 December 2026. Existing user-provisioned instance reused: `enter-outreach-prod`, Mumbai `ap-south-1a`, static IPv4 `65.1.161.196`. No new AWS resources, DNS edits, provider credits, real emails or Recruitment changes.

## Completed and verified

- Direct SSH as `ubuntu`, using the existing Mumbai default key downloaded privately from Lightsail. The ED25519 host identity was matched against the working browser SSH session; strict host-key checking retained. Local key permissions 0600.
- Ubuntu **24.04.5 LTS**, kernel **7.0.0-1021-aws**; package upgrade list empty after the owner's updates. `unattended-upgrades` active. No reboot-required marker before or after preparation.
- Root SSH login, password authentication and keyboard-interactive authentication disabled; SSH configuration checked and a fresh direct connection succeeded. No firewall rules widened.
- Lightsail firewall read-only check: SSH restricted to owner's /32 plus Lightsail browser SSH; HTTP IPv4/IPv6, HTTPS IPv4. No AAAA record proposed.
- Docker **29.10.2**, Compose **5.8.1**, installed from the official signed Docker Ubuntu repository. Docker enabled at boot. No Docker TCP socket or public application/database ports.
- Existing app built on the server from a checksum-verified source archive excluding `.env`, private keys, local environments and backups. Existing uncommitted work included intentionally; no Git push.
- Immutable release tag: `enter-outreach-release:20261218-outreach-paused-01`.
- Image ID: `sha256:a2e743605849b07b411c2a58a2bdc51c170c55031d7d19faf59a23dc422eb1c3`.
- Release path `/opt/enter-outreach/releases/20261218-outreach-paused-01`; `current` symlink points there.
- Separate private production settings `/etc/enter-outreach/.env.production`, root-owned 0600. Independent production Django/database secrets. Existing encryption key and Gmail client configuration transferred privately. Optional paid-provider credentials not enabled; production provider budgets remain zero.
- Added the necessary `OUTREACH_PREVIOUS_SIGNING_KEY` fallback so old unsubscribe signatures remain valid while new signatures use the new production secret. No database migration required.
- Private PostgreSQL 16 restored from the local Outreach export **only after confirming the destination public schema was empty**. No local source records changed by export.
- All **23 accounts/CRM model hashes** match the snapshot: **52 companies, 21 contacts, 6 templates, 16 drafts, 9 approvals**, plus all other model records. Together AI remains approved at revision 4, unchanged. No seeds, deletions or demo generation.
- Production database healthy. Internal web service running as UID 10001 with no published port. Both restart automatically with Docker. **Proxy and worker not started**, to prevent public launch or duplicate discovery against an independently changing copy.
- Actual internal Gunicorn HTTP: app 200, database readiness 200, unauthenticated workspace 403.
- Existing Gmail tokens decrypt; no live Google request or email performed.
- Existing-message unsubscribe **GET** validates with old signing key; invalid token gives 400. No recipient suppression caused by the check. Public HTTPS validation still pending.
- Five focused production tests passed, including signing-key migration. Full application/provider suites not repeated. Linux systemd unit validation passed for the prepared backup/health/alert units; timers not installed/enabled.
- Global pause ON, `EMAIL_SEND_ENABLED=False`, `REAL_EMAIL_SENDING_APPROVED=False`, provider request budgets zero, PredictLeads disabled.

## Exact DNS record required

At the existing DNS provider for `enter.careers`:

| Type | Host/name | Value | TTL |
| --- | --- | --- | --- |
| A | outreach | 65.1.161.196 | 300 seconds, or provider Automatic |

The resulting name is `outreach.enter.careers`. No AAAA/CNAME, nameserver migration or changes to apex, www, MX, SPF, DKIM or DMARC. DNS verified on 18 December 2026: Namecheap authoritative DNS, Cloudflare 1.1.1.1 and Google 8.8.8.8 resolve outreach.enter.careers to 65.1.161.196. Caddy has not been started and no public certificate issued.

## Stop point and remaining prerequisites

1. DNS record added and propagation verified. Enable Caddy only after the remaining public-access security checks below.
2. Confirm authorised named users and rotate/deactivate known demo/default-password logins before public access. Their historical records are preserved. No users/passwords were silently changed. Prefer a controlled password entry process; never put passwords in chat.
3. Add/validate the production Google OAuth callback `https://outreach.enter.careers/api/v1/email-accounts/oauth/callback/` in the authorised Google client, preserve existing Recruitment redirects, and confirm consent-screen/internal-use eligibility. No Google console settings changed.
4. Private off-host backup destination, credentials, retention and any resource cost need approval/access. No S3 bucket, snapshots or notification service purchased. Initial snapshot restored successfully and hashes checked; **automated encrypted off-host backups and monitoring notifications are not yet operational**.
5. Enable health/backup timers only after their prerequisites; verify notifications and an isolated restore/rollback on approved backup infrastructure. Health check currently deliberately requires the paused launch state.
6. This server contains a **staged snapshot**, not an announced cutover. The local database remains authoritative. If local records change, perform a final controlled snapshot/cutover without overwriting either copy blindly. Stop the local free worker before enabling the production worker, then review migrated schedule/overdue follow-up state.
7. Public HTTPS unsubscribe/cookies/authentication and DNS/TLS checks remain unperformed. Internal check passed; do not represent it as public validation.

Django deploy check reports only HSTS include-subdomains/preload recommendations. These remain deliberately unset for the first unlaunched hostname, rather than applying an unreviewed preload/subdomain policy. HTTPS redirect, secure cookies and a positive HSTS duration are configured.

## Recovery and costs

- Owner's existing instance: approved **$24/month base**. No additional resources purchased by this task; taxes/usage remain account-dependent.
- Production pre-DNS import backup: `/var/lib/enter-outreach/backups/pre-dns-initial-import.dump`, root 0600. Private matching local dump, data manifest and production configuration retained under `/tmp/enter-outreach-production-private` (0700 directory); move recovery material to an approved encrypted durable vault before cleaning temporary files.
- Source manifest on server: `/opt/enter-outreach/current/release-manifest.json`. Data manifest at `/home/ubuntu/data-manifest.json`, no raw record contents.
- No previous deployed Outreach app release exists yet, so there is no claimed code rollback drill. To stop this staged copy safely: from `current/deploy/aws`, `sudo docker compose --env-file .env.production stop web`. This retains the database and private volume; never run `down -v`.
- Follow `PRODUCTION-PLAN.md` for subsequent immutable-image rollback and restore into a new empty database. Do not involve Recruitment resources.

## Latest continuation gate

DNS is confirmed correct. Read-only production review found only `demo.manager` (active admin) and `demo.bd` (active BD), both without official email identities. Owner decision requested before changing identities/passwords or disabling accounts, preserving IDs/history. Proposed conversion: demo.manager to sheba@enterrecruitment.com and disable demo.bd. No account mutations made.

Google Cloud credentials console requires an interactive identity re-verification for sheba@enterrecruitment.com. Tab left open; owner must complete password/2FA privately. No OAuth settings changed. No existing approved off-host backup destination was provided; destination/access requested, no resource created.

Private web/database remain healthy; pause ON, both sending flags OFF. Proxy and worker remain stopped pending these prerequisites. No new charges, provider requests, repeated test suite or Recruitment modifications.
