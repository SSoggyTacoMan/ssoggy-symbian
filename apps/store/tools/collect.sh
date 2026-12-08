#!/usr/bin/env bash
# Gathers what store-release.yml needs into <workdir>, using the gh CLI (GH_TOKEN, GITHUB_REPOSITORY):
#
#   <workdir>/previous/          every asset of the newest published store/build-N release
#   <workdir>/artifacts/<id>/    the newest main-branch build artifact of each app that has a meta.json
#   <workdir>/legacy/<id>/       only where an app has neither: its newest old per-app release
#   <workdir>/changelogs/<id>.txt  commit subjects since the previous release, for apps with a new artifact
#
# Writes `tag=store/build-N` (the next tag) to $GITHUB_OUTPUT when that is set.
# Which apps exist, their workflows, artifact names and old tag patterns: apps/store/catalog/apps.json.
set -euo pipefail

work=${1:?usage: collect.sh <workdir>}
here=$(cd "$(dirname "$0")" && pwd)
cfg="$here/../catalog/apps.json"
repo=${GITHUB_REPOSITORY:?}

rm -rf "$work"
mkdir -p "$work/previous" "$work/artifacts" "$work/legacy" "$work/changelogs"

# ---- previous store release (the newest published one; drafts are ignored)
prev_n=$(gh release list --limit 200 --json tagName,isDraft \
    --jq '[.[] | select(.isDraft | not) | .tagName | select(startswith("store/build-")) | sub("store/build-"; "") | tonumber] | max // 0')
echo "previous store release: ${prev_n}"
if [ "$prev_n" -gt 0 ]; then
    gh release download "store/build-${prev_n}" --dir "$work/previous" --clobber
fi
tag="store/build-$((prev_n + 1))"
if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "tag=${tag}" >> "$GITHUB_OUTPUT"; fi

all_tags=$(gh release list --limit 300 --json tagName --jq '.[].tagName')

while IFS=$'\t' read -r id workflow artifact prefix regex version_from signer; do
    echo "== ${id}"
    # tab is whitespace to `read`, so an empty field would collapse: "-" stands for none
    [ "$prefix" = "-" ] && prefix=""
    [ "$regex" = "-" ] && regex=""
    signer_args=()
    [ "$signer" != "-" ] && signer_args=(--signer "$signer")
    # ---- newest usable artifact on main (an old artifact without meta.json is skipped)
    found=""
    # Only pushes to main of THIS repository count. Without --event push a pull request from a fork whose
    # branch is called "main" would match --branch main, and its artifact (any meta.json it likes) would be
    # published as Latest. Belt and braces: the run's head repository must be this one and its commit must
    # be on the checked-out main.
    while IFS=$'\t' read -r run sha; do
        head_repo=$(gh api "repos/${repo}/actions/runs/${run}" --jq '.head_repository.full_name // ""')
        if [ "$head_repo" != "$repo" ] || ! git merge-base --is-ancestor "$sha" HEAD 2>/dev/null; then
            echo "skipping run ${run}: not a build of ${repo} main"
            continue
        fi
        dir="$work/artifacts/$id"
        rm -rf "$dir"; mkdir -p "$dir"
        if gh run download "$run" --name "$artifact" --dir "$dir" 2>/dev/null \
            && [ -n "$(find "$dir" -name meta.json -print -quit)" ]; then
            found=$run
            echo "artifact of run ${run}"
            break
        fi
        rm -rf "$dir"
    done < <(gh run list --workflow "$workflow" --branch main --event push --status success --limit 8 \
                --json databaseId,headSha --jq '.[] | [.databaseId, .headSha] | @tsv')

    # ---- changelog: what changed in this app's folders since the commit the previous release was built from
    if [ -n "$found" ]; then
        new_commit=$(jq -r .commit "$(find "$work/artifacts/$id" -name meta.json -print -quit)")
        old_commit=""
        if [ -f "$work/previous/catalog.json" ]; then
            old_commit=$(jq -r --arg id "$id" '.apps[] | select(.id == $id) | .commit // ""' "$work/previous/catalog.json")
        fi
        mapfile -t paths < <(jq -r --arg id "$id" '.apps[] | select(.id == $id) | .paths[]' "$cfg")
        range=("-n" "6" "$new_commit")
        if [ -n "$old_commit" ] && git cat-file -e "${old_commit}^{commit}" 2>/dev/null; then
            range=("-n" "8" "${old_commit}..${new_commit}")
        fi
        git log --no-merges --pretty='- %s' "${range[@]}" -- "${paths[@]}" > "$work/changelogs/$id.txt" || true
    fi

    # ---- old per-app release, only for an app with nothing else to go on
    in_previous=""
    if [ -f "$work/previous/catalog.json" ]; then
        in_previous=$(jq -r --arg id "$id" '.apps[] | select(.id == $id) | .id' "$work/previous/catalog.json")
    fi
    if [ -z "$found" ] && [ -z "$in_previous" ] && [ -n "$prefix" ]; then
        best_code=0; best_tag=""
        while IFS= read -r t; do
            case "$t" in "$prefix"*) ;; *) continue ;; esac
            if [[ "$t" =~ $regex ]] && [ "${BASH_REMATCH[1]}" -gt "$best_code" ]; then
                best_code=${BASH_REMATCH[1]}; best_tag=$t
            fi
        done <<< "$all_tags"
        if [ -n "$best_tag" ]; then
            echo "old release ${best_tag} (build ${best_code})"
            mkdir -p "$work/legacy/$id"
            gh release download "$best_tag" --dir "$work/legacy/$id" --clobber
            # The old releases carry no meta.json: the build comes from the tag, the version from the repo now,
            # and the signer is the one their release job insisted on (Symspot's own certificate).
            python3 "$here/make_meta.py" --app "$id" --version-from "$here/../../../$version_from" \
                --version-code "$best_code" --commit "$(git rev-parse HEAD)" "${signer_args[@]}" --out "$work/legacy/$id/meta.json"
        fi
    fi
done < <(jq -r '.apps[] | [.id, .workflow, .artifact, (.legacyTagPrefix // "-"), (.legacyCodeRegex // "-"), .versionFrom, (.requireSigner // "-")] | @tsv' "$cfg")

echo "collected for ${repo}:"
find "$work" -maxdepth 3 -type f | sort
