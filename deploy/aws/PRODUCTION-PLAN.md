# ENTER Outreach production plan and recovery reference

**Current deployment is live and paused. Read [current validation and rollback instructions](../../docs/production-deployment/review.md) first.** The original proposal below is historical. Do not rerun initial provisioning/import commands on the live server. Runtime database roles now use outreach_app for the application and a separate root-private .env.database for recovery; the bootstrap password is not supplied to web/worker.

Prepared 18 December 2026. The initial proposal below is now supplemented by [current deployment status](DEPLOYMENT-STATUS.md): the owner provisioned the server and the app is staged internally, with public launch blocked. Existing local records, Together AI, templates, approvals and local credentials have not been changed. PredictLeads remains optional; no automatic paid discovery. Global pause ON and real sending OFF remain launch requirements.

## Recommended isolated launch

Use a **new Linux Lightsail server in Mumbai, 4 GB RAM, 2 vCPU, 80 GB SSD, public IPv4**, dedicated to Outreach. Proposed hostname: **outreach.enter.careers**, subject to approval. Keep the existing ENTER Recruitment host, database, OAuth client/redirects, repository and apex/www DNS records untouched. Use the existing Compose project `enter-outreach-production` and private PostgreSQL 16 volume, web, worker and Caddy proxy. This is a small single-host production launch, not high availability or a managed database. Host failure causes downtime until restored. A managed/HA database would require a different approved cost proposal; it is not silently included.

Do not reuse the Recruitment server or existing database. The earlier README's $12/2 GB suggestion is superseded by this $24/4 GB proposal, providing more headroom for PostgreSQL, worker, web and image builds. Capacity still requires measurement after launch.

## Cost — fixed prices versus variable bill

Official prices checked 18 December 2026:

| Component | Cost before tax |
| --- | --- |
| Dedicated Linux/public IPv4 4 GB Lightsail bundle | **US$24/month base** |
| PostgreSQL on that host | Included in host cost; self-managed |
| Caddy HTTPS certificate/software | No additional license/certificate purchase proposed |
| Attached Lightsail static IPv4 | Included while attached; release unused addresses to avoid separate charges |
| Lightsail resource monitoring/alarms | No additional Lightsail monitoring charge |
| Snapshots | **US$0.05 per stored GB-month**; variable, not $0.05 per provisioned host GB |
| Private S3 backup storage + PUT/GET/transfer | Usage-based, Mumbai rate to be confirmed in calculator at approval |
| SNS operational failure notifications | Within published free monthly allowance if available account-wide; otherwise usage-based |
| Existing domain | No new domain purchase; existing renewal remains separate |

The **exact fixed hosting subtotal is $24/month**. An exact all-in bill cannot be promised: retained backup size, snapshot changes, transfer overages, account-wide free allowances, taxes and INR exchange rate are unknown. Planning allowance: **$30/month before tax**, not a guaranteed cap or a permission to spend. AWS budget alerts do not cap expenditure. No assumed promotional/free AWS credits. Approval must cover the variable storage/request costs as well as the server. No Route 53 hosted-zone migration, load balancer, NAT gateway, RDS, Redis or Celery is proposed.

