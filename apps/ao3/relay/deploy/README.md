# Symao3 relay on a1

**Nothing here has been applied to a1.** These are the files and steps. a1 is shared with other tenants:
add files, never edit another site's config, run `nginx -t` before every reload.

```
phone --TLS 1.0-1.2, self-signed cert pinned on first use--> a1:9448 (nginx) --> 127.0.0.1:8803 (ao3relay)
```

The relay does not talk to AO3. You download an EPUB with AO3's own **Download** button in a browser and upload
it to the relay (a page at `https://<a1>:9448/upload`, or `curl`). The relay renders it into small chunks the
phone reads.

Ports: **8803** (relay, localhost only) and **9448** (nginx). Other relays use 8800-8802, 8080, 8090, 9445 and
9447 according to this repo's docs; check what a1 really has open first:

```sh
ssh a1 'ss -ltn | grep -E ":(8803|9448)\b" || echo both free'
```

## Install (Ubuntu, user `ubuntu`)

1. Code and venv:

   ```sh
   ssh a1
   git clone https://github.com/SSoggyTacoMan/ssoggy-symbian.git ~/ao3relay-src   # or copy apps/ao3/relay
   mkdir -p ~/ao3relay/data && cp -r ~/ao3relay-src/apps/ao3/relay ~/ao3relay/relay
   python3 -m venv ~/ao3relay/.venv && ~/ao3relay/.venv/bin/pip install -e ~/ao3relay/relay
   ```

2. The relay key (the phone sends it as `X-Relay-Key`; do not reuse another app's secret):

   ```sh
   umask 077; echo "AO3RELAY_KEY=$(openssl rand -hex 24)" > ~/ao3relay/relay.env
   ```

   Read it back only on a1 when you type it into the phone: `cat ~/ao3relay/relay.env`.

3. Service:

   ```sh
   sudo cp ~/ao3relay/relay/deploy/ao3relay.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now ao3relay
   curl -s http://127.0.0.1:8803/v1/health        # {"ok": true}
   ```

4. nginx, with a certificate for the phone to pin:

   ```sh
   sudo mkdir -p /etc/nginx/ao3relay && cd /etc/nginx/ao3relay
   sudo openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=belle.ssoggy.com" -keyout relay.key -out relay.crt
   sudo chmod 600 relay.key
   sudo openssl dhparam -out dhparam.pem 2048
   sudo cp ~/ao3relay/relay/deploy/nginx-ao3.conf /etc/nginx/sites-available/ao3relay.conf
   sudo ln -s /etc/nginx/sites-available/ao3relay.conf /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   ```

5. Open TCP **9448** the way the other relays' ports are open: the VCN security list (Networking > your VCN >
   Security Lists > Add Ingress Rule) and the server's iptables, before its final REJECT:

   ```sh
   sudo iptables -I INPUT 5 -p tcp --dport 9448 -j ACCEPT
   sudo netfilter-persistent save
   ```

## Check it

```sh
KEY=$(grep ^AO3RELAY_KEY ~/ao3relay/relay.env | cut -d= -f2)
curl -sk https://127.0.0.1:9448/health                                              # ok
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:9448/v1/library         # 403 (no key)
curl -sk -H "X-Relay-Key: $KEY" https://127.0.0.1:9448/v1/library                   # {"books": []}
curl -sk -H "X-Relay-Key: $KEY" --data-binary @fic.epub https://127.0.0.1:9448/v1/upload
openssl s_client -connect 127.0.0.1:9448 -tls1 </dev/null 2>&1 | grep -E 'Protocol|Cipher'   # old phones' TLS
```

