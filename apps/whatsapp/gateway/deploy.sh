#!/usr/bin/env bash
# Server-side deploy for the relay + gateway, run by .github/workflows/whatsapp-deploy-relay.yml.
#
# The CI key in ~/.ssh/authorized_keys is pinned to this script with a forced command, so a leaked
# key can only ever deploy a commit that is already on origin/main:
#
#   command="$HOME/belle-chat/apps/whatsapp/gateway/deploy.sh",restrict ssh-ed25519 AAAA... belle-relay-deploy
#
# The workflow passes the commit to deploy as the ssh "command"; it arrives in SSH_ORIGINAL_COMMAND.
# Run by hand as:  apps/whatsapp/gateway/deploy.sh <sha>   (no sha: latest origin/main)
#
# Everything sits inside main() so bash parses the whole file before running it: the git merge below
# rewrites this very file, and bash otherwise keeps reading a script from disk as it executes.
set -euo pipefail

main() {
  local repo="${BELLE_REPO:-$HOME/belle-chat}"
  local want="${SSH_ORIGINAL_COMMAND:-${1:-}}"

  if [[ -n "$want" && ! "$want" =~ ^[0-9a-f]{7,40}$ ]]; then
    echo "deploy: refusing '$want': expected a commit sha" >&2
    exit 2
  fi

  # One deploy at a time, even if two workflow runs (or a person) start at once.
  exec 9>"/tmp/belle-deploy.lock"
  flock -w 600 9 || { echo "deploy: another deploy is still running" >&2; exit 3; }

  cd "$repo"
  git fetch --quiet origin main
  local target
  target="$(git rev-parse --verify "${want:-origin/main}^{commit}")"
  if ! git merge-base --is-ancestor "$target" origin/main; then
    echo "deploy: $target is not on origin/main" >&2
    exit 2
  fi

  local before
  before="$(git rev-parse HEAD)"
  # Fast-forward only: a hand edit on the server makes this fail loudly instead of being overwritten.
  git merge --ff-only --quiet "$target"
  echo "deploy: $(git rev-parse --short "$before") -> $(git rev-parse --short HEAD)"

  cd apps/whatsapp/gateway
  # Only services whose image or config changed are recreated, so OpenWA (and everyone's linked
  # WhatsApp session) stays up across relay-only deploys. --wait blocks until healthchecks pass.
  if docker compose up -d --build --wait --wait-timeout 180; then
    docker image prune -f >/dev/null   # drop the dangling layers each rebuild leaves behind
    docker compose ps
    echo "deploy: ok"
    return 0
  fi

  # The repo is public, so its Actions logs are too: container logs (phone numbers, IPs) stay on the
  # server and only health state goes back over the CI channel.
  local log
  log="$HOME/belle-deploy-logs/$(date -u +%Y%m%dT%H%M%SZ)-$(git rev-parse --short HEAD).log"
  mkdir -p "$(dirname "$log")" && chmod 700 "$(dirname "$log")"
  docker compose logs --tail 200 relay openwa >"$log" 2>&1 || true
  echo "deploy: unhealthy after update, container logs saved on the server in $log" >&2
  docker compose ps --format '{{.Name}}: {{.Status}}' >&2 || true
  rollback "$before"
  exit 1
}

# Put the server back on the commit that was running before this deploy.
rollback() {
  local before="$1"
  echo "deploy: rolling back to $(git rev-parse --short "$before")" >&2
  git reset --hard --quiet "$before"
  docker compose up -d --build --wait --wait-timeout 180 >&2 \
    && echo "deploy: rolled back, previous version is healthy" >&2 \
    || echo "deploy: ROLLBACK ALSO UNHEALTHY, check the server by hand" >&2
}

main "$@"; exit $?   # same line: never read past here, even if the file changed under us
