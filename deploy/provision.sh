#!/bin/sh
# Runs on the server as root: provision.sh <domain>. Needs sites/<domain>.json.
# The admin login and the Stats API key are generated once into admin.json (root only).
set -eu
umask 077
cd /opt/analytics
spec=sites/${1:?domain}.json
test -f "$spec"
dc() { docker compose --env-file compose.env -f compose.yml "$@"; }
if [ ! -s admin.json ]; then
  printf '{"email":"admin@%s","password":"%s","api_key":"%s"}\n' \
    "$1" "$(openssl rand -base64 24)" "$(openssl rand -hex 32)" > admin.json
fi
run() { dc exec -T analytics-app sh -c "$1"; }
trap 'run "rm -rf /tmp/provision"' EXIT
run "umask 077; mkdir -p /tmp/provision"
run "cat > /tmp/provision/site.json" < "$spec"
run "cat > /tmp/provision/admin.json" < admin.json
run "cat > /tmp/provision/provision.exs" < provision.exs
run '/app/bin/plausible rpc "Code.eval_file(\"/tmp/provision/provision.exs\")"'
