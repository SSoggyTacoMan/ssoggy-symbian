# Running the relay on a server

The relay can run on an always-on Linux server instead of your computer.
The phone then connects over the internet instead of your home WLAN.

**Security:** the phone talks to the relay over HTTPS on port 8801. The
relay makes its own certificate on first start (in
`~/.config/symspot/tls/`); the phone shows its fingerprint while pairing
and pins it, so compare it with the one on the setup page. Plain HTTP
(port 8800) stays for the setup page and the LAN: don't open it to the
internet.

People set it up from any computer's browser on its **setup site**, such as
`https://symspot.example.com` (nginx in front of the relay gives it a real
certificate). **Anyone with a Symspot phone can make an account there:** the
code the phone shows, typed on the site, makes the account and pairs the
phone. Each account is separate (its own Spotify app, sign-in, player and
phones), and a browser only ever sees its own. Later computers sign in with a
code from a paired phone.

Each account runs its own player (librespot, about 20 MB of memory while
it plays), so the relay takes at most 10 accounts (`SYMSPOT_MAX_ACCOUNTS`),
at most 3 new ones per address a day, and removes accounts that never saved
a Client ID after a day. As in Spotifast, every account registers its own
Spotify developer app (the site explains how): the relay has no app of its
own that strangers could use up, and Spotify lets only five people use one.
Streaming Spotify for other people from your server may not sit well with
Spotify's terms: share the site with friends, not the whole internet.

The phone needs TLS 1.0 or newer in its Qt (Reborn CFW has TLS 1.2). It
talks to the relay directly on port 8801, not through nginx, so it doesn't
need TLS 1.2 or today's certificate authorities.

## Install (Ubuntu 24.04, user `ubuntu`)

```sh
sudo apt-get install -y rustup build-essential pkg-config ffmpeg git python3-venv fonts-noto-core fonts-noto-cjk   # fonts: lyrics cards
rustup default stable
# librespot, with only what a headless relay needs (its audio goes to a pipe)
cargo install librespot --version 0.8.0 --locked \
    --no-default-features --features rustls-tls-webpki-roots,with-libmdns

# the monorepo, checked out as ~/symspot (update.sh expects that path)
git clone https://github.com/SSoggyTacoMan/ssoggy-symbian.git ~/symspot
python3 -m venv ~/symspot/.venv
~/symspot/.venv/bin/pip install -e ~/symspot/apps/spotify/relay

sudo cp ~/symspot/apps/spotify/relay/deploy/symspot-relay.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now symspot-relay
journalctl -u symspot-relay -f      # its log
```

## Setup site

1. A DNS **A record** for a name such as `symspot.example.com` → the
   server's address. On Cloudflare make it *DNS only* (grey cloud): the phone
   connects to port 8801 on the same name, which Cloudflare's proxy doesn't
   pass.
2. nginx and a certificate (ports 80 and 443 open):

   ```sh
   sudo apt-get install -y nginx certbot python3-certbot-nginx
   sudo cp ~/symspot/apps/spotify/relay/deploy/nginx-symspot.conf /etc/nginx/sites-available/symspot.conf
   sudo nano /etc/nginx/sites-available/symspot.conf        # server_name
   sudo ln -s /etc/nginx/sites-available/symspot.conf /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   sudo certbot --nginx -d symspot.example.com --redirect
   ```

3. Tell the relay its address, and restart it:

   ```sh
   sudo systemctl edit symspot-relay
   #   [Service]
   #   Environment=SYMSPOT_PUBLIC_URL=https://symspot.example.com
   #   Environment=SYMSPOT_MAX_ACCOUNTS=10
   #   Environment=SYMSPOT_AUTOPLAY=on    # similar songs after a list ends; off, or "" for Spotify's setting
   sudo systemctl restart symspot-relay
   ```

4. Each person: open Symspot on the phone. A build whose built-in relay is
   this site (`phone/qml/js/config.js`) connects by itself; otherwise type
   `symspot.example.com`. The phone shows a link such as
   `symspot.example.com/c/KQ7M4HXT` and its QR code: open it on a computer
   or another phone and press **Continue** (that makes the account; only do
   it for a code your own phone shows). Then, on the site: register a
   Spotify app with redirect URI `https://symspot.example.com/login` and
   **Sign in with Spotify**. The phone player signs in with that same login.

   If the phone player can't use that login, the site shows **Approve
   playback**: Spotify then sends the browser to a
   `http://127.0.0.1:5588/login?code=…` page that won't load: paste that
   address into the box on the site.

   People who signed in before Symspot could edit playlists press **Sign in
   again** on the site once.

To sign in another computer later: on the phone, **Settings → Sign in on a
computer** shows a code (valid once, for ten minutes).

## Firewall

Two layers on Oracle Cloud: the VCN's security list (in the web console:
Networking → your VCN → Security Lists → Add Ingress Rule, TCP 8801) and the
server's own iptables, before its final REJECT rule:

```sh
sudo iptables -I INPUT 5 -p tcp --dport 8801 -j ACCEPT
sudo netfilter-persistent save
```

