# Running the Sympress relay as a service

There are two ways to run it. **At home**, the systemd unit on any Linux machine that is always on, and you pair your phone
with a code. **The public relay** on a1, which the app has built in: install Sympress from Symstore and it works, with no
code or password.

## The public relay on a1

| What | Where |
|---|---|
| Phone address (built in, `phone/qml/js/config.js`) | `https://sympress.ssoggy.com:9443` |
| Service | `sympress-relay`, user `sympress`, listening on `127.0.0.1:8790` only |
| Code and data | `/srv/sympress/src` (a clone of this repo), `/srv/sympress/data` (one database per phone in `accounts/`) |
| Settings | `/srv/sympress/relay.env` (mode 600), see below |
| nginx | `/etc/nginx/sites-available/sympress.conf`, a copy of `nginx-sympress.conf` |
| Certificates | `:9443` Symbiscord's self-signed one, built into the app; `:443` Let's Encrypt (certbot) |
| DNS | `sympress.ssoggy.com` A record, DNS only |
| Monitoring | Better Stack monitor "Sympress news relay" (status.ssoggy.com), and the Symbian heartbeat on a1 |

`relay.env`:

```
SYMPRESS_HOST=127.0.0.1
SYMPRESS_PORT=8790
SYMPRESS_OPEN=1
SYMPRESS_RETENTION_DAYS=30
SYMPRESS_RETENTION_ITEMS=100
```

**The certificate is part of the app.** `phone/certs/relay.crt` is `/etc/nginx/symbiscord/relay.crt` (valid until 2036). If
that certificate is ever replaced, copy the new one into the app and release it first, or installed phones can't connect.

### Automatic deploys

A push to `main` that touches `apps/press/relay/` runs **press / Deploy relay** (`.github/workflows/press-deploy-relay.yml`):
the relay tests, then `deploy <commit>` over SSH, then `smoke.py` signs up on the public relay the way a new phone does.

The deploy key can only run `/home/ubuntu/sympress/deploy.sh` (a forced command). That script accepts commits on `main`
only, opens a Better Stack maintenance report and pauses the monitor, restarts, checks `/health`, goes back to the old
commit if that fails, and closes the report. It needs a Better Stack API token in `/home/ubuntu/sympress/betterstack.token`
(mode 600) and restarts nothing without it. Each run adds lines to `/home/ubuntu/sympress/deploy.log`.

`deploy.sh` and the nginx file are **not** updated by deploys (a commit can't change what the key may run). Copy them by hand.

One-time setup, from the repo root:

```sh
ssh-keygen -t ed25519 -N "" -C sympress-deploy -f /tmp/sympress-deploy
ssh a1 'mkdir -p -m 700 sympress' && scp apps/press/relay/deploy/deploy.sh a1:sympress/deploy.sh && ssh a1 chmod 700 sympress/deploy.sh
echo "command=\"/home/ubuntu/sympress/deploy.sh\",restrict $(cat /tmp/sympress-deploy.pub)" | ssh a1 'cat >> ~/.ssh/authorized_keys'
gh api -X PUT repos/SSoggyTacoMan/ssoggy-symbian/environments/sympress-relay
gh secret set SYMPRESS_DEPLOY_KEY --env sympress-relay < /tmp/sympress-deploy
gh secret set SYMPRESS_DEPLOY_HOST --env sympress-relay --body "ubuntu@84.235.185.250"
ssh-keyscan -t ed25519 84.235.185.250 2>/dev/null | gh secret set SYMPRESS_HOST_KEY --env sympress-relay
rm /tmp/sympress-deploy /tmp/sympress-deploy.pub
```

Compare the host key with the server's own (`ssh a1 cat /etc/ssh/ssh_host_ed25519_key.pub`).

## Service (another machine)

```sh
sudo useradd --system --create-home --home-dir /srv/sympress sympress
sudo -u sympress git clone https://github.com/SSoggyTacoMan/ssoggy-symbian.git /srv/sympress/src
cd /srv/sympress/src/apps/press/relay
sudo -u sympress uv sync --python 3.13 --frozen --no-install-project   # without uv: see a1's /srv/sympress/tool venv
sudo cp deploy/sympress-relay.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now sympress-relay
curl -s http://127.0.0.1:8790/api/v1/health
```

Settings go in `/srv/sympress/relay.env` (mode 600), one `NAME=value` per line; see [../README.md](../README.md). Make the
pairing code on the relay's page (`http://<server's address>:8790/`); the service doesn't print it, so it stays out of the journal.

Back up `/srv/sympress/data/sympress.db`. Copy it with `sqlite3 sympress.db ".backup copy.db"` while the relay runs.

## TLS in front (optional)

`nginx-sympress.conf` is the block a1 runs. Elsewhere, change `server_name` and the certificate paths, and drop
`listen 9443` unless something else there already offers TLS 1.0 on that port. On a shared server: add this file only,
never edit another site's, and run `nginx -t` before every reload. With nginx in front:

- set `SYMPRESS_HOST=127.0.0.1` and `SYMPRESS_RELAY_KEY`,
- the relay's own page is not passed on; open it through an SSH tunnel (`ssh -L 8790:127.0.0.1:8790 <server>`).
