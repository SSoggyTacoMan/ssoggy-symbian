# Moving from the three old repos

The history, tags and CI are already here. What GitHub and your servers still hold from the old repos
(`belle-chat`, `symspot`, `symbiscord`) has to be moved by hand. Do it in this order, **then** enable Actions.

GitHub Actions is **disabled** on this repo on purpose: the first push would otherwise have run every
workflow (including the three relay deploys and two release builds) against nothing configured.

## 1. Secrets (values cannot be copied; GitHub never shows them)

Re-create from your password manager / the original key files:

| App | Where | Names |
|---|---|---|
| whatsapp | environment `a1` | `A1_SSH_KEY`, `A1_KNOWN_HOSTS`, `A1_HOST` |
| spotify | repository | `SYMSPOT_SIGN_KEY`, `RELAY_SSH_KEY`, `RELAY_KNOWN_HOSTS`, `RELAY_HOST` |
| discord | environment `relay` | `RELAY_DEPLOY_KEY`, `RELAY_HOST_KEY`, `RELAY_DEPLOY_HOST` |

```bash
gh secret set A1_SSH_KEY -R SSoggyTacoMan/symbian-apps --env a1 < path/to/key
gh secret set SYMSPOT_SIGN_KEY -R SSoggyTacoMan/symbian-apps < path/to/symspot.key
```

The environments `a1` (branch policy: `main` only) and `relay` already exist in this repo.

## 2. Servers

The old checkouts on the servers have unrelated history (every commit has a new SHA), so each needs a
one-time switch. Do this per server **before** enabling Actions. Take the server's secrets/state files with you:
gitignored files stay on disk when the branch switches, but they sit at the **old** path.

Private repo: the servers must be able to read it. Either give each server a read-only deploy key
(Settings > Deploy keys) and use the `git@github.com:` URL, or make this repo public (the three old ones were).

### whatsapp (`~/belle-chat`)

```bash
cd ~/belle-chat
git remote set-url origin git@github.com:SSoggyTacoMan/symbian-apps.git
git fetch origin main && git checkout -B main origin/main
mv gateway/.env apps/whatsapp/gateway/.env        # untracked secrets file, if you have one
cd apps/whatsapp/gateway && docker compose up -d --build --wait
```

Containers and volumes keep their names (the compose project is still called `gateway`). Then change the
forced command in `~/.ssh/authorized_keys` to
`command="$HOME/belle-chat/apps/whatsapp/gateway/deploy.sh",restrict ...`.

### spotify (`~/symspot`)

```bash
cd ~/symspot
git status --ignored --short relay                 # lists untracked runtime files (token, .env, librespot-cache, ...)
git remote set-url origin git@github.com:SSoggyTacoMan/symbian-apps.git
git fetch origin main && git checkout -B main origin/main
mkdir -p apps/spotify/relay && mv relay/<each ignored file or dir from above> apps/spotify/relay/
.venv/bin/pip install -e ./apps/spotify/relay
sudo cp apps/spotify/relay/deploy/symspot-relay.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl restart symspot-relay
```

(If you added your own `Environment=` lines with `systemctl edit`, they live in an override and survive the `cp`.)
Then change the forced command in `~/.ssh/authorized_keys` to
`command="/home/ubuntu/symspot/apps/spotify/relay/deploy/update.sh",restrict ...`.

### discord (`~/symbiscord`)

`deploy.sh` is a copy, not a checkout: install the new one once, and it repoints its own source clone.

```bash
scp apps/discord/relay/deploy/deploy.sh <server>:symbiscord/deploy.sh
```

## 3. Switch Actions on

```bash
gh api -X PUT repos/SSoggyTacoMan/symbian-apps/actions/permissions -F enabled=true
```

Then run each deploy once by hand (Actions > the workflow > Run workflow) and watch it go green.

## 4. Release numbering and "latest"

Builds continue the old counters (whatsapp from 32, spotify from b61, discord from 29), so new tags
don't collide with imported ones. Releases never claim GitHub's "Latest" badge, because three apps share
one repo and GitHub allows only one.

## 5. After everything works

Archive `belle-chat`, `symspot` and `symbiscord` with a pointer to this repo (Settings > Archive), and
update any links to them. Not before: the old servers' deploy keys and your forks may still point there.
