# Running the Sympress relay as a service

**Nothing here has been applied to a server.** At home you need only the systemd unit, on any Linux machine that is always on.
The nginx block is for when the phone reaches the relay over a network you don't trust. There is no automatic deploy.

## Service

```sh
sudo useradd --system --create-home --home-dir /srv/sympress sympress
sudo -u sympress git clone https://github.com/SSoggyTacoMan/ssoggy-symbian.git /srv/sympress/src
cd /srv/sympress/src/apps/press/relay
sudo -u sympress uv sync --python 3.13 --frozen --no-install-project
sudo cp deploy/sympress-relay.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now sympress-relay
curl -s http://127.0.0.1:8790/api/v1/health
```

Settings go in `/srv/sympress/relay.env` (mode 600), one `NAME=value` per line; see [../README.md](../README.md). Make the
pairing code on the relay's page (`http://<server's address>:8790/`); the service doesn't print it, so it stays out of the journal.

Back up `/srv/sympress/data/sympress.db`. Copy it with `sqlite3 sympress.db ".backup copy.db"` while the relay runs.

## TLS in front (optional)

`nginx-sympress.conf` listens on 9449 with TLS 1.0 to 1.2, for the phone's old Qt. On a shared server: add this file only, never
edit another site's, and run `nginx -t` before every reload. With nginx in front:

- set `SYMPRESS_HOST=127.0.0.1` and `SYMPRESS_RELAY_KEY`,
- the relay's own page is not passed on; open it through an SSH tunnel (`ssh -L 8790:127.0.0.1:8790 <server>`).

Whether an N8 accepts the self-signed certificate is not tested ([../../docs/HARDWARE.md](../../docs/HARDWARE.md)).