**Certificate trust:** the app keeps the certificate it first sees at the relay's address and accepts only that
one there (`phone/src/pinning.h`; not yet tried on a phone). That holds for a certificate from an authority
too, so renewing one (every 90 days with Let's Encrypt) also needs *Forget relay certificate*. Settings shows its SHA-1; compare it with
`sudo openssl x509 -in /etc/nginx/ao3relay/relay.crt -noout -fingerprint -sha1`. If you replace `relay.crt`,
each phone needs *Forget relay certificate* in Settings.

## What lives in the data dir (back it up)

`~/ao3relay/data/` holds one `<book-id>.json` (rendered book), `<book-id>.meta.json` (tiny listing/TOC sidecar
the API reads instead of the big book file) and optional `<book-id>.cover` per book, plus
`progress.json` (last reading position per book) and `bookmarks.json`. All are rewritten atomically
(tmp + rename), so a crash never leaves half a file; deleting a book removes all four.

## Automatic deploys from GitHub (optional)

`.github/workflows/ao3-deploy-relay.yml` runs the relay tests on a push to `main` that touches `apps/ao3/relay/`,
then asks a1 to deploy that commit. It follows the Symbiscord setup
([apps/discord/relay/deploy/README.md](../../../discord/relay/deploy/README.md)): a deploy key tied to a forced
command that can only run `~/ao3relay/deploy.sh deploy <40-char commit id>`. The script refuses commits not on
`main` or older than the commit already live (`~/ao3relay/deployed.sha`, checked under the lock, since GitHub may
start queued runs out of order), copies the new code in, restarts `ao3relay`, checks `/v1/health`, and rolls back if
the install, the restart or the health check fails.
**It is off until you finish this and set `AO3_DEPLOY_ENABLED=true`**; nothing here has been run.

One-time setup, from the repo root (nothing secret is printed; the private key is deleted at the end):

```bash
ssh-keygen -t ed25519 -N "" -C ao3relay-deploy -f /tmp/ao3relay-deploy
scp apps/ao3/relay/deploy/deploy.sh a1:ao3relay/deploy.sh && ssh a1 chmod 755 ao3relay/deploy.sh
ssh a1 "echo 'command=\"/home/ubuntu/ao3relay/deploy.sh\",restrict $(cat /tmp/ao3relay-deploy.pub)' >> ~/.ssh/authorized_keys"
```

The deploy user must be allowed to restart only this unit without a password. On a1, `sudo visudo -f /etc/sudoers.d/ao3relay`
and add the line below (check how the other relays' rule looks there and match it):

```
ubuntu ALL=(root) NOPASSWD: /usr/bin/systemctl restart ao3relay
```

`deploy.sh` clones the repo through the `github-symbian-apps` SSH alias that the Symbiscord deploy uses. Check it exists in
a1's `~/.ssh/config` (or set `SYMBIAN_APPS_REPO`). Then give GitHub the key, a1's address and its host key, in an
environment called `ao3-relay`:

```bash
gh api -X PUT repos/SSoggyTacoMan/ssoggy-symbian/environments/ao3-relay
gh secret set AO3_DEPLOY_KEY --env ao3-relay < /tmp/ao3relay-deploy
gh secret set AO3_DEPLOY_HOST --env ao3-relay --body "ubuntu@84.235.185.250"
ssh-keyscan -t ed25519 84.235.185.250 2>/dev/null | gh secret set AO3_HOST_KEY --env ao3-relay
rm /tmp/ao3relay-deploy /tmp/ao3relay-deploy.pub
gh variable set AO3_DEPLOY_ENABLED --body true
```

Compare the host key fingerprints before trusting it (`ssh-keyscan -t ed25519 84.235.185.250 | ssh-keygen -lf -` against
`ssh a1 ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`). Try it: Actions > ao3 / Deploy relay > Run workflow on `main`,
then `ssh a1 tail -3 ao3relay/deploy.log`. To turn it off, set `AO3_DEPLOY_ENABLED` to anything else, or remove the
`ao3relay-deploy` line from `~/.ssh/authorized_keys`.

## Error reports to Sentry (optional)

Off unless `SENTRY_DSN` is set in `~/ao3relay/relay.env` (then restart `ao3relay`). Optional:
`SENTRY_ENVIRONMENT` (default `production`), `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` (0 to 1;
default `0.1`, or `1.0` when the environment is `development`).

Sent: the error and its stack trace, the route's pattern (`/v1/book/{id}`), warnings and errors from
the log, and the timing of one request in ten. Not sent: bodies, headers, cookies, query strings,
local variables, request addresses, client addresses, info lines and the command lines of programs
the relay starts. Text that is left goes through a filter for the relay key, which doesn't know
prose: an exception that quotes a book would carry it. `tests/test_observability.py` checks the real
payload; run it after every `sentry-sdk` update, because a new SDK version can collect something new
by default.

## Security notes

- TLS 1.0 is allowed on port 9448 only. The link carries book text and the relay key, so use a key made for
  this relay. No AO3 account or password is ever involved.
- The relay listens on 127.0.0.1 and refuses to start without a key of 16+ characters.
- Uploads are capped at 25 MB, and EPUBs are checked for zip bombs and unsafe XML before import.
- Delete a book with `DELETE /v1/book/<id>` (same key header).