Sources: [AWS bundle table](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-bundles.html), [Lightsail pricing](https://aws.amazon.com/lightsail/pricing/), [snapshot rates](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-faq-snapshots.html), [monitoring](https://aws.amazon.com/lightsail/faq/), [S3 pricing](https://aws.amazon.com/s3/pricing/), [SNS allowances](https://aws.amazon.com/sns/faqs/).

## Prepared operations files

- Existing `Dockerfile`, `compose.yaml`, `Caddyfile`, private environment template and local export script reused.
- Compose now accepts `OUTREACH_RELEASE_IMAGE` so web and worker use the same immutable release tag. Database volume/project identity stays unchanged across releases. Container logs rotate at 3 × 10 MB per service.
- `backup-production.sh`: PostgreSQL custom-format dump, archive-list check, SHA256 checksum, encrypted off-host S3 upload; temporary local copy removed afterwards. Writes success time only after uploads succeed. This is not a restore test.
- `check-production.sh`: public HTTPS/database readiness, all four containers running, launch safety flags still off/paused, last backup less than 26 hours old, host disk below 80%. No sending or provider requests.
- Daily UTC backup timer with restart catch-up; five-minute health timer; failed checks notify a separately approved SNS operations topic. Notifications are bounded to one per day on this host. These infrastructure notifications are separate from Gmail outreach.
- Nothing installs/enables these timers locally. Scripts require Linux/Docker/AWS CLI and approved private configuration on the new server.

## Exact deployment procedure — only after approval

### 1. Approve scope and resource access

Approve the new $24/month Mumbai instance plus variable storage/notification costs, `outreach.enter.careers`, and the private backup destination/retention. Confirm DNS control without changing nameservers or the Recruitment records. Choose the operations alert recipient and authorised production users. Use a separate AWS account if available; otherwise restrict/tag all new resources `Project=ENTER-Outreach` and use dedicated permissions. Enable MFA for AWS administrators. Do not use root AWS access keys.

Provision the dedicated Ubuntu LTS server, attach a static IP, enable host snapshots, patch the OS, install Docker Engine/Compose and AWS CLI from official sources. Allow inbound 80/443; SSH only from the approved administrator's IP. No public ports 5432 or 10000. Configure Lightsail instance-status and CPU/burst alarms with email notifications; this is needed to detect whole-host failure when an on-host timer cannot run.

### 2. Release and private configuration

Create `/opt/enter-outreach/releases/APPROVED_RELEASE_ID`, put the approved release there by private transfer, and link `/opt/enter-outreach/current` to it. Transfer neither the laptop `.env` nor local virtual environments nor the separate recruiter project. Since this repository contains existing uncommitted work, the first release needs an explicit file manifest/checksum; do not assume current Git HEAD contains it. No Git push is needed or authorised.

Keep a single root-owned private environment file at `/etc/enter-outreach/.env.production`, mode 0600, with `/opt/enter-outreach/current/deploy/aws/.env.production` as a symlink to it. Use the existing `env.example` names:

- New independent random Django secret and production database password.
- `OUTREACH_HOST=outreach.enter.careers` and matching `OUTREACH_PUBLIC_BASE_URL=https://outreach.enter.careers`.
- `OUTREACH_RELEASE_IMAGE=enter-outreach-release:APPROVED_RELEASE_ID`.
- Existing token encryption key copied privately **only** to retain encrypted credentials from migrated Outreach records; store an encrypted recovery copy separately from database backups. A wrong replacement key makes saved tokens unreadable.
- Production Gmail OAuth client credentials as approved below. Never display secrets via Compose `config`, logs, chat or screenshots. `config --quiet` is safe for validation.

Production settings deliberately do not load the laptop `.env`; PredictLeads/TheirStack/Gemini are disabled and provider budgets are zero. Do not copy those optional API credentials into production yet. Enabling them later requires separate approval and configuration; the worker must never call them automatically. The database and Gmail encrypted tokens live on the new isolated host/storage. Restrict SSH, Docker group membership and backup access; Docker access is effectively root. The initial proposal uses encrypted host storage plus a root-private environment file, not an unconfigured claim of Secrets Manager integration. A managed secret-store/instance-role architecture can be separately approved if required.

From the new host only:

```sh
cd /opt/enter-outreach/current
sudo docker build -f deploy/aws/Dockerfile -t enter-outreach-release:APPROVED_RELEASE_ID .
cd deploy/aws
sudo docker compose --env-file .env.production config --quiet
sudo docker compose --env-file .env.production up -d db
```

Record the built image ID and release manifest. Keep the previous image and release; do not prune either during rollout.

### 3. Database migration without losing existing data

Temporarily stop Outreach writes and its local free-discovery worker for the approved migration window (not the Recruitment service). Create a fresh private local export using `backup-local.sh`; copy it through an encrypted private channel. Preserve the local database as rollback reference.

Verify the destination database is the newly created, empty **enter_outreach_production**, not any existing database. Then, on the new host:

```sh
sudo docker compose --env-file .env.production exec -T db pg_restore --exit-on-error --no-owner --no-acl -U enter_outreach -d enter_outreach_production < /PRIVATE/TRANSFER/outreach.dump
sudo docker compose --env-file .env.production run --rm web python manage.py migrate --noinput
sudo docker compose --env-file .env.production run --rm web python manage.py check --deploy
```

Compare counts and hashes for companies, contacts, evidence, drafts, templates, approvals, campaigns, recipients, mail history, suppressions and usages. Confirm current Together AI content/revision/approval unchanged. Verify pause ON and sending flags OFF before worker start. Run no seed/demo commands. Remove the transfer copy after verified off-host backup. Only one authoritative Outreach deployment should run discovery after cutover; do not leave the laptop worker running against a diverging dataset.

### 4. Authentication, domain and HTTPS

Before public access, review restored users: retain their records/history but rotate known/demo passwords and deactivate unapproved accounts with explicit owner approval. Create/use named manager/BD accounts, strong unique passwords and least-privilege roles. Existing Django session authentication, CSRF protection, login throttling and secure production cookies are retained. Native application MFA/password recovery is not part of the existing scaffolding; if organisation policy requires these, this is a launch dependency. Existing in-process login throttling is not a shared distributed brute-force control; restrict initial access/network exposure or approve stronger edge controls if needed.

Add **only** an A record for `outreach.enter.careers` to the new static IPv4. Do not edit apex/www, MX, SPF, DKIM or DMARC records in this deployment. Do not add AAAA unless IPv6 is actually configured. After DNS approval/propagation:

```sh
sudo docker compose --env-file .env.production up -d web proxy worker
```

Caddy obtains/renews HTTPS using its persistent volumes. Validate certificate chain, HTTP→HTTPS, secure cookies, CSRF, denied unauthenticated business endpoints, `/api/v1/health/live/` and `/api/v1/health/ready/`. Trust only the internal Caddy proxy; backend port is not public. No email sending during any smoke check.

### 5. Persistent scheduling

The existing worker restarts with Docker and uses database-backed discovery schedules, request claims and outbound due timestamps. Start only one worker instance. Free-source schedules run only if enabled in the migrated settings; review them before launch. PredictLeads is supplementary and must stay outside automatic scheduling.

The existing worker's Gmail/delivery branch runs only when **both sending flags are true and global pause is false**. With the required paused launch, follow-ups and mailbox processing do not execute; their records persist. Do not relax the gates to test deployment. Due follow-ups require review before any later unpause so old jobs cannot unexpectedly send. No Celery or Redis.

Container-running health is not proof of business progress. Review durable discovery run timestamps/errors daily; establish a schedule-aware missed-run alarm after the actual enabled schedule is approved. This has not been falsely labelled an implemented worker-heartbeat monitor.

### 6. Production Gmail OAuth

Prefer a dedicated Outreach OAuth client in the existing authorised Google project or another approved project, preserving all Recruitment OAuth clients and existing redirects. Decide Internal (eligible Workspace organisation only) versus External based on actual users; do not assume verification exemption. Add only the approved callback:

`https://outreach.enter.careers/api/v1/email-accounts/oauth/callback/`

The app currently requests `gmail.send` and `gmail.readonly`. Configure the consent screen, domain ownership, privacy/support details and minimum required scopes. External Gmail restricted-scope use can require Google verification/security assessment unless exempt; confirm with the actual Workspace setup before promising a date. Testing-mode refresh-token lifetime can interrupt ongoing access. [Google requirements](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification).

Reconnect **sheba@enterrecruitment.com** after approval if required; validate callback, granted scopes and encrypted token persistence without sending. A separate live Gmail send/reply pilot still needs explicit approval. Near-instant Gmail push updates are not implemented by hosting; current sync remains available. The paused worker does not automatically poll Gmail.

### 7. Public unsubscribe

The existing signed unsubscribe URL derives from `OUTREACH_PUBLIC_BASE_URL` and needs no login. Keep an encrypted recovery copy of the old signing key as well as the new production key. A new Django secret invalidates old signed unsubscribe links unless an explicitly reviewed signing-key fallback is configured; the current deployment configures `OUTREACH_PREVIOUS_SIGNING_KEY` as a private fallback and verifies an existing unsubscribe signature without suppressing a recipient. New signatures use only the new production key. Once HTTPS is live, validate the endpoint with a dedicated synthetic test record only; do not click an actual prospect's unsubscribe link. Confirm suppression and pending-follow-up cancellation persist. Invalid tokens should return an error without changing records. Review pre-existing queued/rendered message snapshots for localhost links before any future sending approval; do not rewrite already approved content silently.

### 8. Backup and monitoring installation

Create a **new private S3 bucket in Mumbai** with Block Public Access, default encryption, versioning, TLS-only policy and an Outreach-only prefix. Approve lifecycle expiry (proposed 30-day current dumps and 7-day noncurrent versions) and retain a separate pre-release backup as required. Default SSE-S3 avoids a separately billed KMS key; no claim of cross-account isolation is made. Grant the host's dedicated backup identity only required bucket-prefix upload/metadata access and publish to the operations SNS topic; use a separate restore identity for read/recovery. Store credentials privately with rotation; do not reuse the Recruitment identity or root credentials. The immutable naming/timestamp is not S3 Object Lock; stronger ransomware protection needs explicit retention approval.

Create/confirm the SNS alert recipient. In root-private `/etc/enter-outreach/operations.env` set the approved values for `OUTREACH_COMPOSE_DIR`, `OUTREACH_PUBLIC_BASE_URL`, `OUTREACH_BACKUP_S3_URI=s3://APPROVED_BUCKET/outreach`, `OUTREACH_ALERT_TOPIC_ARN`, `AWS_DEFAULT_REGION=ap-south-1` and private AWS credential/config locations as appropriate. No secret examples are committed.

Run the initial backup, then install timers:

```sh
sudo sh -c 'set -a; . /etc/enter-outreach/operations.env; set +a; exec sh /opt/enter-outreach/current/deploy/aws/backup-production.sh'
sudo cp /opt/enter-outreach/current/deploy/aws/outreach-*.service /etc/systemd/system/
sudo cp /opt/enter-outreach/current/deploy/aws/outreach-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now outreach-backup.timer outreach-health.timer
```

Perform a restore drill into a **separate disposable database**, validate hashes/row counts and token-decryption recovery, and remove only that explicitly disposable test database afterwards. Never test restore over production. Daily dumps imply up to 24-hour recovery-point loss; snapshots supplement them but do not replace PostgreSQL backups. Recovery time depends on dump size and must be measured, not promised. On-host checks cannot detect a totally dead host; configure Lightsail host-status alarms and an approved external HTTPS check. Snapshot/backup failure alerts must themselves be tested after approval. Operational notifications are authorised only as part of the approved deployment, not sent during local preparation.

### 9. Rollback

Before every release: pause Outreach, keep real sending OFF, capture an off-host database backup, record current immutable image ID and release path, and review migrations for backward compatibility. Keep the private environment and Compose project/volume names stable.

For a code-only failure with compatible schema: set `OUTREACH_RELEASE_IMAGE` privately back to the previous immutable tag, switch `current` to the previous release, keep its private environment symlink, then run `docker compose --env-file .env.production up -d --no-build web worker proxy`. Verify readiness, counts, login, pause and sending flags. Database containers/volumes are not recreated or deleted. Do not run `down -v`, destructive restore or migration reversal blindly.

For incompatible migrations/data corruption: stop web/worker writes, preserve the failed database and its backup, restore the last validated dump to a **new empty database/volume**, attach the matching old application release, and cut over only after verification. Record potential loss of post-backup writes. Host failure: provision an approved replacement Outreach host, restore environment/encryption key and database, recover Caddy or obtain a certificate, then reattach the Outreach static IP (or change only its DNS record after approval). Never roll back by touching Recruitment.

## Remaining approval/dependency checklist

- Resource spend, Mumbai region, hostname/DNS ownership, alert recipient and backup retention approved.
- New host, private backup destination and least-privilege access actually provisioned; none exists from this task.
- Private production secrets, retained token-encryption recovery key, named production users and password/account review.
- Final data export/import/cutover and duplicate-safe owner/record comparison; local free worker stopped at cutover.
- Real Linux operations scripts, backup restore, monitoring delivery and release rollback validated on the approved infrastructure.
- Google OAuth client/consent/verification status, HTTPS redirect and authorised account reconnection validated.
- Public unsubscribe validated, legacy localhost rendered links reviewed, and signing-key rotation/fallback resolved for any previously issued unsubscribe links.
- SPF/DKIM/DMARC and a separately approved live Gmail pilot remain blockers **to real sending**, not to a paused HTTPS launch. No DNS email-auth changes are included in this approval proposal.
- Unknown-HQ/aggregator discovery candidates remain unverified; production hosting does not improve source quality.

## Preparation validation

Only shell syntax and secret-free Compose configuration validation are necessary for these operations changes; existing application/provider tests are not repeated. No AWS CLI, backup upload, SNS notification, DNS change, container build/deployment or Gmail request is executed during preparation. Platform readiness is conditional on the above infrastructure checks, not claimed as a completed live launch.
