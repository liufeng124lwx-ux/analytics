#!/bin/sh
# Runs on the server as root: activate.sh <tag>
set -eu
new=${1:?tag}
cd /opt/analytics
dc() { docker compose --env-file compose.env -f compose.yml "$@"; }
set_tag() { sed -i "s/^TAG=.*/TAG=$1/" compose.env; }
old=$(sed -n 's/^TAG=//p' compose.env)

restore_old() {
  trap - EXIT
  echo "release $new failed" >&2
  dc logs --tail 40 analytics-app >&2 || true
  if [ -n "$old" ]; then
    set_tag "$old"
    dc up -d --wait --wait-timeout 180 analytics-app && echo "restored $old" >&2
  else
    set_tag ""
  fi
  exit 1
}

set_tag "$new"
trap restore_old EXIT
dc pull -q analytics-app
dc up -d --wait --wait-timeout 180 analytics-postgres analytics-clickhouse
[ -z "$old" ] || sh ./backup.sh
dc run --rm -T analytics-app db createdb
dc run --rm -T analytics-app db migrate
dc up -d --wait --wait-timeout 180 analytics-app
trap - EXIT
echo "running $new (previous: ${old:-none})"
