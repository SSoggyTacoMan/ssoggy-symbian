# Moving from the three old repos

This records how `belle-chat`, `symspot` and `symbiscord` became this repo, and what is left.
Everything on server `a1` was switched on 2026-12-08.

## What was done

- **History, tags, CI paths:** all in this repo (see the README). Release builds continue the old
  counters (whatsapp from 32, spotify from b61, discord from 29) and never claim GitHub's single "Latest" badge.
- **Server `a1`:**
  - `~/belle-chat` and `~/symspot` are checkouts of this repo now (`origin` = `git@github-symbian-apps:...`).
    The gitignored `gateway/.env` moved to `apps/whatsapp/gateway/.env`.
  - `symspot-relay.service` runs from `apps/spotify/relay`; the relay is healthy.
  - `~/symbiscord/deploy.sh` is the new script; its source clone repoints itself.
  - The forced-command paths in `~/.ssh/authorized_keys` point at the new script locations.
  - The three deploy scripts were each run once by hand from the new layout: all succeeded.
  - Backup of the old state: `~/migration-backup-2026-12-08` on `a1`.
- **Private repo access:** `a1` reads this repo with a read-only deploy key (`~/.ssh/symbian_apps_deploy`,
  alias `github-symbian-apps` in `~/.ssh/config`, GitHub host keys pinned in `known_hosts`).
- **CI secrets:** new SSH keypairs, one per app, each pinned to its deploy script with `command=...,restrict`
  in `authorized_keys`. The private halves went straight into GitHub secrets and were deleted locally.

  | App | Where | Secrets |
  |---|---|---|
  | whatsapp | environment `a1` (main only) | `A1_SSH_KEY`, `A1_KNOWN_HOSTS`, `A1_HOST` |
  | spotify | repository | `RELAY_SSH_KEY`, `RELAY_KNOWN_HOSTS`, `RELAY_HOST` |
  | discord | environment `relay` | `RELAY_DEPLOY_KEY`, `RELAY_HOST_KEY`, `RELAY_DEPLOY_HOST` |

## Still open

- **`SYMSPOT_SIGN_KEY`** (repository secret): the private key behind `apps/spotify/phone/signing/symspot.cer`.
  It can't be regenerated, only copied from wherever you keep it. Without it, spotify builds sign with
  Qt's test certificate and the release job refuses to publish.
  `gh secret set SYMSPOT_SIGN_KEY -R SSoggyTacoMan/symbian-apps < path/to/symspot.key`
- **Old CI keys on `a1`:** the three original `command=` lines in `~/.ssh/authorized_keys` still work
  for the old repos. Remove them once those repos are archived (the `.pre-monorepo` backup next to the file
  shows which they were).
- **Archive** `belle-chat`, `symspot` and `symbiscord` with a pointer to this repo (Settings > Archive).
