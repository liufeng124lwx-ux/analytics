#!/bin/sh
# Runs on the server as root. Same-disk backups; keeps 7 days.
set -eu
umask 077
cd /opt/analytics
dc() { docker compose --env-file compose.env -f compose.yml "$@"; }
name=$(date -u +%Y%m%dT%H%M%SZ)
dir=backups/$name
mkdir -p "$dir"
dc exec -T analytics-postgres pg_dump -U plausible -Fc plausible > "$dir/postgres.dump"
dc exec -T analytics-clickhouse sh -c \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -q "$1"' sh \
  "BACKUP DATABASE plausible_events TO File('$name.zip')" > /dev/null
dc cp "analytics-clickhouse:/var/lib/clickhouse/backups/$name.zip" "$dir/clickhouse.zip" 2> /dev/null
dc exec -T analytics-clickhouse rm "/var/lib/clickhouse/backups/$name.zip"
test -s "$dir/postgres.dump" && test -s "$dir/clickhouse.zip"
touch "$dir/complete"
find backups -mindepth 1 -maxdepth 1 -type d -name '20??????T??????Z' -mtime +7 -exec rm -r {} +
echo "backup $dir"
