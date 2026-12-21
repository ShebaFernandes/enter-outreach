#!/bin/sh
# Read-only export of Outreach's local database. Never touches the recruiter DB.
set -eu
umask 077
backup_path=${1:?Supply a private destination ending in .dump}
if [ -e "$backup_path" ]; then
  echo 'Destination already exists; refusing to overwrite.' >&2
  exit 1
fi
docker exec enter-outreach-db sh -c 'exec pg_dump --format=custom --no-owner --no-acl -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$backup_path"
if [ ! -s "$backup_path" ]; then
  echo 'Backup is empty; do not migrate.' >&2
  exit 1
fi
chmod 600 "$backup_path"
echo 'Private Outreach database export completed. Do not upload it publicly.'
