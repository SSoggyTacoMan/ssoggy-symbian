# Running the relay all the time

**Nothing here has been installed anywhere.** These are the files and the steps, for a Linux machine on the home network.
There is no deploy workflow on purpose: where this relay should live is still open (`docs/ROADMAP.md`).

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
  `/api/v1/events` a read timeout over 30 s. A public address needs a decision by the owner first.
