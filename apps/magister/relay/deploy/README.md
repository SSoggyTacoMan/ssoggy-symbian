# Running the relay all the time

Two ways: **at home**, for yourself, or **the public relay** on a1, which the app has built in.

## The public relay on a1

| What | Where |
|---|---|
| Phone address (built in, `phone/qml/js/config.js`) | `https://symmagister.ssoggy.com:9443` |
| Page to sign in on a computer | `https://symmagister.ssoggy.com` |
| Service | `symmagister-relay` ([`symmagister-relay.service`](symmagister-relay.service)), user `symmagister`, on `127.0.0.1:8791` only |
| Code and data | `/srv/symmagister/src` (a clone of this repo), `/srv/symmagister/data/accounts` (one encrypted file per phone) |
| Settings | `/srv/symmagister/relay.env` (mode 600), below |
| nginx | `/etc/nginx/sites-available/symmagister.conf`, a copy of [`nginx-symmagister-public.conf`](nginx-symmagister-public.conf) |
| Certificates | `:9443` Symbiscord's self-signed one, built into the app; `:443` Let's Encrypt (certbot, webroot `/var/www/acme`) |
| DNS | `symmagister.ssoggy.com` A record, DNS only |
| Monitoring | The Symbian heartbeat on a1 (`/usr/local/sbin/symbian-heartbeat`, Better Stack "Symbian apps + store"). There is no monitor of its own: the plan's limit is reached |

```
SYMMAGISTER_HOST=127.0.0.1
SYMMAGISTER_PORT=8791
SYMMAGISTER_OPEN=1
SYMMAGISTER_PUBLIC_URL=symmagister.ssoggy.com
```

**What the server can and can't read.** An account's file is encrypted with a key made from the phone's token, and the
relay stores no token. So a stolen disk or backup is useless. But while somebody uses the app, and up to 20 minutes after,
their key and data are in the relay's memory: whoever is root on a1 could read them then. Don't promise more than that.

**The certificate is part of the app.** `phone/certs/relay.crt` is `/etc/nginx/symbiscord/relay.crt` (valid until 2036). Put a
new one in the app and release that first, or installed phones can't connect.

### Updating it

By hand; there is no deploy workflow. Open a Better Stack maintenance report and pause the heartbeat first, close both after.

```sh
cd /srv/symmagister/src
sudo -u symmagister -H git fetch -q origin main
sudo -u symmagister -H git checkout -q --detach <commit on main>
sudo -u symmagister -H sh -c 'cd apps/magister/relay && /srv/symmagister/tool/bin/uv sync -q --python 3.13 --frozen --no-dev --no-install-project'
sudo systemctl restart symmagister-relay
```

Then, on any computer, from the repo root (it makes an account and removes it again):

```sh
python3 apps/magister/relay/deploy/smoke.py https://symmagister.ssoggy.com:9443 --page https://symmagister.ssoggy.com \
    --cert apps/magister/phone/certs/relay.crt
```

## At home

For a Linux machine on the home network.

```sh
git clone https://github.com/SSoggyTacoMan/ssoggy-symbian.git ~/ssoggy-symbian
cd ~/ssoggy-symbian/apps/magister/relay
uv sync --no-dev                # or: python3 -m venv .venv && .venv/bin/pip install -e .

mkdir -p -m 700 ~/symmagister/data
( umask 077; printf 'SYMMAGISTER_SECRET_KEY=%s\nSYMMAGISTER_RELAY_KEY=%s\n' \
    "$(openssl rand -hex 24)" "$(openssl rand -hex 12)" > ~/symmagister/relay.env )

sudo cp deploy/symmagister.service /etc/systemd/system/      # fix User and the paths in it
sudo systemctl daemon-reload && sudo systemctl enable --now symmagister
curl -s http://127.0.0.1:8787/api/v1/health                  # {"ok":true,…}
```

Read the relay key once with `grep RELAY_KEY ~/symmagister/relay.env`, then sign in and pair as in [../README.md](../README.md).

- **Logs:** `journalctl -u symmagister`. They have no names, grades, messages or tokens in them.
- **Pairing code without the page:** run `--pair` with the service's settings, in `relay/`:
  `( set -a; . ~/symmagister/relay.env; SYMMAGISTER_DATA_DIR=~/symmagister/data .venv/bin/python -m symmagister_relay --pair )`
- **Port:** 8787/tcp on the home network only. Don't forward it on the router. For use away from home, use a VPN to the
  home network.
- **HTTPS for the relay page:** [`nginx-symmagister.conf`](nginx-symmagister.conf) is an example for the home network. Another
  proxy has to do the same: set `X-Real-IP` (the guess limits count per address) and `X-Forwarded-Proto`, and give
  `/api/v1/events` a read timeout over 30 s.
