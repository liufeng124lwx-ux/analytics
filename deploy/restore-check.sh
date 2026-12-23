#!/bin/sh
# Runs on the server as root. Restores the newest backup into *_restore_check databases,
# prints row counts next to the live ones, and drops only those databases.
set -eu
cd /opt/analytics
dc() { docker compose --env-file compose.env -f compose.yml "$@"; }
pg() { dc exec -T analytics-postgres "$@"; }
ch() {
  dc exec -T analytics-clickhouse sh -c \
    'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -q "$1"' sh "$1"
}
dir=$(dirname "$(ls -d backups/*/complete | sort | tail -1)")
zip=restore-check.zip
cleanup() {
  pg dropdb -U plausible --if-exists plausible_restore_check
  ch "DROP DATABASE IF EXISTS plausible_events_restore_check SYNC"
  dc exec -T analytics-clickhouse rm -f "/var/lib/clickhouse/backups/$zip"
}
trap cleanup EXIT
pg createdb -U plausible plausible_restore_check
pg pg_restore -U plausible --exit-on-error -d plausible_restore_check < "$dir/postgres.dump"
dc exec -T analytics-clickhouse mkdir -p /var/lib/clickhouse/backups
dc cp -q "$dir/clickhouse.zip" "analytics-clickhouse:/var/lib/clickhouse/backups/$zip"
dc exec -T analytics-clickhouse chown clickhouse:clickhouse "/var/lib/clickhouse/backups/$zip"
ch "RESTORE DATABASE plausible_events AS plausible_events_restore_check FROM File('$zip')" > /dev/null
for db in plausible plausible_restore_check; do
  echo "$db: $(pg psql -U plausible -d $db -Atc 'select (select count(*) from users), (select count(*) from sites), (select count(*) from goals), (select count(*) from schema_migrations)')"
done
for db in plausible_events plausible_events_restore_check; do
  echo "$db: $(ch "SELECT (SELECT count() FROM $db.events_v2), (SELECT count() FROM $db.sessions_v2)")"
done
echo "restored from $dir"
