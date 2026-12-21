# ENTER Outreach — internal production deployment

18 December 2026. **Live: https://outreach.enter.careers/**. Paused internal use only; not authorised for real outreach.

## Scope and isolation

Reused the owner's `enter-outreach-prod` Lightsail instance in Mumbai, static IPv4 `65.1.161.196`. No second server, bucket, managed database, load balancer or paid monitoring service created. ENTER Recruitment services, databases, configurations, DNS records and backup objects were not modified. No Git/image push.

Namecheap's authoritative DNS, Google and Cloudflare DNS all resolve Outreach to the approved static IPv4. Only Outreach's Caddy proxy publishes ports 80/443; web port 10000 and PostgreSQL 5432 remain private. SSH stays restricted to the owner's IP and Lightsail browser SSH. Ubuntu 24.04.5 LTS, security updates active, no reboot required at preparation.

## Completed validations

| Check | Result |
| --- | --- |
| HTTPS app | HTTP 200; TLS certificate validation passed |
| HTTP redirect | 308 to HTTPS |
| Certificate | Let's Encrypt, correct hostname, TLS 1.3; expires 18 March 2027; Caddy automatic renewal configured |
| Response protections | HSTS, nosniff, frame DENY, same-origin referrer policy |
| Named user login | Browser login successful as sheba@enterrecruitment.com |
| Anonymous workspace | HTTP 403 |
| CSRF | Untrusted login POST blocked with HTTP 403 |
| Public unsubscribe | Old signed token confirmation GET 200; invalid token 400; no real recipient unsubscribed |
| Gmail credentials | One profile-only read returned 200 for the authorised ENTER mailbox; no messages read or sent |
| Database app role | outreach_app, no superuser/createdb/createrole/replication/bypass-RLS privileges; cannot connect to recovery/test databases |
| Recovery credential | Rotated bootstrap enter_outreach password; root-private .env.database, not present in web/worker configuration |
| Off-host backup | Uploaded within the approved prefix, encryption metadata AES256, downloaded checksum verified |
| Isolated restore | All 23 model hashes matched the post-account-change source; production database not overwritten |
| Scheduled backup service | Run through installed systemd service: Result=success, exit 0 |
| Health monitoring | Five-minute timer; readiness, containers, pause/sending flags, backup age and disk checks passed |
| Host-failure alarm | Free Lightsail status-check-failure alarm enabled, greater than zero over five minutes; OK state at validation |
| Scheduler restart | Controlled worker restart succeeded; database-backed schedules and pause remain intact |
| Email/credit preservation | Draft, approval, template, outbound-mail, ProviderUsage and AIUsage hashes unchanged against pre-deployment snapshot |

The restored dataset includes 52 companies, 21 contacts, 6 templates, 16 drafts and 9 approvals, including historical/inactive records. All existing records were preserved; the real workspace applies its existing filters. Together AI remains approved at revision 4 with its existing history and content. No Together AI pilot repeated.

Only five focused production-configuration tests were run (all passed), including signing-key fallback. No unnecessary full application or isolated-provider reruns.

## Authorised accounts

The existing demo.manager account was converted to **sheba@enterrecruitment.com**, retaining its ID, roles, ownership and approval history. A strong random password was stored privately; demo.bd was disabled, not deleted. No other production user is active. The live site is left signed in in the owner's ENTER Chrome profile.

The private login file already saved on the owner's Mac is `/tmp/enter-outreach-production-private/production-login-private.json` (0700 parent, 0600 file). Do not post its contents in chat. The server copy is `/etc/enter-outreach/production-login-private.json`, root 0600. Additional production secrets remain under root-private `/etc/enter-outreach`; they are not public assets or Git files.

An optional bulk export of the updated server secrets to a new persistent local folder was rejected by automatic approval review because that payload/destination was not explicitly authorised. No such export occurred. This was not required to serve the app; no bypass was attempted. Existing private signing/encryption recovery material from initial staging remains available on the owner's computer. A future bulk credential export needs separate explicit approval and a chosen secure destination.

## S3 isolation

