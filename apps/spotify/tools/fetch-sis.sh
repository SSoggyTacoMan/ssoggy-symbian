#!/bin/sh
# Download the newest symspot.sis built by GitHub Actions into ./dist.
set -eu
repo="${SYMSPOT_REPO:-SSoggyTacoMan/symspot}"
run_id=$(gh run list --repo "$repo" --workflow build-sis.yml --branch main --status success \
  --limit 1 --json databaseId --jq '.[0].databaseId')
[ -n "$run_id" ] || { echo "no successful build-sis run yet" >&2; exit 1; }
rm -rf dist && mkdir -p dist
gh run download "$run_id" --repo "$repo" --name symspot-sis --dir dist
echo "dist/symspot.sis from run $run_id; copy it to the phone and open it to install."
