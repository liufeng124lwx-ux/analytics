#!/bin/sh
# Usage: DEPLOY_HOST=<ssh alias> deploy/release.sh <full commit sha>
#        DEPLOY_HOST=<ssh alias> deploy/release.sh --files   (uploads deploy/ only)
# Uploads deploy/ and switches the server to that image; puts the old tag back if it is not ready.
set -eu
tag=${1:?commit sha}
case $tag in --files) ;; *[!0-9a-f]*) echo "not a commit sha: $tag" >&2; exit 2;; esac
host=${DEPLOY_HOST:?}
cd "$(dirname "$0")"
COPYFILE_DISABLE=1 tar --no-xattrs --exclude __pycache__ -cf - compose.yml clickhouse backup.sh restore-check.sh activate.sh provision.sh provision.exs sites monitor |
  ssh "$host" 'sudo tar --no-same-owner -C /opt/analytics -xf -'
[ "$tag" = --files ] || ssh "$host" "sudo sh /opt/analytics/activate.sh $tag"