Add `-s YOUR.HOME.IP.0/24` (and the same source in the VCN rule) to let only
your home in. To check from the server that HTTPS answers, and with which
TLS versions:

```sh
curl -sk https://127.0.0.1:8801/v1/health
openssl s_client -connect 127.0.0.1:8801 -tls1_2 </dev/null | grep -E 'Protocol|Cipher'
```

## On the phone

When the phone finds no relay on its WLAN it connects to its built-in relay
(`defaultRelay` in `phone/qml/js/config.js`; "" turns that off), or you type
the site's name on the Welcome screen: `symspot.example.com` (the phone adds
`https://` and port 8801). It shows a link with its code, a QR code of that
link, the code itself (`KQ7M-4HXT`) and the relay's key, such as
`A1B2 C3D4 E5F6 0718`. The site shows the key too: check they match.

## Error reports to Sentry (optional)

Off unless `SENTRY_DSN` is set. Set it with `sudo systemctl edit symspot-relay`
(`Environment=SENTRY_DSN=...`), then restart. Optional: `SENTRY_ENVIRONMENT` (default `production`),
`SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` (0 to 1; default `0.1`, or `1.0` when the environment
is `development`).

Sent: the error and its stack trace, the route's pattern (`/c/{code}`), warnings and errors from the
log, and the timing of one request in ten. Not sent: bodies, headers, cookies, query strings, local
variables, request addresses, client addresses, info lines and the command lines of programs the
relay starts. Text that is left goes through `symspot_relay/redact.py`.
`tests/test_observability.py` checks the real payload; run it after every `sentry-sdk` update,
because a new SDK version can collect something new by default.

## librespot: pinned, and how to move the pin

librespot is pinned to **0.8.0** (the install line above). Spotify changes its
servers without notice, and a new librespot can change its log lines and
events, which `librespot.py` reads. Both can break playback (PLAN.md risk R2).

- **Is it broken?** `GET /v1/status` (paired phone; also on the Phone test
  page) reports `canary.librespot`: `ok`, `idle`, `starting`, `signed_out`,
  `missing` or `broken`. `broken` means librespot stopped with an error, or a
  song played on the phone for 20 s without sound. `tools.librespot` shows the
  installed version. The canary never starts playback by itself.
- **Moving the pin:** on a computer, `cargo install librespot --version X.Y.Z
  --locked ...` (same features), then check what `librespot.py` relies on:
  `librespot --help` still lists every flag in `Librespot._player_args`
  (checked for 0.8.0 on 2026-12-11: `--backend pipe`, `--format S16`,
  `--cache-size-limit`, `--enable-volume-normalisation`, `--onevent`,
  `--disable-discovery`; gapless is on by default, `--disable-gapless` turns it
  off; `--autoplay {on|off}` exists and the relay passes `SYMSPOT_AUTOPLAY`,
  default `on`), and the log lines in `_BAD_CREDS`, `_PREMIUM` and
  `_UNAVAILABLE` still appear in the binary (`strings $(which librespot) | grep
  "is not available"`). Run the relay tests, play a song on the phone for a
  few minutes, then change the version above and on the server.
- **Going back:** `cargo install librespot --version 0.8.0 --locked --force ...`
  and `sudo systemctl restart symspot-relay`.

## Updating

```sh
~/symspot/apps/spotify/relay/deploy/update.sh
```

It checks out the latest `main`, installs it (with any new dependencies),
restarts the relay and waits for `/v1/health`. If the relay doesn't answer
within 30 seconds it goes back to the commit it ran before.

### Automatically, from GitHub Actions

The `deploy` job in `.github/workflows/spotify-relay.yml` runs `update.sh` over SSH
after the relay tests pass on a push to `main` that changes `apps/spotify/relay/` (or from
**Actions → spotify / relay → Run workflow**). So merging relay changes to `main` deploys them. Its key may run only that script:

1. Make a key for it, on your computer:

   ```sh
   ssh-keygen -t ed25519 -N "" -C github-actions-symspot -f relay_deploy_key
   ```

2. On the server, add `relay_deploy_key.pub` to `~/.ssh/authorized_keys`
   with a forced command, so the key can't open a shell:

   ```
   command="/home/ubuntu/symspot/apps/spotify/relay/deploy/update.sh",restrict ssh-ed25519 AAAA... github-actions-symspot
   ```

3. Three repository secrets (Settings → Secrets and variables → Actions),
   from your computer:

   ```sh
   gh secret set RELAY_SSH_KEY < relay_deploy_key
   ssh-keyscan -t ed25519 SERVER_IP | gh secret set RELAY_KNOWN_HOSTS
   printf SERVER_IP | gh secret set RELAY_HOST
   rm relay_deploy_key
   ```

   Check that the key `ssh-keyscan` prints matches the one in your own
   `~/.ssh/known_hosts` for the server (`ssh-keygen -F SERVER_IP -l`).

The user `ubuntu` needs `sudo systemctl restart` without a password (the
default on Oracle Cloud's Ubuntu).
