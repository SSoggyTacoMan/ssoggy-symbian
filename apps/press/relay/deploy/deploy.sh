#!/usr/bin/env bash
# Deploys one commit of main to the Sympress relay. Installed once on the server as
# ~/sympress/deploy.sh and run through the deploy key's forced command (see README.md next to this
# file): GitHub Actions can ask for "deploy <sha>", nothing else.
#
# It opens a Better Stack maintenance report, pauses the relay's monitor, checks the commit out,
# restarts, checks /health, goes back to the old commit if that fails, and closes the report.
#
# Everything is inside main(), which bash reads whole before running it.
set -euo pipefail

BASE="$HOME/sympress"
REPO=/srv/sympress/src
UV=/srv/sympress/tool/bin/uv
SERVICE=sympress-relay
HEALTH=http://127.0.0.1:8790/api/v1/health
# Better Stack: the token is in $BASE/betterstack.token (mode 600). The rest are not secrets.
API=https://uptime.betterstack.com/api/v2
STATUS_PAGE=272813
RESOURCE=9106945
MONITOR=5474431

log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$BASE/deploy.log" >&2; }
as_relay() { sudo -n -u sympress -H "$@"; }

stack() {  # stack <method> <path> <json>
    curl -sS -f -m 20 -X "$1" "$API$2" -H "Authorization: Bearer $(cat "$BASE/betterstack.token")" \
        -H "Content-Type: application/json" -d "$3"
}

report=""
announce() {
    local now end
    now=$(date -u +%FT%TZ)
    end=$(date -u -d '+10 minutes' +%FT%TZ)
    report=$(stack POST "/status-pages/$STATUS_PAGE/status-reports" "{\"title\":\"Sympress news relay update\",
        \"message\":\"We're updating the Sympress news relay. It'll be back within a few minutes.\",
        \"report_type\":\"maintenance\",\"starts_at\":\"$now\",\"ends_at\":\"$end\",
        \"affected_resources\":[{\"status_page_resource_id\":\"$RESOURCE\",\"status\":\"maintenance\"}]}" |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["id"])')
    stack PATCH "/monitors/$MONITOR" '{"paused":true}' >/dev/null
}

finish() {  # finish <message>: close the report and watch again. Runs however the deploy ends.
    [ -n "$report" ] || return 0
    stack POST "/status-pages/$STATUS_PAGE/status-reports/$report/status-updates" "{\"message\":\"$1\",
        \"affected_resources\":[{\"status_page_resource_id\":\"$RESOURCE\",\"status\":\"resolved\"}]}" >/dev/null ||
        log "could not post the completion update"
    stack PATCH "/status-pages/$STATUS_PAGE/status-reports/$report" "{\"ends_at\":\"$(date -u +%FT%TZ)\"}" >/dev/null ||
        log "could not end the report"
    stack PATCH "/monitors/$MONITOR" '{"paused":false}' >/dev/null || log "could not resume the monitor: do it by hand"
    report=""
}

install_and_restart() {  # one chain: inside `if`, set -e doesn't stop at a step that fails
    as_relay git -C "$REPO" checkout -q --force --detach "$1" &&
        as_relay sh -c "cd $REPO/apps/press/relay && $UV sync -q --python 3.13 --frozen --no-install-project" &&
        sudo -n systemctl restart "$SERVICE"
}

healthy() {
    local answer
    for _ in $(seq 30); do
        if answer=$(curl -fsS -m 2 "$HEALTH" 2>/dev/null) && [[ "$answer" == *'"ok": true'* ]]; then return 0; fi
        sleep 1
    done
    return 1
}

main() {
    # The forced command passes what the client asked for in SSH_ORIGINAL_COMMAND.
    local request="${SSH_ORIGINAL_COMMAND:-${1:-} ${2:-}}"
    if [[ ! "$request" =~ ^deploy\ ([0-9a-f]{40})$ ]]; then
        log "refused: not 'deploy <sha>'"
        return 2
    fi
    local new="${BASH_REMATCH[1]}" old
    exec 9>"$BASE/deploy.lock"
    flock -w 600 9 || { log "another deploy is still running"; return 3; }

    as_relay git -C "$REPO" fetch -q origin main
    if ! as_relay git -C "$REPO" merge-base --is-ancestor "$new" origin/main; then
        log "refused: $new is not on main"
        return 4
    fi
    old=$(as_relay git -C "$REPO" rev-parse HEAD)
    if as_relay git -C "$REPO" diff --quiet "$old" "$new" -- apps/press/relay && healthy; then
        log "$new changes nothing in the relay: not restarted"
        return 0
    fi
    [ -s "$BASE/betterstack.token" ] || { log "no $BASE/betterstack.token: no maintenance report, so no restart"; return 6; }

    trap 'finish "The update did not finish. We are looking into it."' EXIT    # first: announce can fail halfway
    announce
    log "deploying $new (was $old)"
    if install_and_restart "$new" && healthy; then
        finish "Completed - service is healthy."
        log "deployed $new"
        return 0
    fi
    log "$new is not healthy: rolling back to $old"
    sudo -n journalctl -u "$SERVICE" -n 30 --no-pager >&2 || true
    if install_and_restart "$old" && healthy; then
        finish "The update was undone - service is healthy on the previous version."
        log "rolled back"
    else
        log "rollback didn't come back either: check 'journalctl -u $SERVICE'"
    fi
    return 5
}

# One line, so bash has read the exit before anything changes this file.
main "$@"; exit
