#!/bin/sh
# Usage: DEPLOY_HOST=<ssh alias> deploy/release.sh <full commit sha>
# Uploads deploy/ and switches the server to that image; puts the old tag back if it is not ready.
set -eu
tag=${1:?commit sha}
case $tag in *[!0-9a-f]*) echo "not a commit sha: $tag" >&2; exit 2;; esac
host=${DEPLOY_HOST:?}
cd "$(dirname "$0")"
tar -cf - compose.yml clickhouse backup.sh restore-check.sh activate.sh provision.sh provision.exs sites |
  ssh "$host" 'sudo tar --no-same-owner -C /opt/analytics -xf -'
ssh "$host" "sudo sh /opt/analytics/activate.sh $tag"
