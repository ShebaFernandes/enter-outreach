#!/bin/sh
# Journal alert always; optional existing SNS topic only when separately configured.
set -eu
logger -p daemon.crit -t enter-outreach 'Outreach backup or health check failed. Inspect systemd service logs. No automatic repair or sending attempted.'
if [ -z "${OUTREACH_ALERT_TOPIC_ARN:-}" ]; then exit 0; fi
install -d -m 700 /var/lib/enter-outreach
# Bound notifications while a persistent fault is being investigated.
now=$(date -u +%s)
if [ -s /var/lib/enter-outreach/last-alert-success ]; then
  last=$(cat /var/lib/enter-outreach/last-alert-success)
  if [ "$((now-last))" -lt 86400 ]; then exit 0; fi
fi
aws sns publish --topic-arn "$OUTREACH_ALERT_TOPIC_ARN" --subject 'ENTER Outreach operations failure' --message 'An Outreach backup or health check failed. Inspect the systemd journal on the dedicated Outreach host. No automatic repair, provider retry or sending was attempted.' > /dev/null
echo "$now" > /var/lib/enter-outreach/last-alert-success
