# Running the Sympress relay as a service

At home you need only the systemd unit, on any Linux machine that is always on. The nginx block is for when the phone
reaches the relay over a network you don't trust. There is no automatic deploy.

## On a1 (set up 2026-12-26)

| What | Where |
|---|---|
| Phone address | `https://sympress.ssoggy.com` (TLS 1.2+), or `https://sympress.ssoggy.com:9443` for a stock phone (TLS 1.0) |
| Service | `sympress-relay`, user `sympress`, listening on `127.0.0.1:8790` only |
| Code and data | `/srv/sympress/src` (a clone of this repo), `/srv/sympress/data` |
| Settings | `/srv/sympress/relay.env` (mode 600): host, port and the relay key |
| nginx | `/etc/nginx/sites-available/sympress.conf`, a copy of `nginx-sympress.conf` |
| Certificate | Let's Encrypt, RSA, renewed by certbot (webroot `/var/www/acme`) |
| DNS | `sympress.ssoggy.com` A record, DNS only |

Type the address on the phone **with `https://`**: without it the phone assumes plain HTTP on port 8790, which is closed.

Make a pairing code on the relay's page, which is not public. On your computer:

```sh
ssh a1 sudo grep RELAY_KEY /srv/sympress/relay.env     # the page's password (any user name)
ssh -L 8790:127.0.0.1:8790 a1                          # then open http://127.0.0.1:8790/
```

Update to the latest `main`:

```sh
ssh a1
sudo -u sympress -H git -C /srv/sympress/src pull --ff-only
cd /srv/sympress/src/apps/press/relay
sudo -u sympress -H /srv/sympress/tool/bin/uv sync --python 3.13 --frozen --no-install-project
sudo systemctl restart sympress-relay
curl -s http://127.0.0.1:8790/api/v1/health
```

Not yet known: whether an N8 trusts the certificate. Its chain ends at ISRG Root X1, which stock Belle's certificate
store predates, and Sympress does not pin certificates. If the phone refuses it, install that root certificate on the
phone, and note the result in [HARDWARE.md](../../docs/HARDWARE.md) row H5.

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
