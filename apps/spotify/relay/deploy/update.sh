#!/usr/bin/env bash
# Updates the relay on a server to the latest main, restarts it and checks
# that it answers. If it doesn't, goes back to the commit it ran before.
#
# GitHub Actions runs this over SSH (.github/workflows/spotify-relay.yml): the
# deploy key in ~/.ssh/authorized_keys may run only this script, e.g.
#   command="/home/ubuntu/symspot/apps/spotify/relay/deploy/update.sh",restrict ssh-ed25519 AAAA... github-actions-symspot
# It also works by hand: ~/symspot/apps/spotify/relay/deploy/update.sh
#
# Everything is inside main(), which bash reads whole before running it:
# the git checkout below rewrites this very file.
set -euo pipefail

main() {
    local repo=/home/ubuntu/symspot
    local service=symspot-relay
    local health=https://127.0.0.1:8801/v1/health

    cd "$repo"
    local old new
    old=$(git rev-parse HEAD)
    git fetch --quiet origin main
    new=$(git rev-parse FETCH_HEAD)

    if [[ "$old" == "$new" ]] && healthy "$health"; then
        echo "Already at $(git log -1 --format='%h %s'), relay healthy."
        return 0
    fi

    echo "Deploying $(git log -1 --format='%h %s' "$new") (was ${old:0:7})"
    install_and_restart "$new" "$service"

    if healthy "$health"; then
        echo "Relay healthy at ${new:0:7}."
        return 0
    fi

    echo "Relay not healthy after restart, rolling back to ${old:0:7}." >&2
    sudo journalctl -u "$service" -n 40 --no-pager >&2 || true
    install_and_restart "$old" "$service"
    if healthy "$health"; then
        echo "Rolled back; relay healthy at ${old:0:7}." >&2
    else
        echo "Rollback did not help either: relay is down." >&2
    fi
    return 1
}

install_and_restart() {
    local commit=$1 service=$2
    git checkout --quiet --force -B main "$commit"
    .venv/bin/pip install --quiet -e ./apps/spotify/relay
    sudo systemctl restart "$service"
}

# Up to 30 s for the relay to answer on its HTTPS port.
healthy() {
    local url=$1
    for _ in $(seq 30); do
        if curl -skf -o /dev/null --max-time 2 "$url"; then
            return 0
        fi
        sleep 1
    done
    return 1
}

# One line, so bash has read the exit before main changes the file.
main "$@"; exit
