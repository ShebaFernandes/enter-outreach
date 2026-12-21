#!/bin/sh
# Installed only on the separately approved Outreach host. No provisioning.
set -eu
umask 077
: "${OUTREACH_BACKUP_S3_URI:?Set the approved private Outreach prefix}"
case "$OUTREACH_BACKUP_S3_URI" in s3://enter-prod-mumbai-backups-431988153216/outreach/production/backups) ;; *) echo 'Only the approved Outreach backup prefix is permitted.' >&2; exit 1;; esac
export AWS_MAX_ATTEMPTS=1
cd "${OUTREACH_COMPOSE_DIR:-/opt/enter-outreach/current/deploy/aws}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
stamp=$(date -u +%Y%m%dT%H%M%SZ)-$(cat /proc/sys/kernel/random/uuid)
docker compose --env-file .env.production exec -T db pg_dump --format=custom --no-owner --no-acl -U outreach_app -d enter_outreach_production > "$work/outreach.dump"
test -s "$work/outreach.dump"
# Verify archive structure locally before upload. A restore drill is still required.
docker compose --env-file .env.production exec -T db pg_restore --list < "$work/outreach.dump" > /dev/null
(cd "$work" && sha256sum outreach.dump) > "$work/outreach.sha256"
aws s3 cp "$work/outreach.dump" "$OUTREACH_BACKUP_S3_URI/$stamp.dump" --sse AES256 --only-show-errors
aws s3 cp "$work/outreach.sha256" "$OUTREACH_BACKUP_S3_URI/$stamp.sha256" --sse AES256 --only-show-errors
install -d -m 700 /var/lib/enter-outreach
date -u +%s > /var/lib/enter-outreach/last-backup-success
echo 'Outreach off-host backup uploaded. Restore drill not implied.'