Bucket: `enter-prod-mumbai-backups-431988153216`, region ap-south-1. Dedicated prefix: **outreach/production/backups/**.

Read-only review found Block All Public Access ON, Bucket Owner Enforced/ACLs disabled, SSE-S3 default encryption, and an existing bucket policy denying insecure transport. There are no lifecycle rules; versioning and Object Lock are disabled. These shared bucket settings were left unchanged.

Created only the approved no-console-login identity `enter-outreach-prod-backup`, with policy **ENTEROutreachProductionBackupPrefixOnly** attached both as permissions and boundary. The policy allows bucket-location lookup, prefix-conditioned listing and read/write objects only under the approved prefix; explicit denies prevent other AWS operations, cross-prefix/bucket access, deletion and insecure transport. No administrator/root AWS credentials installed on the server.

Actual prefix listing succeeded; a bucket-root listing attempt was denied with AccessDenied and returned no Recruitment object names/content. Only Outreach objects created by this deployment were read for restoration. No Recruitment backup was opened, copied, overwritten or deleted. The [reviewed policy](../../deploy/aws/iam/outreach-backup-prefix-policy.json) is retained locally.

The daily systemd backup runs at 02:30 UTC (08:00 India), with a small random delay and restart catch-up. Each dump has a timestamp/UUID name and checksum. The backup identity is root-private, limited to the prefix; the PostgreSQL dump uses the restricted app role. No automatic deletion or bucket lifecycle change was introduced. Existing S3 storage/request usage is billed normally; indefinite retention and lack of versioning/Object Lock remain limitations, not an immutability claim.

The isolated restore database is named `outreach_restore_validation_20261218`, separate from production and denied to the running app role after hardening. No production restore-overwrite was performed.

## Running services and schedules

Compose project `enter-outreach-production`, release `enter-outreach-release:20261218-outreach-paused-01` (image ID `sha256:a2e743605849b07b411c2a58a2bdc51c170c55031d7d19faf59a23dc422eb1c3`). Database, web, Caddy and the existing Outreach worker run with restart=unless-stopped. The immutable app image was not rebuilt for operational role/backup changes; current Compose/scripts carry those changes separately.

Systemd `outreach-backup.timer` and `outreach-health.timer` are enabled. Failures are recorded in the server journal. The Lightsail host-status alarm produces console banners only; email/SMS delivery and an external application-uptime notification channel were not configured, to avoid modifying shared regional contacts or creating notification infrastructure. This is console/journal monitoring, not a claim of delivered email alerts.

Local Outreach free-discovery, legacy scheduler and backend were stopped at cutover to prevent divergent writes or duplicate scheduled discovery. Business model hashes were checked against the staged snapshot before cutover and had not changed. The local database and all source records remain intact; production is now the operational workspace. Do not resume laptop workers against a diverging copy without an explicit plan.

The production worker retains database-backed free-source schedules. It does not run paid discovery. Its Gmail/delivery branch is gated off by global pause and both sending flags. Follow-up records persist but do not send. Legacy overdue jobs must be reviewed before any later, separately approved sending enablement.

## Gmail — deliberately Testing

Used **shebafernandes5@gmail.com Chrome** to manage the existing `enter-outreach-gmail` Google Cloud project; confirmed its client matches production configuration without displaying secrets. Added only:

`https://outreach.enter.careers/api/v1/email-accounts/oauth/callback/`

The existing localhost callback was retained. The authorised mailbox remains **sheba@enterrecruitment.com**; the personal Cloud administrator account is not substituted as an Outreach sender.

Per the owner's explicit direction, OAuth remains **External / Testing**, with the existing authorised test users. Privacy policy, terms, branding completion, verification and publishing are deferred. Testing refresh-token expiry/reconnection and Google's applicable verification requirements remain limitations to durable general production Gmail use. No bypass, new scope or publishing action was performed. Near-instant Gmail push updates remain unimplemented; this deployment does not add them.

## Safety and costs

- Global pause ON; EMAIL_SEND_ENABLED=False; REAL_EMAIL_SENDING_APPROVED=False.
- Production paid-provider budgets zero; PredictLeads automatic discovery disabled; no Hunter/Gemini/TheirStack/PredictLeads credit-consuming calls.
- No real emails, no real unsubscribe/suppression changes, no fictional production opportunities added.
- Existing server base cost remains the approved **US$24/month** before tax. No new paid infrastructure purchased. Normal existing-bucket S3 storage/request charges apply; no fixed all-in invoice or hard spending cap is claimed. Lightsail's resource alarm feature has no additional monitoring charge.

## Rollback and recovery

On the dedicated Outreach host only:

```sh
cd /opt/enter-outreach/current/deploy/aws
sudo docker compose --env-file .env.production stop worker proxy web
```

This immediately stops public access and scheduling while retaining PostgreSQL and all volumes. **Never use `down -v` or restore over the production database.** Resume only the same approved image/configuration after fixing the issue, and recheck pause and sending gates.

This is the first live Outreach release, so there is no previous production image to claim as a completed code-version rollback. Database restore into an isolated target and scheduler restart recovery were validated. For future releases, save the prior immutable image/configuration and an off-host snapshot before migrations; revert code only when schema-compatible.

For database recovery: use the recovery-only bootstrap login, create a new empty database and restricted app role, assign that database to outreach_app, then restore using `pg_restore --no-owner --no-acl --role=outreach_app` under the recovery login. Validate model hashes and signing/token-encryption keys before switching the application. The current bootstrap credential is in `.env.database`, separate from `.env.production`. Restored secrets must not be guessed; never reuse Recruitment credentials or resources. Retain the old database during validation. Replacement infrastructure or destructive cleanup needs its own approval.

![Live authorised workspace](live-workspace.png)
