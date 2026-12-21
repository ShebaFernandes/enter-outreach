#!/bin/sh
# Read-only health check; no email/provider calls or automatic repair.
set -eu
: "${OUTREACH_PUBLIC_BASE_URL:?Set the approved HTTPS origin}"
case "$OUTREACH_PUBLIC_BASE_URL" in https://*) ;; *) exit 1;; esac
cd "${OUTREACH_COMPOSE_DIR:-/opt/enter-outreach/current/deploy/aws}"
curl --fail --silent --show-error --max-time 20 "$OUTREACH_PUBLIC_BASE_URL/api/v1/health/ready/" > /dev/null
for service in db web worker proxy; do
  container=$(docker compose --env-file .env.production ps -q "$service")
  test -n "$container"
  test "$(docker inspect -f '{{.State.Running}}' "$container")" = true
done
docker compose --env-file .env.production exec -T web python -c 'import django; django.setup(); from django.conf import settings; from crm.models import DeliverySettings; assert DeliverySettings.objects.get().paused and not settings.EMAIL_SEND_ENABLED and not settings.REAL_EMAIL_SENDING_APPROVED'
test -s /var/lib/enter-outreach/last-backup-success
last=$(cat /var/lib/enter-outreach/last-backup-success)
now=$(date -u +%s)
test "$((now-last))" -lt 93600
used=$(df -P . | awk 'NR==2 {gsub(/%/,"",$5); print $5}')
test "$used" -lt 80
echo 'Outreach health, paused sending, backup freshness and disk checks passed.'
