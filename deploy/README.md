# Self-hosted deployment

Pushing to `custom` builds `ghcr.io/<owner>/analytics:<commit sha>` (community edition, amd64).

    DEPLOY_HOST=<ssh alias> deploy/release.sh <commit sha>

- Roll back: run the same command with the older sha. Database migrations are not reversed; if the
  older version cannot run on the newer schema, restore the backup taken just before the release.
- `backup.sh` runs daily from cron on the server and before each release, and keeps 7 days on the
  same disk. `restore-check.sh` proves the newest backup restores.
- `env.example` lists the server-side env files. Never commit real values.
- `master` follows upstream; merge it into `custom` to update.
- `provision.sh <domain>` creates the admin, site, goals, allowed properties and Stats API key from
  `sites/<domain>.json`. Add new events there and run it again.
- Shared Caddy: the config file inside the container can be stale, because a file bind mount keeps
  the old inode when the host file is replaced. Never reload from the container's
  `/etc/caddy/Caddyfile`. Copy the current host file in, validate and reload that copy, and compare
  every hostname in the *running* config (admin API) before and after.
- `monitor/` sends a daily report and hourly alerts to a Feishu group bot; thresholds are in
  `sites/<domain>.json`. Turn it on with `ssh -t <host> 'sudo bash /opt/analytics/monitor/setup-feishu.sh'`.
  It runs on the same server, so it cannot report that the whole server is down.
