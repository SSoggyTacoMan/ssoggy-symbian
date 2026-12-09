#!/bin/bash
# Deploys one commit of main to the AO3 relay. Installed once on a1 as ~/ao3relay/deploy.sh and run ONLY
# through the deploy key's forced command (see README.md): GitHub Actions can ask for "deploy <sha>", nothing else.
#
# It fetches the repo, checks the commit is on main, copies apps/ao3/relay/ over ~/ao3relay/relay, reinstalls
# dependencies if pyproject.toml changed, restarts `ao3relay`, and checks /v1/health. If the relay doesn't
# come back, the previous code is put back and restarted. The key (relay.env), the books (data/) and the venv
# live outside relay/, so a deploy never touches them.
set -euo pipefail

BASE="$HOME/ao3relay"
LIVE="$BASE/relay"
SRC="$BASE/src"                      # a plain clone of the repo, used only here
PREV="$BASE/relay-prev"              # the code before this deploy, for the rollback
REPO="${SYMBIAN_APPS_REPO:-git@github-symbian-apps:SSoggyTacoMan/ssoggy-symbian.git}"
UNIT="ao3relay"
PORT=8803
KEEP=(--exclude .pytest_cache --exclude __pycache__ --exclude '*.egg-info')

log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$BASE/deploy.log" >&2; }

# Accept exactly "deploy <40-hex sha>"; anything else is refused.
req="${SSH_ORIGINAL_COMMAND:-${1:-} ${2:-}}"
if [[ ! "$req" =~ ^deploy\ ([0-9a-f]{40})$ ]]; then
    log "refused: not 'deploy <sha>'"
    exit 2
fi
SHA="${BASH_REMATCH[1]}"

exec 9>"$BASE/deploy.lock"
flock -w 600 9 || { log "another deploy is still running"; exit 3; }

if [[ ! -d "$SRC/.git" ]]; then
    git clone -q --no-checkout "$REPO" "$SRC"
fi
git -C "$SRC" remote set-url origin "$REPO"
git -C "$SRC" fetch -q origin main
if ! git -C "$SRC" merge-base --is-ancestor "$SHA" origin/main; then
    log "refused: $SHA is not on main"
    exit 4
fi
# Under the lock: refuse a commit older than the one already live. GitHub doesn't guarantee that queued runs
# start in push order, so an old run can arrive after its descendant has deployed.
DEPLOYED_FILE="$BASE/deployed.sha"
if [[ -s "$DEPLOYED_FILE" ]]; then
    LAST="$(tr -d '[:space:]' < "$DEPLOYED_FILE")"
    if [[ "$LAST" != "$SHA" ]] && git -C "$SRC" cat-file -e "${LAST}^{commit}" 2>/dev/null \
        && git -C "$SRC" merge-base --is-ancestor "$SHA" "$LAST"; then
        log "refused: $SHA is older than the deployed $LAST"
        exit 6
    fi
fi

NEW="$(mktemp -d)"
trap 'rm -rf "$NEW"' EXIT
git -C "$SRC" archive "$SHA" apps/ao3/relay | tar -x -C "$NEW"

health() {
    for _ in $(seq 1 20); do
        if curl -fsS -m 3 "http://127.0.0.1:${PORT}/v1/health" >/dev/null 2>&1; then return 0; fi
        sleep 2
    done
    return 1
}

deps_changed=0
cmp -s "$NEW/apps/ao3/relay/pyproject.toml" "$LIVE/pyproject.toml" || deps_changed=1

install_deps() { "$BASE/.venv/bin/pip" install -q -e "$LIVE"; }

log "deploying $SHA (dependencies changed: $deps_changed)"
mkdir -p "$PREV"
rsync -a --delete "${KEEP[@]}" "$LIVE/" "$PREV/"

# Every step after the snapshot is guarded with `|| ok=0` (set -e would exit here and skip the rollback below).
ok=1
rsync -a --delete "${KEEP[@]}" "$NEW/apps/ao3/relay/" "$LIVE/" || { log "copying the new code failed"; ok=0; }
if [[ "$ok" = 1 ]] && [[ "$deps_changed" = 1 ]]; then
    install_deps || { log "installing dependencies failed"; ok=0; }
fi
if [[ "$ok" = 1 ]]; then
    sudo -n systemctl restart "$UNIT" || { log "restart failed"; ok=0; }
fi
if [[ "$ok" = 1 ]] && health; then
    echo "$SHA" > "$DEPLOYED_FILE"
    log "deployed $SHA"
    exit 0
fi

log "deploy of $SHA failed: rolling back"
rb=1
rsync -a --delete "${KEEP[@]}" "$PREV/" "$LIVE/" || rb=0
# Dependencies may have been (partly) changed even if the install failed: put the old set back.
if [[ "$rb" = 1 ]] && [[ "$deps_changed" = 1 ]]; then install_deps || rb=0; fi
if [[ "$rb" = 1 ]]; then sudo -n systemctl restart "$UNIT" || rb=0; fi
if [[ "$rb" = 1 ]] && health; then
    log "rolled back"
else
    log "rollback didn't come back either: check 'journalctl -u $UNIT'"
fi
exit 5
